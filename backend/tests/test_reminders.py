"""Tests du moteur interne de rappels ponctuels (AdminIA L2.3 / T-06, T-07, T-08)."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.clock import local_to_utc_iso, utc_to_local_iso, validate_timezone
from app.core.permissions import PermissionDeniedError, PermissionPolicy
from app.db.connection import DatabaseManager
from app.db.migrations import initialize_database
from app.schemas.reminders import ReminderCreate, ReminderSnooze, ReminderUpdate
from app.services.reminder_service import (
    ReminderNotFoundError,
    ReminderService,
    ReminderStateTransitionError,
    ReminderValidationError,
)
from app.services.reminder_worker import (
    CommittedNotification,
    ReminderWorker,
    build_reminder_idempotency_key,
)


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self._current = start

    def now_utc(self) -> datetime:
        return self._current

    def advance(self, *, seconds: int = 0, minutes: int = 0, hours: int = 0) -> None:
        self._current = self._current + timedelta(
            seconds=seconds,
            minutes=minutes,
            hours=hours,
        )


def _setup_env(tmp_path: Path, *, start: datetime | None = None, policy: PermissionPolicy | None = None):
    db_path = tmp_path / "data" / "adminia_reminders.db"
    initialize_database(db_path)
    db_manager = DatabaseManager(db_path)
    clock = _FakeClock(start or datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc))
    service = ReminderService(db_manager, permission_policy=policy, clock=clock)
    return db_path, db_manager, service, clock


@pytest.mark.T06
def test_reminder_triggered_offline_without_ai_and_snooze_ack_lifecycle(tmp_path: Path) -> None:
    db_path, db_manager, service, clock = _setup_env(tmp_path)
    hook_calls: list[tuple[CommittedNotification, ...]] = []

    def _hook(items: tuple[CommittedNotification, ...]) -> None:
        hook_calls.append(items)

    worker = ReminderWorker(
        db_path,
        clock=clock,
        poll_interval_seconds=60.0,
        grace_window_seconds=120,
        on_notifications_committed=_hook,
    )

    # Création d'un rappel futur lié à aucune IA ni aucun réseau.
    created = service.create_reminder(
        ReminderCreate(
            title="Prendre médicament",
            notes="Note confidentielle test",
            trigger_at_utc="2026-12-27T09:05:00Z",
            user_timezone="Europe/Paris",
        )
    )
    assert created.status == "scheduled"
    assert created.trigger_at_local == "2026-12-27T10:05:00+01:00"

    # Avant l'échéance : aucune notification.
    before = asyncio.run(worker.run_once())
    assert before.checked == 0
    assert before.notified_due == 0
    assert before.notified_missed == 0

    # À l'échéance exacte (dans la fenêtre de grâce) -> notified + reminder_due.
    clock.advance(minutes=5)
    due_res = asyncio.run(worker.run_once())
    assert due_res.checked == 1
    assert due_res.notified_due == 1
    assert due_res.notified_missed == 0
    assert len(hook_calls) == 1
    assert hook_calls[0][0].idempotency_key == build_reminder_idempotency_key(
        created.id,
        "2026-12-27T09:05:00Z",
    )

    after_due = service.get_reminder(created.id)
    assert after_due.status == "notified"
    assert after_due.last_notified_at == "2026-12-27T09:05:00Z"

    # Un second passage ne génère aucun doublon.
    replay = asyncio.run(worker.run_once())
    assert replay.checked == 0
    assert replay.notified_due == 0

    # Snooze vers une nouvelle échéance future -> nouvelle occurrence (snooze_count = 1).
    snoozed = service.snooze_reminder(created.id, ReminderSnooze(duration_minutes=15))
    assert snoozed.status == "scheduled"
    assert snoozed.snooze_count == 1
    assert snoozed.trigger_at_utc == "2026-12-27T09:20:00Z"
    assert snoozed.last_notified_at is None

    # Refus d'un snooze dans le passé.
    with pytest.raises(ReminderValidationError):
        service.snooze_reminder(
            created.id,
            ReminderSnooze(new_trigger_at_utc="2026-12-27T09:00:00Z"),
        )

    # À la nouvelle échéance -> seconde notification légitime avec nouvelle idempotency_key.
    clock.advance(minutes=15)
    due_res_2 = asyncio.run(worker.run_once())
    assert due_res_2.notified_due == 1

    # Acquittement idempotent : stoppe tout déclenchement futur et interdit snooze/cancel.
    acked = service.acknowledge_reminder(created.id)
    assert acked.status == "acknowledged"
    assert acked.acknowledged_at == "2026-12-27T09:20:00Z"
    assert service.acknowledge_reminder(created.id).acknowledged_at == acked.acknowledged_at

    with pytest.raises(ReminderStateTransitionError):
        service.snooze_reminder(created.id, ReminderSnooze(duration_minutes=5))
    with pytest.raises(ReminderStateTransitionError):
        service.cancel_reminder(created.id)

    # Vérifie que 2 notifications distinctes existent et qu'aucun titre/notes ne fuite dans audit_events.
    with db_manager.connection() as conn:
        notif_rows = conn.execute(
            "SELECT kind, idempotency_key, os_delivery_status FROM notifications ORDER BY created_at ASC"
        ).fetchall()
        assert len(notif_rows) == 2
        assert {r["os_delivery_status"] for r in notif_rows} == {"pending"}
        assert notif_rows[0]["idempotency_key"] != notif_rows[1]["idempotency_key"]
        audit_rows = conn.execute("SELECT actor, event_type, metadata_json FROM audit_events").fetchall()
        for row in audit_rows:
            meta = str(row["metadata_json"])
            assert "Prendre médicament" not in meta
            assert "Note confidentielle test" not in meta
            assert isinstance(json.loads(meta), dict)

    db_manager.close()


@pytest.mark.T07
def test_timezone_iana_utc_and_dst_transitions(tmp_path: Path) -> None:
    _, db_manager, service, _ = _setup_env(tmp_path)

    # Validation stricte des fuseaux IANA.
    assert validate_timezone("Europe/Paris").key == "Europe/Paris"
    assert validate_timezone("America/New_York").key == "America/New_York"
    with pytest.raises(ValueError):
        validate_timezone("Mars/Olympus_Mons")
    with pytest.raises(ValueError):
        validate_timezone("   ")

    # Conversion été (CEST +02:00) et hiver (CET +01:00).
    summer_utc = local_to_utc_iso("2026-07-15T14:30:00", "Europe/Paris")
    assert summer_utc == "2026-07-15T12:30:00Z"
    assert utc_to_local_iso(summer_utc, "Europe/Paris") == "2026-07-15T14:30:00+02:00"

    winter_utc = local_to_utc_iso("2026-01-15T14:30:00", "Europe/Paris")
    assert winter_utc == "2026-01-15T13:30:00Z"
    assert utc_to_local_iso(winter_utc, "Europe/Paris") == "2026-01-15T14:30:00+01:00"

    # Passage à l'heure d'été (Europe/Paris 2026-03-29 02:30 inexistant) -> rejet strict.
    with pytest.raises(ValueError, match="inexistante"):
        local_to_utc_iso("2026-03-29T02:30:00", "Europe/Paris")
    with pytest.raises(ReminderValidationError, match="inexistante"):
        service.create_reminder(
            ReminderCreate(
                title="Rappel DST invalide",
                trigger_at_local="2026-03-29T02:30:00",
                user_timezone="Europe/Paris",
            )
        )

    # Retour à l'heure d'hiver (Europe/Paris 2026-10-25 02:30 ambigu) -> rejet par défaut, fold=0 explicite.
    with pytest.raises(ValueError, match="ambiguë"):
        local_to_utc_iso("2026-10-25T02:30:00", "Europe/Paris")
    first_occ = local_to_utc_iso(
        "2026-10-25T02:30:00",
        "Europe/Paris",
        ambiguous_policy="first",
    )
    assert first_occ == "2026-10-25T00:30:00Z"
    assert utc_to_local_iso(first_occ, "Europe/Paris") == "2026-10-25T02:30:00+02:00"

    # Création via trigger_at_local : trigger_at_utc immuable, affichage local recalculé si fuseau change.
    rem = service.create_reminder(
        ReminderCreate(
            title="Rappel fuseau NY",
            trigger_at_local="2026-07-01T09:00:00",
            user_timezone="America/New_York",
        )
    )
    assert rem.trigger_at_utc == "2026-07-01T13:00:00Z"
    assert rem.trigger_at_local == "2026-07-01T09:00:00-04:00"
    shifted = service.update_reminder(rem.id, ReminderUpdate(user_timezone="Europe/Paris"))
    assert shifted.trigger_at_utc == "2026-07-01T13:00:00Z"
    assert shifted.trigger_at_local == "2026-07-01T15:00:00+02:00"

    db_manager.close()


@pytest.mark.T08
def test_missed_recovery_concurrency_idempotency_and_crash_resume(tmp_path: Path) -> None:
    start = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)
    db_path, db_manager, service, clock = _setup_env(tmp_path, start=start)

    # 1. Rappel manqué (retard > 120s).
    r_missed = service.create_reminder(
        ReminderCreate(
            title="Échéance passée",
            trigger_at_utc="2026-12-27T11:30:00Z",
            user_timezone="UTC",
        )
    )
    # 2. Rappel dû (retard 60s <= 120s).
    r_due = service.create_reminder(
        ReminderCreate(
            title="Échéance récente",
            trigger_at_utc="2026-12-27T11:59:00Z",
            user_timezone="UTC",
        )
    )
    # 3. Rappel annulé dans le passé -> ne doit jamais se déclencher.
    r_cancelled = service.create_reminder(
        ReminderCreate(
            title="Annulé",
            trigger_at_utc="2026-12-27T11:00:00Z",
            user_timezone="UTC",
        )
    )
    service.cancel_reminder(r_cancelled.id)

    # 4. Rappel interrompu après réclamation avant notification (last_notified_at IS NULL).
    with db_manager.connection() as conn:
        ts = "2026-12-27T11:45:00Z"
        conn.execute(
            "INSERT INTO reminders "
            "(id, title, trigger_at_utc, user_timezone, status, origin, last_notified_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'due', 'manual', NULL, ?, ?)",
            ("r-crashed", "Interrompu", ts, "UTC", ts, ts),
        )

    # Deux cycles run_once() strictement concurrents -> 1 seule notification par rappel !
    async def _run_concurrent():
        w1 = ReminderWorker(db_path, clock=clock, grace_window_seconds=120)
        w2 = ReminderWorker(db_path, clock=clock, grace_window_seconds=120)
        return await asyncio.gather(w1.run_once(), w2.run_once())

    res1, res2 = asyncio.run(_run_concurrent())
    total_due = res1.notified_due + res2.notified_due
    total_missed = res1.notified_missed + res2.notified_missed
    assert total_due == 1  # r_due uniquement (r-crashed a > 120s donc classé missed)
    assert total_missed == 2  # r_missed + r-crashed

    assert service.get_reminder(r_missed.id).status == "missed"
    assert service.get_reminder(r_due.id).status == "notified"
    assert service.get_reminder(r_cancelled.id).status == "cancelled"
    assert service.get_reminder("r-crashed").status == "missed"

    # Re-scan après redémarrage : zéro nouvelle notification (pas de rafale).
    w_restart = ReminderWorker(db_path, clock=clock, grace_window_seconds=120)
    again = asyncio.run(w_restart.run_once())
    assert again.checked == 0
    assert again.notified_due == 0
    assert again.notified_missed == 0

    with db_manager.connection() as conn:
        rows = conn.execute(
            "SELECT reference_id, kind FROM notifications ORDER BY reference_id ASC"
        ).fetchall()
        assert [(r["reference_id"], r["kind"]) for r in rows] == sorted(
            [
                (r_due.id, "reminder_due"),
                (r_missed.id, "reminder_missed"),
                ("r-crashed", "reminder_missed"),
            ],
            key=lambda x: x[0],
        )

    db_manager.close()


@pytest.mark.T06
def test_reminder_permissions_validation_and_worker_lifecycle(tmp_path: Path) -> None:
    db_path, db_manager, service, clock = _setup_env(tmp_path)

    # Validation stricte des schémas.
    with pytest.raises(ValidationError):
        ReminderCreate(title="Both", trigger_at_utc="2026-12-27T10:00:00Z", trigger_at_local="2026-12-27T11:00:00", user_timezone="UTC")
    with pytest.raises(ValidationError):
        ReminderCreate(title="Neither", user_timezone="UTC")
    with pytest.raises(ValidationError):
        ReminderCreate(title="IA sans ref", trigger_at_utc="2026-12-27T10:00:00Z", user_timezone="UTC", origin="ai_approved")
    with pytest.raises(ValidationError):
        ReminderCreate(title="Extra", trigger_at_utc="2026-12-27T10:00:00Z", user_timezone="UTC", foo="bar")  # type: ignore[call-arg]
    with pytest.raises(ReminderValidationError):
        service.create_reminder(
            ReminderCreate(
                title="Tâche inexistante",
                task_id="missing-task",
                trigger_at_utc="2026-12-27T10:00:00Z",
                user_timezone="UTC",
            )
        )

    # Permission fail-closed pour un rappel issu de l'IA.
    ai_rem = ReminderCreate(
        title="Rappel IA",
        trigger_at_utc="2026-12-27T10:00:00Z",
        user_timezone="UTC",
        origin="ai_approved",
        source_approval_id="apr-123",
    )
    with pytest.raises(PermissionDeniedError):
        service.create_reminder(ai_rem, human_approved=False)
    created_ai = service.create_reminder(ai_rem, human_approved=True)
    assert created_ai.origin == "ai_approved"

    service.delete_reminder(created_ai.id)
    with pytest.raises(ReminderNotFoundError):
        service.get_reminder(created_ai.id)

    # Démarrage/arrêt idempotent et propre du worker asyncio (zéro tâche orpheline).
    async def _lifecycle() -> None:
        worker = ReminderWorker(db_path, clock=clock, poll_interval_seconds=0.05)
        assert not worker.is_running
        await worker.start()
        assert worker.is_running
        await worker.start()  # idempotent
        await asyncio.sleep(0.02)
        await worker.stop()
        assert not worker.is_running
        await worker.stop()  # idempotent

    asyncio.run(_lifecycle())
    db_manager.close()
