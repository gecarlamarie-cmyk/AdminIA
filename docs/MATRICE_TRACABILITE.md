# Matrice de traçabilité — AdminIA (MVP)

> **Statut du document** : Figé (`J0`) — `L1` validé avec réserves (`L1.8.1`), **`L2 — VALIDÉE AVEC RÉSERVES`** (`L2.6.2` — `R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`)
> **Version** : 1.5.0
> **Date** : 29 décembre 2026
> **État du développement** : Socle `L1` validé (`T-01`–`T-03`, `T-24`, `T-25`, `R3` reporté au `.deb`) ; lot `L2` validé avec réserves (`T-04`, `T-06`–`T-10` : **PASS**, `101/101` pytest locaux `88 %` en `L2.6.1`, confirmés par CI GitHub Actions Run `#5` / `52575904237` en `L2.6.2` ; `L2-R2`, `R1`, `R3` et FK `source_approval_id` ouvertes) ; **`L3 — NON DÉMARRÉE`**

---

## 1. Traçabilité des exigences fonctionnelles (EF)

| ID | Exigence fonctionnelle | Composant responsable | Données concernées (SQLite / local) | Permissions requises | Tests nécessaires | Jalon |
|----|----------------------|----------------------|--------------------------------------|---------------------|-------------------|-------|
| **EF-01** | Interface conversationnelle | `api/chat.py`, frontend React 19 / Vite / TS (`H-01` validée) | `conversations`, `messages`, `missions` | Authentification session locale | `T-11`, `T-24` | J4, J6 |
| **EF-02** | Orchestrateur central | `orchestrator/engine.py`, `router.py`, `tool_registry.py` | `missions`, `mission_steps`, `tool_executions`, `audit_events` | `core/permissions.py` (allowlist dynamique) | `T-12`, `T-14`, `T-23` | J4 |
| **EF-03** | Gestion des tâches | `services/task_service.py`, `api/tasks.py` | `tasks`, `entity_links`, `audit_events` | `task.read`, `task.write_manual` (ou `task.create_from_ai` via validation) | `T-04`, `T-15` | J2 |
| **EF-04** | Moteur interne de rappels (indépendant IA) | `services/reminder_service.py`, `reminder_worker.py` | `reminders`, `notifications`, `audit_events` | `reminder.read`, `reminder.write_manual` (ou `reminder.create_from_ai` via validation) | `T-06`, `T-07`, `T-08`, `T-09` | J2 |
| **EF-05** | Notifications locales | `services/notification_service.py`, `connectors/notifications/` | `notifications` | `notification.read`, `notification.write` (interne + OS optionnel sans shell) | `T-09`, `T-10` | J2 |
| **EF-06** | Agent Gmail en lecture seule | `orchestrator/agents/gmail_agent.py`, `connectors/gmail_connector.py`, `google_oauth.py` | `google_accounts`, `SecretStore`, `tool_executions` | `gmail.read` (scope `gmail.readonly` strict) | `T-20`, `T-21`, `T-22`, `T-23` | J5 |
| **EF-07** | Agent Google Calendar en lecture seule | `orchestrator/agents/calendar_agent.py`, `connectors/calendar_connector.py`, `google_oauth.py` | `google_accounts`, `SecretStore`, `tool_executions` | `calendar.read` (scope `calendar.readonly` strict) | `T-20`, `T-21`, `T-22`, `T-23` | J5 |
| **EF-08** | Organisation quotidienne (Briefing) | `services/briefing_service.py`, `orchestrator/agents/briefing_agent.py` | `daily_briefings`, `tasks`, `reminders`, `documents` | `task.read`, `reminder.read`, `document.read` (+ `gmail.read`, `calendar.read` si liés) | `T-05` | J6 |
| **EF-09** | Importation et analyse documentaire | `services/document_service.py`, `orchestrator/agents/document_agent.py` | `documents`, `document_chunks`, `document_chunks_fts`, `documents/` (disque) | `document.import_manual`, `document.read` (+ `document.tag_from_ai` via validation) | `T-18`, `T-19`, `T-23`, `T-26` | J3, J4 |
| **EF-10** | Validation humaine (Human-in-the-Loop) | `services/approval_service.py`, `api/approvals.py` | `approval_requests`, `missions`, `tool_executions`, `audit_events` | Décision humaine + revérification `core/permissions.py` | `T-15`, `T-16`, `T-17` | J4 |
| **EF-11** | Historique des missions et exécutions | `api/history.py`, `repositories/`, `audit_events` | `missions`, `mission_steps`, `tool_executions`, `approval_requests`, `ai_usage_logs`, `audit_events` | Lecture locale session | `T-17`, `T-25` | J1, J4 |
| **EF-12** | Configuration du fournisseur IA | `api/settings.py`, `core/budget.py`, `connectors/llm/` | `ai_provider_configs`, `ai_usage_logs`, `SecretStore` | Session locale + validation SSRF `base_url` | `T-13`, `T-14`, `T-25`, `T-26` | J4 |

---

## 2. Traçabilité des exigences non fonctionnelles (ENF)

| ID | Exigence | Composant responsable | Données concernées | Mesures / Contrôles | Tests | Jalon |
|----|----------|----------------------|---------------------|--------------------|-------|-------|
| **ENF-01** | Confidentialité & localité (`127.0.0.1`) | `main.py`, `core/security.py` | Flux réseau locaux | Bind loopback, CORS strict, Host check, zéro télémétrie | `T-24`, `T-26` | J1 |
| **ENF-02** | Sécurité & séparation des 4 niveaux | `core/permissions.py`, `approval_service.py`, `sanitizer.py` | `approval_requests`, `tool_executions`, `audit_events` | Allowlist fail-closed, hash payload, sanitisation | `T-16`, `T-20`, `T-23`, `T-25` | J1, J4, J5 |
| **ENF-03** | Fiabilité SQLite | `db/connection.py`, `db/migrations/` | `adminia.db`, `schema_migrations` | WAL, `foreign_keys = ON`, verrou processus | `T-01`, `T-03` | J1 |
| **ENF-04** | Résilience & mode hors ligne | `reminder_worker.py`, connecteurs HTTP | `reminders`, `notifications` | Indépendance IA, timeouts, backoff borné | `T-06`, `T-10`, `T-22` | J2, J5 |
| **ENF-05** | Maîtrise des coûts IA | `core/budget.py` | `ai_usage_logs`, `ai_provider_configs` | Estimation pré-appel, blocage dur, retries bornés | `T-14` | J4 |
| **ENF-06** | Sauvegarde & portabilité | `services/backup_service.py` | `adminia.db`, `documents/`, `backups/` | API `sqlite3.backup()`, manifeste SHA-256, secrets exclus | `T-02` | J1, J7 |
| **ENF-07** | Maintenabilité | Architecture modulaire, Pydantic, tests | Ensemble du code | Contrats typés, interfaces connecteurs | Suite complète `T-01..T-26` | J1..J7 |
| **ENF-08** | Performance locale | Index SQLite, FTS5, async FastAPI | Tables indexées + FTS5 | Appels externes non bloquants, pagination bornée | Benchmarks manuels J7 | J1, J3, J7 |
| **ENF-09** | Observabilité locale | `core/logging.py` | `logs/` (JSON rotatifs) | Redaction automatique des secrets | `T-25` | J1 |
| **ENF-10** | Compatibilité OS | `config.py` (`platformdirs`), `NotificationChannel` | Chemins utilisateur OS | Abstraction chemins/secrets/notifications | Recette OS cible | J1, J7 |

---

## 3. Contrôle de couverture des exclusions du MVP (EX)

| ID | Exclusion | Mécanisme garantissant le respect | Vérification |
|----|-----------|----------------------------------|--------------|
| **EX-01** | Envoi automatique d'emails | Absent de `EmailReadConnector`, scope `gmail.readonly`, blocage `core/permissions.py` | `T-20`, `T-23` |
| **EX-02** | Modification/suppression Calendar | Absent de `CalendarReadConnector`, scope `calendar.readonly`, blocage `core/permissions.py` | `T-20`, `T-23` |
| **EX-03** | Agents autonomes sans supervision | Toutes les écritures initiées par IA passent par `approval_requests` | `T-15`, `T-16` |
| **EX-04** | Multi-comptes Google | Index unique partiel `google_accounts(is_active) WHERE is_active = 1` | `T-21` |
| **EX-05** | Automatisations financières | Aucun connecteur financier ; permission `finance.execute` interdite | `T-20`, `T-23` |
| **EX-06** | Hébergement public | Bind `127.0.0.1` uniquement, CORS/Host locaux stricts | `T-24` |

---

## 4. Suivi de vérification `L2` et état des réserves (`L2.6.2`)

| Élément | Source de preuve | Statut | Détails vérifiables |
|---|---|---|---|
| `L2-R1` — Suite `pytest` backend complète (`T-01`–`T-04`, `T-06`–`T-10`, `T-24`, `T-25`) | Exécution locale `L2.6.1` (29/12/2026) | **LEVÉE** | `101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`, couverture `88 %` (`backend/.venv` reconstruit). |
| `R5` — CI distante GitHub Actions | CI distante GitHub (`L2.6.2`, non exécutée localement) | **`LEVÉE`** | **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`** — branche `main` (https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3), workflow `CI`, Run `#5`, Run ID `52575904237` (`success`, https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237) : Backend `101 passed / 0 failed / 0 skipped / 4 warnings`, Frontend `bun run lint` & `bun run build` PASS. |
| `L2-R2` — Test réel Linux `notify-send` | Hors conteneur headless | **REPORTÉE** | À vérifier sur environnement Linux graphique réel avec données synthétiques. |
| `R1` (`D1`) — Dépôt public | Décision propriétaire | **ACCEPTÉE** | Dépôt public maintenu temporairement ; à réexaminer selon la stratégie de confidentialité. |
| `R3` (`D5`) — Test réel Keyring Linux | Hors conteneur headless | **REPORTÉE** | À exécuter lors du packaging `.deb` (`backend/README.md`). |
| FK `source_approval_id` | Décision `L2.0` | **REPORTÉE À `L4`** | Contrainte FK vers `approval_requests(id)` à ajouter en `L4` (stratégie d'intégrité documentée). |
