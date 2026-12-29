"""Repository append-only minimal pour la table technique `audit_events` (migration 002)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any, Literal
from uuid import uuid4

from app.core.time_utils import format_utc_iso, utc_now

AuditActor = Literal["user", "orchestrator", "reminder_worker", "backend_policy", "system"]

VALID_AUDIT_ACTORS: frozenset[str] = frozenset(
    {"user", "orchestrator", "reminder_worker", "backend_policy", "system"}
)


def append_audit_event(
    conn: sqlite3.Connection,
    *,
    actor: AuditActor,
    event_type: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    created_at: str | None = None,
) -> str:
    """Insère un événement d'audit expurgé dans `audit_events` (aucun secret ni texte libre sensible)."""
    if actor not in VALID_AUDIT_ACTORS:
        raise ValueError(f"Acteur d'audit invalide : {actor!r}.")
    clean_event_type = event_type.strip()
    if not clean_event_type:
        raise ValueError("event_type ne peut pas être vide.")

    event_id = str(uuid4())
    timestamp = created_at if created_at is not None else format_utc_iso(utc_now())
    metadata_json = json.dumps(
        dict(metadata) if metadata is not None else {},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )

    conn.execute(
        """
        INSERT INTO audit_events (
            id, actor, event_type, target_type, target_id, metadata_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            actor,
            clean_event_type,
            target_type,
            target_id,
            metadata_json,
            timestamp,
        ),
    )
    return event_id
