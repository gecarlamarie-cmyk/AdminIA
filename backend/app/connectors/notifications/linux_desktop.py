"""Adaptateur Linux desktop optionnel via `notify-send` sans shell (ADR-013 / H-02).

Règles de sécurité strictes :
- Invocation exclusive par `asyncio.create_subprocess_exec` (`shell=False`).
- Séparateur explicite `--` avant titre et corps pour empêcher toute injection d'options.
- Nettoyage des caractères de contrôle (NUL inclus) et troncature de longueur.
- Timeout borné et arrêt du sous-processus en cas de dépassement.
- Aucune donnée personnelle (`title`, `body`) n'est journalisée.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from collections.abc import Callable, Mapping
from typing import Any

from app.connectors.notifications.base import DeliveryResult, NotificationPayload

DEFAULT_NOTIFY_BINARY = "notify-send"
DEFAULT_NOTIFY_TIMEOUT_SECONDS = 3.0
MAX_OS_TITLE_LENGTH = 120
MAX_OS_BODY_LENGTH = 500


def sanitize_os_text(text: str, *, max_length: int) -> str:
    """Retire les caractères de contrôle dangereux (NUL, ESC...) et tronque à `max_length`."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "".join(
        ch for ch in normalized if ch in ("\n", "\t") or (ord(ch) >= 32 and ord(ch) != 127)
    ).strip()
    if len(cleaned) <= max_length:
        return cleaned
    if max_length <= 1:
        return cleaned[:max_length]
    return f"{cleaned[: max_length - 1].rstrip()}…"


class LinuxDesktopNotificationAdapter:
    """Adaptateur secondaire *best-effort* vers `notify-send` (`libnotify-bin`)."""

    def __init__(
        self,
        *,
        binary_name: str = DEFAULT_NOTIFY_BINARY,
        app_name: str = "AdminIA",
        timeout_seconds: float = DEFAULT_NOTIFY_TIMEOUT_SECONDS,
        env: Mapping[str, str] | None = None,
        which_fn: Callable[[str], str | None] = shutil.which,
        exec_fn: Callable[..., Any] = asyncio.create_subprocess_exec,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds doit être strictement positif.")
        self._binary_name = binary_name
        self._app_name = sanitize_os_text(app_name, max_length=64) or "AdminIA"
        self._timeout_seconds = float(timeout_seconds)
        self._env = env
        self._which_fn = which_fn
        self._exec_fn = exec_fn

    async def deliver(self, payload: NotificationPayload) -> DeliveryResult:
        """Tente d'afficher une notification desktop sans jamais lever d'exception bloquante."""
        env_map = self._env if self._env is not None else os.environ
        dbus_addr = env_map.get("DBUS_SESSION_BUS_ADDRESS", "")
        if not isinstance(dbus_addr, str) or not dbus_addr.strip():
            return DeliveryResult(status="skipped", reason="DBUS_UNAVAILABLE")

        binary_path = self._which_fn(self._binary_name)
        if not binary_path:
            return DeliveryResult(status="skipped", reason="BINARY_NOT_FOUND")

        safe_title = sanitize_os_text(payload.title, max_length=MAX_OS_TITLE_LENGTH)
        safe_body = sanitize_os_text(payload.body, max_length=MAX_OS_BODY_LENGTH)
        argv = (
            binary_path,
            f"--app-name={self._app_name}",
            "--",
            safe_title,
            safe_body,
        )

        proc: Any = None
        try:
            proc = await self._exec_fn(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            returncode = await asyncio.wait_for(
                proc.wait(),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError:
            if proc is not None:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=1.0)
                except Exception:
                    pass
            return DeliveryResult(status="failed", reason="TIMEOUT")
        except Exception as exc:
            return DeliveryResult(status="failed", reason=type(exc).__name__)

        if returncode == 0:
            return DeliveryResult(status="sent")
        return DeliveryResult(status="failed", reason=f"EXIT_CODE_{returncode}")
