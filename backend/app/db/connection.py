"""Gestion fiable des connexions SQLite locales (WAL, clés étrangères, permissions privées)."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

DEFAULT_BUSY_TIMEOUT_MS = 5000
DEFAULT_JOURNAL_MODE = "WAL"
DEFAULT_SYNCHRONOUS: Literal["NORMAL", "FULL", "EXTRA"] = "NORMAL"

_SYNCHRONOUS_CODES: dict[str, int] = {
    "NORMAL": 1,
    "FULL": 2,
    "EXTRA": 3,
}
_CODE_TO_SYNCHRONOUS: dict[int, str] = {v: k for k, v in _SYNCHRONOUS_CODES.items()}


class DatabaseError(RuntimeError):
    """Erreur de base de la couche de persistance SQLite."""


class DatabaseConnectionError(DatabaseError):
    """Levée lorsque l'ouverture, la validation ou l'accès à la base SQLite échoue."""


class DatabaseConfigurationError(DatabaseError):
    """Levée lorsque les paramètres SQLite critiques (WAL, foreign_keys...) sont invalides."""


@dataclass(frozen=True, slots=True)
class DatabaseConnectionConfig:
    """Paramètres non sensibles appliqués systématiquement à chaque connexion SQLite."""

    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS
    synchronous: Literal["NORMAL", "FULL", "EXTRA"] = DEFAULT_SYNCHRONOUS

    def __post_init__(self) -> None:
        if not isinstance(self.busy_timeout_ms, int) or isinstance(self.busy_timeout_ms, bool):
            raise DatabaseConfigurationError("busy_timeout_ms doit être un entier positif.")
        if self.busy_timeout_ms < 1 or self.busy_timeout_ms > 60_000:
            raise DatabaseConfigurationError("busy_timeout_ms doit être compris entre 1 et 60000 ms.")
        if self.synchronous not in _SYNCHRONOUS_CODES:
            raise DatabaseConfigurationError(
                f"Mode synchronous interdit ou invalide : {self.synchronous!r} "
                "(valeurs autorisées : NORMAL, FULL, EXTRA)."
            )


@dataclass(frozen=True, slots=True)
class ConnectionPragmas:
    """Instantané vérifié des PRAGMA SQLite actifs sur une connexion."""

    journal_mode: str
    foreign_keys: bool
    busy_timeout_ms: int
    synchronous: str


def _validate_db_path(db_path: Path) -> Path:
    """Valide strictement le chemin du fichier SQLite (absolu, non lien symbolique, non répertoire)."""
    if not isinstance(db_path, Path):
        raise DatabaseConnectionError("Le chemin de la base SQLite doit être une instance de Path.")
    raw = str(db_path)
    if not raw or "\x00" in raw:
        raise DatabaseConnectionError("Chemin de base SQLite invalide.")
    if not db_path.is_absolute():
        raise DatabaseConnectionError("Le chemin de la base SQLite doit être absolu (XDG).")
    if db_path.is_symlink():
        raise DatabaseConnectionError(
            "Le fichier de base SQLite ne doit pas être un lien symbolique."
        )
    if db_path.exists() and db_path.is_dir():
        raise DatabaseConnectionError("Le chemin de la base SQLite pointe vers un répertoire.")
    return db_path


def _ensure_private_dir(directory: Path) -> None:
    """Crée le répertoire parent de la base avec des permissions privées (0o700)."""
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise DatabaseConnectionError(
            f"Impossible de créer le répertoire de données SQLite : {exc}"
        ) from exc
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass


def _ensure_private_file_permissions(db_path: Path) -> None:
    """Restreint les permissions (0o600) sur la base SQLite et ses fichiers auxiliaires WAL/SHM."""
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists() and not candidate.is_symlink():
            try:
                os.chmod(candidate, 0o600)
            except OSError:
                pass


def configure_connection(
    conn: sqlite3.Connection,
    config: DatabaseConnectionConfig,
    *,
    enable_wal: bool = False,
) -> None:
    """Applique les PRAGMA obligatoires sur une connexion SQLite existante.

    `PRAGMA foreign_keys = ON` et `PRAGMA busy_timeout` étant propres à chaque connexion,
    cette fonction doit être exécutée à chaque ouverture.
    """
    try:
        # Toujours activer les clés étrangères en premier et hors transaction.
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {config.busy_timeout_ms}")
        conn.execute(f"PRAGMA synchronous = {config.synchronous}")
        if enable_wal:
            conn.execute(f"PRAGMA journal_mode = {DEFAULT_JOURNAL_MODE}")
    except sqlite3.Error as exc:
        raise DatabaseConfigurationError(
            f"Impossible d'appliquer les paramètres SQLite obligatoires : {exc}"
        ) from exc


def verify_connection_settings(
    conn: sqlite3.Connection,
    *,
    expected_busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    expected_synchronous: Literal["NORMAL", "FULL", "EXTRA"] = DEFAULT_SYNCHRONOUS,
    require_wal: bool = True,
) -> ConnectionPragmas:
    """Lit et vérifie les PRAGMA critiques actifs sur la connexion."""
    try:
        fk_row = conn.execute("PRAGMA foreign_keys").fetchone()
        jm_row = conn.execute("PRAGMA journal_mode").fetchone()
        bt_row = conn.execute("PRAGMA busy_timeout").fetchone()
        sync_row = conn.execute("PRAGMA synchronous").fetchone()
    except sqlite3.Error as exc:
        raise DatabaseConfigurationError(
            f"Impossible de vérifier les paramètres SQLite : {exc}"
        ) from exc

    foreign_keys = bool(fk_row[0]) if fk_row is not None else False
    journal_mode = str(jm_row[0]).lower() if jm_row is not None else ""
    busy_timeout_ms = int(bt_row[0]) if bt_row is not None else -1
    sync_code = int(sync_row[0]) if sync_row is not None else -1
    synchronous = _CODE_TO_SYNCHRONOUS.get(sync_code, f"UNKNOWN({sync_code})")

    if not foreign_keys:
        raise DatabaseConfigurationError("PRAGMA foreign_keys doit être activé (ON) sur chaque connexion.")
    if require_wal and journal_mode != "wal":
        raise DatabaseConfigurationError(
            f"Le mode WAL est requis (mode actif détecté : {journal_mode!r})."
        )
    if busy_timeout_ms != expected_busy_timeout_ms:
        raise DatabaseConfigurationError(
            f"busy_timeout inattendu ({busy_timeout_ms} ms au lieu de {expected_busy_timeout_ms} ms)."
        )
    expected_code = _SYNCHRONOUS_CODES.get(expected_synchronous)
    if sync_code != expected_code:
        raise DatabaseConfigurationError(
            f"Mode synchronous inattendu ({synchronous!r} au lieu de {expected_synchronous!r})."
        )

    return ConnectionPragmas(
        journal_mode=journal_mode,
        foreign_keys=foreign_keys,
        busy_timeout_ms=busy_timeout_ms,
        synchronous=synchronous,
    )


def open_connection(
    db_path: Path,
    *,
    config: DatabaseConnectionConfig | None = None,
    enable_wal: bool = False,
    require_wal: bool = True,
) -> sqlite3.Connection:
    """Ouvre, configure et vérifie une connexion SQLite locale en mode autonome."""
    cfg = config or DatabaseConnectionConfig()
    validated = _validate_db_path(db_path)
    _ensure_private_dir(validated.parent)

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(
            str(validated),
            timeout=cfg.busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        configure_connection(conn, cfg, enable_wal=enable_wal)
        verify_connection_settings(
            conn,
            expected_busy_timeout_ms=cfg.busy_timeout_ms,
            expected_synchronous=cfg.synchronous,
            require_wal=require_wal,
        )
        _ensure_private_file_permissions(validated)
        return conn
    except DatabaseError:
        if conn is not None:
            close_connection(conn)
        raise
    except (sqlite3.Error, OSError) as exc:
        if conn is not None:
            close_connection(conn)
        raise DatabaseConnectionError(f"Échec de connexion à la base SQLite : {exc}") from exc


def close_connection(conn: sqlite3.Connection) -> None:
    """Ferme proprement une connexion SQLite (annule toute transaction ouverte non validée)."""
    try:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
    except sqlite3.Error:
        # La connexion peut déjà être fermée ou cassée : on tente tout de même close().
        pass
    try:
        conn.close()
    except sqlite3.Error:
        pass


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Exécute un bloc dans une transaction SQLite explicite (`BEGIN IMMEDIATE`)."""
    if conn.in_transaction:
        raise DatabaseError("Une transaction SQLite est déjà active sur cette connexion.")
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.Error as exc:
        raise DatabaseError(f"Impossible de démarrer la transaction SQLite : {exc}") from exc

    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        raise
    else:
        if not conn.in_transaction:
            raise DatabaseError(
                "La transaction SQLite a été clôturée prématurément avant la validation finale."
            )
        conn.execute("COMMIT")


class DatabaseManager:
    """Gestionnaire léger de connexions SQLite locales avec suivi et fermeture propre."""

    def __init__(
        self,
        db_path: Path,
        config: DatabaseConnectionConfig | None = None,
    ) -> None:
        self._db_path = _validate_db_path(db_path)
        self._config = config or DatabaseConnectionConfig()
        self._open_connections: list[sqlite3.Connection] = []

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def config(self) -> DatabaseConnectionConfig:
        return self._config

    @property
    def open_connection_count(self) -> int:
        return len(self._open_connections)

    def initialize(self) -> ConnectionPragmas:
        """Crée la base si absente, active le mode WAL et vérifie les paramètres requis."""
        conn = open_connection(
            self._db_path,
            config=self._config,
            enable_wal=True,
            require_wal=True,
        )
        try:
            pragmas = verify_connection_settings(
                conn,
                expected_busy_timeout_ms=self._config.busy_timeout_ms,
                expected_synchronous=self._config.synchronous,
                require_wal=True,
            )
            _ensure_private_file_permissions(self._db_path)
            return pragmas
        finally:
            close_connection(conn)

    def connect(self) -> sqlite3.Connection:
        """Ouvre une nouvelle connexion suivie avec `foreign_keys=ON` et vérification WAL."""
        conn = open_connection(
            self._db_path,
            config=self._config,
            enable_wal=False,
            require_wal=True,
        )
        self._open_connections.append(conn)
        return conn

    def release(self, conn: sqlite3.Connection) -> None:
        """Ferme une connexion suivie et la retire du registre interne."""
        try:
            self._open_connections.remove(conn)
        except ValueError:
            pass
        close_connection(conn)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Contexte ouvrant une connexion vérifiée et garantissant sa fermeture propre."""
        conn = self.connect()
        try:
            yield conn
        finally:
            self.release(conn)

    def close(self) -> None:
        """Ferme proprement toutes les connexions suivies encore ouvertes."""
        remaining = list(self._open_connections)
        self._open_connections.clear()
        for conn in remaining:
            close_connection(conn)

    def __enter__(self) -> DatabaseManager:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
