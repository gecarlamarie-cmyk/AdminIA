"""Service métier déterministe des rappels ponctuels (AdminIA L2.3 / T-06, T-07, T-08).

Aucune dépendance IA, réseau ou notification OS n'existe dans ce module.
Toute action passe par `PermissionPolicy` (fail-closed) et journalise un événement
d'audit expurgé dans `audit_events` au sein de la même transaction SQLite.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from app.core.clock import Clock, SystemClock, local_to_utc_iso, utc_to_local_iso
from app.core.logging import get_logger
from app.core.permissions import PermissionAction, PermissionPolicy
from app.core.time_utils import format_utc_iso, parse_utc_iso
from app.db.connection import DatabaseManager, transaction
from app.repositories.audit_repository import append_audit_event
from app.repositories.reminder_repository import (
    TERMINAL_REMINDER_STATUSES,
    ReminderRecord,
    count_reminders,
    delete_reminder,
    get_reminder_by_id,
    insert_reminder,
    list_reminders,
    update_reminder,
)
from app.repositories.task_repository import get_task_by_id
from app.schemas.reminders import (
    MAX_SNOOZE_MINUTES,
    ReminderCreate,
    ReminderFilter,
    ReminderListResponse,
    ReminderRead,
    ReminderSnooze,
    ReminderUpdate,
)

logger = get_logger("reminders")

SNOOZABLE_STATUSES: tuple[str, ...] = ("scheduled", "due", "missed", "notified", "snoozed")
ACTIVE_FOR_ACK_STATUSES: tuple[str, ...] = ("scheduled", "due", "missed", "notified", "snoozed")
CANCELLABLE_STATUSES: tuple[str, ...] = ("scheduled", "due", "missed", "notified", "snoozed")


class ReminderError(RuntimeError):
    """Erreur métier générique du service de rappels."""


class ReminderNotFoundError(ReminderError):
    """Levée lorsqu'un rappel demandé est introuvable."""


class ReminderValidationError(ReminderError):
    """Levée lorsqu'une opération sur un rappel viole une règle de validation."""


class ReminderStateTransitionError(ReminderError):
    """Levée lorsqu'une transition d'état sur un rappel est interdite."""


def _record_to_read(record: ReminderRecord) -> ReminderRead:
    return ReminderRead(
        id=record.id,
        task_id=record.task_id,
        title=record.title,
        notes=record.notes,
        trigger_at_utc=record.trigger_at_utc,
        trigger_at_local=utc_to_local_iso(record.trigger_at_utc, record.user_timezone),
        user_timezone=record.user_timezone,
        status=record.status,  # type: ignore[arg-type]
        snooze_count=record.snooze_count,
        origin=record.origin,  # type: ignore[arg-type]
        source_approval_id=record.source_approval_id,
        last_notified_at=record.last_notified_at,
        acknowledged_at=record.acknowledged_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _validate_reminder_id(reminder_id: str) -> str:
    clean = reminder_id.strip() if isinstance(reminder_id, str) else ""
    if not clean:
        raise ReminderValidationError("L'identifiant de rappel ne peut pas être vide.")
    return clean


class ReminderService:
    """Orchestration métier CRUD, snooze, acquittement et annulation des rappels ponctuels."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        *,
        permission_policy: PermissionPolicy | None = None,
        clock: Clock | None = None,
    ) -> None:
        self._db_manager = db_manager
        self._permission_policy = permission_policy or PermissionPolicy()
        self._clock = clock or SystemClock()

    def _now_utc(self):
        return self._clock.now_utc()

    def _now_iso(self) -> str:
        return format_utc_iso(self._now_utc())

    def create_reminder(
        self,
        payload: ReminderCreate,
        *,
        human_approved: bool = False,
    ) -> ReminderRead:
        """Crée un rappel ponctuel après validation temporelle stricte et contrôle de permission."""
        if payload.origin == "ai_approved":
            self._permission_policy.require(
                PermissionAction.REMINDER_CREATE_FROM_AI,
                human_approved=human_approved,
                context={"origin": payload.origin},
            )
            actor = "orchestrator"
        else:
            self._permission_policy.require(
                PermissionAction.REMINDER_WRITE_MANUAL,
                context={"origin": payload.origin},
            )
            actor = "user"

        if payload.trigger_at_utc is not None:
            trigger_at_utc = str(payload.trigger_at_utc)
        else:
            assert payload.trigger_at_local is not None
            try:
                trigger_at_utc = local_to_utc_iso(
                    payload.trigger_at_local,
                    payload.user_timezone,
                    ambiguous_policy=payload.ambiguous_time_policy,
                )
            except ValueError as exc:
                raise ReminderValidationError(str(exc)) from exc

        now_iso = self._now_iso()
        record = ReminderRecord(
            id=str(uuid4()),
            task_id=payload.task_id,
            title=payload.title,
            notes=payload.notes,
            trigger_at_utc=trigger_at_utc,
            user_timezone=payload.user_timezone,
            status="scheduled",
            snooze_count=0,
            origin=payload.origin,
            source_approval_id=payload.source_approval_id,
            last_notified_at=None,
            acknowledged_at=None,
            created_at=now_iso,
            updated_at=now_iso,
        )

        with self._db_manager.connection() as conn:
            with transaction(conn):
                if record.task_id is not None and get_task_by_id(conn, record.task_id) is None:
                    raise ReminderValidationError(f"Tâche liée introuvable : {record.task_id}.")
                insert_reminder(conn, record)
                metadata: dict[str, object] = {
                    "origin": record.origin,
                    "status": record.status,
                    "trigger_at_utc": record.trigger_at_utc,
                    "user_timezone": record.user_timezone,
                    "has_task": record.task_id is not None,
                }
                if record.source_approval_id is not None:
                    metadata["source_approval_id"] = record.source_approval_id
                append_audit_event(
                    conn,
                    actor=actor,
                    event_type="reminder.created",
                    target_type="reminder",
                    target_id=record.id,
                    metadata=metadata,
                    created_at=now_iso,
                )

        logger.info(
            "Rappel créé",
            extra={
                "event": "reminder.created",
                "context": {
                    "reminder_id": record.id,
                    "origin": record.origin,
                    "status": record.status,
                    "trigger_at_utc": record.trigger_at_utc,
                },
            },
        )
        return _record_to_read(record)

    def get_reminder(self, reminder_id: str) -> ReminderRead:
        """Retourne un rappel par identifiant ou lève `ReminderNotFoundError`."""
        self._permission_policy.require(PermissionAction.REMINDER_READ)
        clean_id = _validate_reminder_id(reminder_id)

        with self._db_manager.connection() as conn:
            record = get_reminder_by_id(conn, clean_id)
        if record is None:
            raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
        return _record_to_read(record)

    def list_reminders(self, filters: ReminderFilter | None = None) -> ReminderListResponse:
        """Liste et compte les rappels selon les filtres fournis."""
        self._permission_policy.require(PermissionAction.REMINDER_READ)
        active = filters or ReminderFilter()

        with self._db_manager.connection() as conn:
            rows = list_reminders(
                conn,
                statuses=active.statuses,
                task_id=active.task_id,
                origin=active.origin,
                due_before=str(active.due_before) if active.due_before is not None else None,
                include_terminal=active.include_terminal,
                limit=active.limit,
                offset=active.offset,
            )
            total = count_reminders(
                conn,
                statuses=active.statuses,
                task_id=active.task_id,
                origin=active.origin,
                due_before=str(active.due_before) if active.due_before is not None else None,
                include_terminal=active.include_terminal,
            )

        return ReminderListResponse(
            items=[_record_to_read(row) for row in rows],
            total=total,
            limit=active.limit,
            offset=active.offset,
        )

    def update_reminder(self, reminder_id: str, payload: ReminderUpdate) -> ReminderRead:
        """Met à jour un rappel non terminal (un changement d'échéance réarme `scheduled`)."""
        self._permission_policy.require(PermissionAction.REMINDER_WRITE_MANUAL)
        clean_id = _validate_reminder_id(reminder_id)
        provided = payload.model_fields_set
        if not provided:
            return self.get_reminder(clean_id)

        now_iso = self._now_iso()
        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_reminder_by_id(conn, clean_id)
                if current is None:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                if current.status in TERMINAL_REMINDER_STATUSES:
                    raise ReminderStateTransitionError(
                        f"Impossible de modifier un rappel en état terminal ({current.status!r})."
                    )

                new_title = current.title
                new_notes = current.notes
                new_task_id = current.task_id
                new_tz = current.user_timezone
                new_trigger_utc = current.trigger_at_utc
                new_status = current.status
                new_last_notified_at = current.last_notified_at
                changed_fields: list[str] = []

                if "title" in provided:
                    if payload.title is None:
                        raise ReminderValidationError("Le titre du rappel ne peut pas être null.")
                    if payload.title != current.title:
                        new_title = payload.title
                        changed_fields.append("title")

                if "notes" in provided and payload.notes != current.notes:
                    new_notes = payload.notes
                    changed_fields.append("notes")

                if "task_id" in provided and payload.task_id != current.task_id:
                    if payload.task_id is not None and get_task_by_id(conn, payload.task_id) is None:
                        raise ReminderValidationError(
                            f"Tâche liée introuvable : {payload.task_id}."
                        )
                    new_task_id = payload.task_id
                    changed_fields.append("task_id")

                if "user_timezone" in provided:
                    if payload.user_timezone is None:
                        raise ReminderValidationError(
                            "Le fuseau horaire IANA ne peut pas être null."
                        )
                    if payload.user_timezone != current.user_timezone:
                        new_tz = payload.user_timezone
                        changed_fields.append("user_timezone")

                if "trigger_at_utc" in provided and payload.trigger_at_utc is not None:
                    candidate_utc = str(payload.trigger_at_utc)
                    if candidate_utc != current.trigger_at_utc:
                        new_trigger_utc = candidate_utc
                        changed_fields.append("trigger_at_utc")
                elif "trigger_at_local" in provided and payload.trigger_at_local is not None:
                    try:
                        candidate_utc = local_to_utc_iso(
                            payload.trigger_at_local,
                            new_tz,
                            ambiguous_policy=payload.ambiguous_time_policy,
                        )
                    except ValueError as exc:
                        raise ReminderValidationError(str(exc)) from exc
                    if candidate_utc != current.trigger_at_utc:
                        new_trigger_utc = candidate_utc
                        changed_fields.append("trigger_at_utc")

                if not changed_fields:
                    return _record_to_read(current)

                if "trigger_at_utc" in changed_fields:
                    new_status = "scheduled"
                    new_last_notified_at = None

                updated = ReminderRecord(
                    id=current.id,
                    task_id=new_task_id,
                    title=new_title,
                    notes=new_notes,
                    trigger_at_utc=new_trigger_utc,
                    user_timezone=new_tz,
                    status=new_status,
                    snooze_count=current.snooze_count,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    last_notified_at=new_last_notified_at,
                    acknowledged_at=current.acknowledged_at,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                changed = update_reminder(
                    conn,
                    updated,
                    expected_statuses=("scheduled", "due", "missed", "notified", "snoozed"),
                )
                if not changed:
                    raise ReminderStateTransitionError(
                        f"Conflit de modification concurrente sur le rappel {clean_id}."
                    )
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="reminder.updated",
                    target_type="reminder",
                    target_id=updated.id,
                    metadata={"changed_fields": sorted(changed_fields)},
                    created_at=now_iso,
                )

        logger.info(
            "Rappel mis à jour",
            extra={
                "event": "reminder.updated",
                "context": {
                    "reminder_id": updated.id,
                    "changed_fields": sorted(changed_fields),
                },
            },
        )
        return _record_to_read(updated)

    def snooze_reminder(self, reminder_id: str, payload: ReminderSnooze) -> ReminderRead:
        """Reporte un rappel vers une nouvelle échéance UTC strictement future."""
        self._permission_policy.require(PermissionAction.REMINDER_WRITE_MANUAL)
        clean_id = _validate_reminder_id(reminder_id)

        now_dt = self._now_utc().replace(microsecond=0)
        now_iso = format_utc_iso(now_dt)
        max_dt = now_dt + timedelta(minutes=MAX_SNOOZE_MINUTES)

        if payload.duration_minutes is not None:
            target_dt = now_dt + timedelta(minutes=payload.duration_minutes)
        else:
            assert payload.new_trigger_at_utc is not None
            target_dt = parse_utc_iso(str(payload.new_trigger_at_utc))

        if target_dt <= now_dt:
            raise ReminderValidationError(
                "La nouvelle échéance de report (snooze) doit être strictement dans le futur."
            )
        if target_dt > max_dt:
            raise ReminderValidationError(
                "La durée maximale de report (snooze) est dépassée (365 jours)."
            )
        target_iso = format_utc_iso(target_dt)

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_reminder_by_id(conn, clean_id)
                if current is None:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                if current.status not in SNOOZABLE_STATUSES:
                    raise ReminderStateTransitionError(
                        f"Report interdit depuis le statut {current.status!r}."
                    )

                updated = ReminderRecord(
                    id=current.id,
                    task_id=current.task_id,
                    title=current.title,
                    notes=current.notes,
                    trigger_at_utc=target_iso,
                    user_timezone=current.user_timezone,
                    status="scheduled",
                    snooze_count=current.snooze_count + 1,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    last_notified_at=None,
                    acknowledged_at=None,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                changed = update_reminder(
                    conn,
                    updated,
                    expected_statuses=SNOOZABLE_STATUSES,
                    expected_trigger_at_utc=current.trigger_at_utc,
                )
                if not changed:
                    raise ReminderStateTransitionError(
                        f"Conflit de transition concurrente lors du report de {clean_id}."
                    )
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="reminder.snoozed",
                    target_type="reminder",
                    target_id=updated.id,
                    metadata={
                        "from_status": current.status,
                        "new_trigger_at_utc": target_iso,
                        "snooze_count": updated.snooze_count,
                    },
                    created_at=now_iso,
                )

        logger.info(
            "Rappel reporté",
            extra={
                "event": "reminder.snoozed",
                "context": {
                    "reminder_id": updated.id,
                    "new_trigger_at_utc": target_iso,
                    "snooze_count": updated.snooze_count,
                },
            },
        )
        return _record_to_read(updated)

    def acknowledge_reminder(self, reminder_id: str) -> ReminderRead:
        """Acquitte un rappel (opération idempotente ; interdit tout déclenchement futur)."""
        self._permission_policy.require(PermissionAction.REMINDER_WRITE_MANUAL)
        clean_id = _validate_reminder_id(reminder_id)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_reminder_by_id(conn, clean_id)
                if current is None:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                if current.status == "acknowledged":
                    return _record_to_read(current)
                if current.status not in ACTIVE_FOR_ACK_STATUSES:
                    raise ReminderStateTransitionError(
                        f"Acquittement interdit depuis le statut {current.status!r}."
                    )

                updated = ReminderRecord(
                    id=current.id,
                    task_id=current.task_id,
                    title=current.title,
                    notes=current.notes,
                    trigger_at_utc=current.trigger_at_utc,
                    user_timezone=current.user_timezone,
                    status="acknowledged",
                    snooze_count=current.snooze_count,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    last_notified_at=current.last_notified_at,
                    acknowledged_at=now_iso,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                changed = update_reminder(
                    conn,
                    updated,
                    expected_statuses=ACTIVE_FOR_ACK_STATUSES,
                )
                if not changed:
                    raise ReminderStateTransitionError(
                        f"Conflit lors de l'acquittement du rappel {clean_id}."
                    )
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="reminder.acknowledged",
                    target_type="reminder",
                    target_id=updated.id,
                    metadata={"from_status": current.status},
                    created_at=now_iso,
                )

        logger.info(
            "Rappel acquitté",
            extra={
                "event": "reminder.acknowledged",
                "context": {
                    "reminder_id": updated.id,
                    "from_status": current.status,
                },
            },
        )
        return _record_to_read(updated)

    def cancel_reminder(self, reminder_id: str) -> ReminderRead:
        """Annule un rappel (idempotent ; refusé sur un rappel déjà acquitté)."""
        self._permission_policy.require(PermissionAction.REMINDER_WRITE_MANUAL)
        clean_id = _validate_reminder_id(reminder_id)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_reminder_by_id(conn, clean_id)
                if current is None:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                if current.status == "cancelled":
                    return _record_to_read(current)
                if current.status not in CANCELLABLE_STATUSES:
                    raise ReminderStateTransitionError(
                        f"Annulation interdite depuis le statut {current.status!r}."
                    )

                updated = ReminderRecord(
                    id=current.id,
                    task_id=current.task_id,
                    title=current.title,
                    notes=current.notes,
                    trigger_at_utc=current.trigger_at_utc,
                    user_timezone=current.user_timezone,
                    status="cancelled",
                    snooze_count=current.snooze_count,
                    origin=current.origin,
                    source_approval_id=current.source_approval_id,
                    last_notified_at=current.last_notified_at,
                    acknowledged_at=current.acknowledged_at,
                    created_at=current.created_at,
                    updated_at=now_iso,
                )
                changed = update_reminder(
                    conn,
                    updated,
                    expected_statuses=CANCELLABLE_STATUSES,
                )
                if not changed:
                    raise ReminderStateTransitionError(
                        f"Conflit lors de l'annulation du rappel {clean_id}."
                    )
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="reminder.cancelled",
                    target_type="reminder",
                    target_id=updated.id,
                    metadata={"from_status": current.status},
                    created_at=now_iso,
                )

        logger.info(
            "Rappel annulé",
            extra={
                "event": "reminder.cancelled",
                "context": {
                    "reminder_id": updated.id,
                    "from_status": current.status,
                },
            },
        )
        return _record_to_read(updated)

    def delete_reminder(self, reminder_id: str) -> None:
        """Supprime physiquement un rappel."""
        self._permission_policy.require(PermissionAction.REMINDER_WRITE_MANUAL)
        clean_id = _validate_reminder_id(reminder_id)
        now_iso = self._now_iso()

        with self._db_manager.connection() as conn:
            with transaction(conn):
                current = get_reminder_by_id(conn, clean_id)
                if current is None:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                deleted = delete_reminder(conn, clean_id)
                if not deleted:
                    raise ReminderNotFoundError(f"Rappel introuvable : {clean_id}.")
                append_audit_event(
                    conn,
                    actor="user",
                    event_type="reminder.deleted",
                    target_type="reminder",
                    target_id=clean_id,
                    metadata={"previous_status": current.status, "origin": current.origin},
                    created_at=now_iso,
                )

        logger.info(
            "Rappel supprimé",
            extra={
                "event": "reminder.deleted",
                "context": {
                    "reminder_id": clean_id,
                    "previous_status": current.status,
                },
            },
        )
