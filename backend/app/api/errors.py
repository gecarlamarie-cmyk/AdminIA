"""Helpers partagés de gestion d'erreurs HTTP et d'accès aux services (AdminIA L2.5)."""

from __future__ import annotations

from typing import NoReturn

from fastapi import HTTPException, Request, status
from pydantic import ValidationError

from app.core.permissions import PermissionDeniedError
from app.services.notification_service import (
    NotificationNotFoundError,
    NotificationService,
    NotificationValidationError,
)
from app.services.reminder_service import (
    ReminderNotFoundError,
    ReminderService,
    ReminderStateTransitionError,
    ReminderValidationError,
)
from app.services.task_service import (
    TaskNotFoundError,
    TaskService,
    TaskStateTransitionError,
    TaskValidationError,
)


def _get_state_service(request: Request, attr_name: str, label: str) -> object:
    service = getattr(request.app.state, attr_name, None)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Service {label} indisponible.",
        )
    return service


def get_task_service(request: Request) -> TaskService:
    """Retourne le `TaskService` initialisé dans le lifespan FastAPI."""
    return _get_state_service(request, "task_service", "tâches")  # type: ignore[return-value]


def get_reminder_service(request: Request) -> ReminderService:
    """Retourne le `ReminderService` initialisé dans le lifespan FastAPI."""
    return _get_state_service(request, "reminder_service", "rappels")  # type: ignore[return-value]


def get_notification_service(request: Request) -> NotificationService:
    """Retourne le `NotificationService` initialisé dans le lifespan FastAPI."""
    return _get_state_service(
        request,
        "notification_service",
        "notifications",
    )  # type: ignore[return-value]


def raise_http_for_domain_error(exc: Exception) -> NoReturn:
    """Traduit les exceptions métier en codes HTTP explicites sans fuite interne."""
    if isinstance(exc, PermissionDeniedError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Action refusée ({exc.decision.reason}).",
        ) from exc
    if isinstance(
        exc,
        (TaskNotFoundError, ReminderNotFoundError, NotificationNotFoundError),
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (TaskStateTransitionError, ReminderStateTransitionError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if isinstance(
        exc,
        (
            TaskValidationError,
            ReminderValidationError,
            NotificationValidationError,
            ValueError,
        ),
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    if isinstance(exc, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Paramètres de requête invalides.",
        ) from exc
    raise exc
