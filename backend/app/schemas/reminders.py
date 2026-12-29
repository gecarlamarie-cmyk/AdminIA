"""Schémas Pydantic v2 stricts pour les rappels ponctuels (AdminIA L2.3)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.clock import AmbiguousTimePolicy, validate_timezone
from app.core.time_utils import normalize_utc_iso

ReminderStatus = Literal[
    "scheduled",
    "due",
    "missed",
    "notified",
    "snoozed",
    "acknowledged",
    "cancelled",
]
ReminderOrigin = Literal["manual", "ai_approved"]

MAX_REMINDER_TITLE_LENGTH = 200
MAX_REMINDER_NOTES_LENGTH = 4000
MAX_REMINDER_LIST_LIMIT = 500
DEFAULT_REMINDER_LIST_LIMIT = 100
MAX_SNOOZE_MINUTES = 365 * 24 * 60


def _validate_title(value: str) -> str:
    clean = value.strip()
    if not clean:
        raise ValueError("Le titre du rappel ne peut pas être vide.")
    if len(clean) > MAX_REMINDER_TITLE_LENGTH:
        raise ValueError(
            f"Le titre ne doit pas dépasser {MAX_REMINDER_TITLE_LENGTH} caractères."
        )
    return clean


def _normalize_optional_text(value: str | None, *, max_length: int, label: str) -> str | None:
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if len(clean) > max_length:
        raise ValueError(f"{label} ne doit pas dépasser {max_length} caractères.")
    return clean


def _validate_iana_timezone(value: str) -> str:
    tz = validate_timezone(value)
    return tz.key


class ReminderCreate(BaseModel):
    """Données de création d'un rappel ponctuel (via instant UTC ou heure locale IANA)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(..., min_length=1, max_length=MAX_REMINDER_TITLE_LENGTH)
    notes: str | None = Field(default=None, max_length=MAX_REMINDER_NOTES_LENGTH)
    task_id: str | None = None
    trigger_at_utc: str | datetime | None = None
    trigger_at_local: str | datetime | None = None
    user_timezone: str
    ambiguous_time_policy: AmbiguousTimePolicy = "reject"
    origin: ReminderOrigin = "manual"
    source_approval_id: str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _validate_title(value)

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value,
            max_length=MAX_REMINDER_NOTES_LENGTH,
            label="Les notes",
        )

    @field_validator("task_id", "source_approval_id")
    @classmethod
    def validate_optional_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("L'identifiant fourni ne peut pas être vide.")
        return clean

    @field_validator("user_timezone")
    @classmethod
    def validate_tz(cls, value: str) -> str:
        return _validate_iana_timezone(value)

    @field_validator("trigger_at_utc")
    @classmethod
    def validate_trigger_utc(cls, value: str | datetime | None) -> str | None:
        if value is None:
            return None
        return normalize_utc_iso(value)

    @model_validator(mode="after")
    def validate_invariants(self) -> ReminderCreate:
        has_utc = self.trigger_at_utc is not None
        has_local = self.trigger_at_local is not None
        if has_utc == has_local:
            raise ValueError(
                "Fournir exactement l'un de trigger_at_utc ou trigger_at_local."
            )
        if self.origin == "ai_approved" and self.source_approval_id is None:
            raise ValueError(
                "Un rappel d'origine 'ai_approved' exige un identifiant source_approval_id."
            )
        if self.origin == "manual" and self.source_approval_id is not None:
            raise ValueError(
                "Un rappel d'origine 'manual' ne doit pas définir source_approval_id."
            )
        return self


class ReminderUpdate(BaseModel):
    """Mise à jour partielle d'un rappel non terminal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str | None = Field(default=None, min_length=1, max_length=MAX_REMINDER_TITLE_LENGTH)
    notes: str | None = Field(default=None, max_length=MAX_REMINDER_NOTES_LENGTH)
    task_id: str | None = None
    trigger_at_utc: str | datetime | None = None
    trigger_at_local: str | datetime | None = None
    user_timezone: str | None = None
    ambiguous_time_policy: AmbiguousTimePolicy = "reject"

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_title(value)

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        return _normalize_optional_text(
            value,
            max_length=MAX_REMINDER_NOTES_LENGTH,
            label="Les notes",
        )

    @field_validator("task_id")
    @classmethod
    def validate_task_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("task_id ne peut pas être vide.")
        return clean

    @field_validator("user_timezone")
    @classmethod
    def validate_tz(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_iana_timezone(value)

    @field_validator("trigger_at_utc")
    @classmethod
    def validate_trigger_utc(cls, value: str | datetime | None) -> str | None:
        if value is None:
            return None
        return normalize_utc_iso(value)

    @model_validator(mode="after")
    def validate_trigger_exclusivity(self) -> ReminderUpdate:
        if self.trigger_at_utc is not None and self.trigger_at_local is not None:
            raise ValueError(
                "Ne pas fournir simultanément trigger_at_utc et trigger_at_local."
            )
        return self


class ReminderSnooze(BaseModel):
    """Demande de report (`snooze`) par nouvelle échéance UTC ou durée en minutes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    new_trigger_at_utc: str | datetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=MAX_SNOOZE_MINUTES)

    @field_validator("new_trigger_at_utc")
    @classmethod
    def validate_new_trigger(cls, value: str | datetime | None) -> str | None:
        if value is None:
            return None
        return normalize_utc_iso(value)

    @model_validator(mode="after")
    def validate_exactly_one(self) -> ReminderSnooze:
        has_date = self.new_trigger_at_utc is not None
        has_duration = self.duration_minutes is not None
        if has_date == has_duration:
            raise ValueError(
                "Fournir exactement l'un de new_trigger_at_utc ou duration_minutes."
            )
        return self


class ReminderFilter(BaseModel):
    """Filtres de lecture et pagination pour la liste des rappels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    statuses: tuple[ReminderStatus, ...] | None = None
    task_id: str | None = None
    origin: ReminderOrigin | None = None
    due_before: str | datetime | None = None
    include_terminal: bool = False
    limit: int = Field(default=DEFAULT_REMINDER_LIST_LIMIT, ge=1, le=MAX_REMINDER_LIST_LIMIT)
    offset: int = Field(default=0, ge=0)

    @field_validator("due_before")
    @classmethod
    def validate_due_before(cls, value: str | datetime | None) -> str | None:
        if value is None:
            return None
        return normalize_utc_iso(value)


class ReminderRead(BaseModel):
    """Représentation publique d'un rappel avec conversion UTC -> fuseau local IANA."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    task_id: str | None
    title: str
    notes: str | None
    trigger_at_utc: str
    trigger_at_local: str
    user_timezone: str
    status: ReminderStatus
    snooze_count: int = Field(..., ge=0)
    origin: ReminderOrigin
    source_approval_id: str | None
    last_notified_at: str | None
    acknowledged_at: str | None
    created_at: str
    updated_at: str


class ReminderListResponse(BaseModel):
    """Résultat paginé d'une recherche de rappels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[ReminderRead]
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1, le=MAX_REMINDER_LIST_LIMIT)
    offset: int = Field(..., ge=0)
