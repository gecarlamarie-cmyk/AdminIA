"""Worker asynchrone natif de surveillance des rappels (AdminIA L2.3 / ADR-012 / H-07).

Principes stricts :
- **Aucune dépendance** envers `APScheduler`, un fournisseur IA, un réseau ou un canal OS.
- **Source de vérité unique : SQLite** (`reminders` et `notifications`), aucun état mémoire critique.
- **Aucun démarrage à l'import** : cycle de vie piloté explicitement par le `lifespan` FastAPI.
- **Thread-safety SQLite** : chaque cycle `run_once()` s'exécute via `asyncio.to_thread(...)` en
  ouvrant et refermant sa propre connexion éphémère (ne partage jamais `DatabaseManager._open_connections`).
- **Idempotence transactionnelle** : `BEGIN IMMEDIATE`, transition conditionnelle (`rowcount == 1`),
  clé `idempotency_key = reminder:{id}:{trigger_at_utc}` unique en base.
"""

from __future__ import annotations

import asyncio
import inspect
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.core.clock import Clock, SystemClock, utc_to_local_iso
from app.core.logging import get_logger
from app.core.time_utils import format_utc_iso, parse_utc_iso
from app.db.connection import close_connection, open_connection, transaction
from app.repositories.audit_repository import append_audit_event
from app.repositories.reminder_repository import (
    ReminderRecord,
    claim_due_reminder,
    list_due_candidates,
)

logger = get_logger("reminder_worker")

DEFAULT_POLL_INTERVAL_SECONDS = 15.0
DEFAULT_GRACE_WINDOW_SECONDS = 120
DEFAULT_BATCH_SIZE = 50
DEFAULT_STOP_TIMEOUT_SECONDS = 5.0


def build_reminder_idempotency_key(reminder_id: str, trigger_at_utc: str) -> str:
    """Construit la clé déterministe d'idempotence pour une occurrence ponctuelle de rappel."""
    return f"reminder:{reminder_id}:{trigger_at_utc}"


@dataclass(frozen=True, slots=True)
class CommittedNotification:
    """Descripteur d'une notification in-app déjà commitée (transmis au hook post-commit `L2.4`)."""

    notification_id: str
    reminder_id: str
    kind: str
    title: str
    body: str
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class WorkerCycleResult:
    """Bilan observable d'un cycle unitaire `run_once()`."""

    checked: int
    notified_due: int
    notified_missed: int
    skipped: int
    errors: int
    committed_notifications: tuple[CommittedNotification, ...] = ()


NotificationsCommittedHook = Callable[
    [tuple[CommittedNotification, ...]],
    Awaitable[None] | None,
]


def _build_notification_body(record: ReminderRecord, *, is_missed: bool) -> str:
    local_time = utc_to_local_iso(record.trigger_at_utc, record.user_timezone)
    prefix = "Rappel en retard" if is_missed else "Rappel prévu"
    base = f"{prefix} ({local_time}) : {record.title}"
    if record.notes:
        return f"{base}\n{record.notes}"
    return base


class ReminderWorker:
    """Ordonnanceur interne coopératif `asyncio` scrutant SQLite à intervalle régulier."""

    def __init__(
        self,
        db_path: Path,
        *,
        clock: Clock | None = None,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        grace_window_seconds: int = DEFAULT_GRACE_WINDOW_SECONDS,
        batch_size: int = DEFAULT_BATCH_SIZE,
        on_notifications_committed: NotificationsCommittedHook | None = None,
    ) -> None:
        if not isinstance(db_path, Path) or not db_path.is_absolute():
            raise ValueError("db_path doit être un Path absolu.")
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds doit être strictement positif.")
        if grace_window_seconds < 0:
            raise ValueError("grace_window_seconds ne peut pas être négatif.")
        if batch_size < 1 or batch_size > 500:
            raise ValueError("batch_size doit être compris entre 1 et 500.")

        self._db_path = db_path
        self._clock = clock or SystemClock()
        self._poll_interval_seconds = float(poll_interval_seconds)
        self._grace_window_seconds = int(grace_window_seconds)
        self._batch_size = int(batch_size)
        self._on_notifications_committed = on_notifications_committed

        self._lifecycle_lock = asyncio.Lock()
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        """Indique si la boucle interne de surveillance est actuellement active."""
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """Démarre la tâche unique du worker (idempotent si déjà démarrée)."""
        async with self._lifecycle_lock:
            if self.is_running:
                return
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(
                self._run_loop(),
                name="adminia-reminder-worker",
            )
            logger.info(
                "Worker de rappels démarré.",
                extra={
                    "event": "reminder_worker.started",
                    "context": {
                        "poll_interval_seconds": self._poll_interval_seconds,
                        "grace_window_seconds": self._grace_window_seconds,
                        "batch_size": self._batch_size,
                    },
                },
            )

    async def stop(self, timeout_seconds: float = DEFAULT_STOP_TIMEOUT_SECONDS) -> None:
        """Arrête proprement le worker sans laisser de tâche orpheline."""
        async with self._lifecycle_lock:
            task = self._task
            stop_event = self._stop_event
            if task is None:
                return
            if stop_event is not None:
                stop_event.set()
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout_seconds)
            except asyncio.TimeoutError:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            except asyncio.CancelledError:
                pass
            finally:
                self._task = None
                self._stop_event = None
                logger.info(
                    "Worker de rappels arrêté.",
                    extra={"event": "reminder_worker.stopped"},
                )

    async def run_once(self) -> WorkerCycleResult:
        """Exécute un cycle déterministe de détection et de persistance atomique."""
        result = await asyncio.to_thread(self._process_due_batch)
        if result.committed_notifications and self._on_notifications_committed is not None:
            try:
                maybe_coro = self._on_notifications_committed(result.committed_notifications)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro
            except Exception as exc:
                # L'échec d'un hook post-commit (ex. canal OS en L2.4) ne perd jamais les notifications.
                logger.warning(
                    "Échec du hook post-commit des notifications.",
                    extra={
                        "event": "reminder_worker.post_commit_hook_error",
                        "context": {"error_type": type(exc).__name__},
                    },
                )
        return result

    async def _run_loop(self) -> None:
        stop_event = self._stop_event
        assert stop_event is not None
        while not stop_event.is_set():
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Erreur transitoire durant un cycle de rappels.",
                    extra={
                        "event": "reminder_worker.cycle_error",
                        "context": {"error_type": type(exc).__name__},
                    },
                )

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=self._poll_interval_seconds,
                )
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                raise

    def _process_due_batch(self) -> WorkerCycleResult:
        now_dt = self._clock.now_utc().replace(microsecond=0)
        now_iso = format_utc_iso(now_dt)

        checked = 0
        notified_due = 0
        notified_missed = 0
        skipped = 0
        errors = 0
        committed: list[CommittedNotification] = []

        conn = open_connection(
            self._db_path,
            enable_wal=False,
            require_wal=True,
        )
        try:
            try:
                candidates = list_due_candidates(
                    conn,
                    now_iso=now_iso,
                    limit=self._batch_size,
                )
            except sqlite3.OperationalError as exc:
                logger.warning(
                    "Base SQLite temporairement occupée lors de la lecture des rappels.",
                    extra={
                        "event": "reminder_worker.db_busy",
                        "context": {"error_type": type(exc).__name__},
                    },
                )
                return WorkerCycleResult(0, 0, 0, 0, 1)

            for record in candidates:
                checked += 1
                try:
                    outcome = self._process_single_candidate(
                        conn,
                        record,
                        now_dt=now_dt,
                        now_iso=now_iso,
                    )
                except sqlite3.OperationalError as exc:
                    errors += 1
                    logger.warning(
                        "Conflit SQLite transitoire sur un rappel.",
                        extra={
                            "event": "reminder_worker.reminder_busy",
                            "context": {
                                "reminder_id": record.id,
                                "error_type": type(exc).__name__,
                            },
                        },
                    )
                    continue
                except Exception as exc:
                    errors += 1
                    logger.warning(
                        "Erreur isolée lors du traitement d'un rappel.",
                        extra={
                            "event": "reminder_worker.reminder_error",
                            "context": {
                                "reminder_id": record.id,
                                "error_type": type(exc).__name__,
                            },
                        },
                    )
                    continue

                if outcome is None:
                    skipped += 1
                else:
                    committed.append(outcome)
                    if outcome.kind == "reminder_missed":
                        notified_missed += 1
                    else:
                        notified_due += 1

            return WorkerCycleResult(
                checked=checked,
                notified_due=notified_due,
                notified_missed=notified_missed,
                skipped=skipped,
                errors=errors,
                committed_notifications=tuple(committed),
            )
        finally:
            close_connection(conn)

    def _process_single_candidate(
        self,
        conn: sqlite3.Connection,
        record: ReminderRecord,
        *,
        now_dt,
        now_iso: str,
    ) -> CommittedNotification | None:
        trigger_dt = parse_utc_iso(record.trigger_at_utc)
        overdue_seconds = (now_dt - trigger_dt).total_seconds()
        is_missed = record.status == "missed" or overdue_seconds > self._grace_window_seconds

        if is_missed:
            target_status = "missed"
            notif_kind = "reminder_missed"
            audit_event = "reminder.missed"
            notif_title = f"Rappel en retard : {record.title}"
        else:
            target_status = "notified"
            notif_kind = "reminder_due"
            audit_event = "reminder.due"
            notif_title = f"Rappel : {record.title}"

        idempotency_key = build_reminder_idempotency_key(record.id, record.trigger_at_utc)
        notification_id = str(uuid4())
        body = _build_notification_body(record, is_missed=is_missed)

        with transaction(conn):
            claimed = claim_due_reminder(
                conn,
                reminder_id=record.id,
                expected_trigger_at_utc=record.trigger_at_utc,
                target_status=target_status,
                last_notified_at=now_iso,
                updated_at=now_iso,
            )
            if not claimed:
                return None

            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO notifications (
                    id,
                    kind,
                    title,
                    body,
                    reference_type,
                    reference_id,
                    idempotency_key,
                    os_delivery_status,
                    is_read,
                    read_at,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?)
                """,
                (
                    notification_id,
                    notif_kind,
                    notif_title,
                    body,
                    "reminder",
                    record.id,
                    idempotency_key,
                    "pending",
                    now_iso,
                ),
            )
            inserted = cursor.rowcount == 1
            append_audit_event(
                conn,
                actor="reminder_worker",
                event_type=audit_event,
                target_type="reminder",
                target_id=record.id,
                metadata={
                    "from_status": record.status,
                    "to_status": target_status,
                    "trigger_at_utc": record.trigger_at_utc,
                    "notification_created": inserted,
                },
                created_at=now_iso,
            )

        if not inserted:
            return None

        logger.info(
            "Rappel traité.",
            extra={
                "event": audit_event,
                "context": {
                    "reminder_id": record.id,
                    "notification_id": notification_id,
                    "status": target_status,
                    "kind": notif_kind,
                },
            },
        )
        return CommittedNotification(
            notification_id=notification_id,
            reminder_id=record.id,
            kind=notif_kind,
            title=notif_title,
            body=body,
            idempotency_key=idempotency_key,
        )
