"""Repository SQLite paramétré pour la table `reminders` (migration 003)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

TERMINAL_REMINDER_STATUSES: tuple[str, ...] = ("acknowledged", "cancelled")


@dataclass(frozen=True, slots=True)
class ReminderRecord:
    """Représentation persistée d'une ligne de la table `reminders`."""

    id: str
    task_id: str | None
    title: str
    notes: str | None
    trigger_at_utc: str
    user_timezone: str
    status: str
    snooze_count: int
    origin: str
    source_approval_id: str | None
    last_notified_at: str | None
    acknowledged_at: str | None
    created_at: str
    updated_at: str


def _row_to_record(row: sqlite3.Row) -> ReminderRecord:
    return ReminderRecord(
        id=str(row["id"]),
        task_id=str(row["task_id"]) if row["task_id"] is not None else None,
        title=str(row["title"]),
        notes=str(row["notes"]) if row["notes"] is not None else None,
        trigger_at_utc=str(row["trigger_at_utc"]),
        user_timezone=str(row["user_timezone"]),
        status=str(row["status"]),
        snooze_count=int(row["snooze_count"]),
        origin=str(row["origin"]),
        source_approval_id=(
            str(row["source_approval_id"]) if row["source_approval_id"] is not None else None
        ),
        last_notified_at=(
            str(row["last_notified_at"]) if row["last_notified_at"] is not None else None
        ),
        acknowledged_at=(
            str(row["acknowledged_at"]) if row["acknowledged_at"] is not None else None
        ),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _build_where_clause(
    *,
    statuses: Sequence[str] | None = None,
    task_id: str | None = None,
    origin: str | None = None,
    due_before: str | None = None,
    include_terminal: bool = False,
) -> tuple[str, list[object]]:
    conditions: list[str] = []
    params: list[object] = []

    if statuses:
        placeholders = ", ".join("?" for _ in statuses)
        conditions.append(f"status IN ({placeholders})")
        params.extend(statuses)
    elif not include_terminal:
        placeholders = ", ".join("?" for _ in TERMINAL_REMINDER_STATUSES)
        conditions.append(f"status NOT IN ({placeholders})")
        params.extend(TERMINAL_REMINDER_STATUSES)

    if task_id is not None:
        conditions.append("task_id = ?")
        params.append(task_id)

    if origin is not None:
        conditions.append("origin = ?")
        params.append(origin)

    if due_before is not None:
        conditions.append("trigger_at_utc <= ?")
        params.append(due_before)

    if not conditions:
        return "", params
    return f"WHERE {' AND '.join(conditions)}", params


def insert_reminder(conn: sqlite3.Connection, record: ReminderRecord) -> ReminderRecord:
    """Insère un nouveau rappel ponctuel dans SQLite."""
    conn.execute(
        """
        INSERT INTO reminders (
            id,
            task_id,
            title,
            notes,
            trigger_at_utc,
            user_timezone,
            status,
            snooze_count,
            origin,
            source_approval_id,
            last_notified_at,
            acknowledged_at,
            created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.task_id,
            record.title,
            record.notes,
            record.trigger_at_utc,
            record.user_timezone,
            record.status,
            record.snooze_count,
            record.origin,
            record.source_approval_id,
            record.last_notified_at,
            record.acknowledged_at,
            record.created_at,
            record.updated_at,
        ),
    )
    return record


def get_reminder_by_id(conn: sqlite3.Connection, reminder_id: str) -> ReminderRecord | None:
    """Retourne un rappel par identifiant UUID ou `None`."""
    row = conn.execute(
        """
        SELECT
            id, task_id, title, notes, trigger_at_utc, user_timezone,
            status, snooze_count, origin, source_approval_id,
            last_notified_at, acknowledged_at, created_at, updated_at
        FROM reminders
        WHERE id = ?
        """,
        (reminder_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_record(row)


def list_reminders(
    conn: sqlite3.Connection,
    *,
    statuses: Sequence[str] | None = None,
    task_id: str | None = None,
    origin: str | None = None,
    due_before: str | None = None,
    include_terminal: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[ReminderRecord]:
    """Liste les rappels selon des filtres paramétrés, triés par échéance UTC croissante."""
    where_sql, params = _build_where_clause(
        statuses=statuses,
        task_id=task_id,
        origin=origin,
        due_before=due_before,
        include_terminal=include_terminal,
    )
    query = f"""
        SELECT
            id, task_id, title, notes, trigger_at_utc, user_timezone,
            status, snooze_count, origin, source_approval_id,
            last_notified_at, acknowledged_at, created_at, updated_at
        FROM reminders
        {where_sql}
        ORDER BY trigger_at_utc ASC, created_at ASC, id ASC
        LIMIT ? OFFSET ?
    """
    params.extend((limit, offset))
    rows = conn.execute(query, params).fetchall()
    return [_row_to_record(row) for row in rows]


def count_reminders(
    conn: sqlite3.Connection,
    *,
    statuses: Sequence[str] | None = None,
    task_id: str | None = None,
    origin: str | None = None,
    due_before: str | None = None,
    include_terminal: bool = False,
) -> int:
    """Compte le nombre total de rappels correspondant aux filtres."""
    where_sql, params = _build_where_clause(
        statuses=statuses,
        task_id=task_id,
        origin=origin,
        due_before=due_before,
        include_terminal=include_terminal,
    )
    row = conn.execute(f"SELECT COUNT(*) FROM reminders {where_sql}", params).fetchone()
    return int(row[0]) if row is not None else 0


def list_due_candidates(
    conn: sqlite3.Connection,
    *,
    now_iso: str,
    limit: int = 50,
) -> list[ReminderRecord]:
    """Sélectionne un lot borné de rappels arrivés à échéance ou à reprendre après crash.

    Exploite l'index `idx_reminders_due` (`status, trigger_at_utc`).
    Inclut les rappels `due`/`missed` dont `last_notified_at IS NULL` pour reprise sûre.
    """
    rows = conn.execute(
        """
        SELECT
            id, task_id, title, notes, trigger_at_utc, user_timezone,
            status, snooze_count, origin, source_approval_id,
            last_notified_at, acknowledged_at, created_at, updated_at
        FROM reminders
        WHERE (status IN ('scheduled', 'snoozed') AND trigger_at_utc <= ?)
           OR (status IN ('due', 'missed') AND last_notified_at IS NULL)
        ORDER BY trigger_at_utc ASC, id ASC
        LIMIT ?
        """,
        (now_iso, limit),
    ).fetchall()
    return [_row_to_record(row) for row in rows]


def update_reminder(
    conn: sqlite3.Connection,
    record: ReminderRecord,
    *,
    expected_statuses: Sequence[str] | None = None,
    expected_trigger_at_utc: str | None = None,
) -> bool:
    """Met à jour un rappel avec gardes optimistes optionnelles (`rowcount == 1`)."""
    where_parts = ["id = ?"]
    params: list[object] = [
        record.task_id,
        record.title,
        record.notes,
        record.trigger_at_utc,
        record.user_timezone,
        record.status,
        record.snooze_count,
        record.last_notified_at,
        record.acknowledged_at,
        record.updated_at,
        record.id,
    ]
    if expected_statuses:
        placeholders = ", ".join("?" for _ in expected_statuses)
        where_parts.append(f"status IN ({placeholders})")
        params.extend(expected_statuses)
    if expected_trigger_at_utc is not None:
        where_parts.append("trigger_at_utc = ?")
        params.append(expected_trigger_at_utc)

    cursor = conn.execute(
        f"""
        UPDATE reminders
        SET task_id = ?,
            title = ?,
            notes = ?,
            trigger_at_utc = ?,
            user_timezone = ?,
            status = ?,
            snooze_count = ?,
            last_notified_at = ?,
            acknowledged_at = ?,
            updated_at = ?
        WHERE {' AND '.join(where_parts)}
        """,
        params,
    )
    return cursor.rowcount == 1


def claim_due_reminder(
    conn: sqlite3.Connection,
    *,
    reminder_id: str,
    expected_trigger_at_utc: str,
    target_status: str,
    last_notified_at: str,
    updated_at: str,
) -> bool:
    """Réclame atomiquement un rappel échu ou interrompu (`last_notified_at IS NULL`)."""
    cursor = conn.execute(
        """
        UPDATE reminders
        SET status = ?,
            last_notified_at = ?,
            updated_at = ?
        WHERE id = ?
          AND trigger_at_utc = ?
          AND (
              status IN ('scheduled', 'snoozed')
              OR (status IN ('due', 'missed') AND last_notified_at IS NULL)
          )
        """,
        (
            target_status,
            last_notified_at,
            updated_at,
            reminder_id,
            expected_trigger_at_utc,
        ),
    )
    return cursor.rowcount == 1


def delete_reminder(conn: sqlite3.Connection, reminder_id: str) -> bool:
    """Supprime physiquement un rappel."""
    cursor = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
    return cursor.rowcount == 1
