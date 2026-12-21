"""Interface abstraite SecretStore pour la gestion sécurisée des secrets (sans stockage en clair)."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

_SAFE_SECRET_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,127}$")


class SecretStoreError(RuntimeError):
    """Erreur de base du coffre de secrets AdminIA."""


class SecretStoreUnavailableError(SecretStoreError):
    """Levée lorsque le coffre système est absent, verrouillé, non sécurisé ou inaccessible."""


class SecretNotFoundError(SecretStoreError):
    """Levée lorsque la référence demandée n'existe pas dans le coffre de secrets."""


class SecretValidationError(SecretStoreError):
    """Levée lorsque la clé ou la valeur d'un secret est invalide."""


def validate_secret_key(key: str) -> str:
    """Valide une référence symbolique de secret sans exposer d'information sensible."""
    if not isinstance(key, str) or not _SAFE_SECRET_KEY_RE.match(key):
        raise SecretValidationError(
            "Référence de secret invalide (caractères autorisés : a-z, 0-9, '.', '_', ':', '-')."
        )
    return key


def validate_secret_value(value: str) -> str:
    """Valide qu'une valeur secrète est une chaîne non vide sans jamais l'inclure dans l'erreur."""
    if not isinstance(value, str) or not value or not value.strip():
        raise SecretValidationError("La valeur du secret ne peut pas être vide.")
    if "\x00" in value:
        raise SecretValidationError("La valeur du secret contient un caractère interdit.")
    return value


class SecretStore(ABC):
    """Contrat strict du coffre de secrets local (ADR-011, politique fail-closed).

    Aucun repli en clair (fichier, SQLite, variable d'environnement) n'est autorisé.
    """

    @abstractmethod
    def get_secret(self, key: str) -> str:
        """Retourne le secret associé à `key`.

        Lève `SecretNotFoundError` si absent, `SecretStoreUnavailableError` si le coffre
        est indisponible ou verrouillé.
        """

    @abstractmethod
    def set_secret(self, key: str, value: str) -> None:
        """Enregistre le secret associé à `key` dans le coffre sécurisé uniquement."""

    @abstractmethod
    def delete_secret(self, key: str) -> None:
        """Supprime le secret associé à `key`.

        Lève `SecretNotFoundError` si absent, `SecretStoreUnavailableError` si indisponible.
        """

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Indique si `key` existe dans le coffre.

        Lève `SecretStoreUnavailableError` si le coffre est indisponible (ne masque jamais
        une panne en retournant `False`).
        """
