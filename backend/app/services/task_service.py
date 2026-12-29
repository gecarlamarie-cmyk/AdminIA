"""Service métier déterministe de gestion des tâches locales (AdminIA L2.2 / T-04).

Aucune dépendance IA, réseau ou rappel n'existe dans ce module.
Toute action passe par `PermissionPolicy` (fail-closed) et journalise un événement
d'audit expurgé dans `audit_events` au sein de la même transaction SQLite.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from types import MappingProxyType
from uuid import uuid4

from app.core.logging import get_logger
from app.core.permissions import PermissionAction, PermissionPolicy
from app.core.time_utils import format_utc_iso, utc_now
from app.db.connection import DatabaseManager, transaction
from app.repositories.audit_repository import append_audit_event
from app.repositories.task_repository import (
    TaskRecord,
    count_tasks,
    delete_task,
    get_task_by_id,
    insert_task,
    list_tasks,
    update_task,
)
from app.schemas.tasks import (
    TaskCreate,
    TaskFilter,
    TaskListResponse,
    TaskRead,
    TaskStatus,
    TaskUpdate,
)

logger = get_logger("tasks")

# Machine d'états explicite des tâches (docs/02 CU-02 & docs/05 §3.4).
ALLOWED_TASK_TRANSITIONS: MappingProxyType[str, frozenset[str]] = MappingProxyType(
    {
        "todo": frozenset({"in_progress", "done", "cancelled", "archived"}),
        "in_progress": frozenset({"todo", "done", "cancelled", "archived"}),
        "done": frozenset({"todo", "archived"}),
        "cancelled": frozenset({"todo", "archived"}),
        "archived": frozenset({"todo"}),
    }
)


class TaskError(RuntimeError):
    """Erreur métier générique du service de tâches."""


class TaskNotFoundError(TaskError):
    """Levée lorsqu'une tâche demandée est introuvable."""


class TaskValidationError(TaskError):
    """Levée lorsqu'une opération sur une tâche viole un invariant métier."""


class TaskStateTransitionError(TaskError):
    """Levée lorsqu'une transition de statut de tâche est interdite."""


def _record_to_read(record: TaskRecord) -> TaskRead:
    return TaskRead(
        id=record.id,
        title=record.title,
        description=record.description,
        status=record.status,  # type: ignore[arg-type]
        priority=record.priority,  # type: ignore[arg-type]
        due_at=record.due_at,
        tags=record.tags,
        origin=record.origin,  # type: ignore[arg-type]
        source_approval_id=record.source_approval_id,
        completed_at=record.completed_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _validate_task_id(task_id: str) -> str:
    clean = task_id.strip() if isinstance(task_id, str) else ""
    if not clean:
        raise TaskValidationError("L'identifiant de tâche ne peut pas être vide.")
    return clean


class TaskService:
    """Orchestration métier CRUD et cycle de vie des tâches locales."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        *,
        permission_policy: PermissionPolicy | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._permission_policy = permission_policy or PermissionPolicy()
        self._clock = clock or utc_now

    def _now_iso(self) -> str:
        return format_utc_iso(self._clock())

    def create_task(
        self,
        payload: TaskCreate,
        *,
        human_approved: bool = False,
    ) -> TaskRead:
        """Crée une tâche locale après contrôle de permission strict (*fail-closed*)."""
        if payload.origin == "ai_approved":
            self._permission_policy.require(
                PermissionAction.TASK_CREATE_FROM_AI,
                human_approved=human_approved,
                context={"origin": payload.origin},
            )
            actor = "orchestrator"
        else:
            self._permission_policy.require(
                PermissionAction.TASK_WRITE_MANUAL,
                context={"origin": payload.origin},
            )
            actor = "user"

        now_iso = self._now_iso()
        record = TaskRecord(
            id=str(uuid4()),
            title=payload.title,
            description=payload.description,
            status="todo",
            priority=payload.priority,
            due_at=payload.due_at,  # type: ignore[arg-type]
            tags=payload.tags,
            origin=payload.origin,
            source_approval_id=payload.source_approval_id,
            completed_at=None,
            created_at=now_iso,
            updated_at=now_iso,
        )

        with self._db_manager.connection() as conn:
            with transaction(conn):
                insert_task(conn, record)
                audit_metadata: dict[str, object] = {
                    "origin": record.origin,
                    "priority": record.priority,
                    "status": record.status,
                    "has_due_at": record.due_at is not None,
                    "tag_count": len(record.tags),
                }
                if record.source_approval_id is not None:
                    audit_metadata["source_approval_id"] = record.source_approval_id
                append_audit_event(
                    conn,
                    actor=actor,
                    event_type="task.created",
                    target_type="task",
                    target_id=record.id,
                    metadata=audit_metadata,
                    created_at=now_iso,
                )

        logger.info(
            "Tâche créée",
            extra={
                "event": "task.created",
                "context": {
                    "task_id": record.id,
                    "origin": record.origin,
                    "status": record.status,
                    "priority": record.priority,
                },
            },
        )
        return _record_to_read(record)

    def get_task(self, task_id: str) -> TaskRead:
        """Retourne une tâche par identifiant ou lève `TaskNotFoundError`."""
        self._permission_policy.require(PermissionAction.TASK_READ)
        clean_id = _validate_task_id(task_id)

        with self._db_manager.connection() as conn:
            record = get_task_by_id(conn, clean_id)
        if record is None:
            raise TaskNotFoundError(f"Tâche introuvable : {clean_id}.")
        return _record_to_read(record)

    def list_tasks(self, filters: TaskFilter | None = None) -> TaskListResponse:
        """Liste et compte les tâches selon des critères déterministes."""
        self._permission_policy.require(PermissionAction.TASK_READ)
        active = filters or TaskFilter()
        overdue_before = self._now_iso() if active.overdue_only else None

        with self._db_manager.connection() as conn:
            rows = list_tasks(
                conn,
                statuses=active.statuses,
                priorities=active.priorities,
                origins=active.origins,
                tag=active.tag,
                due_before=active.due_before,  # type: ignore[arg-type]
                due_after=active.due_after,  # type: ignore[arg-type]
                overdue_before=overdue_before,
                search=active.search,
                include_archived=active.include_archived,
                limit=active.limit,
                offset=active.offset,
            )
            total = count_tasks(
                conn,
                statuses=active.statuses,
                priorities=active.priorities,
                origins=active.origins,
                tag=active.tag,
                due_before=active.due_before,  # type: ignore[arg-type]
                due_after=active.due_after,  # type: ignore[arg-type]
                overdue_before=overdue_before,
                search=active.search,
                include_archived=active.include_archived,
            )

        return TaskListResponse(
            items=[_record_to_read(row) for row in rows],
            total=total,
            limit=active.limit,
            offset=active.offset,
        )

    def update_task(self, task_id: str, payload: TaskUpdate) -> TaskRead:
        """Applique une mise à jour partielle (seuls les champs fournis sont modifiés)."""
        self._permission_policy.require(PermissionAction.TASK_WRITE_MANUAL)
        clean_id = _validate_task_id(task_id)
        provided = payload.model_fields_set
        if not provided:
            return self.get_task(clean_id)

        if "title" in provided and payload.title is None:
            raise TaskValidationError("Le titre de la tâche ne peut pas être null.")
        if "priority" in provided and payload.priority is None:
            raise TaskValidationError("La priorité de la tâche ne peut pas être null.")
        if "tags" in provided and payload.tags is None:
            raise TaskValidationError("La liste des tags ne peut pas être null.")

        now_iso = self._now_iso()
        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_task_by_id(conn, clean_id)
                if current is None:
                    raise TaskNotFoundError(f"Tâche introuvable : {clean_id}.")

                new_title = current.title
                new_description = current.description
                new_priority = current.priority
                new_due_at = current.due_at
                new_tags = current.tags
                changed_fields: list[str] = []

                if "title" in provided:
                    assert payload.title is not None
                    if payload.title != current.title:
                        new_title = payload.title
                        changed_fields.append("title")

                if "description" in provided and payload.description != current.description:
                    new_description = payload.description
                    changed_fields.append("description")

                if "priority" in provided:
                    assert payload.priority is not None
                    if payload.priority != current.priority:
                        new_priority = payload.priority
                        changed_fields.append("priority")

                if "due_at" in provided and payload.due_at != current.due_at:
                    new_due_at = payload.due_at  # type: ignore[assignment]
                    changed_fields.append("due_at")

                if "tags" in provided:
                    assert payload.tags is not None
                    if payload.tags != current.tags:
                        new_tags = payload.tags
                        changed_fields.append("tags")

                if not changed_fields:
                    return _record_to_read(current)

                updated = TaskRecord(
                    id=current.id,
                    title=new_title,
                    description=new_description,
                    status=current.status,
                    priority=new_priority,
                    due_at=new_due_at,
                    tags=new_tags,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    completed_at=current.completed_at,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                update_task(conn, updated)
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="task.updated",
                    target_type="task",
                    target_id=updated.id,
                    metadata={"changed_fields": sorted(changed_fields)},
                    created_at=now_iso,
                )

        logger.info(
            "Tâche mise à jour",
            extra={
                "event": "task.updated",
                "context": {
                    "task_id": updated.id,
                    "changed_fields": sorted(changed_fields),
                },
            },
        )
        return _record_to_read(updated)

    def change_status(self, task_id: str, new_status: TaskStatus) -> TaskRead:
        """Exécute une transition de statut contrôlée par la machine d'états."""
        self._permission_policy.require(PermissionAction.TASK_WRITE_MANUAL)
        clean_id = _validate_task_id(task_id)
        if new_status not in ALLOWED_TASK_TRANSITIONS:
            raise TaskValidationError(f"Statut de tâche invalide : {new_status!r}.")

        now_iso = self._now_iso()
        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_task_by_id(conn, clean_id)
                if current is None:
                    raise TaskNotFoundError(f"Tâche introuvable : {clean_id}.")

                if new_status == current.status:
                    return _record_to_read(current)

                allowed_targets = ALLOWED_TASK_TRANSITIONS[current.status]
                if new_status not in allowed_targets:
                    raise TaskStateTransitionError(
                        f"Transition interdite pour la tâche {clean_id} : "
                        f"{current.status!r} -> {new_status!r}."
                    )

                new_completed_at = current.completed_at
                if new_status == "done":
                    new_completed_at = now_iso
                elif new_status != "archived":
                    new_completed_at = None

                updated = TaskRecord(
                    id=current.id,
                    title=current.title,
                    description=current.description,
                    status=new_status,
                    priority=current.priority,
                    due_at=current.due_at,
                    tags=current.tags,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    completed_at=new_completed_at,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                changed = update_task(conn, updated, expected_status=current.status)
                if not changed:
                    raise TaskStateTransitionError(
                        f"Conflit de transition concurrente sur la tâche {clean_id}."
                    )
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="task.status_changed",
                    target_type="task",
                    target_id=updated.id,
                    metadata={"from_status": current.status, "to_status": new_status},
                    created_at=now_iso,
                )

        logger.info(
            "Statut de tâche modifié",
            extra={
                "event": "task.status_changed",
                "context": {
                    "task_id": updated.id,
                    "from_status": current.status,
                    "to_status": new_status,
                },
            },
        )
        return _record_to_read(updated)

    def complete_task(self, task_id: str) -> TaskRead:
        """Marque une tâche comme terminée (`done`)."""
        return self.change_status(task_id, "done")

    def archive_task(self, task_id: str) -> TaskRead:
        """Archive une tâche (`archived`)."""
        return self.change_status(task_id, "archived")

    def cancel_task(self, task_id: str) -> TaskRead:
        """Annule une tâche (`cancelled`)."""
        return self.change_status(task_id, "cancelled")

    def delete_task(self, task_id: str) -> None:
        """Supprime physiquement une tâche (les rappels liés passent à `task_id = NULL`)."""
        self._permission_policy.require(PermissionAction.TASK_WRITE_MANUAL)
        clean_id = _validate_task_id(task_id)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_task_by_id(conn, clean_id)
                if current is None:
                    raise TaskNotFoundError(f"Tâche introuvable : {clean_id}.")
                deleted = delete_task(conn, clean_id)
                if not deleted:
                    raise TaskNotFoundError(f"Tâche introuvable : {clean_id}.")
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="task.deleted",
                    target_type="task",
                    target_id=clean_id,
                    metadata={"previous_status": current.status, "origin": current.origin},
                    created_at=now_iso,
                )

        logger.info(
            "Tâche supprimée",
            extra={
                "event": "task.deleted",
                "context": {
                    "task_id": clean_id,
                    "previous_status": current.status,
                },
            },
        )
