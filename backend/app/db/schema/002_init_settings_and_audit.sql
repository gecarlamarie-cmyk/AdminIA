-- Migration 002 : tables techniques minimales app_settings et audit_events (L1.8 / R2).
-- Conforme à docs/05_MODELE_DONNEES.md (§3.1 app_settings, §3.6 audit_events).
-- Aucune table métier et aucun secret en clair ne doivent être stockés dans ces tables.

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY CHECK (length(trim(key)) > 0),
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY CHECK (length(trim(id)) > 0),
    actor TEXT NOT NULL CHECK (
        actor IN ('user', 'orchestrator', 'reminder_worker', 'backend_policy', 'system')
    ),
    event_type TEXT NOT NULL CHECK (length(trim(event_type)) > 0),
    target_type TEXT,
    target_id TEXT,
    metadata_json TEXT NOT NULL CHECK (json_valid(metadata_json)),
    created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0)
);

CREATE INDEX IF NOT EXISTS idx_audit_events_created_at
    ON audit_events (created_at DESC);
