"""Tests HTTP API locaux pour `/api/v1/tasks`, `/api/v1/reminders` et `/api/v1/notifications` (L2.5)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.permissions import PermissionPolicy
from app.core.time_utils import format_utc_iso
from app.db.connection import transaction
from app.main import create_app
from app.repositories.notification_repository import (
    NotificationRecord,
    insert_notification_idempotent,
)


def _client_for(application) -> TestClient:
    return TestClient(
        application,
        base_url="http://127.0.0.1:8000",
        client=("127.0.0.1", 50000),
    )


@pytest.mark.T04
def test_tasks_api_crud_transitions_filters_and_errors(test_settings: Settings) -> None:
    application = create_app(test_settings)
    with _client_for(application) as client:
        # Création valide (201)
        created = client.post(
            "/api/v1/tasks",
            json={
                "title": "Préparer budget",
                "description": "Factures Q4",
                "priority": "high",
                "due_at": "2026-12-30T10:00:00Z",
                "tags": ["finance", "Q4"],
            },
        )
        assert created.status_code == 201
        task = created.json()
        task_id = task["id"]
        assert task["status"] == "todo"
        assert task["origin"] == "manual"
        assert created.headers["x-content-type-options"] == "nosniff"
        assert created.headers["cache-control"] == "no-store"

        # Champ inconnu rejeté (extra="forbid" -> 422)
        bad_extra = client.post(
            "/api/v1/tasks",
            json={"title": "Test", "unexpected": "x"},
        )
        assert bad_extra.status_code == 422

        # Anti-escalade : `ai_approved` via HTTP est toujours refusé (403)
        ai_denied = client.post(
            "/api/v1/tasks",
            json={
                "title": "Tâche IA",
                "origin": "ai_approved",
                "source_approval_id": "appr-123",
            },
        )
        assert ai_denied.status_code == 403

        # Protection Host / CORS conservée sur les nouvelles routes
        bad_host = client.get("/api/v1/tasks", headers={"Host": "evil.example"})
        assert bad_host.status_code == 403
        bad_origin = client.get("/api/v1/tasks", headers={"Origin": "https://evil.example"})
        assert bad_origin.status_code == 403

        # Liste + filtres + recherche échappée
        listed = client.get("/api/v1/tasks", params={"status": "todo", "tag": "finance"})
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert listed.json()["items"][0]["id"] == task_id

        # Mise à jour partielle (PATCH)
        patched = client.patch(
            f"/api/v1/tasks/{task_id}",
            json={"priority": "urgent"},
        )
        assert patched.status_code == 200
        assert patched.json()["priority"] == "urgent"

        # Transitions de statut (complete -> archive -> transition invalide 409)
        completed = client.post(f"/api/v1/tasks/{task_id}/complete")
        assert completed.status_code == 200
        assert completed.json()["status"] == "done"
        assert completed.json()["completed_at"] is not None

        archived = client.post(f"/api/v1/tasks/{task_id}/archive")
        assert archived.status_code == 200
        assert archived.json()["status"] == "archived"
        assert archived.json()["completed_at"] == completed.json()["completed_at"]

        invalid_transition = client.post(
            f"/api/v1/tasks/{task_id}/status",
            json={"status": "done"},
        )
        assert invalid_transition.status_code == 409

        # Inexistant -> 404
        assert client.get("/api/v1/tasks/missing-id").status_code == 404
        assert client.delete("/api/v1/tasks/missing-id").status_code == 404

        # Suppression -> 204 puis 404
        deleted = client.delete(f"/api/v1/tasks/{task_id}")
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/tasks/{task_id}").status_code == 404


@pytest.mark.T06
def test_reminders_api_lifecycle_dst_and_errors(test_settings: Settings) -> None:
    application = create_app(test_settings)
    with _client_for(application) as client:
        # Créer une tâche liée pour vérifier la FK
        task_resp = client.post("/api/v1/tasks", json={"title": "Rendez-vous"})
        assert task_resp.status_code == 201
        task_id = task_resp.json()["id"]

        future_utc = format_utc_iso(datetime.now(timezone.utc) + timedelta(hours=2))
        created = client.post(
            "/api/v1/reminders",
            json={
                "title": "Appeler le médecin",
                "notes": "Apporter carte",
                "task_id": task_id,
                "trigger_at_utc": future_utc,
                "user_timezone": "Europe/Paris",
            },
        )
        assert created.status_code == 201
        reminder = created.json()
        reminder_id = reminder["id"]
        assert reminder["status"] == "scheduled"
        assert reminder["task_id"] == task_id
        assert reminder["trigger_at_local"]

        # Heure DST inexistante (Europe/Paris passage heure d'été) -> 422
        dst_invalid = client.post(
            "/api/v1/reminders",
            json={
                "title": "DST invalide",
                "trigger_at_local": "2026-03-29T02:30:00",
                "user_timezone": "Europe/Paris",
            },
        )
        assert dst_invalid.status_code == 422

        # Fuseau inconnu -> 422
        bad_tz = client.post(
            "/api/v1/reminders",
            json={
                "title": "Mauvais fuseau",
                "trigger_at_utc": future_utc,
                "user_timezone": "Mars/Olympus",
            },
        )
        assert bad_tz.status_code == 422

        # Anti-escalade : `ai_approved` via HTTP est toujours refusé (403)
        ai_denied = client.post(
            "/api/v1/reminders",
            json={
                "title": "Rappel IA",
                "trigger_at_utc": future_utc,
                "user_timezone": "UTC",
                "origin": "ai_approved",
                "source_approval_id": "appr-456",
            },
        )
        assert ai_denied.status_code == 403

        # Tâche liée inexistante -> 422
        missing_task = client.post(
            "/api/v1/reminders",
            json={
                "title": "Rappel orphelin",
                "task_id": "does-not-exist",
                "trigger_at_utc": future_utc,
                "user_timezone": "UTC",
            },
        )
        assert missing_task.status_code == 422

        # Liste filtrée
        listed = client.get("/api/v1/reminders", params={"task_id": task_id})
        assert listed.status_code == 200
        assert listed.json()["total"] == 1

        # Snooze dans le passé -> 422
        past_utc = format_utc_iso(datetime.now(timezone.utc) - timedelta(minutes=10))
        bad_snooze = client.post(
            f"/api/v1/reminders/{reminder_id}/snooze",
            json={"new_trigger_at_utc": past_utc},
        )
        assert bad_snooze.status_code == 422

        # Snooze valide par durée
        snoozed = client.post(
            f"/api/v1/reminders/{reminder_id}/snooze",
            json={"duration_minutes": 45},
        )
        assert snoozed.status_code == 200
        assert snoozed.json()["snooze_count"] == 1
        assert snoozed.json()["status"] == "scheduled"

        # Acknowledge idempotent -> puis cancel interdit (409)
        acked = client.post(f"/api/v1/reminders/{reminder_id}/acknowledge")
        assert acked.status_code == 200
        assert acked.json()["status"] == "acknowledged"
        acked_again = client.post(f"/api/v1/reminders/{reminder_id}/acknowledge")
        assert acked_again.status_code == 200
        assert acked_again.json()["acknowledged_at"] == acked.json()["acknowledged_at"]

        cancel_after_ack = client.post(f"/api/v1/reminders/{reminder_id}/cancel")
        assert cancel_after_ack.status_code == 409

        # Suppression -> 204 puis 404
        assert client.delete(f"/api/v1/reminders/{reminder_id}").status_code == 204
        assert client.get(f"/api/v1/reminders/{reminder_id}").status_code == 404


@pytest.mark.T09
def test_notifications_api_read_flows_and_fail_closed_permissions(
    test_settings: Settings,
) -> None:
    application = create_app(test_settings)
    with _client_for(application) as client:
        # Insérer deux notifications directement via repository
        with application.state.db_manager.connection() as conn:
            with transaction(conn):
                insert_notification_idempotent(
                    conn,
                    NotificationRecord(
                        id="notif-api-1",
                        kind="reminder_due",
                        title="Rappel API 1",
                        body="Contenu 1",
                        reference_type="reminder",
                        reference_id="rem-1",
                        idempotency_key="api-key-1",
                        os_delivery_status="skipped",
                        is_read=False,
                        read_at=None,
                        created_at="2026-12-27T01:00:00Z",
                    ),
                )
                insert_notification_idempotent(
                    conn,
                    NotificationRecord(
                        id="notif-api-2",
                        kind="reminder_missed",
                        title="Rappel API 2",
                        body="Contenu 2",
                        reference_type="reminder",
                        reference_id="rem-2",
                        idempotency_key="api-key-2",
                        os_delivery_status="failed",
                        is_read=False,
                        read_at=None,
                        created_at="2026-12-27T02:00:00Z",
                    ),
                )

        # Compteur non lu (route statique résolue avant /{notification_id})
        count_resp = client.get("/api/v1/notifications/unread-count")
        assert count_resp.status_code == 200
        assert count_resp.json() == {"unread_count": 2}

        # Liste filtrée
        listed = client.get(
            "/api/v1/notifications",
            params={"unread_only": "true", "kind": "reminder_missed"},
        )
        assert listed.status_code == 200
        body = listed.json()
        assert body["total"] == 1
        assert body["unread_count"] == 2
        assert body["items"][0]["id"] == "notif-api-2"

        # Détail et 404
        assert client.get("/api/v1/notifications/notif-api-1").status_code == 200
        assert client.get("/api/v1/notifications/missing").status_code == 404

        # Marquage individuel idempotent
        read1 = client.post("/api/v1/notifications/notif-api-1/read")
        assert read1.status_code == 200
        assert read1.json()["is_read"] is True
        read1_again = client.post("/api/v1/notifications/notif-api-1/read")
        assert read1_again.status_code == 200
        assert read1_again.json()["read_at"] == read1.json()["read_at"]

        # read-all ne marque que la restante
        read_all = client.post("/api/v1/notifications/read-all")
        assert read_all.status_code == 200
        assert read_all.json() == {"updated_count": 1}
        assert client.get("/api/v1/notifications/unread-count").json() == {"unread_count": 0}

        # Vérification fail-closed : politique vide => 403
        application.state.notification_service._permission_policy = PermissionPolicy(rules={})
        assert client.get("/api/v1/notifications").status_code == 403
        assert client.get("/api/v1/notifications/unread-count").status_code == 403
        assert client.post("/api/v1/notifications/read-all").status_code == 403


def test_api_returns_503_when_services_not_initialized(test_settings: Settings) -> None:
    application = create_app(test_settings)
    # Sans entrer dans le lifespan, les services ne sont pas présents sur app.state.
    client = _client_for(application)
    assert client.get("/api/v1/tasks").status_code == 503
    assert client.get("/api/v1/reminders").status_code == 503
    assert client.get("/api/v1/notifications").status_code == 503
