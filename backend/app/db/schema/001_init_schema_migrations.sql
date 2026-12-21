-- Migration 001 : initialisation du schéma technique de suivi des migrations (L1.3).
-- Conforme à docs/05_MODELE_DONNEES.md (§3.1 : schema_migrations).
-- Aucune table métier et aucun secret ne doivent être créés à ce stade.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY CHECK (length(trim(version)) > 0),
    applied_at TEXT NOT NULL CHECK (length(trim(applied_at)) > 0),
    checksum TEXT NOT NULL CHECK (length(checksum) = 64)
);
