"""Manifeste strict et empreinte SHA-256 des sauvegardes SQLite locales (L1.6)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MANIFEST_VERSION = 1
MANIFEST_FILENAME = "manifest.json"
BACKUP_DATABASE_FILENAME = "database.sqlite"
_HASH_CHUNK_SIZE = 65_536

_SAFE_BACKUP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{7,95}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_UTC_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_SAFE_DB_FILENAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}\.(?:sqlite|db)$")


class BackupManifestError(ValueError):
    """Levée lorsqu'un manifeste de sauvegarde est absent, illisible ou invalide."""


def validate_backup_id(backup_id: str) -> str:
    """Valide un identifiant de sauvegarde sûr (sans séparateur ni traversée de chemin)."""
    if not isinstance(backup_id, str) or not _SAFE_BACKUP_ID_RE.match(backup_id):
        raise BackupManifestError(
            "Identifiant de sauvegarde invalide (format alphanumérique minuscule, '_' ou '-')."
        )
    return backup_id


def compute_file_sha256(file_path: Path) -> tuple[str, int]:
    """Calcule l'empreinte SHA-256 en streaming et la taille exacte d'un fichier régulier."""
    if file_path.is_symlink():
        raise BackupManifestError(
            f"Lien symbolique interdit pour le calcul SHA-256 : {file_path.name}"
        )
    if not file_path.is_file():
        raise BackupManifestError(
            f"Fichier introuvable ou non régulier : {file_path.name}"
        )

    digest = hashlib.sha256()
    total_bytes = 0
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            total_bytes += len(chunk)
    return digest.hexdigest(), total_bytes


class BackupManifest(BaseModel):
    """Métadonnées immuables et strictement validées d'une sauvegarde SQLite locale.

    Ne contient jamais de secret, de clé API, de jeton OAuth ni de document personnel.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest_version: Literal[1] = Field(default=MANIFEST_VERSION)
    backup_id: str
    created_at: str
    database_filename: str = Field(default=BACKUP_DATABASE_FILENAME)
    size_bytes: int = Field(gt=0)
    sha256: str
    schema_version: str | None = Field(default=None)
    applied_migrations: tuple[str, ...] = Field(default=())
    integrity_check: Literal["ok"] = Field(default="ok")
    includes_secrets: Literal[False] = Field(default=False)
    includes_documents: Literal[False] = Field(default=False)

    @field_validator("backup_id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        return validate_backup_id(value)

    @field_validator("created_at")
    @classmethod
    def _validate_created_at(cls, value: str) -> str:
        if not _UTC_ISO_RE.match(value):
            raise ValueError("created_at doit être un horodatage UTC ISO-8601 (YYYY-MM-DDTHH:MM:SSZ).")
        return value

    @field_validator("database_filename")
    @classmethod
    def _validate_db_filename(cls, value: str) -> str:
        if not _SAFE_DB_FILENAME_RE.match(value) or ".." in value:
            raise ValueError("Nom de fichier SQLite invalide dans le manifeste.")
        return value

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str) -> str:
        if not _SHA256_HEX_RE.match(value):
            raise ValueError("L'empreinte sha256 doit contenir exactement 64 caractères hexadécimaux minuscules.")
        return value


def save_manifest(manifest: BackupManifest, destination: Path) -> None:
    """Écrit le manifeste de façon atomique avec permissions privées (0o600)."""
    if destination.is_symlink():
        raise BackupManifestError("Refus d'écrire un manifeste vers un lien symbolique.")
    payload = json.dumps(
        manifest.model_dump(mode="json"),
        indent=2,
        ensure_ascii=False,
        sort_keys=True,
    ) + "\n"

    tmp_path = destination.parent / f".{destination.name}.tmp"
    if tmp_path.is_symlink():
        raise BackupManifestError("Fichier temporaire de manifeste invalide (lien symbolique).")

    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp_path), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    os.replace(tmp_path, destination)
    try:
        os.chmod(destination, 0o600)
    except OSError:
        pass


def load_manifest(manifest_path: Path) -> BackupManifest:
    """Charge et valide strictement un fichier manifest.json (refus des liens symboliques)."""
    try:
        lstat_info = os.lstat(manifest_path)
    except OSError as exc:
        raise BackupManifestError(f"Manifeste introuvable ou illisible : {exc}") from exc

    if stat.S_ISLNK(lstat_info.st_mode):
        raise BackupManifestError("Lien symbolique interdit pour le manifeste de sauvegarde.")
    if not stat.S_ISREG(lstat_info.st_mode):
        raise BackupManifestError("Le manifeste de sauvegarde doit être un fichier régulier.")

    try:
        raw_text = manifest_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupManifestError(f"Manifeste JSON invalide : {exc}") from exc

    if not isinstance(data, dict):
        raise BackupManifestError("Le manifeste de sauvegarde doit être un objet JSON.")

    try:
        return BackupManifest.model_validate(data)
    except ValidationError as exc:
        raise BackupManifestError(f"Schéma de manifeste invalide : {exc}") from exc
