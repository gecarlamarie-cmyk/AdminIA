"""Tests de résolution et de sécurisation des chemins Linux XDG (L1.2)."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from app.core.paths import InvalidXDGPathError, ensure_dirs, resolve_paths
from tests.conftest import XDG_VARS


def test_resolve_paths_respects_xdg_env_vars(isolated_xdg_env: dict[str, Path]) -> None:
    paths = resolve_paths(app_name="adminia")
    assert paths.config_dir == isolated_xdg_env["XDG_CONFIG_HOME"].resolve() / "adminia"
    assert paths.data_dir == isolated_xdg_env["XDG_DATA_HOME"].resolve() / "adminia"
    assert paths.state_dir == isolated_xdg_env["XDG_STATE_HOME"].resolve() / "adminia"
    assert paths.cache_dir == isolated_xdg_env["XDG_CACHE_HOME"].resolve() / "adminia"
    assert paths.runtime_dir == isolated_xdg_env["XDG_RUNTIME_DIR"].resolve() / "adminia"
    assert paths.documents_dir == paths.data_dir / "documents"
    assert paths.backups_dir == paths.data_dir / "backups"
    assert paths.logs_dir == paths.state_dir / "logs"
    assert paths.lock_file == paths.runtime_dir / "adminia.lock"
    assert paths.database_file == paths.data_dir / "adminia.db"
    assert paths.log_file == paths.logs_dir / "adminia.jsonl"
    assert not paths.data_dir.exists()


def test_resolve_paths_falls_back_when_xdg_runtime_dir_unset(
    isolated_xdg_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    paths = resolve_paths(app_name="adminia")
    assert paths.runtime_dir == paths.state_dir / "run"
    assert paths.lock_file == paths.state_dir / "run" / "adminia.lock"


@pytest.mark.parametrize("var_name", XDG_VARS)
def test_relative_xdg_env_var_is_rejected(
    var_name: str,
    isolated_xdg_env: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(var_name, "relative/dir")
    with pytest.raises(InvalidXDGPathError, match=var_name):
        resolve_paths(app_name="adminia")


def test_data_dir_override_isolates_all_paths(tmp_path: Path) -> None:
    override = tmp_path / "custom_root"
    paths = resolve_paths(app_name="adminia", data_dir_override=override)
    for directory in paths.all_directories():
        assert directory.is_relative_to(override.resolve())


def test_relative_data_dir_override_is_rejected() -> None:
    with pytest.raises(InvalidXDGPathError, match="absolu"):
        resolve_paths(data_dir_override=Path("relative/override"))


def test_ensure_dirs_creates_private_0700_directories(tmp_path: Path) -> None:
    paths = resolve_paths(app_name="adminia", data_dir_override=tmp_path / "isolated")
    ensure_dirs(paths)
    for directory in paths.all_directories():
        assert directory.is_dir()
        mode = stat.S_IMODE(directory.stat().st_mode)
        assert mode == 0o700
