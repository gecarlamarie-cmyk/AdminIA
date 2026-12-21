"""Configuration locale centralisée et strictement typée (sans secrets)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app import __version__
from app.security.http_security import LOOPBACK_HOSTS, normalize_origin

ALLOWED_LOOPBACK_HOST = "127.0.0.1"
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost")
DEFAULT_CORS_ALLOWED_ORIGINS: tuple[str, ...] = (
    "http://127.0.0.1:3000",
    "http://localhost:3000",
)
_SAFE_APP_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")


class Settings(BaseSettings):
    """Paramètres non sensibles du backend local AdminIA.

    Aucun secret (clé API, jeton OAuth) ne doit jamais transiter par cette configuration.
    """

    model_config = SettingsConfigDict(
        env_prefix="ADMINIA_",
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
    )

    app_name: str = Field(default="adminia", description="Identifiant applicatif XDG.")
    app_version: str = Field(default=__version__, description="Version du backend.")
    environment: Literal["local", "test"] = Field(
        default="local",
        description="Mode d'exécution local.",
    )
    host: str = Field(
        default=ALLOWED_LOOPBACK_HOST,
        description="Adresse d'écoute locale (strictement 127.0.0.1).",
    )
    port: int = Field(
        default=8000,
        ge=1,
        le=65535,
        description="Port TCP local.",
    )
    allowed_hosts: tuple[str, ...] = Field(
        default=DEFAULT_ALLOWED_HOSTS,
        description="En-têtes Host locaux autorisés (protection DNS rebinding).",
    )
    cors_allowed_origins: tuple[str, ...] = Field(
        default=DEFAULT_CORS_ALLOWED_ORIGINS,
        description="Origines CORS locales explicitement autorisées (jamais '*').",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Niveau de journalisation.",
    )
    data_dir: Path | None = Field(
        default=None,
        description="Répertoire racine optionnel (absolu) surchargeant XDG (ex. tests).",
    )

    @field_validator("app_name")
    @classmethod
    def validate_app_name(cls, value: str) -> str:
        if not _SAFE_APP_NAME_RE.match(value):
            raise ValueError(
                "app_name doit être en minuscules alphanumériques (2 à 32 caractères, _ ou -)."
            )
        return value

    @field_validator("host")
    @classmethod
    def validate_loopback_host(cls, value: str) -> str:
        if value != ALLOWED_LOOPBACK_HOST:
            raise ValueError(
                f"Exposition réseau refusée : host doit être strictement '{ALLOWED_LOOPBACK_HOST}'."
            )
        return value

    @field_validator("allowed_hosts")
    @classmethod
    def validate_allowed_hosts(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if not values:
            raise ValueError("allowed_hosts ne peut pas être vide.")
        normalized: list[str] = []
        for entry in values:
            host = entry.strip().lower()
            if host not in LOOPBACK_HOSTS:
                raise ValueError(
                    f"Hôte non local interdit dans allowed_hosts : {entry!r} "
                    "(uniquement '127.0.0.1' ou 'localhost')."
                )
            if host not in normalized:
                normalized.append(host)
        return tuple(normalized)

    @field_validator("cors_allowed_origins")
    @classmethod
    def validate_cors_allowed_origins(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if not values:
            raise ValueError("cors_allowed_origins ne peut pas être vide.")
        normalized: list[str] = []
        for entry in values:
            origin = normalize_origin(entry)
            if origin is None:
                raise ValueError(f"Origine CORS invalide ou wildcard interdit : {entry!r}.")
            # Extrait le hostname pour garantir que seule la boucle locale est autorisée.
            host_part = origin.split("://", 1)[1].split(":", 1)[0].lower()
            if host_part not in LOOPBACK_HOSTS:
                raise ValueError(
                    f"Origine CORS non locale interdite : {entry!r} "
                    "(uniquement 127.0.0.1 ou localhost)."
                )
            if origin not in normalized:
                normalized.append(origin)
        return tuple(normalized)

    @field_validator("data_dir")
    @classmethod
    def validate_data_dir(cls, value: Path | None) -> Path | None:
        if value is not None and not value.is_absolute():
            raise ValueError("data_dir doit être un chemin absolu.")
        return value


def load_settings() -> Settings:
    """Charge et valide la configuration depuis les variables d'environnement ADMINIA_*."""
    return Settings()
