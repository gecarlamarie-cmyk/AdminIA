-- Migration 003 : tables métier L2.1 (tasks, reminders, notifications) et index associés.
-- Conforme à docs/05_MODELE_DONNEES.md (§3.4 et §4) et aux arbitrages L2.0 (ADR-012, ADR-013).
-- La table technique audit_events (migration 002) est réutilisée sans modification.
-- Arbitrage L2.0 validé : source_approval_id est conservée en TEXT NULL sans clause REFERENCES
-- approval_requests(id) jusqu'à la migration L4, tout en imposant un identifiant si origin = 'ai_approved'.
-- Aucun secret en clair ne doit être stocké dans ces tables.

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('todo', 'in_progress', 'done', 'archived', 'cancelled')
    ),
    priority TEXT NOT NULL CHECK (
        priority IN ('low', 'medium', 'high', 'urgent')
    ),
    due_at TEXT CHECK (due_at IS NULL OR length(trim(due_at)) > 0),
    tags_json TEXT NOT NULL DEFAULT '[]' CHECK (
        json_valid(tags_json) AND json_type(tags_json) = 'array'
    ),
    origin TEXT NOT NULL CHECK (origin IN ('manual', 'ai_approved')),
    source_approval_id TEXT CHECK (
        source_approval_id IS NULL OR length(trim(source_approval_id)) > 0
    ),
    completed_at TEXT CHECK (completed_at IS NULL OR length(trim(completed_at)) > 0),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
    updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
    CHECK (origin = 'manual' OR source_approval_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS reminders (
    id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    notes TEXT,
    trigger_at_utc TEXT NOT NULL CHECK (length(trim(trigger_at_utc)) > 0),
    user_timezone TEXT NOT NULL CHECK (length(trim(user_timezone)) > 0),
    status TEXT NOT NULL CHECK (
        status IN (
            'scheduled',
            'due',
            'missed',
            'notified',
            'snoozed',
            'acknowledged',
            'cancelled'
        )
    ),
    snooze_count INTEGER NOT NULL DEFAULT 0 CHECK (snooze_count >= 0),
    origin TEXT NOT NULL CHECK (origin IN ('manual', 'ai_approved')),
    source_approval_id TEXT CHECK (
        source_approval_id IS NULL OR length(trim(source_approval_id)) > 0
    ),
    last_notified_at TEXT CHECK (
        last_notified_at IS NULL OR length(trim(last_notified_at)) > 0
    ),
    acknowledged_at TEXT CHECK (
        acknowledged_at IS NULL OR length(trim(acknowledged_at)) > 0
    ),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
    updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
    CHECK (origin = 'manual' OR source_approval_id IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
    kind TEXT NOT NULL CHECK (
        kind IN (
            'reminder_due',
            'reminder_missed',
            'approval_pending',
            'mission_completed',
            'mission_failed',
            'connector_warning',
            'budget_warning'
        )
    ),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0),
    body TEXT NOT NULL,
    reference_type TEXT CHECK (
        reference_type IS NULL
        OR reference_type IN ('reminder', 'approval_request', 'mission', 'google_account')
    ),
    reference_id TEXT CHECK (reference_id IS NULL OR length(trim(reference_id)) > 0),
    idempotency_key TEXT NOT NULL UNIQUE CHECK (length(trim(idempotency_key)) > 0),
    os_delivery_status TEXT NOT NULL CHECK (
        os_delivery_status IN ('pending', 'sent', 'skipped', 'failed')
    ),
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    read_at TEXT CHECK (read_at IS NULL OR length(trim(read_at)) > 0),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
    CHECK ((is_read = 0 AND read_at IS NULL) OR (is_read = 1 AND read_at IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_due
    ON tasks (status, due_at);

CREATE INDEX IF NOT EXISTS idx_reminders_due
    ON reminders (status, trigger_at_utc);

CREATE INDEX IF NOT EXISTS idx_notifications_unread
    ON notifications (is_read, created_at DESC);
