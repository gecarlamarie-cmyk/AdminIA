"""Tests du service de notifications locales et adaptateur OS Linux (AdminIA L2.4 / T-09, T-10)."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.connectors.notifications.base import DeliveryResult, NotificationPayload
from app.connectors.notifications.linux_desktop import (
    MAX_OS_BODY_LENGTH,
    MAX_OS_TITLE_LENGTH,
    LinuxDesktopNotificationAdapter,
    sanitize_os_text,
)
from app.core.permissions import PermissionDeniedError, PermissionPolicy
from app.db.connection import DatabaseManager, transaction
from app.db.migrations import initialize_database
from app.repositories.notification_repository import (
    NotificationRecord,
    insert_notification_idempotent,
)
from app.repositories.reminder_repository import ReminderRecord, insert_reminder
from app.schemas.notifications import NotificationFilter
from app.services.notification_service import (
    NotificationNotFoundError,
    NotificationService,
)
from app.services.reminder_worker import CommittedNotification, ReminderWorker


class _FakeClock:
    def __init__(self, dt: datetime) -> None:
        self._dt = dt

    def now_utc(self) -> datetime:
        return self._dt


class _FakeProcess:
    def __init__(self, returncode: int = 0, *, delay: float = 0.0) -> None:
        self.returncode = returncode
        self._delay = delay
        self.killed = False

    async def wait(self) -> int:
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        return self.returncode

    def kill(self) -> None:
        self.killed = True


class _RecordingAdapter:
    def __init__(self, outcomes: dict[str, DeliveryResult | Exception]) -> None:
        self._outcomes = outcomes
        self.received: list[NotificationPayload] = []

    async def deliver(self, payload: NotificationPayload) -> DeliveryResult:
        self.received.append(payload)
        outcome = self._outcomes.get(payload.notification_id, DeliveryResult(status="sent"))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _setup_env(tmp_path: Path, *, adapter=None, max_os_per_batch=1, policy=None):
    db_path = tmp_path / "data" / "adminia_notif.db"
    initialize_database(db_path)
    db_manager = DatabaseManager(db_path)
    clock = _FakeClock(datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc))
    service = NotificationService(
        db_manager,
        os_adapter=adapter,
        permission_policy=policy,
        clock=clock,
        max_os_per_batch=max_os_per_batch,
    )
    return db_path, db_manager, service, clock


@pytest.mark.T09
def test_notification_idempotency_concurrency_read_state_and_permissions(tmp_path: Path) -> None:
    adapter = _RecordingAdapter({})
    db_path, db_manager, service, clock = _setup_env(tmp_path, adapter=adapter)
    ts = "2026-12-27T10:00:00Z"

    with db_manager.connection() as conn:
        with transaction(conn):
            insert_reminder(
                conn,
                ReminderRecord(
                    id="r-1",
                    task_id=None,
                    title="Confidentiel titre",
                    notes="Confidentiel note",
                    trigger_at_utc="2026-12-27T09:59:00Z",
                    user_timezone="Europe/Paris",
                    status="scheduled",
                    snooze_count=0,
                    origin="manual",
                    source_approval_id=None,
                    last_notified_at=None,
                    acknowledged_at=None,
                    created_at=ts,
                    updated_at=ts,
                ),
            )

    async def _run_concurrent() -> None:
        w1 = ReminderWorker(
            db_path,
            clock=clock,
            on_notifications_committed=service.dispatch_os_delivery,
        )
        w2 = ReminderWorker(
            db_path,
            clock=clock,
            on_notifications_committed=service.dispatch_os_delivery,
        )
        await asyncio.gather(w1.run_once(), w2.run_once())

    asyncio.run(_run_concurrent())

    # Exactement 1 notification persistée et livrée à l'adaptateur OS.
    listed = service.list_notifications()
    assert listed.total == 1
    assert listed.unread_count == 1
    notif = listed.items[0]
    assert notif.os_delivery_status == "sent"
    assert notif.is_read is False
    assert notif.read_at is None
    assert len(adapter.received) == 1

    # Lecture filtrée non lue + mark_as_read idempotent (read_at inchangé).
    read_1 = service.mark_as_read(notif.id)
    assert read_1.is_read is True
    assert read_1.read_at == ts
    read_2 = service.mark_as_read(notif.id)
    assert read_2.read_at == ts
    assert service.count_unread() == 0
    assert service.list_notifications(NotificationFilter(unread_only=True)).total == 0

    # Insertion directe en doublon avec même idempotency_key refusée silencieusement.
    with db_manager.connection() as conn:
        with transaction(conn):
            inserted = insert_notification_idempotent(
                conn,
                NotificationRecord(
                    id="n-dup",
                    kind="reminder_due",
                    title="Doublon",
                    body="Ignoré",
                    reference_type="reminder",
                    reference_id="r-1",
                    idempotency_key=notif.idempotency_key,
                    os_delivery_status="pending",
                    is_read=False,
                    read_at=None,
                    created_at=ts,
                ),
            )
            assert inserted is False
            # Ajout de deux notifications non lues pour tester mark_all_as_read.
            for idx in (1, 2):
                assert insert_notification_idempotent(
                    conn,
                    NotificationRecord(
                        id=f"n-extra-{idx}",
                        kind="reminder_due",
                        title="Extra",
                        body="Msg",
                        reference_type="reminder",
                        reference_id=None,
                        idempotency_key=f"extra:{idx}",
                        os_delivery_status="skipped",
                        is_read=False,
                        read_at=None,
                        created_at=ts,
                    ),
                )

    assert service.mark_all_as_read() == 2
    assert service.count_unread() == 0

    # Notification introuvable.
    with pytest.raises(NotificationNotFoundError):
        service.get_notification("missing-notif")

    # Audit : aucune fuite du titre ni du corps.
    with db_manager.connection() as conn:
        for row in conn.execute("SELECT metadata_json FROM audit_events").fetchall():
            meta_str = str(row["metadata_json"])
            assert "Confidentiel titre" not in meta_str
            assert "Confidentiel note" not in meta_str
            assert isinstance(json.loads(meta_str), dict)

    # Permissions fail-closed.
    _, denied_mgr, denied_service, _ = _setup_env(
        tmp_path / "denied",
        policy=PermissionPolicy(rules={}),
    )
    with pytest.raises(PermissionDeniedError):
        denied_service.list_notifications()
    with pytest.raises(PermissionDeniedError):
        denied_service.mark_all_as_read()
    denied_mgr.close()
    db_manager.close()


@pytest.mark.T10
def test_linux_desktop_adapter_security_timeouts_and_skip_fallbacks() -> None:
    payload = NotificationPayload(
        notification_id="n-sec",
        kind="reminder_due",
        title="-u critical --expire-time=0 \x00" + ("T" * 200),
        body="Corps\x00avec\r\ncontrole " + ("B" * 600),
        idempotency_key="reminder:r:2026-12-27T10:00:00Z",
    )

    # 1. Absence de D-Bus -> skipped sans appeler exec.
    called = False

    async def _never_exec(*_args, **_kwargs):
        nonlocal called
        called = True
        return _FakeProcess(0)

    no_dbus = LinuxDesktopNotificationAdapter(
        env={},
        which_fn=lambda _: "/usr/bin/notify-send",
        exec_fn=_never_exec,
    )
    assert asyncio.run(no_dbus.deliver(payload)).status == "skipped"
    assert not called

    # 2. Absence du binaire notify-send -> skipped.
    no_bin = LinuxDesktopNotificationAdapter(
        env={"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"},
        which_fn=lambda _: None,
        exec_fn=_never_exec,
    )
    assert asyncio.run(no_bin.deliver(payload)).status == "skipped"
    assert not called

    # 3. Invocation nominale : séparateur `--`, pas de shell, NUL retirés, troncature appliquée.
    captured_argv: list[tuple[str, ...]] = []

    async def _ok_exec(*args, **_kwargs):
        captured_argv.append(args)
        return _FakeProcess(0)

    ok_adapter = LinuxDesktopNotificationAdapter(
        env={"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"},
        which_fn=lambda _: "/usr/bin/notify-send",
        exec_fn=_ok_exec,
    )
    res_ok = asyncio.run(ok_adapter.deliver(payload))
    assert res_ok.status == "sent"
    assert len(captured_argv) == 1
    argv = captured_argv[0]
    assert argv[0] == "/usr/bin/notify-send"
    assert argv[1] == "--app-name=AdminIA"
    assert argv[2] == "--"
    assert "\x00" not in argv[3] and len(argv[3]) <= MAX_OS_TITLE_LENGTH
    assert "\x00" not in argv[4] and len(argv[4]) <= MAX_OS_BODY_LENGTH
    assert argv[3].startswith("-u critical")  # traité strictement comme texte après `--`
    assert sanitize_os_text("a\x00b\rc\nd", max_length=10) == "ab\nc\nd"
    assert sanitize_os_text("a\x00b\r\nc\nd", max_length=10) == "ab\nc\nd"

    # 4. Code de sortie non nul -> failed.
    async def _fail_exec(*_args, **_kwargs):
        return _FakeProcess(2)

    fail_adapter = LinuxDesktopNotificationAdapter(
        env={"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"},
        which_fn=lambda _: "/usr/bin/notify-send",
        exec_fn=_fail_exec,
    )
    res_fail = asyncio.run(fail_adapter.deliver(payload))
    assert res_fail.status == "failed"
    assert res_fail.reason == "EXIT_CODE_2"

    # 5. Timeout -> kill du processus et statut failed.
    slow_proc = _FakeProcess(0, delay=1.0)

    async def _slow_exec(*_args, **_kwargs):
        return slow_proc

    timeout_adapter = LinuxDesktopNotificationAdapter(
        env={"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"},
        which_fn=lambda _: "/usr/bin/notify-send",
        exec_fn=_slow_exec,
        timeout_seconds=0.05,
    )
    res_timeout = asyncio.run(timeout_adapter.deliver(payload))
    assert res_timeout.status == "failed"
    assert res_timeout.reason == "TIMEOUT"
    assert slow_proc.killed is True


@pytest.mark.T10
def test_os_failure_isolation_and_anti_burst_batch_policy(tmp_path: Path) -> None:
    ts = "2026-12-27T10:00:00Z"

    # Partie 1 : échec d'un item ne bloque pas les suivants (max_os_per_batch=None).
    adapter_fail = _RecordingAdapter(
        {
            "n-1": RuntimeError("D-Bus crashed"),
            "n-2": DeliveryResult(status="sent"),
        }
    )
    _, mgr1, svc1, _ = _setup_env(tmp_path / "iso", adapter=adapter_fail, max_os_per_batch=None)
    with mgr1.connection() as conn:
        with transaction(conn):
            for nid in ("n-1", "n-2"):
                insert_notification_idempotent(
                    conn,
                    NotificationRecord(
                        id=nid,
                        kind="reminder_due",
                        title=f"Titre {nid}",
                        body="Message",
                        reference_type="reminder",
                        reference_id=None,
                        idempotency_key=f"k:{nid}",
                        os_delivery_status="pending",
                        is_read=False,
                        read_at=None,
                        created_at=ts,
                    ),
                )

    committed = (
        CommittedNotification("n-1", "r-1", "reminder_due", "T1", "B1", "k:n-1"),
        CommittedNotification("n-2", "r-2", "reminder_due", "T2", "B2", "k:n-2"),
    )
    statuses = asyncio.run(svc1.dispatch_os_delivery(committed))
    assert statuses == {"n-1": "failed", "n-2": "sent"}
    assert svc1.get_notification("n-1").os_delivery_status == "failed"
    assert svc1.get_notification("n-2").os_delivery_status == "sent"
    assert svc1.list_notifications().total == 2
    mgr1.close()

    # Partie 2 : anti-rafale par défaut (max_os_per_batch=1) -> seule la dernière tente l'OS.
    adapter_burst = _RecordingAdapter({})
    _, mgr2, svc2, _ = _setup_env(tmp_path / "burst", adapter=adapter_burst, max_os_per_batch=1)
    with mgr2.connection() as conn:
        with transaction(conn):
            for nid in ("b-1", "b-2", "b-3"):
                insert_notification_idempotent(
                    conn,
                    NotificationRecord(
                        id=nid,
                        kind="reminder_missed",
                        title=f"Retard {nid}",
                        body="Message",
                        reference_type="reminder",
                        reference_id=None,
                        idempotency_key=f"k:{nid}",
                        os_delivery_status="pending",
                        is_read=False,
                        read_at=None,
                        created_at=ts,
                    ),
                )

    burst_items = (
        CommittedNotification("b-1", "rb-1", "reminder_missed", "T1", "B1", "k:b-1"),
        CommittedNotification("b-2", "rb-2", "reminder_missed", "T2", "B2", "k:b-2"),
        CommittedNotification("b-3", "rb-3", "reminder_missed", "T3", "B3", "k:b-3"),
    )
    burst_statuses = asyncio.run(svc2.dispatch_os_delivery(burst_items))
    assert burst_statuses == {"b-1": "skipped", "b-2": "skipped", "b-3": "sent"}
    assert [p.notification_id for p in adapter_burst.received] == ["b-3"]
    assert svc2.list_notifications().total == 3
    mgr2.close()
