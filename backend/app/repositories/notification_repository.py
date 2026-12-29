"""Repository SQLite paramétré pour la table `notifications` (migration 003)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

VALID_OS_DELIVERY_STATUSES: frozenset[str] = frozenset(
    {"pending", "sent", "skipped", "failed"}
)


@dataclass(frozen=True, slots=True)
class NotificationRecord:
    """Représentation persistée d'une ligne de la table `notifications`."""

    id: str
    kind: str
    title: str
    body: str
    reference_type: str | None
    reference_id: str | None
    idempotency_key: str
    os_delivery_status: str
    is_read: bool
    read_at: str | None
    created_at: str


def _row_to_record(row: sqlite3.Row) -> NotificationRecord:
    return NotificationRecord(
        id=str(row["id"]),
        kind=str(row["kind"]),
        title=str(row["title"]),
        body=str(row["body"]),
        reference_type=(
            str(row["reference_type"]) if row["reference_type"] is not None else None
        ),
        reference_id=str(row["reference_id"]) if row["reference_id"] is not None else None,
        idempotency_key=str(row["idempotency_key"]),
        os_delivery_status=str(row["os_delivery_status"]),
        is_read=bool(row["is_read"]),
        read_at=str(row["read_at"]) if row["read_at"] is not None else None,
        created_at=str(row["created_at"]),
    )


def _build_where_clause(
    *,
    unread_only: bool = False,
    kinds: Sequence[str] | None = None,
    reference_type: str | None = None,
    reference_id: str | None = None,
) -> tuple[str, list[object]]:
    conditions: list[str] = []
    params: list[object] = []

    if unread_only:
        conditions.append("is_read = 0")

    if kinds:
        placeholders = ", ".join("?" for _ in kinds)
        conditions.append(f"kind IN ({placeholders})")
        params.extend(kinds)

    if reference_type is not None:
        conditions.append("reference_type = ?")
        params.append(reference_type)

    if reference_id is not None:
        conditions.append("reference_id = ?")
        params.append(reference_id)

    if not conditions:
        return "", params
    return f"WHERE {' AND '.join(conditions)}", params


def insert_notification_idempotent(
    conn: sqlite3.Connection,
    record: NotificationRecord,
) -> bool:
    """Insère une notification in-app avec protection `UNIQUE(idempotency_key)`."""
    if record.os_delivery_status not in VALID_OS_DELIVERY_STATUSES:
        raise ValueError(f"Statut OS invalide : {record.os_delivery_status!r}.")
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
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record.id,
            record.kind,
            record.title,
            record.body,
            record.reference_type,
            record.reference_id,
            record.idempotency_key,
            record.os_delivery_status,
            1 if record.is_read else 0,
            record.read_at,
            record.created_at,
        ),
    )
    return cursor.rowcount == 1


def get_notification_by_id(
    conn: sqlite3.Connection,
    notification_id: str,
) -> NotificationRecord | None:
    """Retourne une notification par identifiant UUID ou `None`."""
    row = conn.execute(
        """
        SELECT
            id, kind, title, body, reference_type, reference_id,
            idempotency_key, os_delivery_status, is_read, read_at, created_at
        FROM notifications
        WHERE id = ?
        """,
        (notification_id,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_record(row)


def get_notification_by_idempotency_key(
    conn: sqlite3.Connection,
    idempotency_key: str,
) -> NotificationRecord | None:
    """Retourne une notification par sa clé d'idempotence unique."""
    row = conn.execute(
        """
        SELECT
            id, kind, title, body, reference_type, reference_id,
            idempotency_key, os_delivery_status, is_read, read_at, created_at
        FROM notifications
        WHERE idempotency_key = ?
        """,
        (idempotency_key,),
    ).fetchone()
    if row is None:
        return None
    return _row_to_record(row)


def list_notifications(
    conn: sqlite3.Connection,
    *,
    unread_only: bool = False,
    kinds: Sequence[str] | None = None,
    reference_type: str | None = None,
    reference_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[NotificationRecord]:
    """Liste les notifications (les plus récentes en premier ; exploite `idx_notifications_unread`)."""
    where_sql, params = _build_where_clause(
        unread_only=unread_only,
        kinds=kinds,
        reference_type=reference_type,
        reference_id=reference_id,
    )
    query = f"""
        SELECT
            id, kind, title, body, reference_type, reference_id,
            idempotency_key, os_delivery_status, is_read, read_at, created_at
        FROM notifications
        {where_sql}
        ORDER BY created_at DESC, id ASC
        LIMIT ? OFFSET ?
    """
    params.extend((limit, offset))
    rows = conn.execute(query, params).fetchall()
    return [_row_to_record(row) for row in rows]


def count_notifications(
    conn: sqlite3.Connection,
    *,
    unread_only: bool = False,
    kinds: Sequence[str] | None = None,
    reference_type: str | None = None,
    reference_id: str | None = None,
) -> int:
    """Compte les notifications correspondant aux filtres donnés."""
    where_sql, params = _build_where_clause(
        unread_only=unread_only,
        kinds=kinds,
        reference_type=reference_type,
        reference_id=reference_id,
    )
    row = conn.execute(f"SELECT COUNT(*) FROM notifications {where_sql}", params).fetchone()
    return int(row[0]) if row is not None else 0


def mark_notification_read(
    conn: sqlite3.Connection,
    *,
    notification_id: str,
    read_at: str,
) -> bool:
    """Marque une notification comme lue (idempotent : préserve `read_at` existant)."""
    cursor = conn.execute(
        """
        UPDATE notifications
        SET is_read = 1,
            read_at = ?
        WHERE id = ? AND is_read = 0
        """,
        (read_at, notification_id),
    )
    return cursor.rowcount == 1


def mark_all_notifications_read(
    conn: sqlite3.Connection,
    *,
    read_at: str,
) -> int:
    """Marque toutes les notifications non lues comme lues et retourne le nombre modifié."""
    cursor = conn.execute(
        """
        UPDATE notifications
        SET is_read = 1,
            read_at = ?
        WHERE is_read = 0
        """,
        (read_at,),
    )
    return int(cursor.rowcount)


def update_os_delivery_status(
    conn: sqlite3.Connection,
    *,
    notification_id: str,
    status: str,
) -> bool:
    """Met à jour `os_delivery_status` sans jamais affecter la notification in-app."""
    if status not in VALID_OS_DELIVERY_STATUSES:
        raise ValueError(f"Statut OS invalide : {status!r}.")
    cursor = conn.execute(
        """
        UPDATE notifications
        SET os_delivery_status = ?
        WHERE id = ?
        """,
        (status, notification_id),
    )
    return cursor.rowcount == 1
