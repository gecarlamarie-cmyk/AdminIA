"""Implémentation Linux Keyring de SecretStore (strictement fail-closed, sans repli en clair)."""

from __future__ import annotations

import re
from typing import Protocol

from keyring.errors import (
    KeyringError,
    KeyringLocked,
    NoKeyringError,
    PasswordDeleteError,
    PasswordSetError,
)

from app.security.secret_store import (
    SecretNotFoundError,
    SecretStore,
    SecretStoreError,
    SecretStoreUnavailableError,
    SecretValidationError,
    validate_secret_key,
    validate_secret_value,
)

_SAFE_SERVICE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")

# Liste blanche stricte des backends Keyring Linux chiffrés / gérés par le système.
# Tout backend fail, null, plaintext ou tiers non vérifié est refusé (fail-closed).
ALLOWED_LINUX_KEYRING_BACKENDS: frozenset[tuple[str, str]] = frozenset(
    {
        ("keyring.backends.SecretService", "Keyring"),
        ("keyring.backends.kwallet", "DBusKeyring"),
        ("keyring.backends.kwallet", "DBusKeyringKWallet4"),
        ("keyring.backends.libsecret", "Keyring"),
    }
)


class KeyringBackendProtocol(Protocol):
    """Protocole minimal compatible avec les backends `keyring` (facilite l'injection en test)."""

    def get_password(self, service: str, username: str) -> str | None: ...
    def set_password(self, service: str, username: str, password: str) -> None: ...
    def delete_password(self, service: str, username: str) -> None: ...


def _is_allowed_linux_backend(backend: object) -> bool:
    cls = backend.__class__
    identity = (cls.__module__, cls.__name__)
    if identity not in ALLOWED_LINUX_KEYRING_BACKENDS:
        return False
    # Vérifie que la priorité du backend est strictement positive lorsqu'exposée.
    priority = getattr(backend, "priority", 0)
    try:
        return float(priority) > 0
    except (TypeError, ValueError):
        return False


def resolve_linux_keyring_backend() -> KeyringBackendProtocol:
    """Résout le backend Keyring Linux système ou échoue explicitement (fail-closed)."""
    try:
        import keyring

        backend = keyring.get_keyring()
    except Exception as exc:
        raise SecretStoreUnavailableError(
            "Le Keyring Linux est indisponible ou n'a pas pu être initialisé."
        ) from exc

    if backend is None or not _is_allowed_linux_backend(backend):
        backend_label = (
            f"{backend.__class__.__module__}.{backend.__class__.__name__}"
            if backend is not None
            else "None"
        )
        raise SecretStoreUnavailableError(
            f"Backend Keyring non autorisé ou indisponible ({backend_label}). "
            "Aucun repli en clair n'est autorisé."
        )
    return backend


class LinuxKeyringSecretStore(SecretStore):
    """Coffre de secrets adossé exclusivement au Keyring Linux (ADR-011).

    Aucun cache disque, aucun stockage SQLite, aucun fichier de secours.
    """

    def __init__(
        self,
        service_name: str = "adminia",
        *,
        backend: KeyringBackendProtocol | None = None,
    ) -> None:
        if not isinstance(service_name, str) or not _SAFE_SERVICE_NAME_RE.match(service_name):
            raise SecretValidationError("Nom de service Keyring invalide.")
        self._service_name = service_name
        self._injected_backend = backend

    @property
    def service_name(self) -> str:
        return self._service_name

    def _get_backend(self) -> KeyringBackendProtocol:
        if self._injected_backend is not None:
            return self._injected_backend
        return resolve_linux_keyring_backend()

    def check_availability(self) -> None:
        """Vérifie qu'un backend Keyring Linux sécurisé est disponible (fail-closed)."""
        self._get_backend()

    def get_secret(self, key: str) -> str:
        validated_key = validate_secret_key(key)
        backend = self._get_backend()
        try:
            value = backend.get_password(self._service_name, validated_key)
        except (NoKeyringError, KeyringLocked) as exc:
            raise SecretStoreUnavailableError(
                "Impossible de lire le secret : Keyring Linux verrouillé ou indisponible."
            ) from exc
        except KeyringError as exc:
            raise SecretStoreUnavailableError(
                "Échec de lecture dans le Keyring Linux."
            ) from exc
        except Exception as exc:
            raise SecretStoreError(
                "Erreur inattendue lors de la lecture du secret dans le Keyring Linux."
            ) from exc

        if value is None:
            raise SecretNotFoundError(f"Secret introuvable pour la référence '{validated_key}'.")
        return value

    def set_secret(self, key: str, value: str) -> None:
        validated_key = validate_secret_key(key)
        validated_value = validate_secret_value(value)
        backend = self._get_backend()
        try:
            backend.set_password(self._service_name, validated_key, validated_value)
        except (NoKeyringError, KeyringLocked, PasswordSetError) as exc:
            raise SecretStoreUnavailableError(
                "Impossible d'enregistrer le secret : Keyring Linux verrouillé, indisponible ou refus d'écriture."
            ) from exc
        except KeyringError as exc:
            raise SecretStoreUnavailableError(
                "Échec d'écriture dans le Keyring Linux."
            ) from exc
        except Exception as exc:
            raise SecretStoreError(
                "Erreur inattendue lors de l'enregistrement du secret dans le Keyring Linux."
            ) from exc

    def delete_secret(self, key: str) -> None:
        validated_key = validate_secret_key(key)
        backend = self._get_backend()
        try:
            existing = backend.get_password(self._service_name, validated_key)
        except (NoKeyringError, KeyringLocked, KeyringError) as exc:
            raise SecretStoreUnavailableError(
                "Impossible d'accéder au Keyring Linux pour supprimer le secret."
            ) from exc
        except Exception as exc:
            raise SecretStoreError(
                "Erreur inattendue lors de la vérification du secret avant suppression."
            ) from exc

        if existing is None:
            raise SecretNotFoundError(f"Secret introuvable pour la référence '{validated_key}'.")

        try:
            backend.delete_password(self._service_name, validated_key)
        except (NoKeyringError, KeyringLocked, PasswordDeleteError, KeyringError) as exc:
            raise SecretStoreUnavailableError(
                "Impossible de supprimer le secret dans le Keyring Linux."
            ) from exc
        except Exception as exc:
            raise SecretStoreError(
                "Erreur inattendue lors de la suppression du secret dans le Keyring Linux."
            ) from exc

    def exists(self, key: str) -> bool:
        try:
            self.get_secret(key)
            return True
        except SecretNotFoundError:
            return False
