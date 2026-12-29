# CHANGELOG — AdminIA

Toutes les évolutions notables du projet sont consignées ici par ordre chronologique inverse.

---

## [Non publié] — 2026-12-29

### Modifié
- **`L2.6.2` — Clôture documentaire de `L2` et levée de la réserve `R5`** *(verdict : **`L2 — VALIDÉE AVEC RÉSERVES`**, **`L3 — NON DÉMARRÉE`** ; clôture exclusivement documentaire — aucun code, test, migration, dépendance ou workflow CI modifié)* :
  - **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`** (branche `main`, message `fix(backend): resolve pytest L2-R1 reserves and apply target fixes`, 29 décembre 2026, https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3).
  - Preuves **CI GitHub Actions distante** *(non exécutées localement)* : Workflow `CI`, Run `#5`, Run ID `52575904237`, `success` (https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237) — Backend `Backend FastAPI (pytest)` : `SUCCESS` (`101 passed`, `0` échec, `0` ignoré, `4 warnings`) ; Frontend `Frontend React/Vite (typecheck & build)` : `SUCCESS` (`bun run lint` PASS, `bun run build` PASS).
  - Réserves conservées ouvertes : `L2-R2` (`notify-send` Linux réel), `R1` (`D1`, dépôt public), `R3` (`D5`, Keyring Linux au `.deb`), FK `source_approval_id` (reportée à `L4`).
  - Mise à jour de `docs/rapports/RECETTE_L2.md`, `docs/09_ROADMAP.md`, `docs/MATRICE_TRACABILITE.md`, `CONTEXT.md`, `CHANGELOG.md`, `README.md`, `docs/01_CAHIER_DES_CHARGES.md` et notes de clôture sur `docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md` / `docs/rapports/RECETTE_L1.8.md`.

### Corrigé
- **`L2.6.1` — Levée de la réserve `pytest` `L2-R1` et correctifs ciblés** *(verdict historique : `L2 ACCEPTÉE AVEC RÉSERVES` — CI distante `R5` levée ultérieurement en `L2.6.2`)* :
  - **`backend/app/services/task_service.py`** : effacement de `completed_at` lors de toute réouverture vers un statut autre que `done`/`archived` (correction `done -> archived -> todo`) et validation des `null` explicites (`title`, `priority`, `tags`) avant l'ouverture de transaction SQLite (évite `TaskNotFoundError` au lieu de `TaskValidationError`).
  - **`backend/tests/test_notifications.py`** : alignement de l'assertion `sanitize_os_text("a\x00b\rc\nd", max_length=10)` sur `"ab\nc\nd"` (normalisation intentionnelle `\r` → `\n`) et ajout d'un cas `\r\n`.
  - **Vérifications réelles (`backend/.venv` reconstruit)** : **`101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`**, couverture **`88 %`** (`3551` instructions, `416` manquantes), `bun`/`npm` `lint` + `build` PASS (`583 ms`). Mise à jour de `docs/rapports/RECETTE_L2.md`, `docs/09_ROADMAP.md`, `docs/MATRICE_TRACABILITE.md`, `CONTEXT.md`.

---

## [Non publié] — 2026-12-27

### Ajouté
- **`L2.6` — Recette finale `L2` et clôture documentaire** *(validé par le propriétaire avant `L2.6.1`)* :
  - Création de `docs/rapports/RECETTE_L2.md` consolidant `L2.0`–`L2.5`, les vérifications exécutées (`60` fichiers `.py` compilés, `0` import interdit, `0` fuite `title`/`body`/`notes` dans les logs, fumée bout-en-bout SQLite `3.40.1`/`asyncio`/`zoneinfo` PASS, `npm run lint && npm run build` PASS en `396 ms`), l'inventaire réel des `18` nouveaux tests `L2` (`101` attendus au total) et les réserves résiduelles (`L2-R1`, `L2-R2`, `R1`, `R3`, `R5`, FK `source_approval_id` reportée à `L4`).
  - Alignement documentaire (`docs/09_ROADMAP.md`, `docs/MATRICE_TRACABILITE.md`, `CONTEXT.md`, `CHANGELOG.md`). Aucun code métier modifié, aucun commit/push.
- **`L2.5` — Routes API locales (`/api/v1/tasks`, `/api/v1/reminders`, `/api/v1/notifications`)** *(validé par le propriétaire le 27/12/2026)* :
  - **Gestion d'erreurs & dépendances (`backend/app/api/errors.py`)** : traduction explicite vers HTTP `403`/`404`/`409`/`422`/`503` sans fuite interne de stack trace ou de contenu personnel.
  - **Routers FastAPI (`backend/app/api/{tasks,reminders,notifications}.py`)** : 22 routes REST locales (CRUD tâches + transitions, CRUD rappels + `snooze`/`acknowledge`/`cancel`, liste/détail/compteur non lu/`read`/`read-all` notifications), validation stricte via `Query(...)` et schémas `extra="forbid"`, `human_approved=False` forcé sur `POST` (anti-escalade `ai_approved` → `403`), routes statiques `/unread-count` et `/read-all` déclarées avant `/{notification_id}`.
  - **Câblage `lifespan` (`backend/app/main.py`)** : instanciation de `TaskService` et `ReminderService` sur `application.state` et inclusion des trois routers sous les middlewares `LocalOnly` / `HostValidation` / `StrictCORS` / `SecurityHeaders`.
  - **Tests & configuration (`backend/tests/test_api_l2.py`, `test_health_and_lifespan.py`, `backend/pyproject.toml`)** : 4 tests d'intégration HTTP (`403`/`404`/`409`/`422`/`503`, `Host`/`CORS`, DST, idempotence, permissions *fail-closed*) ; déclaration des marqueurs `T04` et `T06`–`T10` dans `pyproject.toml` pour compatibilité `--strict-markers`. *(Note : `backend/.venv` absent — `py_compile` et contrôles statiques AST/sécurité PASS ; suite `pytest` complète de `101` tests attendus à relancer dans `backend/.venv` ou CI).*
- **`L2.4` — Service de notifications locales et adaptateur Linux desktop optionnel (`T-09`, `T-10`, `ADR-013` / `H-02`)** *(validé par le propriétaire le 27/12/2026)* :
  - **Permissions (`backend/app/core/permissions.py`)** : ajout de `NOTIFICATION_READ` et `NOTIFICATION_WRITE` en refus par défaut (*fail-closed*).
  - **Connecteurs (`backend/app/connectors/notifications/`)** : protocole `NotificationDeliveryAdapter` + `NoopNotificationAdapter` (`base.py`) et `LinuxDesktopNotificationAdapter` (`linux_desktop.py`) utilisant exclusivement `asyncio.create_subprocess_exec` (`shell=False`), séparateur `--`, nettoyage des caractères de contrôle, troncature (`120`/`500`), timeout borné (`3.0 s`) avec `proc.kill()`, repli `skipped`/`failed` non bloquant et absence de `title`/`body` dans les logs.
  - **Repository (`backend/app/repositories/notification_repository.py`)** : insertion idempotente (`INSERT OR IGNORE`), lecture/filtrage/comptage (exploitant `idx_notifications_unread`), `mark_notification_read` idempotent (préservation de `read_at`), `mark_all_notifications_read`, `update_os_delivery_status`.
  - **Schémas Pydantic v2 (`backend/app/schemas/notifications.py`)** : `NotificationFilter`, `NotificationRead`, `NotificationListResponse` (`extra="forbid"`, `frozen=True`).
  - **Service & lifespan (`backend/app/services/notification_service.py`, `backend/app/main.py`)** : `NotificationService` (CRUD lecture/acquittement, audit minimal sans données sensibles, `dispatch_os_delivery` post-commit thread-safe via `asyncio.to_thread`, anti-rafale `max_os_per_batch=1`), câblé sur `ReminderWorker` dans le `lifespan` FastAPI.
  - **Tests (`backend/tests/test_notifications.py`)** : 3 tests (`T-09`, `T-10`). *(Note : `backend/.venv` absent — `py_compile` sur 10 fichiers et vérifications réelles Python `3.11.2`/`asyncio`/SQLite `3.40.1` PASS ; suite `pytest` complète de `97` tests attendus à relancer dans `backend/.venv` ou CI).*
- **`L2.3` — Moteur interne de rappels ponctuels (`T-06`, `T-07`, `T-08`)** *(validé par le propriétaire le 27/12/2026)* :
  - **Horloge et fuseaux (`backend/app/core/clock.py`)** : protocole `Clock`, `SystemClock`, `validate_timezone`, `local_to_utc_iso` (rejet strict des heures DST inexistantes et des heures ambiguës par défaut, option `fold=0`), `utc_to_local_iso`.
  - **Repository (`backend/app/repositories/reminder_repository.py`)** : CRUD paramétré sur `reminders`, `list_due_candidates` (index `idx_reminders_due` + reprise `last_notified_at IS NULL`), `claim_due_reminder` conditionnel.
  - **Schémas Pydantic v2 (`backend/app/schemas/reminders.py`)** : `ReminderCreate`, `ReminderUpdate`, `ReminderSnooze`, `ReminderFilter`, `ReminderRead`, `ReminderListResponse` (`extra="forbid"`, validation IANA et invariants `origin`/`source_approval_id`).
  - **Service métier (`backend/app/services/reminder_service.py`)** : `ReminderService` (CRUD, `snooze` futur avec incrément `snooze_count`, `acknowledge` idempotent, `cancel`, `PermissionPolicy` *fail-closed*, audit expurgé).
  - **Worker asynchrone (`backend/app/services/reminder_worker.py`)** : `ReminderWorker` (`asyncio` natif, `ADR-012`), thread-safe (connexion éphémère par cycle via `asyncio.to_thread`), `BEGIN IMMEDIATE`, idempotence `reminder:{id}:{trigger_at_utc}`, hook post-commit prêt pour `L2.4`, intégré au `lifespan` FastAPI (`backend/app/main.py`).
  - **Tests (`backend/tests/test_reminders.py` + `test_health_and_lifespan.py`)** : 4 tests (`T-06`, `T-07`, `T-08`, concurrence, reprise crash, cycle de vie `start`/`stop`). *(Note : `backend/.venv` absent — `py_compile` et vérifications réelles `asyncio`/`zoneinfo`/SQLite 3.40.1 PASS ; `pytest` complet à relancer dans `backend/.venv` ou CI).*
- **`L2.2` — Service de tâches déterministe (`T-04`)** *(validé par le propriétaire le 27/12/2026)* :
  - **Utilitaires UTC (`backend/app/core/time_utils.py`)** : `utc_now`, `format_utc_iso`, `parse_utc_iso`, `normalize_utc_iso` (format canonique `YYYY-MM-DDTHH:MM:SSZ`, refus des dates naïves).
  - **Repositories paramétrés (`backend/app/repositories/`)** : `audit_repository.py` (append-only réutilisant `audit_events` de `002`) et `task_repository.py` (CRUD SQLite paramétré, filtre exact `json_each` sur `tags_json`, échappement `LIKE`, tri déterministe, pagination, garde optimiste `expected_status`).
  - **Schémas Pydantic v2 (`backend/app/schemas/tasks.py`)** : `TaskCreate`, `TaskUpdate`, `TaskStatusChange`, `TaskFilter`, `TaskRead`, `TaskListResponse` (`extra="forbid"`, normalisation/déduplication des tags, invariant `origin`/`source_approval_id`).
  - **Service métier (`backend/app/services/task_service.py`)** : `TaskService` (CRUD, machine d'états explicite, `completed_at` renseigné sur `done`, préservé sur `done -> archived` et effacé à la réouverture, contrôle `PermissionPolicy` *fail-closed* y compris `TASK_CREATE_FROM_AI`, audit append-only sans contenu sensible et logs redactés).
  - **Tests (`backend/tests/test_tasks.py`)** : 4 tests `@pytest.mark.T04` (CRUD + `ON DELETE SET NULL`, filtres/échappement/tri/pagination, machine d'états, validation/permissions/audit).
- **`L2.1` — Modèle de données et migrations SQLite** *(validé par le propriétaire le 27/12/2026)* :
  - **Migration `003_init_tasks_reminders_notifications.sql`** : création des tables `tasks`, `reminders` et `notifications` et des index `idx_tasks_status_due`, `idx_reminders_due`, `idx_notifications_unread` ; réutilisation d'`audit_events` (`002`) sans modification de `001`/`002`.
  - **Contraintes** : statuts/priorités/origines/types énumérés, `tags_json` (`json_valid` + `json_type = 'array'`), `snooze_count >= 0`, `origin`/`source_approval_id` (FK vers `approval_requests(id)` reportée à `L4`), `idempotency_key UNIQUE NOT NULL`, cohérence `is_read`/`read_at`, FK `reminders.task_id REFERENCES tasks(id) ON DELETE SET NULL`.
  - **Tests** : ajout de `backend/tests/test_schema_l2.py` (3 tests `@pytest.mark.T01`) ; mise à jour des assertions de version de schéma dans `backend/tests/test_database.py`, `backend/tests/test_health_and_lifespan.py` et `backend/tests/test_backup.py`.
- **`L2.0` — Cadrage technique `L2` et arbitrages `H-07` / `H-02`** *(validé par le propriétaire le 27/12/2026)* :
  - Ajout de `docs/adr/ADR-012-ordonnanceur-rappels-asyncio.md` (`H-07` : `asyncio` natif + scrutation SQLite, zéro dépendance, pas d'`APScheduler`, récurrences reportées post-MVP).
  - Ajout de `docs/adr/ADR-013-notifications-inapp-et-adaptateur-linux.md` (`H-02` : notification in-app SQLite comme source de vérité + adaptateur optionnel `notify-send` sans shell, `shell=False`, séparateur `--`, timeout borné).
  - Ajout de `docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md` (audit du code réel, politique temporelle/DST, cycle de vie worker, idempotence transactionnelle, report FK `source_approval_id` à `L4`).

### Corrigé
- **`L1.8.1` — Stabilisation CI GitHub Actions** *(validé localement ; CI distante `R5` en attente à cette date — levée ultérieurement en `L2.6.2`)* :
  - Création de `backend/tests/__init__.py` (correction `ModuleNotFoundError: No module named 'tests'`).
  - Retrait de `ADMINIA_ENVIRONMENT: test` global dans `.github/workflows/ci.yml` (correction `test_default_settings_are_strictly_loopback`).

### Modifié
- **Alignement documentaire (`L2.0` / `L2.1`)** : mise à jour de `ADR-012`, `ADR-013`, `docs/adr/README.md`, `docs/01_CAHIER_DES_CHARGES.md`, `docs/05_MODELE_DONNEES.md`, `docs/09_ROADMAP.md`, `CONTEXT.md` et `CHANGELOG.md`.

---

## [Non publié] — 2026-12-24

### Ajouté
- **`L1.8` (Étape 2) — Corrections autorisées (`D1`–`D10`)** *(validation finale de `L1` par le propriétaire le 24/12/2026 ; `R3` reporté à la création du `.deb`)* :
  - **Migration `002_init_settings_and_audit.sql` (`D2`)** : ajout des deux tables techniques minimales `app_settings` et `audit_events` (`CHECK (json_valid(...))`, `CHECK (actor IN ...)`, index `idx_audit_events_created_at`).
  - **Sauvegarde pré-migration *fail-closed* (`D4`)** : `apply_migrations()` / `initialize_database()` acceptent `pre_migration_backup_dir` (câblé sur `paths.backups_dir` dans `backend/app/main.py`) ; sauvegarde automatique avant toute migration pendante sur base existante, arrêt immédiat (`MigrationError`) en cas d'échec.
  - **CI GitHub Actions minimale (`D7`)** : ajout de `.github/workflows/ci.yml` (`permissions: contents: read`), jobs `backend` (`pytest -v --strict-markers`) et `frontend` (`bun install --frozen-lockfile`, `lint`, `build`).
  - **Protocole manuel Keyring Linux (`D5` / `R3`)** : procédure d'auto-test reproductible avec valeur factice ajoutée dans `backend/README.md` (exécution reportée au packaging `.deb`).
  - **Rapport autonome de recette (`D9`)** : création de `docs/rapports/RECETTE_L1.8.md` consolidant `L1.7` et `L1.8`.
  - **Tests `L1.8`** : **`83/83` tests `pytest` verts**, couverture **`88 %`** (`T-01` 6/6, `T-02` 5/5, `T-03` 7/7, `T-24` 3/3, `T-25` 14/14 hors `R3` desktop) ; `tsc --noEmit` (`strict: true`) et `vite build` (`355 ms`, 0 warning) **PASS**.

### Modifié
- **Durcissements techniques (`D8`)** : `backend/app/core/process_lock.py` (ajout `os.O_NOFOLLOW` et erreur explicite `ProcessLockError` si `os.fchmod` échoue) ; `tsconfig.json` (`"strict": true`).
- **Nettoyage des résidus gabarit (`D6` / `R4`)** : `.env.example` (variables `ADMINIA_*` commentées par défaut pour éviter l'invite de secrets AI Studio), `package.json` (`adminia-frontend`, `clean` cross-platform), `bun.lock`, `index.html` (FR + métadonnées AdminIA), `vite.config.ts` (`import.meta.dirname`, suppression du plugin inutilisé `copy-unbundled-src-assets`), `metadata.json` (`name`/`description` AdminIA ; champ plateforme `majorCapabilities` conservé).
- **Alignement documentaire (`D1`, `D3`, `D9`, `D10`)** : `H-04` tranchée (SQLite standard + `0o700`/`0o600`, LUKS recommandé), risque `R1` (dépôt public) documenté, validation explicite de `L1.4`–`L1.6` (`D10`) et validation finale de `L1` enregistrées (`R3` reporté au `.deb`), en-têtes `docs/00`–`10`, `docs/adr/README.md`, `docs/MATRICE_TRACABILITE.md`, `backend/README.md`, `README.md`, `CONTEXT.md` actualisés.

### Supprimé
- **`L1.8` (`D6`)** : retrait des `devDependencies` inutilisées `autoprefixer` et `tsx` de `package.json` / `bun.lock`.

---

## [Non publié] — 2026-12-22

### Ajouté
- **`L1.7` — Recette finale et audit du socle `L1`** :
  - Exécution vérifiée des tests obligatoires `T-01` (4/4), `T-02` (5/5), `T-03` (5/5), `T-24` périmètre `L1` (3/3) et `T-25` (14/14).
  - Suite backend complète : **79/79 tests passés**, couverture **88 %** ; frontend `tsc --noEmit` et `vite build` **PASS**.
  - Actualisation de la documentation (`README.md`, `CONTEXT.md`, `CHANGELOG.md`, `docs/04`, `docs/07`, `docs/08`, `docs/09`, `docs/MATRICE_TRACABILITE.md`) alignée sur les chemins réels de `backend/app/` sans modification des décisions gelées.
  - Verdict : **`ACCEPTABLE AVEC RÉSERVES`** (réserves `R1`–`R5` traitées en `L1.8`).
- **`L1.6` — Sauvegarde et restauration SQLite** *(validé par le propriétaire — `D10`)* :
  - Modules `backend/app/backup/manifest.py` et `backend/app/backup/manager.py` : sauvegarde à chaud `sqlite3.Connection.backup()`, manifeste strict JSON + SHA-256 (`0o600`), vérification d'intégrité/schéma/permissions, restauration atomique avec instantané `.recovery/` et rollback automatique, exclusion stricte des secrets et documents.
  - Suite `backend/tests/test_backup.py` (`T-02`).
- **`L1.5` — Journalisation sécurisée** *(validé par le propriétaire — `D10`)* :
  - Module `backend/app/core/logging.py` : logs JSONL structurés (`DEBUG`–`CRITICAL`), redaction centralisée récursive et par motifs (secrets, tokens, en-têtes, PEM, emails, exceptions imbriquées), rotation privée `0o600` (`O_NOFOLLOW`) sous XDG `logs/`.
  - Suite `backend/tests/test_logging.py` (complète `T-25`).

---

## [Non publié] — 2026-12-21

### Ajouté
- **`L1.4` — Sécurité, permissions et Keyring** *(validé par le propriétaire — `D10`)* :
  - Dépendance `keyring>=25.0,<26.0` (installée : `25.7.0`).
  - Interface abstraite `SecretStore` (`backend/app/security/secret_store.py`) et implémentation `LinuxKeyringSecretStore` (`backend/app/security/linux_keyring.py`) filtrée par liste blanche stricte (`SecretService`, `KWallet`, `libsecret`) et strictement *fail-closed* (aucun repli en clair).
  - Moteur central de permissions `PermissionPolicy` (`backend/app/core/permissions.py`) en liste blanche immuable, refus par défaut et refus automatique sur erreur d'évaluation.
  - Protections HTTP locales (`backend/app/security/http_security.py`) : `LocalOnlyMiddleware`, `HostValidationMiddleware`, `StrictCORSMiddleware` (liste blanche exacte sans `*`) et `SecurityHeadersMiddleware`.
  - Validation loopback stricte de `ADMINIA_ALLOWED_HOSTS` et `ADMINIA_CORS_ALLOWED_ORIGINS` dans `backend/app/core/config.py` (défaut CORS aligné sur `http://127.0.0.1:3000` et `http://localhost:3000`).
  - Audit et durcissement des permissions fichiers/répertoires (`backend/app/security/file_permissions.py`) en `0o700` / `0o600` avec rejet des liens symboliques.
  - Suite de tests `backend/tests/test_security.py` (`T-24` et volet Keyring de `T-25`). Total : **64 tests passés, 92 % de couverture**.
- **`L1.3` — Persistance SQLite et migrations** *(validé)* :
  - Chemin XDG `database_file` (`data_dir/<app_name>.db`).
  - Gestionnaire de connexions `sqlite3` standard (`backend/app/db/connection.py`) : mode `WAL`, `PRAGMA foreign_keys = ON` systématique, `busy_timeout = 5000`, `synchronous = NORMAL`, permissions `0o600`, transactions `BEGIN IMMEDIATE`, fermeture propre.
  - Moteur de migrations atomiques et idempotentes vérifiées par SHA-256 (`backend/app/db/migrations.py`) sans `executescript()`.
  - Migration technique initiale `001_init_schema_migrations.sql` (table `schema_migrations` uniquement, aucune table métier).
  - Intégration de l'initialisation et de la fermeture SQLite dans le `lifespan` FastAPI.
  - Tests `backend/tests/test_database.py` (`T-01`).
- **`L1.2` — Backend FastAPI et configuration Linux** *(validé)* :
  - Package Python `backend/` (`pyproject.toml`, `backend/README.md`).
  - Application FastAPI/Uvicorn liée exclusivement à `127.0.0.1` (`proxy_headers=False`).
  - Configuration typée `ADMINIA_*` (`extra="forbid"`, sans secrets).
  - Résolution stricte des chemins Linux XDG (`platformdirs`, `0o700`).
  - Verrouillage d'instance unique via `fcntl.flock` (`0o600`, `T-03`).
  - Route technique `GET /api/v1/health` (sans fuite de chemins ni secrets).
- **Suivi projet** :
  - Création de `CONTEXT.md` et `CHANGELOG.md`, mise à jour de `README.md`.

### Modifié
- **`L1.1` — Hygiène et protection du dépôt** *(validé)* :
  - Verrouillage de `vite.config.ts` et des scripts `package.json` sur `127.0.0.1`.
  - Durcissement de `.gitignore` (secrets `.env`, SQLite/WAL/SHM, documents, sauvegardes, logs, caches, verrous, `.venv/`).
- **`J0` — Validation documentaire et gel de l'architecture** *(validé)* :
  - Ajout de `ADR-010` (React 19 / Vite / TypeScript) et `ADR-011` (Keyring Linux *fail-closed*).
  - Mise à jour de `ADR-002`, `ADR-006`, `ADR-008`, `docs/adr/README.md`, `docs/01`, `04`, `05`, `07`, `08`, `09`, `MATRICE_TRACABILITE.md`, `README.md` et `.github/copilot-instructions.md`.

### Supprimé
- **`L1.1`** : retrait des dépendances inutiles héritées du gabarit (`express`, `@types/express`, `@google/genai`, `dotenv`).
