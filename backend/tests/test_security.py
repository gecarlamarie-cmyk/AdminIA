"""Tests de sécurité L1.4 : SecretStore / Keyring Linux, permissions, HTTP local et droits fichiers."""

from __future__ import annotations

import stat
import sys
import types
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from keyring.errors import (
    KeyringError,
    KeyringLocked,
    NoKeyringError,
    PasswordDeleteError,
    PasswordSetError,
)
from pydantic import ValidationError

from app.core.config import Settings
from app.core.paths import ensure_dirs, resolve_paths
from app.core.permissions import (
    DEFAULT_PERMISSION_RULES,
    PermissionAction,
    PermissionDeniedError,
    PermissionPolicy,
)
from app.db.connection import DatabaseManager
from app.main import create_app
from app.security.file_permissions import (
    enforce_private_permissions,
    harden_path_permissions,
    verify_adminia_paths,
    verify_path_permissions,
)
from app.security.http_security import (
    is_loopback_ip,
    normalize_host_header,
    normalize_origin,
    validate_allowed_host,
    validate_cors_origin,
)
from app.security.linux_keyring import (
    LinuxKeyringSecretStore,
    resolve_linux_keyring_backend,
)
from app.security.secret_store import (
    SecretNotFoundError,
    SecretStoreError,
    SecretStoreUnavailableError,
    SecretValidationError,
)


class _FakeMemoryKeyring:
    """Backend Keyring en mémoire strictement destiné aux tests isolés (sans disque)."""

    def __init__(self) -> None:
        self._storage: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self._storage.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._storage[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self._storage:
            raise PasswordDeleteError("missing")
        del self._storage[(service, username)]


class _FailingKeyring:
    """Backend simulant un Keyring absent, verrouillé ou en erreur."""

    def __init__(
        self,
        *,
        get_exc: Exception | None = None,
        set_exc: Exception | None = None,
        delete_exc: Exception | None = None,
        existing_value: str | None = "present",
    ) -> None:
        self.get_exc = get_exc
        self.set_exc = set_exc
        self.delete_exc = delete_exc
        self.existing_value = existing_value

    def get_password(self, service: str, username: str) -> str | None:
        if self.get_exc is not None:
            raise self.get_exc
        return self.existing_value

    def set_password(self, service: str, username: str, password: str) -> None:
        if self.set_exc is not None:
            raise self.set_exc

    def delete_password(self, service: str, username: str) -> None:
        if self.delete_exc is not None:
            raise self.delete_exc


# ---------------------------------------------------------------------------
# 1. SecretStore & Keyring Linux (T-25 partiel)
# ---------------------------------------------------------------------------


@pytest.mark.T25
def test_keyring_available_crud_and_no_plaintext_persistence(tmp_path: Path) -> None:
    fake_backend = _FakeMemoryKeyring()
    store = LinuxKeyringSecretStore(service_name="adminia-test", backend=fake_backend)

    # Aucune écriture sur disque / SQLite pour stocker un secret.
    secret_value = "synthetic-test-token-NOT-REAL-12345"
    store.check_availability()
    assert not store.exists("openrouter.api_key")

    store.set_secret("openrouter.api_key", secret_value)
    assert store.exists("openrouter.api_key")
    assert store.get_secret("openrouter.api_key") == secret_value

    # Vérifie que la base SQLite créée dans l'environnement isolé ne contient aucun secret.
    paths = resolve_paths(app_name="adminia-test", data_dir_override=tmp_path / "isolated")
    ensure_dirs(paths)
    with DatabaseManager(paths.database_file) as manager:
        manager.initialize()
    db_bytes = paths.database_file.read_bytes()
    assert secret_value.encode("utf-8") not in db_bytes
    assert list(paths.config_dir.iterdir()) == []

    store.delete_secret("openrouter.api_key")
    assert not store.exists("openrouter.api_key")
    with pytest.raises(SecretNotFoundError):
        store.get_secret("openrouter.api_key")
    with pytest.raises(SecretNotFoundError):
        store.delete_secret("openrouter.api_key")


@pytest.mark.T25
@pytest.mark.parametrize(
    "exc",
    [NoKeyringError("missing"), KeyringLocked("locked"), KeyringError("boom")],
)
def test_keyring_unavailable_fails_closed_without_fallback(exc: Exception) -> None:
    failing = _FailingKeyring(get_exc=exc, set_exc=exc, delete_exc=exc)
    store = LinuxKeyringSecretStore(service_name="adminia-test", backend=failing)
    secret_value = "never-leaked-secret-value-999"

    with pytest.raises(SecretStoreUnavailableError) as get_err:
        store.get_secret("google.oauth_token")
    assert secret_value not in str(get_err.value)

    with pytest.raises(SecretStoreUnavailableError) as set_err:
        store.set_secret("google.oauth_token", secret_value)
    assert secret_value not in str(set_err.value)

    with pytest.raises(SecretStoreUnavailableError):
        store.exists("google.oauth_token")

    with pytest.raises(SecretStoreUnavailableError):
        store.delete_secret("google.oauth_token")


@pytest.mark.T25
def test_keyring_write_and_delete_errors_never_leak_secret() -> None:
    secret_value = "ultra-sensitive-dummy-value-XYZ"

    store_set_fail = LinuxKeyringSecretStore(
        service_name="adminia-test",
        backend=_FailingKeyring(set_exc=PasswordSetError(f"denied {secret_value}")),
    )
    with pytest.raises(SecretStoreUnavailableError) as err:
        store_set_fail.set_secret("api.key", secret_value)
    assert secret_value not in str(err.value)

    store_del_fail = LinuxKeyringSecretStore(
        service_name="adminia-test",
        backend=_FailingKeyring(delete_exc=PasswordDeleteError("denied")),
    )
    with pytest.raises(SecretStoreUnavailableError):
        store_del_fail.delete_secret("api.key")

    store_unexpected = LinuxKeyringSecretStore(
        service_name="adminia-test",
        backend=_FailingKeyring(
            get_exc=RuntimeError("unexpected"),
            set_exc=RuntimeError("unexpected"),
            delete_exc=RuntimeError("unexpected"),
        ),
    )
    with pytest.raises(SecretStoreError):
        store_unexpected.get_secret("api.key")
    with pytest.raises(SecretStoreError):
        store_unexpected.set_secret("api.key", secret_value)
    with pytest.raises(SecretStoreError):
        store_unexpected.delete_secret("api.key")


@pytest.mark.T25
def test_system_keyring_resolution_rejects_insecure_or_missing_backends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import keyring
    from keyring.backends import fail, null

    # Backend fail / null toujours refusés.
    monkeypatch.setattr(keyring, "get_keyring", lambda: fail.Keyring())
    with pytest.raises(SecretStoreUnavailableError):
        resolve_linux_keyring_backend()

    monkeypatch.setattr(keyring, "get_keyring", lambda: null.Keyring())
    with pytest.raises(SecretStoreUnavailableError):
        resolve_linux_keyring_backend()

    # Backend plaintext simulé (ex. keyrings.alt) strictement refusé.
    plaintext_mod = types.ModuleType("keyrings.alt.file")

    class PlaintextKeyring:
        priority = 10

    PlaintextKeyring.__module__ = "keyrings.alt.file"
    plaintext_mod.PlaintextKeyring = PlaintextKeyring  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "keyrings.alt.file", plaintext_mod)
    monkeypatch.setattr(keyring, "get_keyring", lambda: PlaintextKeyring())
    with pytest.raises(SecretStoreUnavailableError, match="non autorisé"):
        resolve_linux_keyring_backend()

    # Backend SecretService simulé avec priorité positive accepté.
    ss_mod = types.ModuleType("keyring.backends.SecretService")

    class _AllowedSecretServiceKeyring:
        priority = 5

    _AllowedSecretServiceKeyring.__module__ = "keyring.backends.SecretService"
    _AllowedSecretServiceKeyring.__name__ = "Keyring"
    _AllowedSecretServiceKeyring.__qualname__ = "Keyring"
    ss_backend = _AllowedSecretServiceKeyring()
    monkeypatch.setattr(keyring, "get_keyring", lambda: ss_backend)
    assert resolve_linux_keyring_backend() is ss_backend

    # Même module autorisé mais priorité <= 0 refusée.
    ss_backend.priority = 0
    with pytest.raises(SecretStoreUnavailableError):
        resolve_linux_keyring_backend()


def test_secret_store_validation_rejects_bad_keys_services_and_values() -> None:
    store = LinuxKeyringSecretStore(service_name="adminia-test", backend=_FakeMemoryKeyring())

    with pytest.raises(SecretValidationError):
        LinuxKeyringSecretStore(service_name="Bad Service!")
    with pytest.raises(SecretValidationError):
        store.set_secret("../traversal", "synthetic")
    with pytest.raises(SecretValidationError):
        store.set_secret("valid.key", "")
    with pytest.raises(SecretValidationError):
        store.set_secret("valid.key", "   ")
    with pytest.raises(SecretValidationError):
        store.set_secret("valid.key", "bad\x00value")


# ---------------------------------------------------------------------------
# 2. Permissions applicatives (fail-closed)
# ---------------------------------------------------------------------------


def test_permissions_explicit_allow_approval_and_default_deny() -> None:
    policy = PermissionPolicy()

    # Permissions explicitement autorisées.
    assert policy.check(PermissionAction.TASK_READ).allowed is True
    assert policy.require("task.write_manual").allowed is True
    assert policy.check(PermissionAction.GMAIL_READ).allowed is True

    # Actions soumises à validation humaine stricte.
    denied_no_approval = policy.check(PermissionAction.TASK_CREATE_FROM_AI)
    assert denied_no_approval.allowed is False
    assert denied_no_approval.requires_human_approval is True
    assert denied_no_approval.reason == "HUMAN_APPROVAL_REQUIRED"

    # Une valeur truthy non booléenne ne suffit pas.
    assert policy.check("task.create_from_ai", human_approved="yes").allowed is False  # type: ignore[arg-type]
    assert policy.check("task.create_from_ai", human_approved=True).allowed is True

    # Actions explicitement interdites même si human_approved=True.
    for forbidden in (
        PermissionAction.GMAIL_SEND,
        PermissionAction.CALENDAR_DELETE,
        PermissionAction.SHELL_EXEC,
        PermissionAction.FILESYSTEM_ARBITRARY,
        PermissionAction.NETWORK_ARBITRARY_FETCH,
        PermissionAction.FINANCE_EXECUTE,
    ):
        decision = policy.check(forbidden, human_approved=True)
        assert decision.allowed is False
        assert decision.reason == "EXPLICITLY_FORBIDDEN"
        with pytest.raises(PermissionDeniedError):
            policy.require(forbidden, human_approved=True)

    # Refus par défaut pour toute action inconnue, vide ou de mauvais type.
    assert policy.check("unknown.capability").allowed is False
    assert policy.check("unknown.capability").reason == "UNKNOWN_ACTION_DEFAULT_DENY"
    assert policy.check("   ").allowed is False
    assert policy.check(123).allowed is False  # type: ignore[arg-type]

    # Les règles par défaut sont immuables à l'exécution.
    with pytest.raises(TypeError):
        DEFAULT_PERMISSION_RULES["evil.action"] = None  # type: ignore[index,assignment]


def test_permissions_error_during_evaluation_always_denies() -> None:
    def broken_guard(action: str, context: object) -> bool:
        raise RuntimeError("boom inside policy check")

    policy_error = PermissionPolicy(extra_guard=broken_guard)
    decision = policy_error.check(PermissionAction.TASK_READ)
    assert decision.allowed is False
    assert decision.reason == "POLICY_EVALUATION_ERROR"

    policy_non_bool = PermissionPolicy(extra_guard=lambda a, c: "allow")  # type: ignore[arg-type,return-value]
    decision2 = policy_non_bool.check(PermissionAction.TASK_READ)
    assert decision2.allowed is False
    assert decision2.reason == "GUARD_DENIED"


# ---------------------------------------------------------------------------
# 3. Sécurité HTTP locale (loopback, Host, CORS) — T-24
# ---------------------------------------------------------------------------


@pytest.mark.T24
def test_http_security_helpers_validation() -> None:
    assert is_loopback_ip("127.0.0.1") is True
    assert is_loopback_ip("127.0.1.1") is True
    assert is_loopback_ip("::1") is True
    assert is_loopback_ip("::ffff:127.0.0.1") is True
    for non_local in ("0.0.0.0", "::", "192.168.1.20", "10.0.0.1", "8.8.8.8", "testclient", ""):
        assert is_loopback_ip(non_local) is False

    assert normalize_host_header("127.0.0.1:8000") == "127.0.0.1"
    assert normalize_host_header("LOCALHOST:3000") == "localhost"
    assert normalize_host_header("[::1]:8000") == "::1"
    for bad_host in ("", "127.0.0.1:99999", "127.0.0.1@evil.com", "127.0.0.1/path", "1:2:3"):
        assert normalize_host_header(bad_host) is None

    assert validate_allowed_host("127.0.0.1:8000", ("127.0.0.1", "localhost")) is True
    assert validate_allowed_host("evil.example", ("127.0.0.1", "localhost")) is False

    assert normalize_origin("http://127.0.0.1:3000") == "http://127.0.0.1:3000"
    for bad_origin in (
        "*",
        "null",
        "ftp://127.0.0.1:3000",
        "http://127.0.0.1:3000/path",
        "http://user:pass@127.0.0.1:3000",
        "http://127.0.0.1:99999",
    ):
        assert normalize_origin(bad_origin) is None
    assert validate_cors_origin("http://127.0.0.1:3000", ("http://127.0.0.1:3000",)) is True
    assert validate_cors_origin("https://evil.example", ("http://127.0.0.1:3000",)) is False


@pytest.mark.T24
def test_network_config_rejects_non_loopback_hosts_and_origins(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        Settings(allowed_hosts=("evil.example",), data_dir=tmp_path)
    with pytest.raises(ValidationError):
        Settings(allowed_hosts=(), data_dir=tmp_path)
    with pytest.raises(ValidationError):
        Settings(cors_allowed_origins=("*",), data_dir=tmp_path)
    with pytest.raises(ValidationError):
        Settings(cors_allowed_origins=("https://evil.example",), data_dir=tmp_path)
    with pytest.raises(ValidationError):
        Settings(cors_allowed_origins=("http://127.0.0.1:3000/subpath",), data_dir=tmp_path)
    with pytest.raises(ValidationError):
        Settings(cors_allowed_origins=(), data_dir=tmp_path)


@pytest.mark.T24
def test_http_middlewares_enforce_local_only_host_and_strict_cors(test_settings: Settings) -> None:
    application = create_app(test_settings)

    # Client local + Host autorisé + origine autorisée -> 200 OK.
    with TestClient(
        application,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
    ) as client:
        ok = client.get("/api/v1/health", headers={"Origin": "http://127.0.0.1:3000"})
        assert ok.status_code == 200
        assert ok.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
        assert ok.headers["vary"] == "Origin"
        assert ok.headers["x-content-type-options"] == "nosniff"
        assert ok.headers["referrer-policy"] == "no-referrer"

        # Preflight CORS autorisé.
        preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 204
        assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"

        # Host localhost autorisé.
        ok_localhost = client.get("/api/v1/health", headers={"Host": "localhost:8000"})
        assert ok_localhost.status_code == 200

        # Host interdit -> 403.
        for bad_host in ("evil.example", "0.0.0.0:8000", "192.168.1.10:8000", "127.0.0.1@evil.com"):
            res = client.get("/api/v1/health", headers={"Host": bad_host})
            assert res.status_code == 403
            assert "Host" in res.json()["detail"]

        # Origines CORS interdites -> 403 sans header Access-Control-Allow-Origin.
        for bad_origin in ("https://evil.example", "null", "*", "http://127.0.0.1:9999"):
            res = client.get("/api/v1/health", headers={"Origin": bad_origin})
            assert res.status_code == 403
            assert "access-control-allow-origin" not in res.headers

        bad_preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert bad_preflight.status_code == 403
        assert "access-control-allow-origin" not in bad_preflight.headers

    # Accès réseau non local refusé -> 403.
    with TestClient(
        application,
        base_url="http://127.0.0.1:8000",
        client=("192.168.1.50", 50000),
    ) as remote_client:
        denied = remote_client.get("/api/v1/health")
        assert denied.status_code == 403
        assert "local" in denied.json()["detail"].lower()

    # Client non-IP (ex. 'testclient') également refusé (fail-closed).
    with TestClient(application, base_url="http://127.0.0.1:8000") as non_ip_client:
        denied2 = non_ip_client.get("/api/v1/health")
        assert denied2.status_code == 403


# ---------------------------------------------------------------------------
# 4. Permissions des fichiers et répertoires sensibles
# ---------------------------------------------------------------------------


def test_file_permissions_audit_harden_and_reject_symlinks(tmp_path: Path) -> None:
    paths = resolve_paths(app_name="adminia-perms", data_dir_override=tmp_path / "root")
    ensure_dirs(paths)
    with DatabaseManager(paths.database_file) as manager:
        manager.initialize()

    # État initial sain : aucune anomalie.
    assert verify_adminia_paths(paths) == []

    # Dégradation volontaire : répertoire en 0o755, fichier DB en 0o644.
    paths.data_dir.chmod(0o755)
    paths.database_file.chmod(0o644)
    issues = verify_adminia_paths(paths)
    kinds = {(issue.path.name, issue.kind) for issue in issues}
    assert ("data", "too_permissive") in kinds
    assert ("adminia-perms.db", "too_permissive") in kinds

    # enforce_private_permissions durcit puis revérifie.
    enforce_private_permissions(paths)
    assert stat.S_IMODE(paths.data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(paths.database_file.stat().st_mode) == 0o600
    assert verify_adminia_paths(paths) == []

    # Un lien symbolique sur un fichier sensible est refusé (fail-closed).
    outside_file = tmp_path / "outside.json"
    outside_file.write_text("{}", encoding="utf-8")
    paths.config_file.symlink_to(outside_file)
    symlink_issues = verify_path_permissions(paths.config_file, expected_mode=0o600)
    assert any(issue.kind == "symlink" for issue in symlink_issues)

    with pytest.raises(PermissionError, match="lien symbolique"):
        harden_path_permissions(paths.config_file, mode=0o600)
    with pytest.raises(PermissionError, match="lien symbolique"):
        enforce_private_permissions(paths)
