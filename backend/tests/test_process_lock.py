"""Tests du verrouillage d'instance unique Linux (T-03 officiel)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.process_lock import ProcessLock, ProcessLockError


@pytest.mark.T03
def test_lock_acquire_writes_pid_with_private_permissions(tmp_path: Path) -> None:
    lock_file = tmp_path / "run" / "adminia.lock"
    with ProcessLock(lock_file) as lock:
        assert lock.is_held
        assert lock_file.exists()
        assert lock_file.read_text(encoding="ascii").strip() == str(os.getpid())
        assert stat.S_IMODE(lock_file.stat().st_mode) == 0o600
    assert not lock.is_held


@pytest.mark.T03
def test_concurrent_in_process_acquisition_is_refused(tmp_path: Path) -> None:
    lock_file = tmp_path / "adminia.lock"
    first = ProcessLock(lock_file)
    second = ProcessLock(lock_file)

    first.acquire()
    try:
        with pytest.raises(ProcessLockError):
            second.acquire()
        assert not second.is_held
    finally:
        first.release()

    # Une fois libéré, une nouvelle acquisition doit réussir.
    second.acquire()
    second.release()


@pytest.mark.T03
def test_concurrent_subprocess_acquisition_is_refused(tmp_path: Path) -> None:
    lock_file = tmp_path / "adminia.lock"
    script = (
        "from pathlib import Path; "
        "from app.core.process_lock import ProcessLock, ProcessLockError; "
        f"lock = ProcessLock(Path({str(lock_file)!r})); "
        "lock.acquire(); "
        "lock.release()"
    )
    with ProcessLock(lock_file):
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode != 0
        assert "ProcessLockError" in proc.stderr

    # Après libération par l'instance principale, le sous-processus peut acquérir le verrou.
    proc_after = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc_after.returncode == 0


@pytest.mark.T03
def test_release_is_idempotent(tmp_path: Path) -> None:
    lock = ProcessLock(tmp_path / "adminia.lock")
    lock.acquire()
    lock.release()
    lock.release()
    assert not lock.is_held


@pytest.mark.T03
def test_lock_rejects_symlink_target(tmp_path: Path) -> None:
    real_file = tmp_path / "real.lock"
    real_file.write_text("existing\n", encoding="ascii")
    symlink_lock = tmp_path / "adminia.lock"
    symlink_lock.symlink_to(real_file)

    lock = ProcessLock(symlink_lock)
    with pytest.raises(ProcessLockError, match="Lien symbolique"):
        lock.acquire()
    assert not lock.is_held
    assert real_file.read_text(encoding="ascii") == "existing\n"


@pytest.mark.T03
def test_lock_fails_closed_if_fchmod_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock_file = tmp_path / "adminia.lock"

    def _boom(_fd: int, _mode: int) -> None:
        raise OSError("chmod denied")

    monkeypatch.setattr(os, "fchmod", _boom)
    lock = ProcessLock(lock_file)
    with pytest.raises(ProcessLockError, match="0o600"):
        lock.acquire()
    assert not lock.is_held
