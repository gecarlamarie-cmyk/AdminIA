"""Tests du modèle de données et de la migration 003 (AdminIA L2.1)."""

from __future__ import annotations

import sqlite3
import stat
from pathlib import Path

import pytest

from app.db.connection import DatabaseManager
from app.db.migrations import (
    DEFAULT_SCHEMA_DIR,
    MigrationChecksumError,
    MigrationError,
    apply_migrations,
    get_applied_migrations,
    initialize_database,
)


def _column_names(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return [str(row[1]) for row in rows]


def _index_names(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA index_list({table})").fetchall()
    return {str(row[1]) for row in rows}


def _user_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    return {str(row[0]) for row in rows}


@pytest.mark.T01
def test_migration_003_structure_indexes_and_l1_compatibility(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "adminia_l2.db"
    backups_dir = tmp_path / "backups"

    result = initialize_database(db_path, pre_migration_backup_dir=backups_dir)
    assert result.current_version == "003_init_tasks_reminders_notifications"
    assert result.applied_versions == (
        "001_init_schema_migrations",
        "002_init_settings_and_audit",
        "003_init_tasks_reminders_notifications",
    )

    with DatabaseManager(db_path).connection() as conn:
        assert _user_tables(conn) == {
            "schema_migrations",
            "app_settings",
            "audit_events",
            "tasks",
            "reminders",
            "notifications",
        }
        assert _column_names(conn, "tasks") == [
            "id",
            "title",
            "description",
            "status",
            "priority",
            "due_at",
            "tags_json",
            "origin",
            "source_approval_id",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        assert _column_names(conn, "reminders") == [
            "id",
            "task_id",
            "title",
            "notes",
            "trigger_at_utc",
            "user_timezone",
            "status",
            "snooze_count",
            "origin",
            "source_approval_id",
            "last_notified_at",
            "acknowledged_at",
            "created_at",
            "updated_at",
        ]
        assert _column_names(conn, "notifications") == [
            "id",
            "kind",
            "title",
            "body",
            "reference_type",
            "reference_id",
            "idempotency_key",
            "os_delivery_status",
            "is_read",
            "read_at",
            "created_at",
        ]
        assert "idx_tasks_status_due" in _index_names(conn, "tasks")
        assert "idx_reminders_due" in _index_names(conn, "reminders")
        assert "idx_notifications_unread" in _index_names(conn, "notifications")
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.T01
def test_upgrade_from_l1_creates_pre_migration_backup_and_is_idempotent(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schema"
    schema_dir.mkdir()
    backups_dir = tmp_path / "backups"
    db_path = tmp_path / "data" / "from_l1.db"

    for name in ("001_init_schema_migrations.sql", "002_init_settings_and_audit.sql"):
        (schema_dir / name).write_text(
            (DEFAULT_SCHEMA_DIR / name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    l1 = initialize_database(db_path, schema_dir=schema_dir, pre_migration_backup_dir=backups_dir)
    assert l1.current_version == "002_init_settings_and_audit"

    # Insère une donnée L1 existante pour vérifier sa préservation après migration 003.
    with DatabaseManager(db_path).connection() as conn:
        conn.execute(
            "INSERT INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            ("timezone", '"Europe/Paris"', "2026-12-27T10:00:00Z"),
        )
        conn.execute(
            "INSERT INTO audit_events "
            "(id, actor, event_type, target_type, target_id, metadata_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("evt-l1", "system", "startup.completed", None, None, "{}", "2026-12-27T10:00:00Z"),
        )

    # Passage L1 -> L2.1 : sauvegarde pré-migration obligatoire vérifiée.
    mig_003 = schema_dir / "003_init_tasks_reminders_notifications.sql"
    mig_003.write_text(
        (DEFAULT_SCHEMA_DIR / "003_init_tasks_reminders_notifications.sql").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    upgraded = initialize_database(
        db_path,
        schema_dir=schema_dir,
        pre_migration_backup_dir=backups_dir,
    )
    assert upgraded.applied_versions == ("003_init_tasks_reminders_notifications",)
    assert upgraded.skipped_versions == (
        "001_init_schema_migrations",
        "002_init_settings_and_audit",
    )
    assert upgraded.pre_migration_backup_path is not None
    assert upgraded.pre_migration_backup_path.is_dir()
    assert stat.S_IMODE(upgraded.pre_migration_backup_path.stat().st_mode) == 0o700
    assert stat.S_IMODE((upgraded.pre_migration_backup_path / "database.sqlite").stat().st_mode) == 0o600

    # Réapplication idempotente : rien à faire, aucune nouvelle sauvegarde.
    reapplied = initialize_database(
        db_path,
        schema_dir=schema_dir,
        pre_migration_backup_dir=backups_dir,
    )
    assert reapplied.applied_versions == ()
    assert reapplied.pre_migration_backup_path is None

    # Données L1 intactes et intégrité SQLite OK.
    with DatabaseManager(db_path).connection() as conn:
        setting = conn.execute(
            "SELECT value_json FROM app_settings WHERE key = 'timezone'"
        ).fetchone()
        assert setting is not None and setting[0] == '"Europe/Paris"'
        audit = conn.execute("SELECT actor FROM audit_events WHERE id = 'evt-l1'").fetchone()
        assert audit is not None and audit[0] == "system"
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    # Détection d'altération de la migration 003.
    mig_003.write_text(mig_003.read_text(encoding="utf-8") + "\n-- tampered\n", encoding="utf-8")
    with DatabaseManager(db_path).connection() as conn:
        with pytest.raises(MigrationChecksumError):
            apply_migrations(conn, schema_dir=schema_dir)

    # Échec de sauvegarde pré-migration (symlink) sur base L1 -> arrêt fail-closed.
    db_l1_blocked = tmp_path / "data" / "blocked.db"
    schema_blocked = tmp_path / "schema_blocked"
    schema_blocked.mkdir()
    for name in ("001_init_schema_migrations.sql", "002_init_settings_and_audit.sql"):
        (schema_blocked / name).write_text(
            (DEFAULT_SCHEMA_DIR / name).read_text(encoding="utf-8"),
            encoding="utf-8",
        )
    initialize_database(db_l1_blocked, schema_dir=schema_blocked)
    (schema_blocked / "003_init_tasks_reminders_notifications.sql").write_text(
        (DEFAULT_SCHEMA_DIR / "003_init_tasks_reminders_notifications.sql").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    real_dir = tmp_path / "real_bkp"
    real_dir.mkdir(mode=0o700)
    link_dir = tmp_path / "link_bkp"
    link_dir.symlink_to(real_dir)
    with pytest.raises(MigrationError, match="sauvegarde préalable"):
        initialize_database(
            db_l1_blocked,
            schema_dir=schema_blocked,
            pre_migration_backup_dir=link_dir,
        )
    with DatabaseManager(db_l1_blocked).connection() as conn:
        assert "tasks" not in _user_tables(conn)
        assert "003_init_tasks_reminders_notifications" not in get_applied_migrations(conn)


@pytest.mark.T01
def test_tasks_reminders_notifications_constraints_and_fk(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "constraints_l2.db"
    initialize_database(db_path)

    ts = "2026-12-27T10:00:00Z"
    with DatabaseManager(db_path).connection() as conn:
        # Tâche manuelle valide.
        conn.execute(
            "INSERT INTO tasks (id, title, status, priority, due_at, tags_json, origin, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("11111111-1111-4111-8111-111111111111", "Tâche test", "todo", "high", ts, '["admin"]', "manual", ts, ts),
        )
        # Rappel lié valide + rappel ai_approved valide avec source_approval_id.
        conn.execute(
            "INSERT INTO reminders "
            "(id, task_id, title, trigger_at_utc, user_timezone, status, origin, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "22222222-2222-4222-8222-222222222222",
                "11111111-1111-4111-8111-111111111111",
                "Rappel lié",
                ts,
                "Europe/Paris",
                "scheduled",
                "manual",
                ts,
                ts,
            ),
        )
        conn.execute(
            "INSERT INTO reminders "
            "(id, task_id, title, trigger_at_utc, user_timezone, status, origin, source_approval_id, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "33333333-3333-4333-8333-333333333333",
                None,
                "Rappel IA",
                ts,
                "UTC",
                "scheduled",
                "ai_approved",
                "44444444-4444-4444-8444-444444444444",
                ts,
                ts,
            ),
        )
        # Suppression de tâche -> ON DELETE SET NULL sur reminders.task_id.
        conn.execute("DELETE FROM tasks WHERE id = '11111111-1111-4111-8111-111111111111'")
        linked = conn.execute(
            "SELECT task_id FROM reminders WHERE id = '22222222-2222-4222-8222-222222222222'"
        ).fetchone()
        assert linked is not None and linked[0] is None

        # FK invalide sur reminders.task_id rejetée.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO reminders "
                "(id, task_id, title, trigger_at_utc, user_timezone, status, origin, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("r-bad-fk", "missing-task", "Bad", ts, "UTC", "scheduled", "manual", ts, ts),
            )

        # Valeurs interdites sur tasks.
        for bad_sql, params in (
            (
                "INSERT INTO tasks (id, title, status, priority, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("t-bad-status", "X", "pending", "low", "manual", ts, ts),
            ),
            (
                "INSERT INTO tasks (id, title, status, priority, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("t-bad-prio", "X", "todo", "critical", "manual", ts, ts),
            ),
            (
                "INSERT INTO tasks (id, title, status, priority, tags_json, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("t-bad-tags", "X", "todo", "low", '{"not":"array"}', "manual", ts, ts),
            ),
            (
                "INSERT INTO tasks (id, title, status, priority, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("t-bad-origin", "X", "todo", "low", "ai_approved", ts, ts),
            ),
            (
                "INSERT INTO tasks (id, title, status, priority, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("t-empty-title", "   ", "todo", "low", "manual", ts, ts),
            ),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(bad_sql, params)

        # Valeurs interdites sur reminders.
        for bad_sql, params in (
            (
                "INSERT INTO reminders (id, title, trigger_at_utc, user_timezone, status, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("r-bad-status", "X", ts, "UTC", "enabled", "manual", ts, ts),
            ),
            (
                "INSERT INTO reminders (id, title, trigger_at_utc, user_timezone, status, snooze_count, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("r-neg-snooze", "X", ts, "UTC", "scheduled", -1, "manual", ts, ts),
            ),
            (
                "INSERT INTO reminders (id, title, trigger_at_utc, user_timezone, status, origin, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("r-ai-no-ref", "X", ts, "UTC", "scheduled", "ai_approved", ts, ts),
            ),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(bad_sql, params)

        # Notifications : unicité idempotency_key + contraintes d'énumération et is_read/read_at.
        conn.execute(
            "INSERT INTO notifications "
            "(id, kind, title, body, reference_type, reference_id, idempotency_key, os_delivery_status, is_read, read_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "n-1",
                "reminder_due",
                "Échéance",
                "Message synthétique",
                "reminder",
                "22222222-2222-4222-8222-222222222222",
                "reminder:22222222-2222-4222-8222-222222222222:2026-12-27T10:00:00Z",
                "pending",
                0,
                None,
                ts,
            ),
        )
        # Doublon d'idempotency_key refusé.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO notifications "
                "(id, kind, title, body, idempotency_key, os_delivery_status, is_read, read_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "n-dup",
                    "reminder_missed",
                    "Doublon",
                    "Refusé",
                    "reminder:22222222-2222-4222-8222-222222222222:2026-12-27T10:00:00Z",
                    "skipped",
                    0,
                    None,
                    ts,
                ),
            )
        # Combinaison is_read / read_at incohérente refusée + kind/os_delivery_status/reference_type invalides.
        for bad_sql, params in (
            (
                "INSERT INTO notifications (id, kind, title, body, idempotency_key, os_delivery_status, is_read, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("n-read-null", "reminder_due", "T", "B", "k1", "sent", 1, None, ts),
            ),
            (
                "INSERT INTO notifications (id, kind, title, body, idempotency_key, os_delivery_status, is_read, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("n-unread-date", "reminder_due", "T", "B", "k2", "sent", 0, ts, ts),
            ),
            (
                "INSERT INTO notifications (id, kind, title, body, idempotency_key, os_delivery_status, is_read, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("n-bad-kind", "email_sent", "T", "B", "k3", "sent", 0, None, ts),
            ),
            (
                "INSERT INTO notifications (id, kind, title, body, idempotency_key, os_delivery_status, is_read, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("n-bad-os", "reminder_due", "T", "B", "k4", "unknown", 0, None, ts),
            ),
            (
                "INSERT INTO notifications (id, kind, title, body, reference_type, idempotency_key, os_delivery_status, is_read, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("n-bad-ref", "reminder_due", "T", "B", "email", "k5", "sent", 0, None, ts),
            ),
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(bad_sql, params)
