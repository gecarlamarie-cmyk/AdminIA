"""Tests automatisés de journalisation JSON structurée et de redaction centralisée (L1.5 / T-25)."""

from __future__ import annotations

import json
import logging
import stat
from logging.handlers import DatagramHandler, HTTPHandler, SocketHandler
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import (
    MAX_REDACTION_DEPTH,
    REDACTED,
    REDACTED_EMAIL,
    SUPPORTED_LOG_LEVELS,
    JsonRedactingFormatter,
    PrivateRotatingFileHandler,
    configure_logging,
    get_logger,
    is_sensitive_key,
    redact_text,
    redact_value,
    shutdown_logging,
)
from app.core.paths import resolve_paths
from app.main import create_app

REQUIRED_FIELDS = {
    "timestamp",
    "level",
    "logger",
    "service",
    "version",
    "environment",
    "event",
    "message",
    "pid",
    "thread",
    "module",
    "function",
    "line",
    "context",
}


def _read_jsonl(path: Path) -> list[dict]:
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


@pytest.mark.T25
def test_json_format_uniform_fields_and_all_levels(tmp_path: Path) -> None:
    log_file = tmp_path / "logs" / "adminia.jsonl"
    logger_name = "adminia.test.levels"
    configure_logging(
        level="DEBUG",
        log_file=log_file,
        service="adminia-backend",
        version="0.1.0",
        environment="test",
        enable_console=False,
        logger_name=logger_name,
    )
    try:
        logger = logging.getLogger(logger_name)
        logger.debug("debug msg", extra={"event": "evt.debug", "context": {"step": 1}})
        logger.info("info msg", extra={"event": "evt.info"})
        logger.warning("warn msg", extra={"event": "evt.warn"})
        logger.error("err msg", extra={"event": "evt.error"})
        logger.critical("crit msg", extra={"event": "evt.crit"})
    finally:
        shutdown_logging(logger_name)

    entries = _read_jsonl(log_file)
    assert len(entries) == 5
    assert [e["level"] for e in entries] == list(SUPPORTED_LOG_LEVELS)
    assert [e["event"] for e in entries] == [
        "evt.debug",
        "evt.info",
        "evt.warn",
        "evt.error",
        "evt.crit",
    ]
    for entry in entries:
        assert REQUIRED_FIELDS.issubset(entry.keys())
        assert entry["service"] == "adminia-backend"
        assert entry["environment"] == "test"
        assert entry["timestamp"].endswith("Z")
        assert isinstance(entry["context"], dict)

    # Vérification du filtrage par seuil (WARNING exclut DEBUG et INFO).
    filtered_log = tmp_path / "logs" / "filtered.jsonl"
    configure_logging(
        level="WARNING",
        log_file=filtered_log,
        enable_console=False,
        logger_name=logger_name,
    )
    try:
        logger = logging.getLogger(logger_name)
        logger.debug("hidden debug")
        logger.info("hidden info")
        logger.warning("visible warn")
        logger.error("visible error")
    finally:
        shutdown_logging(logger_name)

    filtered = _read_jsonl(filtered_log)
    assert [e["level"] for e in filtered] == ["WARNING", "ERROR"]


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValueError, match="invalide"):
        configure_logging(level="VERBOSE", enable_console=False, logger_name="adminia.test.bad")


@pytest.mark.T25
def test_redaction_of_keys_tokens_headers_urls_pem_and_emails() -> None:
    synthetic_secrets = [
        "sk-or-v1-SYNTHETIC0123456789ABCDEF",
        "sk-proj-SYNTHETIC9876543210ABCDEF",
        "AIzaSySYNTHETIC1234567890ABCDEFGHI",
        "ya29.a0SYNTHETIC_OAUTH_ACCESS_TOKEN",
        "1//0gSYNTHETIC_OAUTH_REFRESH_TOKEN",
        "ghp_SYNTHETICGITHUBTOKEN1234567890",
        "AKIAIOSFODNN7EXAMPLE",
        "xoxb-SYNTHETIC-SLACK-TOKEN",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.SYNTHETIC_SIGNATURE",
        "superSecretPass123",
        "cookieValueXYZ",
        "private-key-material-synthetic",
    ]
    sample_text = (
        f"openrouter={synthetic_secrets[0]} openai={synthetic_secrets[1]} "
        f"gkey={synthetic_secrets[2]} access={synthetic_secrets[3]} "
        f"refresh={synthetic_secrets[4]} gh={synthetic_secrets[5]} "
        f"aws={synthetic_secrets[6]} slack={synthetic_secrets[7]} "
        f"jwt={synthetic_secrets[8]} "
        f"Authorization: Bearer {synthetic_secrets[3]} "
        f"Cookie: session={synthetic_secrets[10]} "
        f"https://alice:{synthetic_secrets[9]}@internal.example.local/api "
        f"password={synthetic_secrets[9]} "
        f"-----BEGIN RSA PRIVATE KEY-----\n{synthetic_secrets[11]}\n-----END RSA PRIVATE KEY----- "
        "contact=alice.dupont@example.org"
    )
    redacted = redact_text(sample_text)
    for secret in synthetic_secrets:
        assert secret not in redacted
    assert "alice.dupont@example.org" not in redacted
    assert REDACTED in redacted
    assert REDACTED_EMAIL in redacted


@pytest.mark.T25
def test_sensitive_key_detection_and_safe_diagnostic_counters() -> None:
    for sensitive in (
        "password",
        "api_key",
        "client-secret",
        "Authorization",
        "Cookie",
        "refresh_token",
        "keyring_secret",
        "email_body",
        "document_content",
        "user_prompt",
        "personal_data",
    ):
        assert is_sensitive_key(sensitive) is True, f"{sensitive} devrait être masqué"

    for safe in (
        "token_count",
        "input_tokens",
        "output_tokens",
        "max_tokens",
        "content_type",
        "content_length",
        "api_version",
    ):
        assert is_sensitive_key(safe) is False, f"{safe} devrait rester lisible"


@pytest.mark.T25
def test_redaction_of_nested_structures_cycles_and_max_depth() -> None:
    synthetic_api = "sk-or-v1-NESTEDSYNTHETIC1234567890"
    synthetic_pw = "NestedPassword!987"
    synthetic_email_body = "Contenu confidentiel d'email personnel"
    synthetic_doc = "Texte complet d'un contrat PDF privé"

    payload: dict = {
        "ok": True,
        "input_tokens": 42,
        "nested": {
            "headers": {"Authorization": f"Bearer {synthetic_api}", "Accept": "application/json"},
            "items": [
                {"api_key": synthetic_api, "label": "provider"},
                {"email_body": synthetic_email_body, "document_content": synthetic_doc},
                f"erreur sur url https://bob:{synthetic_pw}@example.test/v1",
            ],
        },
        "password": synthetic_pw,
        "raw_bytes": b"secret-bytes",
        "inner_exc": RuntimeError(f"failed with token={synthetic_api}"),
    }

    sanitized = redact_value(payload)
    dumped = json.dumps(sanitized, ensure_ascii=False)
    for forbidden in (synthetic_api, synthetic_pw, synthetic_email_body, synthetic_doc):
        assert forbidden not in dumped
    assert sanitized["ok"] is True
    assert sanitized["input_tokens"] == 42
    assert sanitized["password"] == REDACTED
    assert sanitized["nested"]["headers"]["Authorization"] == REDACTED
    assert sanitized["nested"]["headers"]["Accept"] == "application/json"
    assert sanitized["raw_bytes"] == "<bytes:12>"
    assert sanitized["inner_exc"]["type"] == "RuntimeError"
    assert synthetic_api not in sanitized["inner_exc"]["message"]

    # Protection contre les cycles.
    cyclic: dict = {"name": "loop"}
    cyclic["self"] = cyclic
    assert redact_value(cyclic)["self"] == "[CYCLE]"

    # Protection contre la profondeur excessive.
    deep: dict = {"leaf": "ok"}
    for _ in range(MAX_REDACTION_DEPTH + 4):
        deep = {"child": deep}
    assert "[MAX_DEPTH]" in json.dumps(redact_value(deep))


@pytest.mark.T25
def test_exception_logging_redacts_message_and_traceback_without_leaking_secrets(
    tmp_path: Path,
) -> None:
    log_file = tmp_path / "logs" / "exc.jsonl"
    logger_name = "adminia.test.exc"
    synthetic_secret = "ya29.a0EXCEPTION_SECRET_TOKEN_987654"
    synthetic_api = "sk-or-v1-TRACEBACK_SECRET_1234567890"

    configure_logging(
        level="ERROR",
        log_file=log_file,
        enable_console=False,
        logger_name=logger_name,
    )
    try:
        logger = logging.getLogger(logger_name)
        try:
            try:
                raise ConnectionError(f"OAuth failed for Bearer {synthetic_secret}")
            except ConnectionError as cause:
                raise RuntimeError(f"Upstream call rejected api_key={synthetic_api}") from cause
        except RuntimeError:
            logger.exception(
                "Échec technique lors d'un appel simulé",
                extra={
                    "event": "connector.error",
                    "api_key": synthetic_api,
                    "context": {"nested_token": synthetic_secret, "status_code": 401},
                },
            )
    finally:
        shutdown_logging(logger_name)

    raw_file = log_file.read_text(encoding="utf-8")
    assert synthetic_secret not in raw_file
    assert synthetic_api not in raw_file

    entries = _read_jsonl(log_file)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["event"] == "connector.error"
    assert entry["context"]["api_key"] == REDACTED
    assert entry["context"]["nested_token"] == REDACTED
    assert entry["context"]["status_code"] == 401
    assert entry["exception"]["type"] == "RuntimeError"
    assert synthetic_api not in entry["exception"]["message"]
    assert synthetic_secret not in entry["exception"]["traceback"]
    assert "ConnectionError" in entry["exception"]["traceback"]


@pytest.mark.T25
def test_xdg_log_location_private_permissions_rollover_and_symlink_rejection(
    isolated_xdg_env: dict[str, Path],
    tmp_path: Path,
) -> None:
    paths = resolve_paths(app_name="adminia")
    assert paths.log_file == isolated_xdg_env["XDG_STATE_HOME"].resolve() / "adminia" / "logs" / "adminia.jsonl"

    logger_name = "adminia.test.file"
    handlers = configure_logging(
        level="INFO",
        log_file=paths.log_file,
        enable_console=False,
        max_bytes=512,
        backup_count=2,
        logger_name=logger_name,
    )
    try:
        # Aucun handler réseau / distant n'est jamais attaché.
        for handler in handlers:
            assert not isinstance(handler, (HTTPHandler, SocketHandler, DatagramHandler))

        logger = logging.getLogger(logger_name)
        for i in range(15):
            logger.info("event payload %s %s", i, "x" * 60)

        assert paths.log_file.is_file()
        assert stat.S_IMODE(paths.log_file.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(paths.log_file.stat().st_mode) == 0o600

        rotated = Path(f"{paths.log_file}.1")
        assert rotated.is_file()
        assert stat.S_IMODE(rotated.stat().st_mode) == 0o600
    finally:
        shutdown_logging(logger_name)

    # Reconfiguration répétée sans doublon de handlers.
    configure_logging(level="INFO", log_file=paths.log_file, enable_console=False, logger_name=logger_name)
    configure_logging(level="DEBUG", log_file=paths.log_file, enable_console=False, logger_name=logger_name)
    assert len(logging.getLogger(logger_name).handlers) == 1
    shutdown_logging(logger_name)

    # Refus strict d'un lien symbolique pour le fichier de log (fail-closed).
    outside = tmp_path / "outside.log"
    outside.write_text("", encoding="utf-8")
    symlink_log = tmp_path / "link.jsonl"
    symlink_log.symlink_to(outside)
    with pytest.raises(PermissionError, match="Lien symbolique"):
        PrivateRotatingFileHandler(symlink_log)

    with pytest.raises(ValueError, match="absolu"):
        PrivateRotatingFileHandler(Path("relative.jsonl"))


@pytest.mark.T25
def test_formatter_safe_fallback_and_get_logger_namespace() -> None:
    formatter = JsonRedactingFormatter(service="adminia-backend", version="0.1.0", environment="test")

    class _ExplodingStr:
        def __str__(self) -> str:
            raise RuntimeError("cannot stringify")

    record = logging.LogRecord(
        name="adminia.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="msg %s",
        args=(_ExplodingStr(),),
        exc_info=None,
    )
    rendered = formatter.format(record)
    parsed = json.loads(rendered)
    assert parsed["event"] == "adminia.test"
    assert parsed["level"] == "INFO"

    assert get_logger("startup").name == "adminia.startup"
    assert get_logger("adminia.custom").name == "adminia.custom"
    assert get_logger("").name == "adminia"


@pytest.mark.T25
def test_fastapi_lifespan_writes_structured_json_logs_with_0600_perms(
    test_settings: Settings,
) -> None:
    info_settings = test_settings.model_copy(update={"log_level": "INFO"})
    paths = resolve_paths(
        app_name=info_settings.app_name,
        data_dir_override=info_settings.data_dir,
    )
    application = create_app(info_settings)
    with TestClient(
        application,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
    ) as client:
        assert client.get("/api/v1/health").status_code == 200

    assert paths.log_file.is_file()
    assert stat.S_IMODE(paths.log_file.stat().st_mode) == 0o600
    entries = _read_jsonl(paths.log_file)
    events = [entry["event"] for entry in entries]
    assert "startup.completed" in events
    assert "shutdown.completed" in events
    for entry in entries:
        assert REQUIRED_FIELDS.issubset(entry.keys())
