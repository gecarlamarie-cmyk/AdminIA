"""Repository SQLite paramétré pour la table `tasks` (migration 003)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TaskRecord:
    """Représentation persistée d'une ligne de la table `tasks`."""

    id: str
    title: str
    description: str | None
    status: str
    priority: str
    due_at: str | None
    tags: tuple[str, ...]
    origin: str
    source_approval_id: str | None
    completed_at: str | None
    created_at: str
    updated_at: str


def _row_to_record(row: sqlite3.Row) -> TaskRecord:
    raw_tags = json.loads(str(row["tags_json"]))
    tags = tuple(str(item) for item in raw_tags)
    return TaskRecord(
        id=str(row["id"]),
        title=str(row["title"]),
        description=str(row["description"]) if row["description"] is not None else None,
        status=str(row["status"]),
        priority=str(row["priority"]),
        due_at=str(row["due_at"]) if row["due_at"] is not None else None,
        tags=tags,
        origin=str(row["origin"]),
        source_approval_id=(
            str(row["source_approval_id"]) if row["source_approval_id"] is not None else None
        ),
        completed_at=str(row["completed_at"]) if row["completed_at"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _escape_like_pattern(value: str) -> str:
    """Échappe les jokers SQL LIKE (`\\`, `%`, `_`) pour une recherche littérale sûre."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_where_clause(
    *,
    statuses: Sequence[str] | None = None,
    priorities: Sequence[str] | None = None,
    origins: Sequence[str] | None = None,
    tag: str | None = None,
    due_before: str | None = None,
    due_after: str | None = None,
    overdue_before: str | None = None,
    search: str | None = None,
    include_archived: bool = False,
) -> tuple[str, list[object]]:
    conditions: list[str] = []
    params: list[object] = []

    if statuses:
        placeholders = ", ".join("?" for _ in statuses)
        conditions.append(f"status IN ({placeholders})")
        params.extend(statuses)
    elif not include_archived:
        conditions.append("status != 'archived'")

    if priorities:
        placeholders = ", ".join("?" for _ in priorities)
        conditions.append(f"priority IN ({placeholders})")
        params.extend(priorities)

    if origins:
        placeholders = ", ".join("?" for _ in origins)
        conditions.append(f"origin IN ({placeholders})")
        params.extend(origins)

    if tag is not None:
        clean_tag = tag.strip()
        if clean_tag:
            conditions.append(
                "EXISTS (SELECT 1 FROM json_each(tasks.tags_json) "
                "WHERE lower(CAST(value AS TEXT)) = lower(?))"
            )
            params.append(clean_tag)

    if due_before is not None:
        conditions.append("due_at IS NOT NULL AND due_at <= ?")
        params.append(due_before)

    if due_after is not None:
        conditions.append("due_at IS NOT NULL AND due_at >= ?")
        params.append(due_after)

    if overdue_before is not None:
        conditions.append(
            "due_at IS NOT NULL AND due_at < ? AND status IN ('todo', 'in_progress')"
        )
        params.append(overdue_before)

    if search is not None:
        clean_search = search.strip()
        if clean_search:
            pattern = f"%{_escape_like_pattern(clean_search)}%"
            conditions.append(
                "(lower(title) LIKE lower(?) ESCAPE '\\' "
                "OR lower(COALESCE(description, '')) LIKE lower(?) ESCAPE '\\')"
            )
            params.extend((pattern, pattern))

    if not conditions:
        return "", params
    return f"WHERE {' AND '.join(conditions)}", params


def insert_task(conn: sqlite3.Connection, record: TaskRecord) -> TaskRecord:
    """Insère une nouvelle tâche dans SQLite."""
    tags_json = json.dumps(list(record.tags), ensure_ascii=False, separators=(",", ":"))
    conn.execute(
        """
        INSERT INTO tasks (
            id,
            title,
            description,
            status,
            priority,
            due_at,
            tags_json,
            origin,
            source_approval_id,
            completed_at,
            created_at,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.title,
            record.description,
            record.status,
            record.priority,
            record.due_at,
            tags_json,
            record.origin,
            record.source_approval_id,
            record.completed_at,
            record.created_at,
            record.updated_at,
        ),
    )
    return record


def get_task_by_id(conn: sqlite3.Connection, task_id: str) -> TaskRecord | None:
    """Retourne une tâche par son identifiant UUID ou `None`."""
    row = conn.execute(
        """
        SELECT
            id, title, description, status, priority, due_at,
            tags_json, origin, source_approval_id, completed_at,
            created_at, updated_at
        FROM tasks
        WHERE id = ?
        """,
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_record(row)


def list_tasks(
    conn: sqlite3.Connection,
    *,
    statuses: Sequence[str] | None = None,
    priorities: Sequence[str] | None = None,
    origins: Sequence[str] | None = None,
    tag: str | None = None,
    due_before: str | None = None,
    due_after: str | None = None,
    overdue_before: str | None = None,
    search: str | None = None,
    include_archived: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> list[TaskRecord]:
    """Liste les tâches selon des filtres strictement paramétrés et un tri déterministe."""
    where_sql, params = _build_where_clause(
        statuses=statuses,
        priorities=priorities,
        origins=origins,
        tag=tag,
        due_before=due_before,
        due_after=due_after,
        overdue_before=overdue_before,
        search=search,
        include_archived=include_archived,
    )
    query = f"""
        SELECT
            id, title, description, status, priority, due_at,
            tags_json, origin, source_approval_id, completed_at,
            created_at, updated_at
        FROM tasks
        {where_sql}
        ORDER BY (due_at IS NULL) ASC, due_at ASC, created_at DESC, id ASC
        LIMIT ? OFFSET ?
    """
    params.extend((limit, offset))
    rows = conn.execute(query, params).fetchall()
    return [_row_to_record(row) for row in rows]


def count_tasks(
    conn: sqlite3.Connection,
    *,
    statuses: Sequence[str] | None = None,
    priorities: Sequence[str] | None = None,
    origins: Sequence[str] | None = None,
    tag: str | None = None,
    due_before: str | None = None,
    due_after: str | None = None,
    overdue_before: str | None = None,
    search: str | None = None,
    include_archived: bool = False,
) -> int:
    """Compte le nombre total de tâches correspondant aux filtres donnés."""
    where_sql, params = _build_where_clause(
        statuses=statuses,
        priorities=priorities,
        origins=origins,
        tag=tag,
        due_before=due_before,
        due_after=due_after,
        overdue_before=overdue_before,
        search=search,
        include_archived=include_archived,
    )
    row = conn.execute(f"SELECT COUNT(*) FROM tasks {where_sql}", params).fetchone()
    return int(row[0]) if row is not None else 0


def update_task(
    conn: sqlite3.Connection,
    record: TaskRecord,
    *,
    expected_status: str | None = None,
) -> bool:
    """Met à jour une tâche existante (avec garde optionnelle sur le statut courant)."""
    tags_json = json.dumps(list(record.tags), ensure_ascii=False, separators=(",", ":"))
    if expected_status is not None:
        cursor = conn.execute(
            """
            UPDATE tasks
            SET title = ?,
                description = ?,
                status = ?,
                priority = ?,
                due_at = ?,
                tags_json = ?,
                completed_at = ?,
                updated_at = ?
            WHERE id = ? AND status = ?
            """,
            (
                record.title,
                record.description,
                record.status,
                record.priority,
                record.due_at,
                tags_json,
                record.completed_at,
                record.updated_at,
                record.id,
                expected_status,
            ),
        )
    else:
        cursor = conn.execute(
            """
            UPDATE tasks
            SET title = ?,
                description = ?,
                status = ?,
                priority = ?,
                due_at = ?,
                tags_json = ?,
                completed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                record.title,
                record.description,
                record.status,
                record.priority,
                record.due_at,
                tags_json,
                record.completed_at,
                record.updated_at,
                record.id,
            ),
        )
    return cursor.rowcount == 1


def delete_task(conn: sqlite3.Connection, task_id: str) -> bool:
    """Supprime une tâche par identifiant (les rappels liés passent à `task_id = NULL`)."""
    cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return cursor.rowcount == 1
