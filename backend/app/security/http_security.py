"""Protections HTTP locales : boucle locale uniquement, validation Host, CORS strict et en-têtes défensifs."""

from __future__ import annotations

import ipaddress
import json
from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost"})
_ALLOWED_CORS_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
_ALLOWED_CORS_HEADERS = "Content-Type, Authorization, X-CSRF-Token"
_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"cache-control", b"no-store"),
    (b"referrer-policy", b"no-referrer"),
)


def is_loopback_ip(raw_ip: str) -> bool:
    """Retourne True uniquement pour une adresse IP de bouclage explicite (127.0.0.0/8, ::1)."""
    if not raw_ip or not isinstance(raw_ip, str):
        return False
    try:
        ip = ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return False
    # Déplie les adresses IPv4 mappées en IPv6 (ex. ::ffff:127.0.0.1).
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback and not ip.is_unspecified


def normalize_host_header(raw_host: str) -> str | None:
    """Extrait le nom d'hôte normalisé (minuscules, sans port) ou None si malformé."""
    if not isinstance(raw_host, str):
        return None
    candidate = raw_host.strip()
    if not candidate:
        return None
    # Refuse toute tentative d'injection d'URI, userinfo, chemin ou caractère de contrôle.
    if any(ch in candidate for ch in ("/", "\\", "@", " ", "\t", "\r", "\n", "?", "#")):
        return None

    if candidate.startswith("["):
        # Adresse IPv6 entre crochets : [::1] ou [::1]:8000 (non autorisée par défaut).
        close_idx = candidate.find("]")
        if close_idx == -1:
            return None
        host_part = candidate[1:close_idx].lower()
        rest = candidate[close_idx + 1 :]
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return None
            port = int(rest[1:])
            if port < 1 or port > 65535:
                return None
        return host_part

    if candidate.count(":") > 1:
        return None
    if ":" in candidate:
        host_part, port_str = candidate.split(":", 1)
        if not port_str.isdigit():
            return None
        port = int(port_str)
        if port < 1 or port > 65535:
            return None
    else:
        host_part = candidate

    host_part = host_part.lower()
    if not host_part:
        return None
    return host_part


def validate_allowed_host(raw_host: str, allowed_hosts: Iterable[str]) -> bool:
    """Vérifie strictement que l'en-tête Host correspond à un hôte local autorisé."""
    normalized = normalize_host_header(raw_host)
    if normalized is None:
        return False
    allowed_set = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
    return normalized in allowed_set


def normalize_origin(raw_origin: str) -> str | None:
    """Valide et normalise une origine HTTP(S) stricte (sans chemin, query ni wildcard)."""
    if not isinstance(raw_origin, str):
        return None
    candidate = raw_origin.strip()
    if not candidate or candidate == "*" or candidate.lower() == "null":
        return None
    if any(ch in candidate for ch in (" ", "\t", "\r", "\n", "\\", "*")):
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme not in ("http", "https"):
        return None
    if parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        return None
    if not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None:
        if port < 1 or port > 65535:
            return None
        return f"{parsed.scheme}://{host}:{port}"
    return f"{parsed.scheme}://{host}"


def validate_cors_origin(raw_origin: str, allowed_origins: Iterable[str]) -> bool:
    """Vérifie qu'une origine CORS figure exactement dans la liste blanche autorisée."""
    normalized = normalize_origin(raw_origin)
    if normalized is None:
        return False
    allowed_set = {
        norm
        for entry in allowed_origins
        if (norm := normalize_origin(entry)) is not None
    }
    return normalized in allowed_set


def _get_header_values(scope: Scope, header_name: bytes) -> list[str]:
    target = header_name.lower()
    values: list[str] = []
    for key, value in scope.get("headers", ()):
        if key.lower() == target:
            values.append(value.decode("latin-1"))
    return values


async def _send_json_error(send: Send, status_code: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
        *_SECURITY_HEADERS,
    ]
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class LocalOnlyMiddleware:
    """Refuse toute requête HTTP provenant d'une adresse cliente non-loopback."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        client = scope.get("client")
        client_host = client[0] if client and len(client) >= 1 else ""
        if not is_loopback_ip(client_host):
            await _send_json_error(send, 403, "Accès local uniquement.")
            return

        await self.app(scope, receive, send)


class HostValidationMiddleware:
    """Protège l'API locale contre le DNS rebinding via validation stricte de l'en-tête Host."""

    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str]) -> None:
        self.app = app
        self._allowed_hosts = frozenset(h.strip().lower() for h in allowed_hosts if h and h.strip())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        host_values = _get_header_values(scope, b"host")
        if len(host_values) != 1 or not validate_allowed_host(host_values[0], self._allowed_hosts):
            await _send_json_error(send, 403, "En-tête Host non autorisé.")
            return

        await self.app(scope, receive, send)


class StrictCORSMiddleware:
    """CORS restrictif par liste blanche exacte (aucun wildcard, rejet explicite des origines tierces)."""

    def __init__(self, app: ASGIApp, allowed_origins: Iterable[str]) -> None:
        self.app = app
        self._allowed_origins = frozenset(
            norm
            for entry in allowed_origins
            if (norm := normalize_origin(entry)) is not None
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        origin_values = _get_header_values(scope, b"origin")
        if not origin_values:
            await self.app(scope, receive, send)
            return

        if len(origin_values) != 1:
            await _send_json_error(send, 403, "Origine CORS non autorisée.")
            return

        normalized_origin = normalize_origin(origin_values[0])
        if normalized_origin is None or normalized_origin not in self._allowed_origins:
            await _send_json_error(send, 403, "Origine CORS non autorisée.")
            return

        origin_bytes = normalized_origin.encode("ascii")

        if scope.get("method") == "OPTIONS" and _get_header_values(
            scope, b"access-control-request-method"
        ):
            headers = [
                (b"access-control-allow-origin", origin_bytes),
                (b"access-control-allow-methods", _ALLOWED_CORS_METHODS.encode("ascii")),
                (b"access-control-allow-headers", _ALLOWED_CORS_HEADERS.encode("ascii")),
                (b"access-control-max-age", b"600"),
                (b"vary", b"Origin"),
                *_SECURITY_HEADERS,
                (b"content-length", b"0"),
            ]
            await send({"type": "http.response.start", "status": 204, "headers": headers})
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"access-control-allow-origin", origin_bytes))
                headers.append((b"vary", b"Origin"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_cors)


class SecurityHeadersMiddleware:
    """Ajoute des en-têtes défensifs minimaux sur toutes les réponses HTTP."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                for key, value in _SECURITY_HEADERS:
                    if key not in existing:
                        headers.append((key, value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)
