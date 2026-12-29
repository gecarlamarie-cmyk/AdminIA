"""Routes API locales `/api/v1/reminders` pour les rappels ponctuels (AdminIA L2.5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import ValidationError

from app.api.errors import get_reminder_service, raise_http_for_domain_error
from app.core.permissions import PermissionDeniedError
from app.schemas.reminders import (
    DEFAULT_REMINDER_LIST_LIMIT,
    MAX_REMINDER_LIST_LIMIT,
    ReminderCreate,
    ReminderFilter,
    ReminderListResponse,
    ReminderOrigin,
    ReminderRead,
    ReminderSnooze,
    ReminderStatus,
    ReminderUpdate,
)
from app.services.reminder_service import (
    ReminderNotFoundError,
    ReminderService,
    ReminderStateTransitionError,
    ReminderValidationError,
)

router = APIRouter(prefix="/api/v1/reminders", tags=["reminders"])

ReminderIdPath = Annotated[str, Path(min_length=1, max_length=128)]
ReminderServiceDep = Annotated[ReminderService, Depends(get_reminder_service)]


@router.post(
    "",
    response_model=ReminderRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un rappel ponctuel",
)
def create_reminder(
    payload: ReminderCreate,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Crée un rappel manuel (`ai_approved` est refusé sans approbation humaine)."""
    try:
        # L'API locale ne permet jamais de contourner la validation humaine IA.
        return service.create_reminder(payload, human_approved=False)
    except (PermissionDeniedError, ReminderValidationError, ValueError) as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "",
    response_model=ReminderListResponse,
    summary="Lister les rappels locaux",
)
def list_reminders(
    service: ReminderServiceDep,
    statuses: Annotated[list[ReminderStatus] | None, Query(alias="status")] = None,
    task_id: Annotated[str | None, Query(max_length=128)] = None,
    origin: ReminderOrigin | None = None,
    due_before: Annotated[str | None, Query(max_length=64)] = None,
    include_terminal: bool = False,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_REMINDER_LIST_LIMIT),
    ] = DEFAULT_REMINDER_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReminderListResponse:
    """Liste et filtre les rappels ponctuels avec pagination bornée."""
    try:
        filters = ReminderFilter(
            statuses=tuple(statuses) if statuses else None,
            task_id=task_id,
            origin=origin,
            due_before=due_before,
            include_terminal=include_terminal,
            limit=limit,
            offset=offset,
        )
        return service.list_reminders(filters)
    except (
        PermissionDeniedError,
        ReminderValidationError,
        ValidationError,
        ValueError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "/{reminder_id}",
    response_model=ReminderRead,
    summary="Consulter un rappel ponctuel",
)
def get_reminder(
    reminder_id: ReminderIdPath,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Retourne le détail d'un rappel avec conversion UTC vers fuseau IANA."""
    try:
        return service.get_reminder(reminder_id)
    except (PermissionDeniedError, ReminderNotFoundError, ReminderValidationError) as exc:
        raise_http_for_domain_error(exc)


@router.patch(
    "/{reminder_id}",
    response_model=ReminderRead,
    summary="Mettre à jour partiellement un rappel",
)
def update_reminder(
    reminder_id: ReminderIdPath,
    payload: ReminderUpdate,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Met à jour un rappel non terminal (une nouvelle échéance le réarme)."""
    try:
        return service.update_reminder(reminder_id, payload)
    except (
        PermissionDeniedError,
        ReminderNotFoundError,
        ReminderStateTransitionError,
        ReminderValidationError,
        ValueError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{reminder_id}/snooze",
    response_model=ReminderRead,
    summary="Reporter un rappel",
)
def snooze_reminder(
    reminder_id: ReminderIdPath,
    payload: ReminderSnooze,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Reporte un rappel vers une échéance UTC strictement future."""
    try:
        return service.snooze_reminder(reminder_id, payload)
    except (
        PermissionDeniedError,
        ReminderNotFoundError,
        ReminderStateTransitionError,
        ReminderValidationError,
        ValueError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{reminder_id}/acknowledge",
    response_model=ReminderRead,
    summary="Acquitter un rappel",
)
def acknowledge_reminder(
    reminder_id: ReminderIdPath,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Acquitte un rappel de manière idempotente."""
    try:
        return service.acknowledge_reminder(reminder_id)
    except (
        PermissionDeniedError,
        ReminderNotFoundError,
        ReminderStateTransitionError,
        ReminderValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{reminder_id}/cancel",
    response_model=ReminderRead,
    summary="Annuler un rappel",
)
def cancel_reminder(
    reminder_id: ReminderIdPath,
    service: ReminderServiceDep,
) -> ReminderRead:
    """Annule un rappel non acquitté de manière idempotente."""
    try:
        return service.cancel_reminder(reminder_id)
    except (
        PermissionDeniedError,
        ReminderNotFoundError,
        ReminderStateTransitionError,
        ReminderValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.delete(
    "/{reminder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un rappel ponctuel",
)
def delete_reminder(
    reminder_id: ReminderIdPath,
    service: ReminderServiceDep,
) -> Response:
    """Supprime physiquement un rappel."""
    try:
        service.delete_reminder(reminder_id)
    except (PermissionDeniedError, ReminderNotFoundError, ReminderValidationError) as exc:
        raise_http_for_domain_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
