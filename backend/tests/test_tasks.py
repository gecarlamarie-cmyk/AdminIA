"""Tests métier du service de tâches locales (AdminIA L2.2 / T-04)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.permissions import PermissionDeniedError, PermissionPolicy
from app.core.time_utils import format_utc_iso, normalize_utc_iso, parse_utc_iso
from app.db.connection import DatabaseManager
from app.db.migrations import initialize_database
from app.schemas.tasks import TaskCreate, TaskFilter, TaskUpdate
from app.services.task_service import (
    TaskNotFoundError,
    TaskService,
    TaskStateTransitionError,
    TaskValidationError,
)


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self._current = start

    def __call__(self) -> datetime:
        return self._current

    def advance(self, *, seconds: int = 0, days: int = 0) -> None:
        self._current = self._current + timedelta(seconds=seconds, days=days)


def _setup_service(tmp_path: Path, *, policy: PermissionPolicy | None = None):
    db_path = tmp_path / "data" / "adminia_tasks.db"
    initialize_database(db_path)
    db_manager = DatabaseManager(db_path)
    clock = _FakeClock(datetime(2026, 12, 27, 9, 0, 0, tzinfo=timezone.utc))
    service = TaskService(db_manager, permission_policy=policy, clock=clock)
    return db_manager, service, clock


@pytest.mark.T04
def test_task_crud_tag_normalization_and_reminder_fk_set_null(tmp_path: Path) -> None:
    db_manager, service, clock = _setup_service(tmp_path)

    # Création manuelle avec fuseau non UTC et tags à normaliser/dédupliquer.
    created = service.create_task(
        TaskCreate(
            title="  Préparer dossier fiscal  ",
            description="  Rassembler les justificatifs  ",
            priority="high",
            due_at="2026-12-28T10:30:00+01:00",
            tags=("Finance", "finance", "  ", "Admin", "admin "),
        )
    )
    assert created.title == "Préparer dossier fiscal"
    assert created.description == "Rassembler les justificatifs"
    assert created.status == "todo"
    assert created.priority == "high"
    assert created.due_at == "2026-12-28T09:30:00Z"
    assert created.tags == ("Finance", "Admin")
    assert created.origin == "manual"
    assert created.source_approval_id is None
    assert created.completed_at is None
    assert created.created_at == "2026-12-27T09:00:00Z"
    assert created.updated_at == "2026-12-27T09:00:00Z"

    # Lecture.
    fetched = service.get_task(created.id)
    assert fetched == created

    # Mise à jour partielle : conservation des champs omis, effacement explicite de due_at.
    clock.advance(seconds=120)
    updated = service.update_task(
        created.id,
        TaskUpdate(priority="urgent", due_at=None, tags=("Urgent", "finance")),
    )
    assert updated.title == "Préparer dossier fiscal"
    assert updated.description == "Rassembler les justificatifs"
    assert updated.priority == "urgent"
    assert updated.due_at is None
    assert updated.tags == ("Urgent", "finance")
    assert updated.updated_at == "2026-12-27T09:02:00Z"

    # Effacement explicite de description avec chaîne blanche.
    cleared = service.update_task(created.id, TaskUpdate(description="   "))
    assert cleared.description is None

    # Mise à jour sans changement effectif : ne modifie pas updated_at.
    unchanged = service.update_task(created.id, TaskUpdate(priority="urgent"))
    assert unchanged.updated_at == cleared.updated_at

    # Attache un rappel synthétique pour vérifier ON DELETE SET NULL lors de la suppression.
    ts = "2026-12-27T09:02:00Z"
    with db_manager.connection() as conn:
        conn.execute(
            "INSERT INTO reminders "
            "(id, task_id, title, trigger_at_utc, user_timezone, status, origin, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("rem-linked", created.id, "Rappel lié", ts, "Europe/Paris", "scheduled", "manual", ts, ts),
        )

    service.delete_task(created.id)
    with pytest.raises(TaskNotFoundError):
        service.get_task(created.id)
    with db_manager.connection() as conn:
        row = conn.execute("SELECT task_id FROM reminders WHERE id = 'rem-linked'").fetchone()
        assert row is not None and row[0] is None

    # Suppression d'une tâche inexistante.
    with pytest.raises(TaskNotFoundError):
        service.delete_task("missing-task-id")

    db_manager.close()


@pytest.mark.T04
def test_task_filters_ordering_wildcard_escaping_and_pagination(tmp_path: Path) -> None:
    db_manager, service, clock = _setup_service(tmp_path)

    # Tâche en retard (due_at < 2026-12-27T09:00:00Z).
    t_overdue = service.create_task(
        TaskCreate(
            title="Payer 100% facture_A",
            priority="urgent",
            due_at="2026-12-26T08:00:00Z",
            tags=("facture",),
        )
    )
    clock.advance(seconds=10)
    t_later = service.create_task(
        TaskCreate(
            title="Bilan annuel",
            description="Comparer 2025 vs 2026",
            priority="low",
            due_at="2026-12-30T12:00:00Z",
            tags=("facturation", "annuel"),
        )
    )
    clock.advance(seconds=10)
    t_no_due = service.create_task(
        TaskCreate(
            title="Ranger bureau",
            priority="medium",
            tags=("maison",),
        )
    )
    clock.advance(seconds=10)
    t_archived = service.create_task(
        TaskCreate(
            title="Ancienne note",
            priority="low",
            due_at="2026-12-25T08:00:00Z",
        )
    )
    service.archive_task(t_archived.id)

    # Tri déterministe : échéances croissantes puis NULL, archivées exclues par défaut.
    all_active = service.list_tasks()
    assert all_active.total == 3
    assert [item.id for item in all_active.items] == [t_overdue.id, t_later.id, t_no_due.id]

    # include_archived=True inclut la tâche archivée.
    with_arch = service.list_tasks(TaskFilter(include_archived=True))
    assert with_arch.total == 4
    assert with_arch.items[0].id == t_archived.id

    # Filtrage exact par tag (json_each) : 'facture' ne doit pas matcher 'facturation'.
    by_tag = service.list_tasks(TaskFilter(tag="FACTURE"))
    assert [item.id for item in by_tag.items] == [t_overdue.id]

    # Filtrage overdue_only (exclut les archivées et les futures).
    overdue = service.list_tasks(TaskFilter(overdue_only=True))
    assert [item.id for item in overdue.items] == [t_overdue.id]

    # Filtrage plage due_after / due_before.
    bounded = service.list_tasks(
        TaskFilter(due_after="2026-12-27T00:00:00Z", due_before="2026-12-31T00:00:00Z")
    )
    assert [item.id for item in bounded.items] == [t_later.id]

    # Échappement LIKE : '%' et '_' sont traités littéralement.
    pct_match = service.list_tasks(TaskFilter(search="100%"))
    assert [item.id for item in pct_match.items] == [t_overdue.id]
    underscore_match = service.list_tasks(TaskFilter(search="facture_A"))
    assert [item.id for item in underscore_match.items] == [t_overdue.id]
    underscore_no_match = service.list_tasks(TaskFilter(search="factureXA"))
    assert underscore_no_match.total == 0

    # Pagination stable.
    page = service.list_tasks(TaskFilter(limit=1, offset=1))
    assert page.total == 3
    assert page.limit == 1
    assert page.offset == 1
    assert [item.id for item in page.items] == [t_later.id]

    db_manager.close()


@pytest.mark.T04
def test_task_status_state_machine_and_completed_at(tmp_path: Path) -> None:
    db_manager, service, clock = _setup_service(tmp_path)
    task = service.create_task(TaskCreate(title="Rédiger rapport"))

    # todo -> in_progress -> done (renseigne completed_at).
    in_prog = service.change_status(task.id, "in_progress")
    assert in_prog.status == "in_progress"
    assert in_prog.completed_at is None

    clock.advance(seconds=300)
    done = service.complete_task(task.id)
    assert done.status == "done"
    assert done.completed_at == "2026-12-27T09:05:00Z"

    # Transition idempotente : pas de réécriture de completed_at ni d'updated_at.
    clock.advance(seconds=60)
    same = service.change_status(task.id, "done")
    assert same.completed_at == "2026-12-27T09:05:00Z"
    assert same.updated_at == done.updated_at

    # Transitions interdites depuis done.
    for forbidden in ("in_progress", "cancelled"):
        with pytest.raises(TaskStateTransitionError):
            service.change_status(task.id, forbidden)  # type: ignore[arg-type]

    # done -> archived : préserve completed_at !
    archived = service.archive_task(task.id)
    assert archived.status == "archived"
    assert archived.completed_at == "2026-12-27T09:05:00Z"

    # Transitions interdites depuis archived.
    for forbidden in ("in_progress", "done", "cancelled"):
        with pytest.raises(TaskStateTransitionError):
            service.change_status(task.id, forbidden)  # type: ignore[arg-type]

    # archived -> todo : réouverture efface completed_at.
    reopened = service.change_status(task.id, "todo")
    assert reopened.status == "todo"
    assert reopened.completed_at is None

    # todo -> cancelled, puis transitions interdites depuis cancelled.
    cancelled = service.cancel_task(task.id)
    assert cancelled.status == "cancelled"
    for forbidden in ("in_progress", "done"):
        with pytest.raises(TaskStateTransitionError):
            service.change_status(task.id, forbidden)  # type: ignore[arg-type]

    db_manager.close()


@pytest.mark.T04
def test_task_validation_permissions_and_audit_redaction(tmp_path: Path) -> None:
    db_manager, service, _ = _setup_service(tmp_path)

    # Champs interdits (extra="forbid"), titre vide, date naïve, provenance incohérente.
    with pytest.raises(ValidationError):
        TaskCreate(title="Test", unexpected_field="boom")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        TaskCreate(title="   ")
    with pytest.raises(ValidationError):
        TaskCreate(title="Date naïve", due_at="2026-12-28T10:00:00")
    with pytest.raises(ValidationError):
        TaskCreate(title="IA sans ref", origin="ai_approved")
    with pytest.raises(ValidationError):
        TaskCreate(title="Manuelle avec ref", origin="manual", source_approval_id="apr-1")
    with pytest.raises(ValidationError):
        TaskCreate(title="Trop de tags", tags=tuple(f"t{i}" for i in range(21)))
    with pytest.raises(TaskValidationError):
        service.get_task("   ")
    with pytest.raises(TaskValidationError):
        service.update_task("some-id", TaskUpdate(title=None))

    # Tâche issue de l'IA refusée sans human_approved=True (fail-closed).
    ai_payload = TaskCreate(
        title="Donnée confidentielle privée",
        description="Ne doit jamais apparaître dans audit_events",
        origin="ai_approved",
        source_approval_id="apr-999",
    )
    with pytest.raises(PermissionDeniedError):
        service.create_task(ai_payload, human_approved=False)
    assert service.list_tasks().total == 0

    # Acceptée uniquement avec human_approved=True et auditée avec actor='orchestrator'.
    created_ai = service.create_task(ai_payload, human_approved=True)
    assert created_ai.origin == "ai_approved"
    assert created_ai.source_approval_id == "apr-999"

    service.update_task(created_ai.id, TaskUpdate(priority="high"))
    service.complete_task(created_ai.id)
    service.delete_task(created_ai.id)

    # Audit append-only minimal : aucune fuite du titre ni de la description.
    with db_manager.connection() as conn:
        rows = conn.execute(
            "SELECT actor, event_type, target_id, metadata_json FROM audit_events ORDER BY rowid ASC"
        ).fetchall()
    assert [(r["actor"], r["event_type"]) for r in rows] == [
        ("orchestrator", "task.created"),
        ("user", "task.updated"),
        ("user", "task.status_changed"),
        ("user", "task.deleted"),
    ]
    for row in rows:
        meta_text = str(row["metadata_json"])
        assert "Donnée confidentielle privée" not in meta_text
        assert "Ne doit jamais apparaître" not in meta_text
        assert isinstance(json.loads(meta_text), dict)

    # Politique de permission restrictive (refus par défaut).
    deny_all = PermissionPolicy(rules={})
    _, denied_service, _ = _setup_service(tmp_path / "denied", policy=deny_all)
    with pytest.raises(PermissionDeniedError):
        denied_service.list_tasks()
    with pytest.raises(PermissionDeniedError):
        denied_service.create_task(TaskCreate(title="Bloquée"))

    # Vérification des utilitaires temporels UTC.
    assert normalize_utc_iso("2026-07-01T14:00:00+02:00") == "2026-07-01T12:00:00Z"
    assert format_utc_iso(parse_utc_iso("2026-07-01T12:00:00Z")) == "2026-07-01T12:00:00Z"
    with pytest.raises(ValueError):
        format_utc_iso(datetime(2026, 7, 1, 12, 0, 0))
    with pytest.raises(ValueError):
        parse_utc_iso("not-a-date")

    db_manager.close()
