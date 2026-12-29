# Rapport de recette — AdminIA `L2` (Tâches, Rappels et Notifications locales)

> **Date** : 29 décembre 2026 *(clôture documentaire `L2.6.2`)*
> **Lot évalué** : `L2` (`L2.0` à `L2.6.2`) — services déterministes hors IA et hors réseau
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA` (public maintenu — risque accepté `D1`)
> **Commit validé en CI distante** : branche `main`, SHA [`e0b39ae0c857a84c0c281cdc544df670564d9ff3`](https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3) *(CI GitHub Actions Run `#5`, Run ID `52575904237` — `success` ; `.git` reste absent localement dans `/app/applet`)*
> **Verdict** : **`L2 — VALIDÉE AVEC RÉSERVES`** *(suite `pytest` locale `L2.6.1` : `101/101`, `88 %` ; `R5 — LEVÉE` sur CI GitHub distante ; `L2-R2`, `R1`, `R3` et FK `source_approval_id` maintenues ouvertes ; `L3 — NON DÉMARRÉE`)*

---

## 1. Historique des jalons `L2`

| Sous-lot | Objet | Statut |
|---|---|---|
| `L2.0` | Cadrage technique, audit du code réel, arbitrages `ADR-012` (`H-07` : `asyncio` natif + SQLite) et `ADR-013` (`H-02` : in-app SQLite + `notify-send` optionnel sans shell), report FK `source_approval_id` à `L4`, report des récurrences post-MVP | **Validé** (27/12/2026) |
| `L2.1` | Migration `003_init_tasks_reminders_notifications.sql` (`tasks`, `reminders`, `notifications`, index `idx_tasks_status_due`, `idx_reminders_due`, `idx_notifications_unread`), `001`/`002` intactes, suite `test_schema_l2.py` | **Validé** (27/12/2026) |
| `L2.2` | Service de tâches déterministe (`time_utils.py`, `audit_repository.py`, `task_repository.py`, `schemas/tasks.py`, `task_service.py`) + suite `test_tasks.py` (`T-04`) | **Validé** (27/12/2026) |
| `L2.3` | Moteur interne de rappels ponctuels (`clock.py` IANA/UTC/DST, `reminder_repository.py`, `schemas/reminders.py`, `reminder_service.py`, `reminder_worker.py` `asyncio` natif), câblage `lifespan` + suite `test_reminders.py` (`T-06`, `T-07`, `T-08`) | **Validé** (27/12/2026) |
| `L2.4` | Service de notifications in-app et adaptateur Linux desktop optionnel (`permissions.py`, `connectors/notifications/{base,linux_desktop}.py`, `notification_repository.py`, `schemas/notifications.py`, `notification_service.py`), câblage `lifespan` + suite `test_notifications.py` (`T-09`, `T-10`) | **Validé** (27/12/2026) |
| `L2.5` | 22 routes API locales (`/api/v1/tasks`, `/api/v1/reminders`, `/api/v1/notifications`), `api/errors.py`, câblage `task_service`/`reminder_service`/routers dans `main.py`, marqueurs `T04`/`T06`–`T10` dans `pyproject.toml` + suite `test_api_l2.py` | **Validé** (27/12/2026) |
| `L2.6` | Rapport initial de recette `L2` et alignement documentaire | **Validé** (27/12/2026) |
| `L2.6.1` | Reconstruction reproductible de `backend/.venv`, exécution réelle de la suite `pytest` complète (`101` tests), correction des 3 échecs détectés (`task_service.py`, `test_notifications.py`), vérification frontend (`bun` + `npm`) et mise à jour du rapport | **Validé** (29/12/2026) |
| `L2.6.2` | Clôture documentaire de `L2`, enregistrement des preuves vérifiées de CI GitHub Actions distante (Run `#5`, Run ID `52575904237`) et levée de la réserve `R5` *(aucun code ni test modifié)* | **Terminé** (29/12/2026) |

---

## 2. Audit initial et corrections `L2.6.1`

### 2.1 État Git, livrables et workflow CI
- **Livrables `L2.0`–`L2.6`** : tous présents (`MISSING_DELIVERABLES: []`).
- **Dépôt Git** : `.git` absent de `/app/applet` (`fatal: not a git repository`). Branche active, commit courant et statut GitHub Actions **non vérifiables localement**.
- **Workflow `.github/workflows/ci.yml`** :
  - Job `backend` (`working-directory: backend`, Python `3.11`) : `pip install -e ".[dev]"` puis `pytest tests -v --strict-markers`.
  - Job `frontend` (Node `22` + Bun) : `bun install --frozen-lockfile`, `bun run lint`, `bun run build`.
- **Reconstruction de `backend/.venv`** : Python `3.11.2` système sans `pip`/`ensurepip` ; environnement isolé recréé via `python3 -m venv --without-pip backend/.venv`, amorçage `pip` officiel (`get-pip.py`, supprimé aussitôt) puis `backend/.venv/bin/pip install -e "backend[dev]"`. Versions installées : `pytest 8.4.2`, `pytest-cov 6.3.0`, `fastapi 0.170.2`, `starlette 1.11.2`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `httpx 0.29.0`, `keyring 25.7.0`, `platformdirs 4.16.0`, `uvicorn 0.58.0`.

### 2.2 Premier passage `pytest` et causes racines corrigées
Le premier passage réel a collecté **101 tests** et détecté **3 échecs** (`3 failed, 98 passed, 4 warnings in 11.07s`, couverture `88 %`) :

| Test en échec | Cause racine | Correction minimale appliquée |
|---|---|---|
| `tests/test_tasks.py::test_task_status_state_machine_and_completed_at` | Dans `TaskService.change_status`, `completed_at` n'était effacé que si `current.status == "done"`, laissant une date résiduelle lors de `done -> archived -> todo`. | `backend/app/services/task_service.py` : `elif new_status != "archived": new_completed_at = None` (`done -> archived` préserve `completed_at` ; toute réouverture l'efface). |
| `tests/test_tasks.py::test_task_validation_permissions_and_audit_redaction` | Dans `TaskService.update_task`, la recherche SQLite (`TaskNotFoundError`) s'exécutait avant la validation des `null` explicites sur `title`/`priority`/`tags`. | `backend/app/services/task_service.py` : rejet immédiat (`TaskValidationError`) des `null` explicites avant l'ouverture de transaction, suppression des doublons internes inatteignables (`assert ... is not None`). |
| `tests/test_notifications.py::test_linux_desktop_adapter_security_timeouts_and_skip_fallbacks` | Assertion erronée (`"abc\nd"`) alors que `sanitize_os_text` normalise intentionnellement `\r` et `\r\n` en `\n` (`"ab\nc\nd"`). | `backend/tests/test_notifications.py` : alignement de l'assertion sur `"ab\nc\nd"` et ajout d'une assertion couvrant `\r\n` (sans affaiblir la sanitisation). |

---

## 3. Résultats réels finaux (`L2.6.1` — 29/12/2026)

### 3.1 Suite `pytest` complète (re-exécutée après correctifs)
Commande exacte :
```bash
env -C backend -u ADMINIA_ENVIRONMENT .venv/bin/pytest tests -v --strict-markers --cov=app --cov-report=term-missing -p no:cacheprovider
```
- **Tests collectés** : **`101`** *(13 fichiers `test_*.py`)*
- **Résultat** : **`101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`**
- **Couverture globale** : **`88 %`** (`3551` instructions, `416` manquantes)

| Marqueur | Exigence vérifiée | Résultat `pytest -m <marqueur>` | Statut |
|---|---|---|---|
| `T01` | Migrations SQLite `001`–`003`, WAL, FK, contraintes et sauvegarde pré-migration | `9 passed, 92 deselected, 1 warning` | **PASS** |
| `T02` | Sauvegarde à chaud `sqlite3.backup()`, SHA-256, restauration atomique | `5 passed, 96 deselected, 1 warning` | **PASS** |
| `T03` | Verrouillage de processus unique (`fcntl.flock`, `O_NOFOLLOW`, `0o600`) | `7 passed, 94 deselected, 1 warning` | **PASS** |
| `T04` | Tâches CRUD, filtres, machine d'états, API `/api/v1/tasks` | `5 passed, 96 deselected, 1 warning` | **PASS** |
| `T06` | Rappels, fuseaux IANA/UTC/DST, API `/api/v1/reminders` | `3 passed, 98 deselected, 4 warnings` | **PASS** |
| `T07` | Reprise après arrêt (`due`/`missed`) sans rafale | `1 passed, 100 deselected, 1 warning` | **PASS** |
| `T08` | `snooze`, acquittement idempotent et annulation | `1 passed, 100 deselected, 1 warning` | **PASS** |
| `T09` | Notifications in-app idempotentes, lecture et permissions *fail-closed* | `2 passed, 99 deselected, 1 warning` | **PASS** |
| `T10` | Adaptateur Linux desktop sans shell, timeout/`kill`, anti-rafale | `2 passed, 99 deselected, 1 warning` | **PASS** |
| `T24` | Sécurité réseau locale `127.0.0.1`, `Host` et `CORS` stricts | `3 passed, 98 deselected, 1 warning` | **PASS** |
| `T25` | Journalisation JSONL redactée et Keyring Linux *fail-closed* | `14 passed, 87 deselected, 1 warning` | **PASS** |

### 3.2 Avertissements constatés (`4 warnings`)
1. `fastapi/testclient.py:1` (`StarletteDeprecationWarning`) : `Using httpx with starlette.testclient is deprecated; install httpx2 instead.` (1 occurrence).
2. `app/api/reminders.py:52` et `:153` (`StarletteDeprecationWarning`) : `'HTTP_422_UNPROCESSABLE_ENTITY' is deprecated. Use 'HTTP_422_UNPROCESSABLE_CONTENT' instead.` (3 occurrences dans `test_api_l2.py::test_reminders_api_lifecycle_dst_and_errors`).

### 3.3 Couverture backend par module (`pytest-cov`)

| Module | Instructions | Manquantes | Couverture |
|---|---:|---:|---:|
| `app/api/health.py`, `app/core/config.py`, `app/core/permissions.py`, `app/schemas/notifications.py`, `app/security/secret_store.py` | 239 | 0 | **100 %** |
| `app/api/notifications.py` | 48 | 2 | **96 %** |
| `app/core/paths.py`, `app/schemas/tasks.py`, `app/services/notification_service.py` | 346 | 18 | **95 %** |
| `app/repositories/task_repository.py` | 93 | 6 | **94 %** |
| `app/main.py`, `app/security/http_security.py`, `app/services/task_service.py` | 448 | 32 | **93 %** |
| `app/db/migrations.py` | 177 | 15 | **92 %** |
| `app/repositories/reminder_repository.py`, `app/security/linux_keyring.py` | 177 | 16 | **91 %** |
| `app/api/errors.py`, `app/connectors/notifications/{base,linux_desktop}.py`, `app/repositories/audit_repository.py` | 131 | 13 | **90 %** |
| `app/core/logging.py`, `app/core/process_lock.py` | 294 | 33 | **89 %** |
| `app/db/connection.py` | 191 | 25 | **87 %** |
| `app/repositories/notification_repository.py` | 74 | 10 | **86 %** |
| `app/schemas/reminders.py` | 181 | 27 | **85 %** |
| `app/api/reminders.py`, `app/core/clock.py`, `app/core/time_utils.py` | 150 | 27 | **82–84 %** |
| `app/api/tasks.py`, `app/backup/manifest.py`, `app/services/reminder_worker.py` | 370 | 68 | **82 %** |
| `app/security/file_permissions.py`, `app/services/reminder_service.py` | 299 | 56 | **81 %** |
| `app/backup/manager.py` | 321 | 71 | **78 %** |
| **TOTAL** | **3551** | **416** | **88 %** |

### 3.4 Frontend (vérification locale `L2.6.1`, alignée sur le job CI `frontend`)
- `bun run lint && bun run build` : **PASS** (`tsc --noEmit` strict OK, `vite build` en `606 ms`).
- `npm run lint && npm run build` : **PASS** (`tsc --noEmit` strict OK, `vite build` en `583 ms`, bundle `index-7Qm5qwg1.js` `425.81 kB` / gzip `129.40 kB`).

### 3.5 Validation CI GitHub Actions distante (`L2.6.2` — preuves externes vérifiées)

> **Distinction explicite** : les résultats ci-dessous proviennent de la **CI GitHub Actions distante** (vérifiés sur GitHub sur le commit poussé) et **non** d'une exécution locale effectuée par Copilot dans `/app/applet`.

- **Branche** : `main`
- **Commit validé** : [`e0b39ae0c857a84c0c281cdc544df670564d9ff3`](https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3)
- **Message de commit** : `fix(backend): resolve pytest L2-R1 reserves and apply target fixes`
- **Date du commit** : `29 décembre 2026`
- **Workflow GitHub Actions** : `CI` — Run **`#5`** — Run ID : **`52575904237`** — Résultat : **`success`**
- **URL du run** : https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237

| Job CI distant | Résultat | Détails vérifiés |
|---|---|---|
| `Backend FastAPI (pytest)` | **SUCCESS** | `101 passed`, `0` échec, `0` test ignoré, `4 warnings` *(avertissements non bloquants — voir §3.2)* |
| `Frontend React/Vite (typecheck & build)` | **SUCCESS** | `bun run lint` : **PASS** ; `bun run build` : **PASS** |

---

## 4. État des réserves

| ID / Sujet | Nature | Statut | Détail / Action restante |
|---|---|---|---|
| `L2-R1` — Exécution `pytest` complète (`101` tests) | Suite backend locale | **LEVÉE** | `101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`, couverture **`88 %`** (`backend/.venv` reconstruit). |
| `L2-R2` — Test bureau Linux `notify-send` réel | Conteneur sans D-Bus / `notify-send` | **REPORTÉE** | À vérifier sur une session bureau Linux cible avec données synthétiques. |
| `R1` (`D1`) — Dépôt GitHub public | Risque accepté | **ACCEPTÉE** | Passage en privé prévu ultérieurement par le propriétaire. |
| `R3` (`D5`) — Test réel Keyring Linux | Reporté | **REPORTÉE** | À exécuter lors du packaging `.deb` (`backend/README.md`). |
| `R5` — CI distante GitHub Actions | Workflow `CI` Run `#5` | **`LEVÉE`** | **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`** — Workflow `CI`, Run `#5`, Run ID `52575904237` (`success`, https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237) : Backend `101 passed / 0 failed / 0 skipped / 4 warnings`, Frontend `bun run lint` & `bun run build` PASS. *(Note d'environnement : `.git` reste absent localement dans `/app/applet`.)* |
| FK `source_approval_id` | Décision `L2.0` | **REPORTÉE À `L4`** | Ajout de la contrainte FK vers `approval_requests(id)` lors de la création de cette table en `L4` (stratégie d'intégrité à documenter et migrer proprement avec sauvegarde pré-migration). |

---

## 5. Verdict et clôture `L2`

- **`L2.6.2 — TERMINÉ`** *(clôture exclusivement documentaire)*
- **`L2 — VALIDÉE AVEC RÉSERVES`** *(suite backend `101/101` verte en local `L2.6.1` à `88 %` de couverture **et** confirmée en CI GitHub Actions distante `Run #5` / `52575904237` sur `e0b39ae0c857a84c0c281cdc544df670564d9ff3` ; réserves ouvertes conservées explicitement : `L2-R2`, `R1`, `R3`, FK `source_approval_id` reportée à `L4`)*
- **`L3 — NON DÉMARRÉE`**

- Aucun développement `L3`, aucune nouvelle fonctionnalité, aucune modification de code, de tests, de dépendances, de migration ou de workflow CI, et aucun commit/push effectués en `L2.6.2`.
- **Prochaine étape conditionnelle** : attente de validation explicite du propriétaire avant tout démarrage de `L3` (avec confirmation préalable de `H-05`).
