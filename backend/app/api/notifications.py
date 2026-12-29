"""Routes API locales `/api/v1/notifications` pour les notifications in-app (AdminIA L2.5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.errors import get_notification_service, raise_http_for_domain_error
from app.core.permissions import PermissionDeniedError
from app.schemas.notifications import (
    DEFAULT_NOTIFICATION_LIST_LIMIT,
    MAX_NOTIFICATION_LIST_LIMIT,
    NotificationFilter,
    NotificationKind,
    NotificationListResponse,
    NotificationRead,
    NotificationReferenceType,
)
from app.services.notification_service import (
    NotificationNotFoundError,
    NotificationService,
    NotificationValidationError,
)

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])

NotificationIdPath = Annotated[str, Path(min_length=1, max_length=128)]
NotificationServiceDep = Annotated[NotificationService, Depends(get_notification_service)]


class UnreadCountResponse(BaseModel):
    """Compteur de notifications locales non lues."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    unread_count: int = Field(..., ge=0)


class MarkAllReadResponse(BaseModel):
    """Nombre de notifications passées à l'état lu."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    updated_count: int = Field(..., ge=0)


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="Lister les notifications locales",
)
def list_notifications(
    service: NotificationServiceDep,
    unread_only: bool = False,
    kinds: Annotated[list[NotificationKind] | None, Query(alias="kind")] = None,
    reference_type: NotificationReferenceType | None = None,
    reference_id: Annotated[str | None, Query(max_length=128)] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_NOTIFICATION_LIST_LIMIT),
    ] = DEFAULT_NOTIFICATION_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationListResponse:
    """Liste et filtre les notifications persistées dans SQLite."""
    try:
        filters = NotificationFilter(
            unread_only=unread_only,
            kinds=tuple(kinds) if kinds else None,
            reference_type=reference_type,
            reference_id=reference_id,
            limit=limit,
            offset=offset,
        )
        return service.list_notifications(filters)
    except (
        PermissionDeniedError,
        NotificationValidationError,
        ValidationError,
        ValueError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "/unread-count",
    response_model=UnreadCountResponse,
    summary="Compter les notifications non lues",
)
def get_unread_count(service: NotificationServiceDep) -> UnreadCountResponse:
    """Retourne le nombre de notifications in-app non lues."""
    try:
        return UnreadCountResponse(unread_count=service.count_unread())
    except PermissionDeniedError as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/read-all",
    response_model=MarkAllReadResponse,
    summary="Marquer toutes les notifications comme lues",
)
def mark_all_notifications_read(service: NotificationServiceDep) -> MarkAllReadResponse:
    """Marque toutes les notifications non lues comme lues de manière idempotente."""
    try:
        return MarkAllReadResponse(updated_count=service.mark_all_as_read())
    except PermissionDeniedError as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "/{notification_id}",
    response_model=NotificationRead,
    summary="Consulter une notification locale",
)
def get_notification(
    notification_id: NotificationIdPath,
    service: NotificationServiceDep,
) -> NotificationRead:
    """Retourne le détail d'une notification locale."""
    try:
        return service.get_notification(notification_id)
    except (
        PermissionDeniedError,
        NotificationNotFoundError,
        NotificationValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationRead,
    summary="Marquer une notification comme lue",
)
def mark_notification_read(
    notification_id: NotificationIdPath,
    service: NotificationServiceDep,
) -> NotificationRead:
    """Marque une notification comme lue de manière idempotente."""
    try:
        return service.mark_as_read(notification_id)
    except (
        PermissionDeniedError,
        NotificationNotFoundError,
        NotificationValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)
