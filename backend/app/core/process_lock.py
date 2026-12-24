"""Verrouillage d'instance unique Linux via fcntl.flock (anti-double exécution)."""

from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
from types import TracebackType


class ProcessLockError(RuntimeError):
    """Levée lorsqu'une autre instance d'AdminIA détient déjà le verrou."""


class ProcessLock:
    """Verrou exclusif non bloquant sur fichier local (stdlib Linux `fcntl.flock`).

    Le fichier de verrou n'est volontairement pas supprimé lors de la libération afin
    d'éviter toute condition de course (race condition) entre deux processus concurrents.
    """

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fd: int | None = None

    @property
    def is_held(self) -> bool:
        """Indique si ce verrou est actuellement détenu par l'instance courante."""
        return self._fd is not None

    def acquire(self) -> None:
        """Acquiert le verrou exclusif ou lève `ProcessLockError` immédiatement."""
        if self._fd is not None:
            raise ProcessLockError("Le verrou d'instance est déjà détenu par cette instance.")

        self.lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(self.lock_path, flags, 0o600)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise ProcessLockError(
                    "Lien symbolique interdit pour le fichier de verrou d'instance."
                ) from exc
            raise ProcessLockError("Impossible d'ouvrir le fichier de verrou d'instance.") from exc

        try:
            os.fchmod(fd, 0o600)
        except OSError as exc:
            os.close(fd)
            raise ProcessLockError(
                "Impossible d'appliquer les permissions privées (0o600) au verrou d'instance."
            ) from exc

        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            if exc.errno in (errno.EACCES, errno.EAGAIN):
                raise ProcessLockError(
                    "Une autre instance du backend AdminIA est déjà en cours d'exécution."
                ) from exc
            raise ProcessLockError("Impossible d'acquérir le verrou d'instance.") from exc

        try:
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.fsync(fd)
        except OSError as exc:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
            raise ProcessLockError("Impossible d'écrire le PID dans le verrou d'instance.") from exc

        self._fd = fd

    def release(self) -> None:
        """Libère proprement le verrou d'instance (idempotent)."""
        if self._fd is None:
            return
        fd = self._fd
        self._fd = None
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def __enter__(self) -> ProcessLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.release()
