"""Module local de sauvegarde et restauration vérifiable SQLite (AdminIA L1.6)."""

from app.backup.manager import (
    BackupError,
    BackupIntegrityError,
    BackupManager,
    BackupPermissionError,
    BackupResult,
    BackupSchemaError,
    BackupVerificationResult,
    RestoreResult,
)
from app.backup.manifest import (
    BACKUP_DATABASE_FILENAME,
    MANIFEST_FILENAME,
    MANIFEST_VERSION,
    BackupManifest,
    BackupManifestError,
    compute_file_sha256,
    load_manifest,
    save_manifest,
    validate_backup_id,
)

__all__ = [
    "BACKUP_DATABASE_FILENAME",
    "BackupError",
    "BackupIntegrityError",
    "BackupManager",
    "BackupManifest",
    "BackupManifestError",
    "BackupPermissionError",
    "BackupResult",
    "BackupSchemaError",
    "BackupVerificationResult",
    "MANIFEST_FILENAME",
    "MANIFEST_VERSION",
    "RestoreResult",
    "compute_file_sha256",
    "load_manifest",
    "save_manifest",
    "validate_backup_id",
]
