"""Journalisation locale structurée au format JSON avec redaction centralisée des secrets (L1.5).

Aucune télémétrie, aucun envoi réseau, aucun service distant.
Les journaux sont écrits localement dans `${XDG_STATE_HOME}/adminia/logs/<app_name>.jsonl`
avec des permissions privées Linux (`0o700` sur le répertoire, `0o600` sur le fichier).
"""

from __future__ import annotations

import json
import logging
import os
import re
import stat
import sys
import traceback
from collections.abc import Mapping
from datetime import datetime, timezone
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

REDACTED = "[REDACTED]"
REDACTED_EMAIL = "[REDACTED_EMAIL]"
MAX_REDACTION_DEPTH = 12
DEFAULT_MAX_LOG_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUP_COUNT = 3
SUPPORTED_LOG_LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

_MANAGED_HANDLER_ATTR = "_adminia_managed"

# Noms de clés techniques sûrs qui ne contiennent jamais de valeur secrète malgré la présence
# de sous-chaînes comme "token", "content" ou "auth".
SAFE_DIAGNOSTIC_KEYS: frozenset[str] = frozenset(
    {
        "api_version",
        "auth_required",
        "content_length",
        "content_type",
        "daily_token_limit",
        "input_tokens",
        "max_output_tokens",
        "max_tokens",
        "max_tokens_per_mission",
        "output_tokens",
        "token_count",
        "token_estimate",
        "total_input_tokens",
        "total_output_tokens",
    }
)

# Clés sensibles exactes ou mots-clés de segments (normalisés en minuscules, séparateur `_`).
SENSITIVE_KEY_EXACT: frozenset[str] = frozenset(
    {
        "address",
        "api_key",
        "apikey",
        "attachment",
        "attachments",
        "auth",
        "auth_header",
        "authorization",
        "bearer",
        "birth_date",
        "body",
        "card_number",
        "client_secret",
        "code_verifier",
        "content",
        "cookie",
        "cookies",
        "credential",
        "credentials",
        "csrf",
        "csrf_token",
        "document_content",
        "email",
        "email_address",
        "email_body",
        "email_content",
        "file_content",
        "html_body",
        "iban",
        "id_token",
        "jwt",
        "keyring",
        "keyring_secret",
        "message_body",
        "oauth_token",
        "passphrase",
        "passwd",
        "password",
        "personal_data",
        "phone",
        "private_key",
        "prompt",
        "proxy_authorization",
        "pwd",
        "raw_email",
        "refresh_token",
        "secret",
        "secret_value",
        "session",
        "session_id",
        "set_cookie",
        "ssn",
        "token",
        "user_prompt",
        "x_api_key",
        "x_auth_token",
        "x_csrf_token",
    }
)

SENSITIVE_KEY_SEGMENTS: frozenset[str] = frozenset(
    {
        "apikey",
        "authorization",
        "bearer",
        "cookie",
        "credential",
        "credentials",
        "csrf",
        "jwt",
        "keyring",
        "oauth",
        "passphrase",
        "passwd",
        "password",
        "privatekey",
        "secret",
        "session",
        "token",
    }
)

_STANDARD_LOG_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
        "event",
        "context",
    }
)

# Règles regex de redaction appliquées à toute chaîne (messages, erreurs, tracebacks, valeurs).
_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Blocs de clés privées PEM (multi-lignes).
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        REDACTED,
    ),
    # Identifiants intégrés dans une URL (ex. https://user:password@host).
    (
        re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://)[^/\s:@]+:[^/\s@]+@"),
        rf"\1{REDACTED}@",
    ),
    # En-têtes sensibles sous forme `Header: valeur` ou `Header=valeur`.
    (
        re.compile(
            r"(?i)\b(authorization|proxy-authorization|cookie|set-cookie|x-api-key|x-auth-token|x-csrf-token)\s*[:=]\s*(?:bearer\s+|basic\s+)?[^\s,;\"'}\]\\]+"
        ),
        rf"\1={REDACTED}",
    ),
    # Jetons Bearer / Basic dans un texte libre.
    (
        re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9\-._~+/]+=*"),
        rf"\1 {REDACTED}",
    ),
    # Affectations clé/valeur JSON ou texte (password=..., "api_key": "...", token: '...').
    (
        re.compile(
            r"""(?i)(["']?\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|oauth[_-]?token|client[_-]?secret|keyring[_-]?secret|private[_-]?key|password|passwd|passphrase|secret(?:[_-]?value)?|token|csrf[_-]?token|session[_-]?id|code[_-]?verifier)\b["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;}\]]+)"""
        ),
        rf"\1{REDACTED}",
    ),
    # Préfixes courants de clés API et jetons OAuth / cloud (OpenRouter, OpenAI, Google, GitHub, AWS, Slack).
    (re.compile(r"\bsk-(?:or-v1-|ant-|proj-)?[A-Za-z0-9_\-]{12,}\b"), REDACTED),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), REDACTED),
    (re.compile(r"\bya29\.[0-9A-Za-z\-_]{10,}\b"), REDACTED),
    (re.compile(r"\b1//[0-9A-Za-z\-_]{15,}\b"), REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{16,}\b"), REDACTED),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"), REDACTED),
    # Jetons JWT (3 segments Base64URL commençant par eyJ).
    (
        re.compile(r"\beyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),
        REDACTED,
    ),
    # Adresses e-mail dans le texte libre (minimisation des données personnelles).
    (
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        REDACTED_EMAIL,
    ),
)


def _normalize_key(raw_key: Any) -> str:
    text = str(raw_key).strip().lower()
    return re.sub(r"[\s\-]+", "_", text)


def is_sensitive_key(key: Any) -> bool:
    """Indique si un nom de champ doit être intégralement masqué dans les journaux."""
    normalized = _normalize_key(key)
    if not normalized or normalized in SAFE_DIAGNOSTIC_KEYS:
        return False
    if normalized in SENSITIVE_KEY_EXACT:
        return True
    segments = [seg for seg in normalized.split("_") if seg]
    return any(seg in SENSITIVE_KEY_SEGMENTS for seg in segments)


def redact_text(text: str) -> str:
    """Masque les motifs sensibles (clés, tokens, en-têtes, URL avec mot de passe, emails)."""
    if not text:
        return text
    result = text
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_value(
    value: Any,
    *,
    _depth: int = 0,
    _seen: set[int] | None = None,
) -> Any:
    """Redacte récursivement toute structure (mappings, listes, tuples, exceptions, objets)."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, bytes):
        return f"<bytes:{len(value)}>"
    if isinstance(value, Enum):
        return redact_value(value.value, _depth=_depth + 1, _seen=_seen)
    if isinstance(value, Path):
        return redact_text(str(value))
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if isinstance(value, BaseException):
        return {
            "type": type(value).__name__,
            "message": redact_text(str(value)),
        }

    if _depth >= MAX_REDACTION_DEPTH:
        return "[MAX_DEPTH]"

    seen = _seen if _seen is not None else set()
    obj_id = id(value)
    if isinstance(value, Mapping):
        if obj_id in seen:
            return "[CYCLE]"
        seen.add(obj_id)
        try:
            sanitized: dict[str, Any] = {}
            for k, v in value.items():
                key_str = str(k)
                if is_sensitive_key(key_str):
                    sanitized[key_str] = REDACTED
                else:
                    sanitized[key_str] = redact_value(v, _depth=_depth + 1, _seen=seen)
            return sanitized
        finally:
            seen.discard(obj_id)

    if isinstance(value, (list, tuple, set, frozenset)):
        if obj_id in seen:
            return "[CYCLE]"
        seen.add(obj_id)
        try:
            return [redact_value(item, _depth=_depth + 1, _seen=seen) for item in value]
        finally:
            seen.discard(obj_id)

    # Repli sûr pour tout objet arbitraire sans exposer de __dict__ brut.
    return redact_text(str(value))


def _format_timestamp_utc(created: float) -> str:
    dt = datetime.fromtimestamp(created, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _format_redacted_exception(exc_info: Any) -> dict[str, str]:
    exc_type, exc_value, exc_tb = exc_info
    type_name = exc_type.__name__ if exc_type is not None else "UnknownError"
    raw_message = str(exc_value) if exc_value is not None else ""
    raw_trace = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    return {
        "type": type_name,
        "message": redact_text(raw_message),
        "traceback": redact_text(raw_trace),
    }


def _safe_render_message(record: logging.LogRecord) -> str:
    """Construit le message en redactant les arguments structurés avant formatage."""
    try:
        if record.args:
            if isinstance(record.args, Mapping):
                safe_args: Any = redact_value(record.args)
            elif isinstance(record.args, tuple):
                safe_args = tuple(redact_value(item) for item in record.args)
            else:
                safe_args = redact_value(record.args)
            if isinstance(record.msg, str):
                rendered = record.msg % safe_args
            else:
                rendered = f"{redact_value(record.msg)}"
        elif isinstance(record.msg, str):
            rendered = record.msg
        else:
            rendered = json.dumps(redact_value(record.msg), ensure_ascii=False, default=str)
        return redact_text(rendered)
    except Exception:
        return redact_text(str(record.msg))


class JsonRedactingFormatter(logging.Formatter):
    """Formateur JSONL uniforme appliquant la redaction sur tous les champs et exceptions."""

    def __init__(
        self,
        *,
        service: str = "adminia-backend",
        version: str = "0.1.0",
        environment: str = "local",
    ) -> None:
        super().__init__()
        self._service = service
        self._version = version
        self._environment = environment

    def format(self, record: logging.LogRecord) -> str:
        try:
            context: dict[str, Any] = {}
            explicit_context = getattr(record, "context", None)
            if isinstance(explicit_context, Mapping):
                context.update(redact_value(explicit_context))

            for attr, val in record.__dict__.items():
                if attr in _STANDARD_LOG_RECORD_ATTRS or attr.startswith("_"):
                    continue
                if is_sensitive_key(attr):
                    context[attr] = REDACTED
                else:
                    context[attr] = redact_value(val)

            event_name = getattr(record, "event", None)
            if not isinstance(event_name, str) or not event_name.strip():
                event_name = record.name

            payload: dict[str, Any] = {
                "timestamp": _format_timestamp_utc(record.created),
                "level": record.levelname,
                "logger": record.name,
                "service": self._service,
                "version": self._version,
                "environment": self._environment,
                "event": redact_text(event_name.strip()),
                "message": _safe_render_message(record),
                "pid": record.process,
                "thread": record.threadName,
                "module": record.module,
                "function": record.funcName,
                "line": record.lineno,
                "context": context,
            }

            if record.exc_info and record.exc_info[0] is not None:
                payload["exception"] = _format_redacted_exception(record.exc_info)

            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
        except Exception:
            fallback = {
                "timestamp": _format_timestamp_utc(record.created),
                "level": "ERROR",
                "logger": "adminia.logging",
                "service": self._service,
                "version": self._version,
                "environment": self._environment,
                "event": "logging.format_error",
                "message": "Impossible de formater l'événement de journalisation en toute sécurité.",
                "pid": record.process,
                "thread": record.threadName,
                "module": record.module,
                "function": record.funcName,
                "line": record.lineno,
                "context": {},
            }
            return json.dumps(fallback, ensure_ascii=False, separators=(",", ":"))


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Handler de rotation locale garantissant des permissions 0o600 et refusant les liens symboliques."""

    def __init__(
        self,
        log_file: Path,
        *,
        max_bytes: int = DEFAULT_MAX_LOG_BYTES,
        backup_count: int = DEFAULT_BACKUP_COUNT,
    ) -> None:
        if not log_file.is_absolute():
            raise ValueError("Le chemin du fichier de log doit être absolu (XDG).")
        if log_file.is_symlink():
            raise PermissionError(f"Lien symbolique interdit pour le fichier de log : {log_file}")
        if log_file.exists() and not log_file.is_file():
            raise PermissionError(f"Le chemin du fichier de log n'est pas un fichier régulier : {log_file}")

        log_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(log_file.parent, 0o700)
        except OSError:
            pass

        self._ensure_private_file(log_file)
        super().__init__(
            filename=str(log_file),
            mode="a",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
            delay=False,
        )

    @staticmethod
    def _ensure_private_file(path: Path) -> None:
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(str(path), flags, 0o600)
        os.close(fd)
        try:
            lstat_info = os.lstat(path)
            if stat.S_ISLNK(lstat_info.st_mode):
                raise PermissionError(f"Lien symbolique interdit pour le fichier de log : {path}")
            os.chmod(path, 0o600)
        except OSError:
            pass

    def _open(self) -> Any:
        target = Path(self.baseFilename)
        self._ensure_private_file(target)
        return super()._open()

    def doRollover(self) -> None:
        super().doRollover()
        self._ensure_private_file(Path(self.baseFilename))
        for idx in range(1, self.backupCount + 1):
            rotated = Path(f"{self.baseFilename}.{idx}")
            if rotated.exists() and not rotated.is_symlink():
                try:
                    os.chmod(rotated, 0o600)
                except OSError:
                    pass


def _validate_log_level(level: str) -> tuple[str, int]:
    if not isinstance(level, str):
        raise ValueError("Le niveau de journalisation doit être une chaîne.")
    normalized = level.strip().upper()
    if normalized not in SUPPORTED_LOG_LEVELS:
        raise ValueError(
            f"Niveau de journalisation invalide : {level!r} "
            f"(valeurs autorisées : {', '.join(SUPPORTED_LOG_LEVELS)})."
        )
    return normalized, int(getattr(logging, normalized))


def shutdown_logging(logger_name: str = "") -> None:
    """Ferme et retire proprement tous les handlers gérés par AdminIA."""
    target_logger = logging.getLogger(logger_name)
    for handler in list(target_logger.handlers):
        if getattr(handler, _MANAGED_HANDLER_ATTR, False):
            target_logger.removeHandler(handler)
            try:
                handler.flush()
            except Exception:
                pass
            try:
                handler.close()
            except Exception:
                pass


def configure_logging(
    *,
    level: str = "INFO",
    log_file: Path | None = None,
    service: str = "adminia-backend",
    version: str = "0.1.0",
    environment: str = "local",
    enable_console: bool = True,
    max_bytes: int = DEFAULT_MAX_LOG_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
    logger_name: str = "",
) -> list[logging.Handler]:
    """Configure la journalisation JSON locale redactée (aucun handler réseau ni télémétrie)."""
    _, level_value = _validate_log_level(level)

    target_logger = logging.getLogger(logger_name)
    shutdown_logging(logger_name)
    target_logger.setLevel(level_value)
    if logger_name:
        target_logger.propagate = False

    formatter = JsonRedactingFormatter(
        service=service,
        version=version,
        environment=environment,
    )
    attached: list[logging.Handler] = []

    if log_file is not None:
        file_handler = PrivateRotatingFileHandler(
            log_file,
            max_bytes=max_bytes,
            backup_count=backup_count,
        )
        file_handler.setLevel(level_value)
        file_handler.setFormatter(formatter)
        setattr(file_handler, _MANAGED_HANDLER_ATTR, True)
        target_logger.addHandler(file_handler)
        attached.append(file_handler)

    if enable_console:
        console_handler = logging.StreamHandler(stream=sys.stderr)
        console_handler.setLevel(level_value)
        console_handler.setFormatter(formatter)
        setattr(console_handler, _MANAGED_HANDLER_ATTR, True)
        target_logger.addHandler(console_handler)
        attached.append(console_handler)

    return attached


def get_logger(name: str) -> logging.Logger:
    """Retourne un logger typé sous l'espace de noms `adminia`."""
    clean = name.strip()
    if not clean:
        return logging.getLogger("adminia")
    if clean.startswith("adminia.") or clean == "adminia":
        return logging.getLogger(clean)
    return logging.getLogger(f"adminia.{clean}")
