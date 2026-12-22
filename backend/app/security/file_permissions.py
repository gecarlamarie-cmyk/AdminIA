"""Vérification et durcissement des permissions Linux des répertoires et fichiers sensibles."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from app.core.paths import AdminIAPaths

EXPECTED_DIR_MODE = 0o700
EXPECTED_FILE_MODE = 0o600


@dataclass(frozen=True, slots=True)
class PermissionAuditIssue:
    """Anomalie détectée sur les permissions ou la nature d'un chemin sensible."""

    path: Path
    kind: str
    expected_mode: int | None
    actual_mode: int | None
    reason: str


def verify_path_permissions(
    path: Path,
    *,
    expected_mode: int,
    expect_dir: bool = False,
) -> list[PermissionAuditIssue]:
    """Vérifie qu'un chemin existant n'est ni un lien symbolique ni accessible à groupe/autres."""
    issues: list[PermissionAuditIssue] = []
    if not path.exists() and not path.is_symlink():
        return issues

    try:
        lstat_info = os.lstat(path)
    except OSError as exc:
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="stat_error",
                expected_mode=expected_mode,
                actual_mode=None,
                reason=f"Impossible d'inspecter le chemin : {exc}",
            )
        )
        return issues

    if stat.S_ISLNK(lstat_info.st_mode):
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="symlink",
                expected_mode=expected_mode,
                actual_mode=stat.S_IMODE(lstat_info.st_mode),
                reason="Lien symbolique interdit pour un chemin sensible.",
            )
        )
        return issues

    if expect_dir and not stat.S_ISDIR(lstat_info.st_mode):
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="wrong_type",
                expected_mode=expected_mode,
                actual_mode=stat.S_IMODE(lstat_info.st_mode),
                reason="Un répertoire était attendu.",
            )
        )
        return issues

    if not expect_dir and not stat.S_ISREG(lstat_info.st_mode):
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="wrong_type",
                expected_mode=expected_mode,
                actual_mode=stat.S_IMODE(lstat_info.st_mode),
                reason="Un fichier régulier était attendu.",
            )
        )
        return issues

    if hasattr(os, "getuid") and lstat_info.st_uid != os.getuid():
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="wrong_owner",
                expected_mode=expected_mode,
                actual_mode=stat.S_IMODE(lstat_info.st_mode),
                reason="Le propriétaire du chemin ne correspond pas à l'utilisateur courant.",
            )
        )

    actual_mode = stat.S_IMODE(lstat_info.st_mode)
    if (actual_mode & 0o077) != 0:
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="too_permissive",
                expected_mode=expected_mode,
                actual_mode=actual_mode,
                reason=(
                    f"Permissions trop ouvertes ({oct(actual_mode)}), "
                    f"attendu {oct(expected_mode)} (aucun accès groupe/autres)."
                ),
            )
        )
    elif actual_mode != expected_mode:
        issues.append(
            PermissionAuditIssue(
                path=path,
                kind="mode_mismatch",
                expected_mode=expected_mode,
                actual_mode=actual_mode,
                reason=(
                    f"Permissions inattendues ({oct(actual_mode)}), "
                    f"attendu {oct(expected_mode)}."
                ),
            )
        )

    return issues


def _sensitive_files(paths: AdminIAPaths) -> tuple[Path, ...]:
    return (
        paths.database_file,
        Path(f"{paths.database_file}-wal"),
        Path(f"{paths.database_file}-shm"),
        paths.lock_file,
        paths.config_file,
        paths.log_file,
    )


def verify_adminia_paths(paths: AdminIAPaths) -> list[PermissionAuditIssue]:
    """Contrôle les permissions de tous les répertoires et fichiers sensibles existants."""
    issues: list[PermissionAuditIssue] = []
    for directory in paths.all_directories():
        issues.extend(
            verify_path_permissions(
                directory,
                expected_mode=EXPECTED_DIR_MODE,
                expect_dir=True,
            )
        )
    for file_path in _sensitive_files(paths):
        issues.extend(
            verify_path_permissions(
                file_path,
                expected_mode=EXPECTED_FILE_MODE,
                expect_dir=False,
            )
        )
    return issues


def harden_path_permissions(path: Path, *, mode: int, expect_dir: bool = False) -> None:
    """Resserre les permissions d'un chemin existant en refusant les liens symboliques."""
    if not path.exists() and not path.is_symlink():
        return

    lstat_info = os.lstat(path)
    if stat.S_ISLNK(lstat_info.st_mode):
        raise PermissionError(f"Refus de modifier un lien symbolique sensible : {path}")
    if expect_dir and not stat.S_ISDIR(lstat_info.st_mode):
        raise PermissionError(f"Un répertoire était attendu : {path}")
    if not expect_dir and not stat.S_ISREG(lstat_info.st_mode):
        raise PermissionError(f"Un fichier régulier était attendu : {path}")
    if hasattr(os, "getuid") and lstat_info.st_uid != os.getuid():
        raise PermissionError(f"Propriétaire inattendu pour le chemin sensible : {path}")

    os.chmod(path, mode)


def enforce_private_permissions(paths: AdminIAPaths) -> None:
    """Durcit puis revérifie l'ensemble des répertoires (0o700) et fichiers (0o600) existants.

    Échoue explicitement (fail-closed) si un lien symbolique, mauvais type, propriétaire
    étranger ou droit excessif persiste après durcissement.
    """
    for directory in paths.all_directories():
        harden_path_permissions(directory, mode=EXPECTED_DIR_MODE, expect_dir=True)
    for file_path in _sensitive_files(paths):
        harden_path_permissions(file_path, mode=EXPECTED_FILE_MODE, expect_dir=False)

    remaining_issues = verify_adminia_paths(paths)
    if remaining_issues:
        summary = "; ".join(f"{issue.path.name}: {issue.kind}" for issue in remaining_issues)
        raise PermissionError(f"Vérification des permissions sensibles en échec : {summary}")
