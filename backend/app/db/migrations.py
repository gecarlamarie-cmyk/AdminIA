"""Moteur de migrations SQLite versionnées, atomiques et idempotentes (sans ORM)."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.db.connection import (
    DatabaseConnectionConfig,
    DatabaseError,
    DatabaseManager,
    transaction,
)

DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parent / "schema"
_MIGRATION_FILENAME_RE = re.compile(r"^(?P<seq>\d{3})_(?P<slug>[a-z0-9_]+)\.sql$")

_CREATE_SCHEMA_MIGRATIONS_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY CHECK (length(trim(version)) > 0),
    applied_at TEXT NOT NULL CHECK (length(trim(applied_at)) > 0),
    checksum TEXT NOT NULL CHECK (length(checksum) = 64)
)
"""


class MigrationError(DatabaseError):
    """Erreur de base du mécanisme de migrations SQLite."""


class MigrationDiscoveryError(MigrationError):
    """Levée lorsque les fichiers de migration sont absents, invalides ou ambigus."""


class MigrationChecksumError(MigrationError):
    """Levée si un fichier de migration déjà appliqué a été modifié sur disque."""


class MigrationExecutionError(MigrationError):
    """Levée lorsqu'une migration SQL échoue (annulée atomiquement via ROLLBACK)."""


@dataclass(frozen=True, slots=True)
class MigrationFile:
    """Description immuable d'un script SQL versionné découvert sur disque."""

    sequence: int
    version: str
    path: Path
    sql: str
    checksum: str


@dataclass(frozen=True, slots=True)
class AppliedMigration:
    """Enregistrement lu depuis la table `schema_migrations`."""

    version: str
    applied_at: str
    checksum: str


@dataclass(frozen=True, slots=True)
class MigrationResult:
    """Compte-rendu d'exécution idempotente des migrations."""

    applied_versions: tuple[str, ...]
    skipped_versions: tuple[str, ...]
    current_version: str | None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _compute_checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _strip_sql_comments(statement: str) -> str:
    """Retire les commentaires SQL `--` et `/* ... */` pour détecter les blocs vides."""
    without_block = re.sub(r"/\*.*?\*/", "", statement, flags=re.DOTALL)
    lines = [re.sub(r"--.*$", "", line) for line in without_block.splitlines()]
    return "\n".join(lines).strip()


def split_sql_statements(sql: str) -> tuple[str, ...]:
    """Découpe un script SQL en instructions individuelles via `sqlite3.complete_statement`.

    Évite `conn.executescript()`, qui déclenche un `COMMIT` implicite et casse
    l'atomicité des transactions de migration en Python/SQLite.
    """
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql.splitlines(keepends=True):
        buffer.append(line)
        candidate = "".join(buffer)
        if sqlite3.complete_statement(candidate):
            cleaned = _strip_sql_comments(candidate)
            if cleaned:
                statements.append(candidate.strip())
            buffer.clear()

    trailing = "".join(buffer)
    if _strip_sql_comments(trailing):
        raise MigrationExecutionError(
            "Instruction SQL incomplète en fin de fichier de migration (point-virgule manquant)."
        )
    if not statements:
        raise MigrationExecutionError("Le fichier de migration ne contient aucune instruction SQL.")
    return tuple(statements)


def discover_migrations(schema_dir: Path | None = None) -> tuple[MigrationFile, ...]:
    """Découvre, valide et ordonne les scripts `NNN_nom.sql` du répertoire de schéma."""
    target_dir = (schema_dir or DEFAULT_SCHEMA_DIR).resolve()
    if not target_dir.exists() or not target_dir.is_dir():
        raise MigrationDiscoveryError(
            f"Répertoire de migrations SQLite introuvable : {target_dir}"
        )

    discovered: list[MigrationFile] = []
    seen_sequences: dict[int, str] = {}

    for entry in sorted(target_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith("."):
            continue
        if entry.is_symlink():
            raise MigrationDiscoveryError(
                f"Lien symbolique interdit dans le répertoire de migrations : {entry.name}"
            )
        if not entry.is_file():
            continue

        match = _MIGRATION_FILENAME_RE.match(entry.name)
        if not match:
            raise MigrationDiscoveryError(
                f"Nom de fichier de migration invalide : {entry.name!r} "
                "(format attendu : NNN_description_snake_case.sql)."
            )

        resolved_file = entry.resolve()
        if not resolved_file.is_relative_to(target_dir):
            raise MigrationDiscoveryError(
                f"Fichier de migration hors du répertoire autorisé : {entry.name}"
            )

        seq = int(match.group("seq"))
        if seq < 1:
            raise MigrationDiscoveryError(
                f"Numéro de migration invalide (doit être >= 001) : {entry.name}"
            )
        if seq in seen_sequences:
            raise MigrationDiscoveryError(
                f"Numéro de migration dupliqué ({seq:03d}) : "
                f"{seen_sequences[seq]} et {entry.name}."
            )
        seen_sequences[seq] = entry.name

        try:
            sql_text = resolved_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise MigrationDiscoveryError(
                f"Impossible de lire la migration {entry.name} : {exc}"
            ) from exc

        discovered.append(
            MigrationFile(
                sequence=seq,
                version=entry.stem,
                path=resolved_file,
                sql=sql_text,
                checksum=_compute_checksum(sql_text),
            )
        )

    if not discovered:
        raise MigrationDiscoveryError(
            f"Aucun fichier de migration trouvé dans {target_dir}."
        )

    discovered.sort(key=lambda m: m.sequence)
    return tuple(discovered)


def ensure_migrations_table(conn: sqlite3.Connection) -> None:
    """Crée la table technique `schema_migrations` si elle n'existe pas encore."""
    try:
        conn.execute(_CREATE_SCHEMA_MIGRATIONS_SQL)
    except sqlite3.Error as exc:
        raise MigrationError(
            f"Impossible d'initialiser la table technique schema_migrations : {exc}"
        ) from exc


def get_applied_migrations(conn: sqlite3.Connection) -> dict[str, AppliedMigration]:
    """Retourne les migrations déjà appliquées indexées par version."""
    ensure_migrations_table(conn)
    try:
        rows = conn.execute(
            "SELECT version, applied_at, checksum FROM schema_migrations ORDER BY version ASC"
        ).fetchall()
    except sqlite3.Error as exc:
        raise MigrationError(
            f"Impossible de lire l'état des migrations appliquées : {exc}"
        ) from exc

    return {
        str(row[0]): AppliedMigration(
            version=str(row[0]),
            applied_at=str(row[1]),
            checksum=str(row[2]),
        )
        for row in rows
    }


_DISABLE_FK_RE = re.compile(
    r"\bpragma\s+(?:[a-z0-9_]+\.)?foreign_keys\s*=\s*(?:0|off|false|no)\b",
    flags=re.IGNORECASE,
)


def apply_migrations(
    conn: sqlite3.Connection,
    schema_dir: Path | None = None,
) -> MigrationResult:
    """Applique de façon idempotente et atomique les migrations SQL manquantes."""
    migrations = discover_migrations(schema_dir)
    applied = get_applied_migrations(conn)

    known_versions = {m.version for m in migrations}
    orphaned = sorted(version for version in applied if version not in known_versions)
    if orphaned:
        raise MigrationError(
            "La base contient des migrations absentes du code source : "
            + ", ".join(orphaned)
        )

    applied_now: list[str] = []
    skipped: list[str] = []

    for migration in migrations:
        existing = applied.get(migration.version)
        if existing is not None:
            if existing.checksum != migration.checksum:
                raise MigrationChecksumError(
                    f"Empreinte SHA-256 divergente pour la migration déjà appliquée "
                    f"'{migration.version}'."
                )
            skipped.append(migration.version)
            continue

        statements = split_sql_statements(migration.sql)
        try:
            with transaction(conn):
                for statement in statements:
                    if _DISABLE_FK_RE.search(_strip_sql_comments(statement)):
                        raise MigrationExecutionError(
                            f"La migration '{migration.version}' tente de désactiver "
                            "PRAGMA foreign_keys (interdit)."
                        )
                    conn.execute(statement)
                # Double contrôle à l'exécution : aucune migration ne doit couper foreign_keys.
                fk_state = conn.execute("PRAGMA foreign_keys").fetchone()
                if fk_state is None or int(fk_state[0]) != 1:
                    raise MigrationExecutionError(
                        f"La migration '{migration.version}' a désactivé PRAGMA foreign_keys."
                    )
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at, checksum) "
                    "VALUES (?, ?, ?)",
                    (migration.version, _utc_now_iso(), migration.checksum),
                )
        except MigrationError:
            raise
        except (sqlite3.Error, DatabaseError) as exc:
            raise MigrationExecutionError(
                f"Échec de la migration '{migration.version}' (annulée atomiquement) : {exc}"
            ) from exc

        applied_now.append(migration.version)

    current_version = migrations[-1].version if migrations else None
    return MigrationResult(
        applied_versions=tuple(applied_now),
        skipped_versions=tuple(skipped),
        current_version=current_version,
    )


def initialize_database(
    db_path: Path,
    *,
    config: DatabaseConnectionConfig | None = None,
    schema_dir: Path | None = None,
) -> MigrationResult:
    """Initialise la base SQLite (WAL, foreign_keys=ON, 0o600) et applique les migrations."""
    with DatabaseManager(db_path=db_path, config=config) as manager:
        manager.initialize()
        with manager.connection() as conn:
            return apply_migrations(conn, schema_dir=schema_dir)
