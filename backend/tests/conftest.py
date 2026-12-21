"""Fixtures synthétiques isolées pour les tests backend L1.2."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings

XDG_VARS = (
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_STATE_HOME",
    "XDG_CACHE_HOME",
    "XDG_RUNTIME_DIR",
)


@pytest.fixture
def isolated_xdg_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isole toutes les variables XDG dans un répertoire temporaire synthétique."""
    mapping = {
        "XDG_CONFIG_HOME": tmp_path / "xdg_config",
        "XDG_DATA_HOME": tmp_path / "xdg_data",
        "XDG_STATE_HOME": tmp_path / "xdg_state",
        "XDG_CACHE_HOME": tmp_path / "xdg_cache",
        "XDG_RUNTIME_DIR": tmp_path / "xdg_runtime",
    }
    for key, path in mapping.items():
        monkeypatch.setenv(key, str(path))
    return mapping


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Configuration synthétique de test totalement isolée du système utilisateur."""
    return Settings(
        app_name="adminia-test",
        environment="test",
        host="127.0.0.1",
        port=8765,
        log_level="WARNING",
        data_dir=tmp_path / "instance",
    )
