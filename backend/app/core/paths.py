"""Résolution des chemins locaux conformes à la spécification Linux XDG."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import PlatformDirs


class InvalidXDGPathError(ValueError):
    """Levée lorsqu'un chemin XDG ou un chemin forcé est invalide (ex. relatif)."""


def _validate_absolute_env_path(var_name: str) -> Path | None:
    """Valide une variable XDG si elle est définie (doit être absolue selon la spec XDG)."""
    raw = os.environ.get(var_name)
    if raw is None or raw == "":
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise InvalidXDGPathError(
            f"La variable {var_name} doit contenir un chemin absolu (valeur reçue invalide)."
        )
    return candidate.resolve()


@dataclass(frozen=True, slots=True)
class AdminIAPaths:
    """Ensemble des répertoires et fichiers locaux gérés par AdminIA sous Linux."""

    config_dir: Path
    data_dir: Path
    state_dir: Path
    cache_dir: Path
    runtime_dir: Path
    documents_dir: Path
    logs_dir: Path
    backups_dir: Path
    lock_file: Path
    config_file: Path
    database_file: Path
    log_file: Path

    def all_directories(self) -> tuple[Path, ...]:
        """Retourne l'ensemble des répertoires locaux à créer si nécessaire."""
        return (
            self.config_dir,
            self.data_dir,
            self.state_dir,
            self.cache_dir,
            self.runtime_dir,
            self.documents_dir,
            self.logs_dir,
            self.backups_dir,
        )


def resolve_paths(
    app_name: str = "adminia",
    data_dir_override: Path | None = None,
) -> AdminIAPaths:
    """Calcule les chemins locaux Linux XDG sans effectuer d'écriture sur disque.

    - Respecte strictement `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`,
      `XDG_CACHE_HOME` et `XDG_RUNTIME_DIR` (chemins absolus requis).
    - Si `data_dir_override` est fourni (tests ou exécution isolée), tous les sous-chemins
      sont confinés dans ce répertoire absolu pour éviter toute pollution de `$HOME`.
    """
    if not app_name or "/" in app_name or ".." in app_name:
        raise InvalidXDGPathError("Nom d'application invalide pour la résolution des chemins.")

    if data_dir_override is not None:
        if not data_dir_override.is_absolute():
            raise InvalidXDGPathError("data_dir_override doit être un chemin absolu.")
        root = data_dir_override.resolve()
        config_dir = root / "config"
        data_dir = root / "data"
        state_dir = root / "state"
        cache_dir = root / "cache"
        runtime_dir = root / "runtime"
    else:
        xdg_config = _validate_absolute_env_path("XDG_CONFIG_HOME")
        xdg_data = _validate_absolute_env_path("XDG_DATA_HOME")
        xdg_state = _validate_absolute_env_path("XDG_STATE_HOME")
        xdg_cache = _validate_absolute_env_path("XDG_CACHE_HOME")
        xdg_runtime = _validate_absolute_env_path("XDG_RUNTIME_DIR")

        dirs = PlatformDirs(appname=app_name, appauthor=False, ensure_exists=False)
        config_dir = (xdg_config / app_name) if xdg_config else Path(dirs.user_config_dir)
        data_dir = (xdg_data / app_name) if xdg_data else Path(dirs.user_data_dir)
        state_dir = (xdg_state / app_name) if xdg_state else Path(dirs.user_state_dir)
        cache_dir = (xdg_cache / app_name) if xdg_cache else Path(dirs.user_cache_dir)
        # XDG_RUNTIME_DIR peut être absent en environnement headless : repli privé dans state_dir.
        runtime_dir = (xdg_runtime / app_name) if xdg_runtime else (state_dir / "run")

    logs_dir = state_dir / "logs"
    return AdminIAPaths(
        config_dir=config_dir,
        data_dir=data_dir,
        state_dir=state_dir,
        cache_dir=cache_dir,
        runtime_dir=runtime_dir,
        documents_dir=data_dir / "documents",
        logs_dir=logs_dir,
        backups_dir=data_dir / "backups",
        lock_file=runtime_dir / f"{app_name}.lock",
        config_file=config_dir / "config.json",
        database_file=data_dir / f"{app_name}.db",
        log_file=logs_dir / f"{app_name}.jsonl",
    )


def ensure_dirs(paths: AdminIAPaths) -> None:
    """Crée les répertoires locaux avec des permissions privées Linux (0o700)."""
    for directory in paths.all_directories():
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(directory, 0o700)
        except OSError:
            # Toléré uniquement si le système de fichiers sous-jacent ne gère pas chmod.
            pass
