# CONTEXT — État de reprise AdminIA

> **Dernière mise à jour** : 29 décembre 2026
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA` (public maintenu — risque accepté `D1`)
> **État courant** : **`L2.6.2 — TERMINÉ`** | **`L2 — VALIDÉE AVEC RÉSERVES`** (`R5 — LEVÉE` sur commit `e0b39ae0c857a84c0c281cdc544df670564d9ff3`, CI Run `#5` / `52575904237`) | **`L3 — NON DÉMARRÉE`** — en attente d'instruction explicite du propriétaire avant d'ouvrir `L3`.

---

## 1. Avancement actuel

| Étape | Statut | Résumé |
|---|---|---|
| `J0` | **Validé** | Dossier documentaire figé (`docs/00`–`10`, `ADR-001`–`ADR-011`, `MATRICE_TRACABILITE.md`, `.github/copilot-instructions.md`). Décisions figées : `H-01`, `H-03`, `H-06`, `H-08`. |
| `L1.1` | **Validé** | Hygiène du dépôt : suppression d'`express`, `@types/express`, `@google/genai`, `dotenv` ; Vite verrouillé sur `127.0.0.1` (`3000`/`4173`) ; `.gitignore` durci. |
| `L1.2` | **Validé** | Backend FastAPI unique (`backend/`), Uvicorn sur `127.0.0.1`, config `ADMINIA_*` typée (`extra="forbid"`), chemins Linux XDG (`0o700`), verrou exclusif `fcntl.flock` (`0o600`), route `GET /api/v1/health`. |
| `L1.3` | **Validé** | Couche SQLite stdlib (`sqlite3`, sans ORM), mode `WAL`, `PRAGMA foreign_keys = ON` à chaque connexion, `busy_timeout`, `synchronous`, migrations atomiques SHA-256 (`001_init_schema_migrations`). |
| `L1.4` | **Validé (`D10`)** | `SecretStore` + `LinuxKeyringSecretStore` (*fail-closed*, liste blanche `SecretService`/`KWallet`/`libsecret`, `keyring 25.7.0`), `PermissionPolicy` (refus par défaut), middlewares `LocalOnly` / `HostValidation` / `StrictCORS` / `SecurityHeaders`, audit/durcissement `0o700`/`0o600`. |
| `L1.5` | **Validé (`D10`)** | Journalisation JSONL structurée (`backend/app/core/logging.py`), niveaux `DEBUG`–`CRITICAL`, redaction récursive et par motifs, rotation privée `0o600` (`O_NOFOLLOW`) sous XDG `logs/`. |
| `L1.6` | **Validé (`D10`)** | Sauvegarde à chaud `sqlite3.Connection.backup()` et restauration atomique contrôlée (`backend/app/backup/manager.py`, `manifest.py`), manifeste strict + SHA-256, `integrity_check`/`foreign_key_check`, instantané `.recovery/` et rollback automatique. |
| `L1.7` | **Recette exécutée** | Recette initiale (`ACCEPTABLE AVEC RÉSERVES`, `R1`–`R5`). |
| `L1.8` | **Validé** | Audit contradictoire (Étape 0), arbitrages `D1`–`D10` (Étape 1), corrections autorisées (Étape 2) : migration `002` (`app_settings`, `audit_events`), sauvegarde pré-migration *fail-closed*, `O_NOFOLLOW`/`fchmod` *fail-closed* sur `process_lock.py`, nettoyage résidus gabarit (`R4`), CI GitHub Actions lecture seule (`R5.a`), `tsconfig.json` `strict: true`, protocole manuel `R3`, alignement documentaire et rapport `docs/rapports/RECETTE_L1.8.md`. Validation finale de `L1` enregistrée le 24/12/2026 (`R3` reporté au `.deb`). |
| `L1.8.1` | **Validé** *(clôture `R5` en `L2.6.2`)* | Correction de deux échecs CI : ajout de `backend/tests/__init__.py` (`ModuleNotFoundError: No module named 'tests'`) et retrait de `ADMINIA_ENVIRONMENT: test` global dans `.github/workflows/ci.yml` (`test_default_settings_are_strictly_loopback`). *(Historiquement CI distante en attente ; `R5` levée ultérieurement en `L2.6.2`.)* |
| `L2.0` | **Validé** | Cadrage technique `L2` sans code ni migration : audit `backend/app/`, `ADR-012` (`H-07` : `asyncio` natif + SQLite), `ADR-013` (`H-02` : in-app SQLite + `notify-send` optionnel sans shell), report FK `source_approval_id` à `L4`, conception temporelle/worker/idempotence, report des récurrences (`docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md`). |
| `L2.1` | **Validé** | Migration `003_init_tasks_reminders_notifications.sql` (`tasks`, `reminders`, `notifications`, index `idx_tasks_status_due`, `idx_reminders_due`, `idx_notifications_unread`), réutilisation d'`audit_events` (`002`), `001`/`002` intactes, suite `backend/tests/test_schema_l2.py`. Validé par le propriétaire le 27/12/2026. |
| `L2.2` | **Validé** | Service de tâches déterministe (`time_utils.py`, `audit_repository.py`, `task_repository.py`, `schemas/tasks.py`, `task_service.py`) avec `PermissionPolicy` *fail-closed*, machine d'états explicite, audit append-only sans fuite de contenu et tests `backend/tests/test_tasks.py` (`T-04`). Validé par le propriétaire le 27/12/2026. |
| `L2.3` | **Validé** | Moteur interne de rappels ponctuels (`clock.py` IANA/UTC/DST, `reminder_repository.py`, `schemas/reminders.py`, `reminder_service.py`, `reminder_worker.py` `asyncio` natif sans `APScheduler`), intégration `lifespan` dans `main.py` et tests `backend/tests/test_reminders.py` (`T-06`, `T-07`, `T-08`). Validé par le propriétaire le 27/12/2026. |
| `L2.4` | **Validé** | Service de notifications locales et adaptateur Linux optionnel (`ADR-013` / `H-02`) : permissions `NOTIFICATION_READ`/`NOTIFICATION_WRITE`, `connectors/notifications/{base,linux_desktop}.py`, `notification_repository.py`, `schemas/notifications.py`, `notification_service.py`, câblage `lifespan` dans `main.py` et tests `backend/tests/test_notifications.py` (`T-09`, `T-10`). Validé par le propriétaire le 27/12/2026. |
| `L2.5` | **Validé** | Routes API locales `/api/v1/tasks`, `/api/v1/reminders`, `/api/v1/notifications` (`22` routes), helper `api/errors.py`, anti-escalade `human_approved=False`, câblage `lifespan` dans `main.py`, marqueurs `T04`/`T06`–`T10` dans `backend/pyproject.toml`, et tests `backend/tests/test_api_l2.py`. Validé par le propriétaire le 27/12/2026. |
| `L2.6` | **Validé** | Recette finale initiale (`docs/rapports/RECETTE_L2.md`). |
| `L2.6.1` | **Validé** | Reconstruction de `backend/.venv`, exécution réelle de `pytest` (`101` tests), correction de 3 échecs (`task_service.py` : `completed_at` sur réouverture et validation `null` avant transaction ; `test_notifications.py` : assertion `\r`/`\r\n` → `\n`), rejeu complet **`101 passed, 0 failed, 0 skipped, 4 warnings` (`88 %`)** et `bun`/`npm` `lint` + `build` PASS. |
| `L2.6.2` | **Terminé — `L2 — VALIDÉE AVEC RÉSERVES`** | Clôture documentaire de `L2` : enregistrement des preuves vérifiées de la CI GitHub Actions distante (Run `#5`, Run ID `52575904237`, SHA `e0b39ae0c857a84c0c281cdc544df670564d9ff3`) et levée de **`R5`**. Aucun code, test, migration ou workflow modifié. |

**Tests vérifiés à ce jour** :
- `L2.6.1` (29/12/2026 — `backend/.venv` reconstruit avec Python `3.11.2`, `pytest 8.4.2`, `pytest-cov 6.3.0`) :
  - `env -C backend -u ADMINIA_ENVIRONMENT .venv/bin/pytest tests -v --strict-markers --cov=app --cov-report=term-missing -p no:cacheprovider` : **`101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`** — couverture globale **`88 %`** (`3551` instructions, `416` manquantes).
  - Marqueurs individuels tous verts : `T01` (9/9), `T02` (5/5), `T03` (7/7), `T04` (5/5), `T06` (3/3), `T07` (1/1), `T08` (1/1), `T09` (2/2), `T10` (2/2), `T24` (3/3), `T25` (14/14).
  - Avertissements (4) : 1 `StarletteDeprecationWarning` (`httpx`/`httpx2`) + 3 `StarletteDeprecationWarning` (`HTTP_422_UNPROCESSABLE_ENTITY` dans `test_api_l2.py::test_reminders_api_lifecycle_dst_and_errors`).
- Frontend (`L2.6.1`, 29/12/2026) : **`bun run lint && bun run build` PASS** (`606 ms`), **`npm run lint && npm run build` PASS** (`583 ms`).
- **CI GitHub Actions distante (`R5` — résultats externes GitHub, non exécutés localement)** : **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`** (`main`, message `fix(backend): resolve pytest L2-R1 reserves and apply target fixes`, 29 décembre 2026, https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3) — Workflow `CI`, Run **`#5`**, Run ID **`52575904237`**, résultat **`success`** (https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237) : Backend `Backend FastAPI (pytest)` **`SUCCESS`** (`101 passed`, `0` failed, `0` skipped, `4 warnings`), Frontend `Frontend React/Vite (typecheck & build)` **`SUCCESS`** (`bun run lint` PASS, `bun run build` PASS).

---

## 2. Ce qu'il reste à faire

### Clôture `L1` (effectuée le 24/12/2026)
1. **Validation finale de `L1`** : **validée** par le propriétaire.
2. **Test réel Keyring Linux (`R3`)** : **reporté** à la phase finale lors de la création du paquet `.deb` (procédure dans `backend/README.md`).
3. **Synchronisation Git** : à l'issue de `L1`, `.git` était absent de `/app/applet` ; depuis lors, la CI `.github/workflows/ci.yml` a été vérifiée verte sur GitHub en **`L2.6.2`** (`R5 — LEVÉE`, Run `#5` / `52575904237`). *(Le répertoire `.git` reste absent localement dans ce conteneur.)*

### Clôture `L2` (effectuée le 29/12/2026 — `L2.6.2`)
1. **`L2 — VALIDÉE AVEC RÉSERVES`** (`L2-R1` et `R5` **levées** ; CI GitHub Actions distante verte sur `e0b39ae0c857a84c0c281cdc544df670564d9ff3`).
2. **Réserves maintenues ouvertes** : `L2-R2` (`notify-send` Linux réel), `R1` (`D1`, dépôt public), `R3` (`D5`, Keyring Linux au `.deb`), FK `source_approval_id` (reportée à `L4`).

### Lots suivants (`L3`–`L7` non démarrés — en attente d'instruction explicite)
- **`L2` (`J2`)** : **Validé avec réserves (`L2.6.2`)** — arbitrage `H-07`/`H-02`, tâches, moteur interne de rappels indépendant de l'IA et notifications locales (`T-04`, `T-06`–`T-10`).
- **`L3` (`J3`)** : **NON DÉMARRÉE** — gestion documentaire locale sécurisée et recherche plein texte SQLite FTS5 (`T-18`, `T-19`). Confirmation `H-05`.
- **`L4` (`J4`)** : `LLMProviderConnector` (**OpenRouter** en 1re intégration), contrôle SSRF `base_url` (`T-13`/`T-24` étendu), budgets, `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états, validation humaine (`approval_requests`, `payload_sha256`), conversations/historique (`T-11`–`T-17`, `T-23`, `T-26`).
- **`L5` (`J5`)** : OAuth 2.0 Desktop + PKCE, connecteurs **Gmail** et **Google Calendar** strictement en lecture seule (`T-20`–`T-22`).
- **`L6` (`J6`)** : briefing quotidien (factuel + synthèse IA optionnelle) et interface React 19 / Vite / TypeScript complète (`T-05`).
- **`L7` (`J7`)** : recette globale (`T-01`–`T-26`), audit sécurité/dépendances, test réel sauvegarde/restauration et guide utilisateur Linux.

---

## 3. Points d'attention / réserves ouvertes

- **LEVÉE (`R5`)** : CI GitHub Actions distante validée sur `e0b39ae0c857a84c0c281cdc544df670564d9ff3` (Run `#5`, Run ID `52575904237`, `success`).
- **REPORTÉE (`L2-R2`)** : test réel de notification bureau Linux `notify-send` à effectuer sur environnement Linux graphique réel.
- **ACCEPTÉE (`R1` / `D1`)** : dépôt GitHub public maintenu temporairement (à réexaminer selon la stratégie de confidentialité).
- **REPORTÉE (`R3` / `D5`)** : Keyring Linux non testable en environnement headless (refus *fail-closed* réel vérifié : `SecretStoreUnavailableError`) ; test réel desktop reporté à la phase finale lors de la création du `.deb`.
- **REPORTÉE À `L4` (FK `source_approval_id`)** : intégrité référentielle vers `approval_requests(id)` à ajouter lors de la création de cette table en `L4` (stratégie d'intégrité à documenter).
- **CONTRAINTE LOCALE (distincte de `R5`)** : `/app/applet` ne contient pas `.git` ; aucun commit/push possible depuis ce conteneur.
- **FAIBLE** : `metadata.json` conserve `majorCapabilities: ["MAJOR_CAPABILITY_SERVER_SIDE_GEMINI_API"]` (champ plateforme AI Studio non utilisé par AdminIA), `src/App.tsx` minimal avant `L6`, aucun test frontend, `ruff`/`mypy`/`bandit`/`pip-audit` absents, warning amont `StarletteDeprecationWarning` (`httpx2`).
- **Hypothèses tranchées** : `H-01`, `H-02` (`ADR-013`, validée en `L2.0`), `H-03`, `H-04` (SQLite standard + `0o700`/`0o600`, LUKS recommandé), `H-06`, `H-07` (`ADR-012`, validée en `L2.0`), `H-08`.
- **Hypothèses encore ouvertes** : `H-05`, `H-09`.

---

## 4. Commandes rapides de vérification

```bash
# Tests backend complets (avec couverture)
PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests -c backend/pyproject.toml -p no:cacheprovider --cov=app --cov-report=term-missing

# Vérification et build frontend (TypeScript strict + Vite)
npm run lint && npm run build

# Installation propre sur la machine Linux cible (depuis backend/)
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
adminia-backend
```
