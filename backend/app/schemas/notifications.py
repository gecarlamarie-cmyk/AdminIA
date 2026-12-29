"""Schémas Pydantic v2 stricts pour les notifications locales (AdminIA L2.4)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

NotificationKind = Literal[
    "reminder_due",
    "reminder_missed",
    "approval_pending",
    "mission_completed",
    "mission_failed",
    "connector_warning",
    "budget_warning",
]
NotificationReferenceType = Literal[
    "reminder",
    "approval_request",
    "mission",
    "google_account",
]
OsDeliveryStatus = Literal["pending", "sent", "skipped", "failed"]

DEFAULT_NOTIFICATION_LIST_LIMIT = 100
MAX_NOTIFICATION_LIST_LIMIT = 500


class NotificationFilter(BaseModel):
    """Filtres de lecture et pagination pour le centre de notifications in-app."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    unread_only: bool = False
    kinds: tuple[NotificationKind, ...] | None = None
    reference_type: NotificationReferenceType | None = None
    reference_id: str | None = None
    limit: int = Field(default=DEFAULT_NOTIFICATION_LIST_LIMIT, ge=1, le=MAX_NOTIFICATION_LIST_LIMIT)
    offset: int = Field(default=0, ge=0)


class NotificationRead(BaseModel):
    """Représentation publique d'une notification in-app."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: NotificationKind
    title: str
    body: str
    reference_type: NotificationReferenceType | None
    reference_id: str | None
    idempotency_key: str
    os_delivery_status: OsDeliveryStatus
    is_read: bool
    read_at: str | None
    created_at: str


class NotificationListResponse(BaseModel):
    """Résultat paginé du centre de notifications locales."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[NotificationRead]
    total: int = Field(..., ge=0)
    unread_count: int = Field(..., ge=0)
    limit: int = Field(..., ge=1, le=MAX_NOTIFICATION_LIST_LIMIT)
    offset: int = Field(..., ge=0)
