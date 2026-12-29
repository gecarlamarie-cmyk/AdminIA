"""Tests de démarrage/arrêt FastAPI, route santé et écoute Uvicorn 127.0.0.1."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.core.paths import resolve_paths
from app.core.process_lock import ProcessLock, ProcessLockError
from app.main import create_app


def _find_free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int, timeout: float = 8.0) -> httpx.Response:
    deadline = time.monotonic() + timeout
    url = f"http://127.0.0.1:{port}/api/v1/health"
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            response = httpx.get(url, timeout=1.0)
            if response.status_code == 200:
                return response
        except Exception as exc:
            last_error = exc
        time.sleep(0.1)
    raise AssertionError(f"Le backend n'a pas répondu à temps sur {url}: {last_error}")


def test_health_endpoint_via_lifespan_and_asgi_client(test_settings: Settings) -> None:
    from fastapi.testclient import TestClient

    application = create_app(test_settings)
    with TestClient(
        application,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
    ) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["service"] == "adminia-backend"
        assert payload["host"] == "127.0.0.1"
        assert payload["environment"] == "test"
        assert isinstance(payload["uptime_seconds"], float)
        assert payload["uptime_seconds"] >= 0.0
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["cache-control"] == "no-store"
        # Aucun chemin interne ni secret divulgué.
        assert str(test_settings.data_dir) not in response.text
        assert application.state.process_lock.is_held
        assert application.state.schema_version == "003_init_tasks_reminders_notifications"
        assert application.state.paths.database_file.is_file()
        assert application.state.db_manager.open_connection_count == 0
        assert application.state.task_service is not None
        assert application.state.reminder_service is not None
        assert application.state.notification_service is not None
        assert application.state.reminder_worker.is_running

    # Après fermeture du lifespan, le worker est arrêté, le verrou est libéré et aucune connexion SQLite ne reste ouverte.
    assert not application.state.reminder_worker.is_running
    assert not application.state.process_lock.is_held
    assert application.state.db_manager.open_connection_count == 0


@pytest.mark.T03
def test_app_startup_refuses_second_concurrent_instance(test_settings: Settings) -> None:
    from fastapi.testclient import TestClient

    paths = resolve_paths(
        app_name=test_settings.app_name,
        data_dir_override=test_settings.data_dir,
    )
    external_lock = ProcessLock(paths.lock_file)
    external_lock.acquire()
    try:
        application = create_app(test_settings)
        with pytest.raises(ProcessLockError):
            with TestClient(
                application,
                base_url="http://127.0.0.1:8000",
                client=("127.0.0.1", 50000),
            ):
                pass
    finally:
        external_lock.release()


def test_uvicorn_real_start_loopback_health_and_graceful_sigterm(tmp_path: Path) -> None:
    port = _find_free_loopback_port()
    env = os.environ.copy()
    env.update(
        {
            "ADMINIA_APP_NAME": "adminia-uvicorn-test",
            "ADMINIA_ENVIRONMENT": "test",
            "ADMINIA_HOST": "127.0.0.1",
            "ADMINIA_PORT": str(port),
            "ADMINIA_LOG_LEVEL": "INFO",
            "ADMINIA_DATA_DIR": str(tmp_path / "srv"),
        }
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "app.main"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        resp = _wait_for_health(port)
        body = resp.json()
        assert body["status"] == "ok"
        assert body["host"] == "127.0.0.1"

        # Vérifier le rejet réel d'un Host forgé et d'une origine CORS tierce.
        bad_host = httpx.get(
            f"http://127.0.0.1:{port}/api/v1/health",
            headers={"Host": "evil.example"},
            timeout=2.0,
        )
        assert bad_host.status_code == 403

        bad_origin = httpx.get(
            f"http://127.0.0.1:{port}/api/v1/health",
            headers={"Origin": "https://evil.example"},
            timeout=2.0,
        )
        assert bad_origin.status_code == 403
        assert "access-control-allow-origin" not in bad_origin.headers

        # Vérifier qu'aucun serveur ne s'est ouvert avec une seconde instance.
        proc2 = subprocess.run(
            [sys.executable, "-m", "app.main"],
            env={**env, "ADMINIA_PORT": str(_find_free_loopback_port())},
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc2.returncode != 0
        assert "déjà en cours" in proc2.stderr
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    assert proc.returncode in (0, -signal.SIGTERM)
    # Le verrou est bien libéré après arrêt propre : on peut le reprendre immédiatement.
    lock_file = tmp_path / "srv" / "runtime" / "adminia-uvicorn-test.lock"
    with ProcessLock(lock_file):
        pass


def test_cli_refuses_non_loopback_host_env(tmp_path: Path) -> None:
    env = os.environ.copy()
    env.update(
        {
            "ADMINIA_HOST": "0.0.0.0",
            "ADMINIA_PORT": str(_find_free_loopback_port()),
            "ADMINIA_DATA_DIR": str(tmp_path / "bad_host"),
        }
    )
    proc = subprocess.run(
        [sys.executable, "-m", "app.main"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode != 0
    assert "127.0.0.1" in proc.stderr
