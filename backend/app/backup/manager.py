"""Gestionnaire de sauvegarde à chaud (sqlite3.backup) et de restauration sûre SQLite (L1.6).

Garanties :
- Aucune sauvegarde distante ni synchronisation.
- Aucun accès au Keyring / SecretStore : les secrets ne sont jamais sauvegardés.
- Aucun document personnel n'est inclus dans la sauvegarde SQLite.
- Vérification complète (permissions, manifeste, SHA-256, taille, integrity_check,
  foreign_key_check, version de schéma) avant toute restauration.
- La base existante n'est jamais écrasée avant validation complète de la copie restaurée,
  avec instantané de récupération préalable et retour arrière automatique en cas d'échec.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sqlite3
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.backup.manifest import (
    BACKUP_DATABASE_FILENAME,
    MANIFEST_FILENAME,
    BackupManifest,
    BackupManifestError,
    compute_file_sha256,
    load_manifest,
    save_manifest,
    validate_backup_id,
)
from app.core.logging import get_logger
from app.db.connection import (
    DEFAULT_BUSY_TIMEOUT_MS,
    DatabaseConnectionConfig,
    DatabaseManager,
    close_connection,
)
from app.security.file_permissions import (
    EXPECTED_DIR_MODE,
    EXPECTED_FILE_MODE,
    verify_path_permissions,
)

logger = get_logger("backup")

_BACKUP_PAGES_PER_STEP = 100
_RECOVERY_DIR_NAME = ".recovery"


class BackupError(RuntimeError):
    """Erreur de base du service de sauvegarde/restauration SQLite."""


class BackupIntegrityError(BackupError):
    """Levée en cas d'empreinte SHA-256, taille, contenu ou intégrité SQLite invalide."""


class BackupPermissionError(BackupError):
    """Levée lorsqu'une sauvegarde ou un répertoire présente des permissions non privées ou un lien symbolique."""


class BackupSchemaError(BackupError):
    """Levée lorsque la version de schéma de la sauvegarde est absente ou incompatible."""


@dataclass(frozen=True, slots=True)
class BackupResult:
    """Compte-rendu immuable d'une création de sauvegarde réussie."""

    manifest: BackupManifest
    backup_dir: Path
    database_path: Path
    manifest_path: Path


@dataclass(frozen=True, slots=True)
class BackupVerificationResult:
    """Résultat d'une vérification complète avant utilisation ou restauration."""

    manifest: BackupManifest
    backup_dir: Path
    database_path: Path
    actual_sha256: str
    actual_size_bytes: int


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """Compte-rendu d'une restauration contrôlée et vérifiée."""

    backup_id: str
    target_db_path: Path
    schema_version: str | None
    recovery_backup_path: Path | None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _generate_backup_id(prefix: str = "adminia-backup") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dt%H%M%Sz")
    suffix = secrets.token_hex(4)
    return validate_backup_id(f"{prefix}-{stamp}-{suffix}")


def _check_private_dir(path: Path) -> None:
    issues = verify_path_permissions(path, expected_mode=EXPECTED_DIR_MODE, expect_dir=True)
    if issues:
        summary = "; ".join(f"{issue.kind}" for issue in issues)
        raise BackupPermissionError(
            f"Permissions invalides pour le répertoire '{path.name}' ({summary})."
        )


def _check_private_file(path: Path) -> None:
    issues = verify_path_permissions(path, expected_mode=EXPECTED_FILE_MODE, expect_dir=False)
    if issues:
        summary = "; ".join(f"{issue.kind}" for issue in issues)
        raise BackupPermissionError(
            f"Permissions invalides pour le fichier '{path.name}' ({summary})."
        )


def _ensure_private_dir(path: Path) -> None:
    if path.is_symlink():
        raise BackupPermissionError(f"Lien symbolique interdit pour le répertoire : {path.name}")
    path.mkdir(parents=True, exist_ok=True, mode=EXPECTED_DIR_MODE)
    try:
        os.chmod(path, EXPECTED_DIR_MODE)
    except OSError:
        pass
    _check_private_dir(path)


def _ensure_private_empty_file(path: Path) -> None:
    if path.is_symlink():
        raise BackupPermissionError(f"Lien symbolique interdit : {path.name}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(path), flags, EXPECTED_FILE_MODE)
    os.close(fd)
    try:
        os.chmod(path, EXPECTED_FILE_MODE)
    except OSError:
        pass


def _hot_sqlite_backup(
    source_db: Path,
    destination_db: Path,
    *,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> None:
    """Copie cohérente à chaud d'une base SQLite active via `sqlite3.Connection.backup()`."""
    source_conn: sqlite3.Connection | None = None
    dest_conn: sqlite3.Connection | None = None
    try:
        _ensure_private_empty_file(destination_db)
        source_conn = sqlite3.connect(
            str(source_db),
            timeout=busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        source_conn.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
        dest_conn = sqlite3.connect(
            str(destination_db),
            timeout=busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        source_conn.backup(dest_conn, pages=_BACKUP_PAGES_PER_STEP)
    except BackupError:
        raise
    except (sqlite3.Error, OSError) as exc:
        raise BackupError(f"Échec de la sauvegarde SQLite à chaud : {exc}") from exc
    finally:
        if dest_conn is not None:
            close_connection(dest_conn)
        if source_conn is not None:
            close_connection(source_conn)

    # Nettoie les éventuels fichiers auxiliaires créés sur la copie fermée.
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{destination_db}{suffix}")
        if sidecar.exists() and not sidecar.is_symlink():
            try:
                sidecar.unlink()
            except OSError:
                pass
    try:
        os.chmod(destination_db, EXPECTED_FILE_MODE)
    except OSError:
        pass


def _inspect_sqlite_integrity_and_schema(
    db_path: Path,
    *,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> tuple[str | None, tuple[str, ...]]:
    """Vérifie `PRAGMA integrity_check`, `foreign_key_check` et lit `schema_migrations`."""
    if db_path.is_symlink() or not db_path.is_file():
        raise BackupIntegrityError(f"Fichier SQLite invalide ou manquant : {db_path.name}")

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(
            str(db_path),
            timeout=busy_timeout_ms / 1000.0,
            isolation_level=None,
        )
        conn.execute("PRAGMA foreign_keys = ON")
        integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
        if integrity_rows != [("ok",)]:
            raise BackupIntegrityError(
                f"Échec de PRAGMA integrity_check sur '{db_path.name}'."
            )

        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise BackupIntegrityError(
                f"Violations de clés étrangères détectées dans '{db_path.name}' "
                f"({len(fk_violations)})."
            )

        has_migrations = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if has_migrations is None:
            raise BackupSchemaError(
                "Table technique schema_migrations absente de la sauvegarde."
            )

        rows = conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version ASC"
        ).fetchall()
        applied = tuple(str(row[0]) for row in rows)
        current_version = applied[-1] if applied else None
        return current_version, applied
    except BackupError:
        raise
    except sqlite3.Error as exc:
        raise BackupIntegrityError(
            f"Base SQLite illisible ou corrompue ('{db_path.name}') : {exc}"
        ) from exc
    finally:
        if conn is not None:
            close_connection(conn)


class BackupManager:
    """Service local de sauvegarde, vérification et restauration atomique SQLite."""

    def __init__(
        self,
        backups_dir: Path,
        *,
        db_config: DatabaseConnectionConfig | None = None,
    ) -> None:
        if not isinstance(backups_dir, Path) or not backups_dir.is_absolute():
            raise BackupError("backups_dir doit être un chemin absolu (XDG).")
        if backups_dir.is_symlink():
            raise BackupPermissionError("backups_dir ne doit pas être un lien symbolique.")
        self._backups_dir = backups_dir
        self._db_config = db_config or DatabaseConnectionConfig()

    @property
    def backups_dir(self) -> Path:
        return self._backups_dir

    def _validate_target_db_path(self, db_path: Path) -> Path:
        if not isinstance(db_path, Path) or not db_path.is_absolute():
            raise BackupError("Le chemin de base SQLite doit être absolu (XDG).")
        if db_path.is_symlink():
            raise BackupPermissionError("La base SQLite ne doit pas être un lien symbolique.")
        if db_path.exists() and not db_path.is_file():
            raise BackupError("Le chemin de la base SQLite ne pointe pas vers un fichier régulier.")
        return db_path

    def _confine_backup_dir(self, backup_dir: Path) -> Path:
        if not isinstance(backup_dir, Path) or not backup_dir.is_absolute():
            raise BackupError("Le répertoire de sauvegarde doit être un chemin absolu.")
        if backup_dir.is_symlink():
            raise BackupPermissionError("Lien symbolique interdit pour un répertoire de sauvegarde.")
        root_resolved = self._backups_dir.resolve()
        candidate_resolved = backup_dir.resolve()
        if candidate_resolved == root_resolved or not candidate_resolved.is_relative_to(root_resolved):
            raise BackupPermissionError(
                "Le répertoire de sauvegarde doit résider strictement dans backups_dir."
            )
        if candidate_resolved.parent != root_resolved:
            raise BackupPermissionError(
                "Structure de répertoire de sauvegarde imbriquée non autorisée."
            )
        if candidate_resolved.name.startswith("."):
            raise BackupError("Répertoire temporaire ou caché non restaurable.")
        return candidate_resolved

    def create_backup(
        self,
        source_db_path: Path,
        *,
        backup_id: str | None = None,
    ) -> BackupResult:
        """Crée une sauvegarde locale cohérente à chaud via `sqlite3.backup()` et son manifeste."""
        source = self._validate_target_db_path(source_db_path)
        if not source.is_file():
            raise BackupError(f"Base source introuvable : {source.name}")

        _ensure_private_dir(self._backups_dir)
        resolved_id = validate_backup_id(backup_id) if backup_id is not None else _generate_backup_id()
        final_dir = self._backups_dir / resolved_id
        if final_dir.exists() or final_dir.is_symlink():
            raise BackupError(f"Une sauvegarde avec l'identifiant '{resolved_id}' existe déjà.")

        staging_dir = self._backups_dir / f".staging-{resolved_id}"
        if staging_dir.exists() or staging_dir.is_symlink():
            raise BackupError(f"Répertoire temporaire déjà présent pour '{resolved_id}'.")

        try:
            _ensure_private_dir(staging_dir)
            staged_db = staging_dir / BACKUP_DATABASE_FILENAME
            _hot_sqlite_backup(
                source,
                staged_db,
                busy_timeout_ms=self._db_config.busy_timeout_ms,
            )

            schema_version, applied_migrations = _inspect_sqlite_integrity_and_schema(
                staged_db,
                busy_timeout_ms=self._db_config.busy_timeout_ms,
            )
            sha256, size_bytes = compute_file_sha256(staged_db)

            manifest = BackupManifest(
                backup_id=resolved_id,
                created_at=_utc_now_iso(),
                database_filename=BACKUP_DATABASE_FILENAME,
                size_bytes=size_bytes,
                sha256=sha256,
                schema_version=schema_version,
                applied_migrations=applied_migrations,
                integrity_check="ok",
                includes_secrets=False,
                includes_documents=False,
            )
            save_manifest(manifest, staging_dir / MANIFEST_FILENAME)
            _check_private_file(staged_db)
            _check_private_file(staging_dir / MANIFEST_FILENAME)
            _check_private_dir(staging_dir)

            os.replace(staging_dir, final_dir)
            logger.info(
                "Sauvegarde SQLite créée et vérifiée.",
                extra={
                    "event": "backup.created",
                    "context": {
                        "backup_id": resolved_id,
                        "size_bytes": size_bytes,
                        "schema_version": schema_version,
                    },
                },
            )
            return BackupResult(
                manifest=manifest,
                backup_dir=final_dir,
                database_path=final_dir / BACKUP_DATABASE_FILENAME,
                manifest_path=final_dir / MANIFEST_FILENAME,
            )
        except BaseException:
            if staging_dir.exists() and not staging_dir.is_symlink():
                shutil.rmtree(staging_dir, ignore_errors=True)
            raise

    def verify_backup(
        self,
        backup_dir: Path,
        *,
        expected_schema_version: str | None = None,
    ) -> BackupVerificationResult:
        """Contrôle strictement une sauvegarde avant toute restauration (fail-closed)."""
        confined_dir = self._confine_backup_dir(backup_dir)
        if not confined_dir.exists():
            raise BackupError(f"Sauvegarde introuvable : {confined_dir.name}")
        _check_private_dir(confined_dir)

        manifest_path = confined_dir / MANIFEST_FILENAME
        _check_private_file(manifest_path)
        try:
            manifest = load_manifest(manifest_path)
        except BackupManifestError as exc:
            raise BackupIntegrityError(str(exc)) from exc

        if manifest.backup_id != confined_dir.name:
            raise BackupIntegrityError(
                "Incohérence entre l'identifiant du manifeste et le nom du dossier."
            )

        # Refuse tout fichier supplémentaire non prévu (ex. documents personnels, config, secrets).
        entries = sorted(entry.name for entry in confined_dir.iterdir())
        expected_entries = sorted((MANIFEST_FILENAME, manifest.database_filename))
        if entries != expected_entries:
            raise BackupIntegrityError(
                f"Contenu inattendu dans la sauvegarde ({entries} au lieu de {expected_entries})."
            )

        db_path = confined_dir / manifest.database_filename
        _check_private_file(db_path)

        try:
            actual_sha256, actual_size = compute_file_sha256(db_path)
        except BackupManifestError as exc:
            raise BackupIntegrityError(str(exc)) from exc

        if actual_size != manifest.size_bytes:
            raise BackupIntegrityError(
                f"Taille de sauvegarde altérée ({actual_size} octets au lieu de {manifest.size_bytes})."
            )
        if actual_sha256 != manifest.sha256:
            raise BackupIntegrityError(
                "Empreinte SHA-256 invalide : la sauvegarde a été altérée."
            )

        actual_schema_version, actual_applied = _inspect_sqlite_integrity_and_schema(
            db_path,
            busy_timeout_ms=self._db_config.busy_timeout_ms,
        )
        if actual_applied != manifest.applied_migrations:
            raise BackupSchemaError(
                "Liste des migrations en base incohérente avec le manifeste."
            )
        if actual_schema_version != manifest.schema_version:
            raise BackupSchemaError(
                "Version de schéma en base incohérente avec le manifeste."
            )
        if expected_schema_version is not None and manifest.schema_version != expected_schema_version:
            raise BackupSchemaError(
                f"Version de schéma incompatible ({manifest.schema_version!r} "
                f"au lieu de {expected_schema_version!r})."
            )

        return BackupVerificationResult(
            manifest=manifest,
            backup_dir=confined_dir,
            database_path=db_path,
            actual_sha256=actual_sha256,
            actual_size_bytes=actual_size,
        )

    def list_backups(self) -> tuple[BackupManifest, ...]:
        """Liste les manifestes valides présents dans backups_dir (ignore dossiers cachés)."""
        if not self._backups_dir.exists():
            return ()
        _check_private_dir(self._backups_dir)
        manifests: list[BackupManifest] = []
        for entry in sorted(self._backups_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith(".") or not entry.is_dir() or entry.is_symlink():
                continue
            manifest_path = entry / MANIFEST_FILENAME
            if not manifest_path.is_file() or manifest_path.is_symlink():
                continue
            try:
                manifests.append(load_manifest(manifest_path))
            except BackupManifestError:
                continue
        manifests.sort(key=lambda m: (m.created_at, m.backup_id), reverse=True)
        return tuple(manifests)

    def restore_backup(
        self,
        backup_dir: Path,
        target_db_path: Path,
        *,
        expected_schema_version: str | None = None,
    ) -> RestoreResult:
        """Restaure une sauvegarde vérifiée sans jamais écraser une base valide en cas d'échec."""
        target = self._validate_target_db_path(target_db_path)

        # 1. Validation complète avant toute manipulation de la cible.
        verified = self.verify_backup(
            backup_dir,
            expected_schema_version=expected_schema_version,
        )

        # 2. Préparation du répertoire cible (privé 0o700).
        _ensure_private_dir(target.parent)

        restore_token = secrets.token_hex(4)
        staged_db = target.parent / f".restore-stage-{restore_token}.db"
        recovery_backup_path: Path | None = None

        # 3. Création et validation complète de la copie stadée (avec en-tête WAL propre).
        try:
            _hot_sqlite_backup(
                verified.database_path,
                staged_db,
                busy_timeout_ms=self._db_config.busy_timeout_ms,
            )
            with DatabaseManager(staged_db, config=self._db_config) as stage_mgr:
                stage_mgr.initialize()
            _inspect_sqlite_integrity_and_schema(
                staged_db,
                busy_timeout_ms=self._db_config.busy_timeout_ms,
            )
            # Supprime les sidecars WAL/SHM de la copie stadée après fermeture propre.
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{staged_db}{suffix}")
                if sidecar.exists() and not sidecar.is_symlink():
                    sidecar.unlink()
        except BaseException:
            self._cleanup_db_and_sidecars(staged_db)
            raise

        # 4. Instantané de récupération préalable si une base existante va être remplacée.
        if target.exists():
            recovery_dir = self._backups_dir / _RECOVERY_DIR_NAME
            _ensure_private_dir(recovery_dir)
            recovery_id = _generate_backup_id(prefix="pre-restore")
            recovery_backup_path = recovery_dir / f"{recovery_id}.db"
            try:
                _hot_sqlite_backup(
                    target,
                    recovery_backup_path,
                    busy_timeout_ms=self._db_config.busy_timeout_ms,
                )
            except BaseException:
                self._cleanup_db_and_sidecars(staged_db)
                raise

        # 5. Remplacement atomique avec sauvegarde temporaire locale pour rollback immédiat.
        moved_files: list[tuple[Path, Path]] = []
        try:
            for suffix in ("", "-wal", "-shm"):
                orig = Path(f"{target}{suffix}")
                if orig.exists() or orig.is_symlink():
                    if stat.S_ISLNK(os.lstat(orig).st_mode):
                        raise BackupPermissionError(
                            f"Lien symbolique interdit sur '{orig.name}'."
                        )
                    rollback_path = target.parent / f".rollback-{restore_token}{suffix or '.db'}"
                    os.replace(orig, rollback_path)
                    moved_files.append((rollback_path, orig))

            os.replace(staged_db, target)
            try:
                os.chmod(target, EXPECTED_FILE_MODE)
            except OSError:
                pass

            # 6. Vérification post-restauration de la base en place.
            with DatabaseManager(target, config=self._db_config) as restored_mgr:
                restored_mgr.initialize()
            restored_schema, _ = _inspect_sqlite_integrity_and_schema(
                target,
                busy_timeout_ms=self._db_config.busy_timeout_ms,
            )
            if restored_schema != verified.manifest.schema_version:
                raise BackupSchemaError("Version de schéma inattendue après restauration.")
        except BaseException:
            # Rollback automatique vers la base initiale et ses fichiers WAL/SHM.
            self._cleanup_db_and_sidecars(target)
            self._cleanup_db_and_sidecars(staged_db)
            for rollback_path, orig_path in reversed(moved_files):
                if rollback_path.exists():
                    try:
                        os.replace(rollback_path, orig_path)
                    except OSError:
                        pass
            logger.error(
                "Échec de restauration SQLite : base initiale préservée.",
                extra={
                    "event": "backup.restore_failed",
                    "context": {"backup_id": verified.manifest.backup_id},
                },
            )
            raise

        # 7. Nettoyage des fichiers temporaires de rollback une fois tout vérifié.
        for rollback_path, _ in moved_files:
            try:
                rollback_path.unlink(missing_ok=True)
            except OSError:
                pass

        logger.info(
            "Restauration SQLite terminée et vérifiée.",
            extra={
                "event": "backup.restored",
                "context": {
                    "backup_id": verified.manifest.backup_id,
                    "schema_version": restored_schema,
                    "has_recovery_snapshot": recovery_backup_path is not None,
                },
            },
        )
        return RestoreResult(
            backup_id=verified.manifest.backup_id,
            target_db_path=target,
            schema_version=restored_schema,
            recovery_backup_path=recovery_backup_path,
        )

    @staticmethod
    def _cleanup_db_and_sidecars(db_path: Path) -> None:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{db_path}{suffix}")
            if candidate.exists() and not candidate.is_symlink():
                try:
                    candidate.unlink()
                except OSError:
                    pass
