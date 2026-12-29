"""Schémas Pydantic v2 stricts pour la gestion des tâches (L2.2)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.time_utils import normalize_utc_iso

TaskStatus = Literal["todo", "in_progress", "done", "archived", "cancelled"]
TaskPriority = Literal["low", "medium", "high", "urgent"]
TaskOrigin = Literal["manual", "ai_approved"]

MAX_TASK_TITLE_LENGTH = 200
MAX_TASK_DESCRIPTION_LENGTH = 4000
MAX_TASK_TAGS = 20
MAX_TASK_TAG_LENGTH = 40
MAX_TASK_SEARCH_LENGTH = 200
DEFAULT_TASK_LIST_LIMIT = 100
MAX_TASK_LIST_LIMIT = 500


def _validate_non_empty_title(value: str) -> str:
    clean = value.strip()
    if not clean:
        raise ValueError("Le titre de la tâche ne peut pas être vide.")
    if len(clean) > MAX_TASK_TITLE_LENGTH:
        raise ValueError(
            f"Le titre ne doit pas dépasser {MAX_TASK_TITLE_LENGTH} caractères."
        )
    return clean


def _normalize_optional_description(value: str | None) -> str | None:
    if value is None:
        return None
    clean = value.strip()
    if not clean:
        return None
    if len(clean) > MAX_TASK_DESCRIPTION_LENGTH:
        raise ValueError(
            f"La description ne doit pas dépasser {MAX_TASK_DESCRIPTION_LENGTH} caractères."
        )
    return clean


def _normalize_tags(tags: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    if len(tags) > MAX_TASK_TAGS:
        raise ValueError(f"Nombre maximal de tags dépassé ({MAX_TASK_TAGS}).")
    normalized: list[str] = []
    seen_lower: set[str] = set()
    for raw in tags:
        if not isinstance(raw, str):
            raise ValueError("Chaque tag doit être une chaîne de caractères.")
        clean = raw.strip()
        if not clean:
            continue
        if len(clean) > MAX_TASK_TAG_LENGTH:
            raise ValueError(
                f"Un tag ne doit pas dépasser {MAX_TASK_TAG_LENGTH} caractères."
            )
        key = clean.lower()
        if key not in seen_lower:
            seen_lower.add(key)
            normalized.append(clean)
    return tuple(normalized)


def _normalize_optional_utc(value: str | datetime | None) -> str | None:
    if value is None:
        return None
    return normalize_utc_iso(value)


class TaskCreate(BaseModel):
    """Données requises pour créer une tâche (manuelle ou validée depuis l'IA)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str = Field(..., min_length=1, max_length=MAX_TASK_TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_TASK_DESCRIPTION_LENGTH)
    priority: TaskPriority = "medium"
    due_at: str | datetime | None = None
    tags: tuple[str, ...] = Field(default_factory=tuple)
    origin: TaskOrigin = "manual"
    source_approval_id: str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return _validate_non_empty_title(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_description(value)

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: str | datetime | None) -> str | None:
        return _normalize_optional_utc(value)

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _normalize_tags(value)

    @field_validator("source_approval_id")
    @classmethod
    def validate_source_approval_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        if not clean:
            raise ValueError("source_approval_id ne peut pas être vide.")
        return clean

    @model_validator(mode="after")
    def validate_origin_invariant(self) -> TaskCreate:
        if self.origin == "ai_approved" and self.source_approval_id is None:
            raise ValueError(
                "Une tâche d'origine 'ai_approved' exige un identifiant source_approval_id."
            )
        if self.origin == "manual" and self.source_approval_id is not None:
            raise ValueError(
                "Une tâche d'origine 'manual' ne doit pas définir source_approval_id."
            )
        return self


class TaskUpdate(BaseModel):
    """Mise à jour partielle des attributs d'une tâche (hors transition de statut)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str | None = Field(default=None, min_length=1, max_length=MAX_TASK_TITLE_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_TASK_DESCRIPTION_LENGTH)
    priority: TaskPriority | None = None
    due_at: str | datetime | None = None
    tags: tuple[str, ...] | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_non_empty_title(value)

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        return _normalize_optional_description(value)

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: str | datetime | None) -> str | None:
        return _normalize_optional_utc(value)

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, value: tuple[str, ...] | None) -> tuple[str, ...] | None:
        if value is None:
            return None
        return _normalize_tags(value)


class TaskStatusChange(BaseModel):
    """Demande explicite de transition de statut d'une tâche."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: TaskStatus


class TaskFilter(BaseModel):
    """Critères de filtrage et de pagination pour la liste des tâches."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    statuses: tuple[TaskStatus, ...] | None = None
    priorities: tuple[TaskPriority, ...] | None = None
    origins: tuple[TaskOrigin, ...] | None = None
    tag: str | None = Field(default=None, max_length=MAX_TASK_TAG_LENGTH)
    due_before: str | datetime | None = None
    due_after: str | datetime | None = None
    overdue_only: bool = False
    search: str | None = Field(default=None, max_length=MAX_TASK_SEARCH_LENGTH)
    include_archived: bool = False
    limit: int = Field(default=DEFAULT_TASK_LIST_LIMIT, ge=1, le=MAX_TASK_LIST_LIMIT)
    offset: int = Field(default=0, ge=0)

    @field_validator("due_before", "due_after")
    @classmethod
    def validate_due_bounds(cls, value: str | datetime | None) -> str | None:
        return _normalize_optional_utc(value)

    @field_validator("tag", "search")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        return clean or None


class TaskRead(BaseModel):
    """Représentation publique d'une tâche persistée."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    due_at: str | None
    tags: tuple[str, ...]
    origin: TaskOrigin
    source_approval_id: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


class TaskListResponse(BaseModel):
    """Résultat paginé d'une recherche de tâches."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[TaskRead]
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1, le=MAX_TASK_LIST_LIMIT)
    offset: int = Field(..., ge=0)
