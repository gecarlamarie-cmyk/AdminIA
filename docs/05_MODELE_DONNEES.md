# 05 — Modèle de données (SQLite)

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Migrations techniques `001_init_schema_migrations` et `002_init_settings_and_audit` (`app_settings`, `audit_events`) implémentées en `L1` ; tables métier (`L2`–`L5`) non démarrées

> **Note L2.0 (24 décembre 2026)** : les FK `tasks.source_approval_id` et `reminders.source_approval_id` vers `approval_requests` ne peuvent pas être installées avant l'existence de cette table (prévue en L4). Voir `docs/11_ARCHITECTURE_L2.md` §8.1 : **L2.1 est reporté sur décision du propriétaire**. Aucune migration n'a été créée.

---

## 1. Conventions générales

- **SGBD** : SQLite 3 (mode WAL, `PRAGMA foreign_keys = ON`).
- **Identifiants primaires** : UUID v4 stockés en `TEXT` (prévisibilité nulle, portabilité lors de sauvegardes/exports).
- **Horodatages** : chaînes ISO-8601 en **UTC** (`TEXT`, ex. `2026-12-21T08:30:00Z`).
- **Fuseaux horaires** : identifiants IANA (ex. `Europe/Paris`) stockés séparément lorsque nécessaire pour l'affichage et les rappels locaux.
- **Champs structurés** : JSON validé côté backend (Pydantic) stocké en `TEXT` avec contrainte `CHECK (json_valid(...))` lorsque pertinent.
- **Secrets interdits en base** : **aucune clé API ni aucun jeton OAuth** (`access_token`, `refresh_token`, `client_secret`) n'est stocké dans SQLite. Seule une référence symbolique (`secret_ref`) vers le coffre local est conservée.

---

## 2. Vue d'ensemble des entités

```text
conversations 1───* messages
conversations 1───* missions
missions      1───* mission_steps
missions      1───* tool_executions
missions      1───* approval_requests
missions      1───* ai_usage_logs

tasks         0───* reminders
tasks         0───* entity_links
documents     1───* document_chunks  (indexé dans document_chunks_fts [FTS5])
reminders     1───* notifications

google_accounts (max 1 ligne active au MVP)
ai_provider_configs (1 active)
app_settings (clé / valeur typée non sensible)
daily_briefings
audit_events (journal append-only logique)
schema_migrations
```

---

## 3. Dictionnaire des tables

### 3.1 Gouvernance technique & configuration

#### `schema_migrations`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `version` | TEXT | PK | Numéro de migration (ex. `001_init`) |
| `applied_at` | TEXT | NOT NULL | Date d'application UTC |
| `checksum` | TEXT | NOT NULL | Empreinte SHA-256 du fichier de migration |

#### `app_settings`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `key` | TEXT | PK | Clé de paramètre (ex. `timezone`, `approval_ttl_hours`, `max_upload_mb`) |
| `value_json` | TEXT | NOT NULL | Valeur JSON validée |
| `updated_at` | TEXT | NOT NULL | Dernière mise à jour UTC |

#### `ai_provider_configs`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `name` | TEXT | NOT NULL | Libellé utilisateur (ex. « Modèle local », « Fournisseur principal ») |
| `provider_type` | TEXT | NOT NULL | Enum : `openrouter`, `openai_compatible`, `gemini`, `anthropic`, `ollama_local` |
| `model_name` | TEXT | NOT NULL | Identifiant du modèle |
| `base_url` | TEXT | NULL | Endpoint personnalisé (strictement validé HTTPS ou loopback) |
| `api_key_ref` | TEXT | NULL | Référence symbolique vers `SecretStore` (jamais la clé brute) |
| `max_tokens_per_mission` | INTEGER | NOT NULL | Plafond par mission |
| `max_output_tokens` | INTEGER | NOT NULL | Plafond de sortie par appel |
| `daily_budget_usd` | REAL | NOT NULL | Budget journalier maximal estimé (0 si local gratuit) |
| `daily_token_limit` | INTEGER | NOT NULL | Plafond journalier de jetons |
| `timeout_seconds` | INTEGER | NOT NULL | Timeout réseau par appel |
| `max_retries` | INTEGER | NOT NULL | Nombre maximal de nouvelles tentatives |
| `allow_external_context` | INTEGER | NOT NULL | `0`/`1` — autorise l'envoi d'extraits Gmail/docs vers un cloud |
| `is_active` | INTEGER | NOT NULL | `0`/`1` (un seul fournisseur actif à la fois) |
| `created_at` | TEXT | NOT NULL | UTC |
| `updated_at` | TEXT | NOT NULL | UTC |

#### `google_accounts`
> **Règle MVP** : index unique partiel garantissant au maximum **1 compte actif** (`is_active = 1`).

| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `email_address` | TEXT | NOT NULL | Adresse Google affichée |
| `status` | TEXT | NOT NULL | Enum : `connected`, `reconnect_required`, `revoked`, `error` |
| `granted_scopes_json` | TEXT | NOT NULL | Scopes réellement accordés (doit être un sous-ensemble strict de `gmail.readonly`, `calendar.readonly`, `openid`, `email`) |
| `token_secret_ref` | TEXT | NOT NULL | Référence vers le coffre de secrets local |
| `is_active` | INTEGER | NOT NULL | `1` (contrainte unique sur `is_active = 1`) |
| `connected_at` | TEXT | NOT NULL | Date de connexion UTC |
| `last_sync_check_at` | TEXT | NULL | Dernier contrôle de validité UTC |
| `last_error_code` | TEXT | NULL | Code d'erreur non sensible |

---

### 3.2 Conversations, missions et orchestrateur

#### `conversations`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `title` | TEXT | NOT NULL | Titre court |
| `is_archived` | INTEGER | NOT NULL | `0`/`1` |
| `created_at` | TEXT | NOT NULL | UTC |
| `updated_at` | TEXT | NOT NULL | UTC |

#### `messages`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `conversation_id` | TEXT | FK → `conversations(id)` ON DELETE CASCADE | Conversation parente |
| `mission_id` | TEXT | FK → `missions(id)` NULL | Mission associée |
| `role` | TEXT | NOT NULL | Enum : `user`, `assistant`, `system_notice` |
| `content` | TEXT | NOT NULL | Texte du message |
| `citations_json` | TEXT | NOT NULL | Liste structurée des sources citées (`type`, `id`, `label`) |
| `created_at` | TEXT | NOT NULL | UTC |

#### `missions`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `conversation_id` | TEXT | FK → `conversations(id)` NULL | Conversation source (null si briefing ou tâche interne) |
| `kind` | TEXT | NOT NULL | Enum : `chat`, `daily_briefing`, `document_analysis`, `email_digest`, `calendar_query` |
| `status` | TEXT | NOT NULL | Enum : `queued`, `running`, `awaiting_approval`, `completed`, `failed`, `cancelled`, `budget_exceeded`, `expired` |
| `user_prompt` | TEXT | NOT NULL | Demande initiale |
| `plan_json` | TEXT | NULL | Plan structuré borné |
| `result_summary` | TEXT | NULL | Résumé final |
| `error_code` | TEXT | NULL | Code d'erreur normalisé |
| `step_count` | INTEGER | NOT NULL DEFAULT 0 | Nombre d'étapes consommées |
| `max_steps` | INTEGER | NOT NULL | Limite stricte anti-boucle |
| `total_input_tokens` | INTEGER | NOT NULL DEFAULT 0 | Jetons d'entrée cumulés |
| `total_output_tokens` | INTEGER | NOT NULL DEFAULT 0 | Jetons de sortie cumulés |
| `estimated_cost_usd` | REAL | NOT NULL DEFAULT 0 | Coût estimé cumulé |
| `started_at` | TEXT | NULL | Début UTC |
| `finished_at` | TEXT | NULL | Fin UTC |
| `created_at` | TEXT | NOT NULL | UTC |

#### `mission_steps`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `mission_id` | TEXT | FK → `missions(id)` ON DELETE CASCADE | Mission parente |
| `step_index` | INTEGER | NOT NULL | Numéro d'étape (UNIQUE avec `mission_id`) |
| `agent_name` | TEXT | NOT NULL | Agent ou composant exécuté |
| `phase` | TEXT | NOT NULL | Enum : `plan`, `read_tool`, `llm_reasoning`, `proposal`, `wait_approval`, `execute_approved`, `finalize` |
| `status` | TEXT | NOT NULL | Enum : `started`, `completed`, `blocked`, `failed` |
| `input_summary` | TEXT | NULL | Résumé expurgé (sans secrets ni données massives) |
| `output_summary` | TEXT | NULL | Résumé expurgé |
| `duration_ms` | INTEGER | NULL | Durée |
| `created_at` | TEXT | NOT NULL | UTC |

#### `tool_executions`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `mission_id` | TEXT | FK → `missions(id)` NULL | Mission associée |
| `step_id` | TEXT | FK → `mission_steps(id)` NULL | Étape associée |
| `approval_request_id` | TEXT | FK → `approval_requests(id)` NULL | Validation humaine ayant autorisé l'exécution (si applicable) |
| `tool_name` | TEXT | NOT NULL | Nom du connecteur/outil |
| `required_permission` | TEXT | NOT NULL | Capacité requise (ex. `gmail.read`, `task.create_from_ai`) |
| `permission_decision` | TEXT | NOT NULL | Enum : `allowed`, `denied` |
| `denial_reason` | TEXT | NULL | Motif de refus backend |
| `idempotency_key` | TEXT | UNIQUE NULL | Garantit la non-double exécution |
| `status` | TEXT | NOT NULL | Enum : `success`, `failed`, `blocked` |
| `latency_ms` | INTEGER | NULL | Latence |
| `created_at` | TEXT | NOT NULL | UTC |

#### `ai_usage_logs`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `mission_id` | TEXT | FK → `missions(id)` NULL | Mission liée |
| `provider_config_id` | TEXT | FK → `ai_provider_configs(id)` | Configuration utilisée |
| `model_name` | TEXT | NOT NULL | Modèle invoqué |
| `input_tokens` | INTEGER | NOT NULL | Jetons envoyés |
| `output_tokens` | INTEGER | NOT NULL | Jetons reçus |
| `estimated_cost_usd` | REAL | NOT NULL | Coût estimé selon table tarifaire locale |
| `status` | TEXT | NOT NULL | Enum : `success`, `timeout`, `rate_limited`, `error`, `blocked_budget` |
| `created_at` | TEXT | NOT NULL | UTC |

---

### 3.3 Validation humaine (Human-in-the-Loop)

#### `approval_requests`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `mission_id` | TEXT | FK → `missions(id)` ON DELETE CASCADE | Mission en pause |
| `action_type` | TEXT | NOT NULL | Capacité ciblée (ex. `task.create_from_ai`, `reminder.create_from_ai`, `document.tag_from_ai`) |
| `title` | TEXT | NOT NULL | Résumé clair pour l'utilisateur |
| `rationale` | TEXT | NOT NULL | Justification proposée par l'IA |
| `source_refs_json` | TEXT | NOT NULL | Références sources (email/event/doc) |
| `payload_json` | TEXT | NOT NULL | Paramètres exacts proposés |
| `payload_sha256` | TEXT | NOT NULL | Empreinte du payload figé (protection altération) |
| `risk_level` | TEXT | NOT NULL | Enum : `low`, `medium`, `high` |
| `status` | TEXT | NOT NULL | Enum : `pending`, `approved`, `approved_modified`, `rejected`, `expired`, `executed`, `execution_failed` |
| `modified_payload_json` | TEXT | NULL | Payload édité par l'utilisateur si `approved_modified` |
| `decision_note` | TEXT | NULL | Commentaire utilisateur |
| `idempotency_key` | TEXT | UNIQUE NOT NULL | Clé consommable une seule fois |
| `expires_at` | TEXT | NOT NULL | Expiration UTC (défaut : +24 h) |
| `decided_at` | TEXT | NULL | Date de décision UTC |
| `executed_at` | TEXT | NULL | Date d'exécution effective UTC |
| `created_at` | TEXT | NOT NULL | UTC |

---

### 3.4 Tâches, rappels, notifications et organisation quotidienne

#### `tasks`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `title` | TEXT | NOT NULL | Titre court |
| `description` | TEXT | NULL | Détails |
| `status` | TEXT | NOT NULL | Enum : `todo`, `in_progress`, `done`, `archived`, `cancelled` |
| `priority` | TEXT | NOT NULL | Enum : `low`, `medium`, `high`, `urgent` |
| `due_at` | TEXT | NULL | Échéance UTC optionnelle |
| `tags_json` | TEXT | NOT NULL DEFAULT `'[]'` | Liste de tags |
| `origin` | TEXT | NOT NULL | Enum : `manual`, `ai_approved` |
| `source_approval_id` | TEXT | FK → `approval_requests(id)` NULL | Traçabilité si issue de l'IA |
| `completed_at` | TEXT | NULL | Date de complétion UTC |
| `created_at` | TEXT | NOT NULL | UTC |
| `updated_at` | TEXT | NOT NULL | UTC |

#### `reminders`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `task_id` | TEXT | FK → `tasks(id)` ON DELETE SET NULL | Tâche liée optionnelle |
| `title` | TEXT | NOT NULL | Message du rappel |
| `notes` | TEXT | NULL | Précisions |
| `trigger_at_utc` | TEXT | NOT NULL | Date/heure exacte de déclenchement UTC |
| `user_timezone` | TEXT | NOT NULL | Fuseau horaire IANA de référence |
| `status` | TEXT | NOT NULL | Enum : `scheduled`, `due`, `missed`, `notified`, `snoozed`, `acknowledged`, `cancelled` |
| `snooze_count` | INTEGER | NOT NULL DEFAULT 0 | Nombre de reports |
| `origin` | TEXT | NOT NULL | Enum : `manual`, `ai_approved` |
| `source_approval_id` | TEXT | FK → `approval_requests(id)` NULL | Traçabilité si issue de l'IA |
| `last_notified_at` | TEXT | NULL | Dernière notification émise UTC |
| `acknowledged_at` | TEXT | NULL | Acquittement utilisateur UTC |
| `created_at` | TEXT | NOT NULL | UTC |
| `updated_at` | TEXT | NOT NULL | UTC |

#### `notifications`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `kind` | TEXT | NOT NULL | Enum : `reminder_due`, `reminder_missed`, `approval_pending`, `mission_completed`, `mission_failed`, `connector_warning`, `budget_warning` |
| `title` | TEXT | NOT NULL | Titre |
| `body` | TEXT | NOT NULL | Message |
| `reference_type` | TEXT | NULL | `reminder`, `approval_request`, `mission`, `google_account` |
| `reference_id` | TEXT | NULL | Identifiant de l'entité liée |
| `idempotency_key` | TEXT | UNIQUE NOT NULL | Empêche toute double notification |
| `os_delivery_status` | TEXT | NOT NULL | Enum : `pending`, `sent`, `skipped`, `failed` |
| `is_read` | INTEGER | NOT NULL DEFAULT 0 | `0`/`1` |
| `read_at` | TEXT | NULL | UTC |
| `created_at` | TEXT | NOT NULL | UTC |

#### `daily_briefings`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `briefing_date` | TEXT | NOT NULL | Date locale `YYYY-MM-DD` |
| `timezone` | TEXT | NOT NULL | Fuseau horaire IANA |
| `mission_id` | TEXT | FK → `missions(id)` NULL | Mission ayant généré le briefing |
| `factual_snapshot_json` | TEXT | NOT NULL | Données factuelles agrégées (tâches, rappels, agenda, emails) |
| `ai_summary` | TEXT | NULL | Synthèse IA (null si généré en mode dégradé sans IA) |
| `generated_at` | TEXT | NOT NULL | UTC |

---

### 3.5 Gestion documentaire

#### `documents`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `original_filename` | TEXT | NOT NULL | Nom d'affichage (assaini, jamais utilisé comme chemin disque) |
| `stored_relpath` | TEXT | NOT NULL UNIQUE | Chemin relatif opaque `<uuid>.<ext>` |
| `mime_type` | TEXT | NOT NULL | Type MIME réel détecté |
| `size_bytes` | INTEGER | NOT NULL | Taille en octets |
| `sha256` | TEXT | NOT NULL UNIQUE | Empreinte pour détection de doublons |
| `extraction_status` | TEXT | NOT NULL | Enum : `pending`, `extracted`, `extraction_empty`, `failed` |
| `extraction_error` | TEXT | NULL | Erreur éventuelle sans chemin sensible |
| `title` | TEXT | NULL | Titre extrait ou renseigné |
| `summary` | TEXT | NULL | Résumé IA optionnel |
| `tags_json` | TEXT | NOT NULL DEFAULT `'[]'` | Tags |
| `source_kind` | TEXT | NOT NULL | Enum : `local_upload`, `gmail_attachment_manual` |
| `imported_at` | TEXT | NOT NULL | UTC |
| `updated_at` | TEXT | NOT NULL | UTC |

#### `document_chunks`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `document_id` | TEXT | FK → `documents(id)` ON DELETE CASCADE | Document parent |
| `chunk_index` | INTEGER | NOT NULL | Ordre du segment (UNIQUE avec `document_id`) |
| `page_number` | INTEGER | NULL | Page source (si PDF) |
| `content` | TEXT | NOT NULL | Texte extrait |
| `token_estimate` | INTEGER | NOT NULL | Estimation pour contrôle du contexte IA |

#### `document_chunks_fts` (table virtuelle SQLite FTS5)
- Index plein texte synchronisé par triggers ou couche repository sur `document_chunks.content` et `documents.title`/`tags_json`.

#### `entity_links`
Permet de relier proprement les objets entre eux (ex. une tâche liée à un email Gmail ID, un événement Calendar ID ou un document local) sans dupliquer de données externes massives.

| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `from_type` | TEXT | NOT NULL | `task`, `reminder`, `mission` |
| `from_id` | TEXT | NOT NULL | UUID local |
| `to_type` | TEXT | NOT NULL | `gmail_message`, `calendar_event`, `document`, `task` |
| `to_id` | TEXT | NOT NULL | Identifiant local ou externe |
| `display_label` | TEXT | NULL | Libellé court d'affichage |
| `created_at` | TEXT | NOT NULL | UTC |

---

### 3.6 Journal d'audit transverse

#### `audit_events`
| Colonne | Type | Contraintes | Description |
|---------|------|-------------|-------------|
| `id` | TEXT | PK | UUID |
| `actor` | TEXT | NOT NULL | Enum : `user`, `orchestrator`, `reminder_worker`, `backend_policy`, `system` |
| `event_type` | TEXT | NOT NULL | Ex. `approval.granted`, `permission.denied`, `google.connected`, `backup.created` |
| `target_type` | TEXT | NULL | Entité concernée |
| `target_id` | TEXT | NULL | Identifiant |
| `metadata_json` | TEXT | NOT NULL | Métadonnées expurgées (aucun secret) |
| `created_at` | TEXT | NOT NULL | UTC |

---

## 4. Index recommandés

- `idx_reminders_due` sur `reminders(status, trigger_at_utc)` — critique pour le worker de rappels.
- `idx_tasks_status_due` sur `tasks(status, due_at)`.
- `idx_approvals_status_exp` sur `approval_requests(status, expires_at)`.
- `idx_missions_status_created` sur `missions(status, created_at DESC)`.
- `idx_ai_usage_created` sur `ai_usage_logs(created_at)` — calcul rapide du budget journalier.
- `idx_notifications_unread` sur `notifications(is_read, created_at DESC)`.
- `idx_google_single_active` : `UNIQUE INDEX` partiel sur `google_accounts(is_active) WHERE is_active = 1`.
- `idx_ai_provider_single_active` : `UNIQUE INDEX` partiel sur `ai_provider_configs(is_active) WHERE is_active = 1`.

---

## 5. Politique de rétention et suppression

- **Cache de données Google** : dans le MVP, AdminIA ne réplique **pas** l'intégralité de la boîte Gmail ou de l'agenda en local. Seuls les identifiants sources, libellés courts (liens/citations) et instantanés de briefing sont conservés.
- **Purge manuelle** : l'utilisateur doit pouvoir supprimer un document (suppression SQLite + suppression physique sécurisée du fichier UUID) et archiver/purger d'anciennes conversations ou journaux d'usage selon ses préférences.
- **Exclusion des sauvegardes** : `ai_provider_configs` est sauvegardée (référence symbolique uniquement), mais les secrets du `SecretStore` ne figurent jamais dans les sauvegardes SQLite.
