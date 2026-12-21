"""Tests de validation typée de la configuration centrale (L1.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, load_settings


def test_default_settings_are_strictly_loopback() -> None:
    settings = Settings()
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.environment == "local"
    assert settings.log_level == "INFO"
    assert settings.data_dir is None


def test_env_overrides_are_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMINIA_PORT", "9123")
    monkeypatch.setenv("ADMINIA_LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("ADMINIA_ENVIRONMENT", "test")
    monkeypatch.setenv("ADMINIA_DATA_DIR", str(tmp_path))

    settings = load_settings()
    assert settings.host == "127.0.0.1"
    assert settings.port == 9123
    assert settings.log_level == "DEBUG"
    assert settings.environment == "test"
    assert settings.data_dir == tmp_path


@pytest.mark.parametrize(
    "forbidden_host",
    ["0.0.0.0", "::", "192.168.1.10", "localhost", "example.com", ""],
)
def test_non_loopback_host_is_rejected(forbidden_host: str) -> None:
    with pytest.raises(ValidationError, match="127.0.0.1"):
        Settings(host=forbidden_host)


@pytest.mark.parametrize("invalid_port", [0, -1, 65536, 99999])
def test_invalid_port_is_rejected(invalid_port: int) -> None:
    with pytest.raises(ValidationError):
        Settings(port=invalid_port)


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="VERBOSE")  # type: ignore[arg-type]


def test_relative_data_dir_is_rejected() -> None:
    with pytest.raises(ValidationError, match="absolu"):
        Settings(data_dir=Path("relative/path"))


@pytest.mark.parametrize("bad_name", ["", "AdminIA", "../evil", "a/b", "x"])
def test_invalid_app_name_is_rejected(bad_name: str) -> None:
    with pytest.raises(ValidationError):
        Settings(app_name=bad_name)


def test_extra_unknown_fields_are_forbidden() -> None:
    with pytest.raises(ValidationError):
        Settings(api_key="synthetic-forbidden-value")  # type: ignore[call-arg]
