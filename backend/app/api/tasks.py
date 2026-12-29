"""Routes API locales `/api/v1/tasks` pour la gestion des tâches (AdminIA L2.5)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from pydantic import ValidationError

from app.api.errors import get_task_service, raise_http_for_domain_error
from app.core.permissions import PermissionDeniedError
from app.schemas.tasks import (
    DEFAULT_TASK_LIST_LIMIT,
    MAX_TASK_LIST_LIMIT,
    MAX_TASK_SEARCH_LENGTH,
    MAX_TASK_TAG_LENGTH,
    TaskCreate,
    TaskFilter,
    TaskListResponse,
    TaskOrigin,
    TaskPriority,
    TaskRead,
    TaskStatus,
    TaskStatusChange,
    TaskUpdate,
)
from app.services.task_service import (
    TaskNotFoundError,
    TaskService,
    TaskStateTransitionError,
    TaskValidationError,
)

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])

TaskIdPath = Annotated[str, Path(min_length=1, max_length=128)]
TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]


@router.post(
    "",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer une tâche locale",
)
def create_task(payload: TaskCreate, service: TaskServiceDep) -> TaskRead:
    """Crée une tâche manuelle (`ai_approved` est refusé sans approbation humaine)."""
    try:
        # L'API locale ne permet jamais de contourner la validation humaine IA.
        return service.create_task(payload, human_approved=False)
    except (PermissionDeniedError, TaskValidationError, ValueError) as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "",
    response_model=TaskListResponse,
    summary="Lister les tâches locales",
)
def list_tasks(
    service: TaskServiceDep,
    statuses: Annotated[list[TaskStatus] | None, Query(alias="status")] = None,
    priorities: Annotated[list[TaskPriority] | None, Query(alias="priority")] = None,
    origins: Annotated[list[TaskOrigin] | None, Query(alias="origin")] = None,
    tag: Annotated[str | None, Query(max_length=MAX_TASK_TAG_LENGTH)] = None,
    due_before: Annotated[str | None, Query(max_length=64)] = None,
    due_after: Annotated[str | None, Query(max_length=64)] = None,
    overdue_only: bool = False,
    search: Annotated[str | None, Query(max_length=MAX_TASK_SEARCH_LENGTH)] = None,
    include_archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=MAX_TASK_LIST_LIMIT)] = DEFAULT_TASK_LIST_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaskListResponse:
    """Liste et filtre les tâches locales avec pagination bornée."""
    try:
        filters = TaskFilter(
            statuses=tuple(statuses) if statuses else None,
            priorities=tuple(priorities) if priorities else None,
            origins=tuple(origins) if origins else None,
            tag=tag,
            due_before=due_before,
            due_after=due_after,
            overdue_only=overdue_only,
            search=search,
            include_archived=include_archived,
            limit=limit,
            offset=offset,
        )
        return service.list_tasks(filters)
    except (PermissionDeniedError, TaskValidationError, ValidationError, ValueError) as exc:
        raise_http_for_domain_error(exc)


@router.get(
    "/{task_id}",
    response_model=TaskRead,
    summary="Consulter une tâche locale",
)
def get_task(task_id: TaskIdPath, service: TaskServiceDep) -> TaskRead:
    """Retourne le détail d'une tâche par son identifiant."""
    try:
        return service.get_task(task_id)
    except (PermissionDeniedError, TaskNotFoundError, TaskValidationError) as exc:
        raise_http_for_domain_error(exc)


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    summary="Mettre à jour partiellement une tâche",
)
def update_task(
    task_id: TaskIdPath,
    payload: TaskUpdate,
    service: TaskServiceDep,
) -> TaskRead:
    """Met à jour les champs fournis d'une tâche (hors transition de statut)."""
    try:
        return service.update_task(task_id, payload)
    except (
        PermissionDeniedError,
        TaskNotFoundError,
        TaskValidationError,
        ValueError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{task_id}/status",
    response_model=TaskRead,
    summary="Changer le statut d'une tâche",
)
def change_task_status(
    task_id: TaskIdPath,
    payload: TaskStatusChange,
    service: TaskServiceDep,
) -> TaskRead:
    """Applique une transition explicite contrôlée par la machine d'états."""
    try:
        return service.change_status(task_id, payload.status)
    except (
        PermissionDeniedError,
        TaskNotFoundError,
        TaskStateTransitionError,
        TaskValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{task_id}/complete",
    response_model=TaskRead,
    summary="Marquer une tâche comme terminée",
)
def complete_task(task_id: TaskIdPath, service: TaskServiceDep) -> TaskRead:
    """Passe une tâche à l'état `done`."""
    try:
        return service.complete_task(task_id)
    except (
        PermissionDeniedError,
        TaskNotFoundError,
        TaskStateTransitionError,
        TaskValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{task_id}/archive",
    response_model=TaskRead,
    summary="Archiver une tâche",
)
def archive_task(task_id: TaskIdPath, service: TaskServiceDep) -> TaskRead:
    """Passe une tâche à l'état `archived`."""
    try:
        return service.archive_task(task_id)
    except (
        PermissionDeniedError,
        TaskNotFoundError,
        TaskStateTransitionError,
        TaskValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.post(
    "/{task_id}/cancel",
    response_model=TaskRead,
    summary="Annuler une tâche",
)
def cancel_task(task_id: TaskIdPath, service: TaskServiceDep) -> TaskRead:
    """Passe une tâche à l'état `cancelled`."""
    try:
        return service.cancel_task(task_id)
    except (
        PermissionDeniedError,
        TaskNotFoundError,
        TaskStateTransitionError,
        TaskValidationError,
    ) as exc:
        raise_http_for_domain_error(exc)


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une tâche locale",
)
def delete_task(task_id: TaskIdPath, service: TaskServiceDep) -> Response:
    """Supprime une tâche locale (les rappels liés conservent `task_id = NULL`)."""
    try:
        service.delete_task(task_id)
    except (PermissionDeniedError, TaskNotFoundError, TaskValidationError) as exc:
        raise_http_for_domain_error(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
