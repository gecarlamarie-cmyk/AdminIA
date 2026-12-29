# Rapport de recette consolidé — AdminIA `L1.7` / `L1.8`

> **Date** : 24 décembre 2026
> **Lot évalué** : Socle technique `L1` (`L1.1` à `L1.8` Étape 2)
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA` (visibilité publique maintenue — risque accepté `D1`)
> **Verdict** : **`VALIDÉ PAR LE PROPRIÉTAIRE`** (`L1` réceptionné le 24 décembre 2026 ; test manuel `R3` reporté à la phase finale de packaging `.deb`)

---

## 1. Historique des validations `L1`

| Sous-lot | Objet | Statut |
|---|---|---|
| `J0` | Architecture et documentation de référence (`ADR-001`–`ADR-011`) | **Validé** |
| `L1.1` | Hygiène du dépôt, suppression des dépendances inutiles, Vite sur `127.0.0.1` | **Validé** |
| `L1.2` | Backend FastAPI unique, config `ADMINIA_*`, chemins XDG, verrou `fcntl.flock`, `/api/v1/health` | **Validé** |
| `L1.3` | SQLite stdlib (WAL, `foreign_keys = ON`, migrations SHA-256 `001`) | **Validé** |
| `L1.4` | `SecretStore` / Keyring Linux *fail-closed*, `PermissionPolicy`, middlewares HTTP locaux | **Validé** (`D10` — validation explicite du propriétaire) |
| `L1.5` | Journalisation JSONL structurée, redaction centralisée, rotation `0o600` (`O_NOFOLLOW`) | **Validé** (`D10` — validation explicite du propriétaire) |
| `L1.6` | Sauvegarde à chaud `sqlite3.backup()`, manifeste SHA-256, restauration atomique `.recovery/` | **Validé** (`D10` — validation explicite du propriétaire) |
| `L1.7` | Recette initiale et identification des réserves `R1`–`R5` | **Exécuté** |
| `L1.8` | Audit contradictoire (Étape 0), arbitrages `D1`–`D10` (Étape 1), corrections autorisées (Étape 2) | **Validé** (validation finale du propriétaire le 24/12/2026 ; `R3` reporté au packaging `.deb`) |
| `L1.8.1` | Stabilisation CI : création `backend/tests/__init__.py` + retrait `ADMINIA_ENVIRONMENT: test` global dans `.github/workflows/ci.yml` | **Validation locale réussie — CI distante en attente** (`.git` absent localement) |

---

## 2. Traçabilité des arbitrages `D1`–`D10`

| Décision | Réserve / Sujet | Disposition appliquée en `L1.8` Étape 2 | Statut |
|---|---|---|---|
| `D1` | `R1` — Visibilité GitHub | Dépôt maintenu **public** par décision du propriétaire (risque accepté, documenté ; aucun paramètre GitHub modifié). | **Accepté (risque documenté)** |
| `D2` | `R2` — Tables techniques absentes | Création de `backend/app/db/schema/002_init_settings_and_audit.sql` (`app_settings`, `audit_events` avec `CHECK (json_valid(...))`, `CHECK (actor IN ...)`, index `idx_audit_events_created_at`). Zéro logique métier, zéro secret. | **Clos** |
| `D3` | `H-04` — Chiffrement au repos | SQLite standard + permissions strictes `0o700`/`0o600` retenu pour le MVP ; chiffrement disque complet **LUKS** recommandé en documentation. | **Clos** |
| `D4` | Sauvegarde pré-migration | Ajout de `pre_migration_backup_dir` dans `apply_migrations()` / `initialize_database()` (`backend/app/db/migrations.py`), déclenché uniquement sur base existante avant migration pendante, mode *fail-closed* (`MigrationError` si la sauvegarde échoue). Câblé sur `paths.backups_dir` dans `backend/app/main.py`. | **Clos** |
| `D5` | `R3` — Test réel Keyring Linux | Protocole d'auto-test manuel reproductible avec valeur factice documenté dans `backend/README.md`. Non exécutable dans le conteneur headless (aucun démon D-Bus / `SecretService` / `KWallet`). | **Reporté** (à exécuter lors de la création du paquet `.deb`) |
| `D6` | `R4` — Résidus du gabarit initial | Nettoyage de `.env.example` (variables `ADMINIA_*` sans secret), `package.json` (`adminia-frontend`, retrait `autoprefixer`/`tsx`), `bun.lock` (`frozen-lockfile` vérifié), `index.html` (FR + métadonnées AdminIA), `vite.config.ts` (`import.meta.dirname`, retrait plugin mort), `metadata.json` (`name`/`description` AdminIA ; champ plateforme `majorCapabilities` conservé). | **Clos** *(note plateforme `metadata.json` ci-dessous)* |
| `D7` | `R5.a` — Absence de CI | Création de `.github/workflows/ci.yml` en lecture seule (`permissions: contents: read`) : job `backend` (`python 3.11`, `pytest tests -v --strict-markers`), job `frontend` (`node 22`, `bun install --frozen-lockfile`, `lint`, `build`). Zéro secret. Corrigé en `L1.8.1` (`backend/tests/__init__.py` + retrait `ADMINIA_ENVIRONMENT: test` global). | **Non résolu (CI distante à vérifier après push)** |
| `D8` | Durcissements mineurs | `backend/app/core/process_lock.py` : ajout `os.O_NOFOLLOW` (rejet symlink) et échec explicite `ProcessLockError` si `os.fchmod(fd, 0o600)` échoue. `tsconfig.json` : activation `"strict": true`. `ruff`/`mypy` laissés hors périmètre (aucune nouvelle dépendance). | **Clos** |
| `D9` | `R5.b` — Documentation / rapport | Création du présent rapport autonome ; alignement des en-têtes `docs/00`–`10`, `docs/adr/README.md`, `docs/MATRICE_TRACABILITE.md`, `backend/README.md`, `README.md`, `CONTEXT.md`, `CHANGELOG.md`. | **Clos** |
| `D10` | Validation `L1.4`–`L1.6` | Validation explicite du propriétaire enregistrée dans `CONTEXT.md`, `CHANGELOG.md` et le présent rapport. | **Clos** |

---

## 3. Résultats des tests obligatoires (`L1.8` — 24/12/2026)

Commande complète backend :
```bash
PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests -c backend/pyproject.toml -p no:cacheprovider --cov=app --cov-report=term-missing
```
Résultat global : **`83 passed, 1 warning in 6.79s`** — couverture **`88 %`** (`1800` instructions, `212` manquantes).

| Test | Exigence vérifiée (`L1`) | Commande | Résultat obtenu | Statut |
|---|---|---|---|---|
| `T-01` | SQLite WAL, `foreign_keys = ON`, migrations `001` & `002`, contraintes `app_settings`/`audit_events`, sauvegarde pré-migration *fail-closed* | `pytest -m T01 -q` | `6 passed, 77 deselected` (`backend/tests/test_database.py`) | **PASS** |
| `T-02` | Sauvegarde à chaud `sqlite3.backup()`, manifeste SHA-256, rejet altération, restauration atomique `integrity_check == ok`, zéro secret | `pytest -m T02 -q` | `5 passed, 78 deselected` (`backend/tests/test_backup.py`) | **PASS** |
| `T-03` | Verrouillage de processus unique (`fcntl.flock`, `O_NOFOLLOW`, `fchmod 0o600` *fail-closed*) | `pytest -m T03 -q` | `7 passed, 76 deselected` (`test_process_lock.py` × 6, `test_health_and_lifespan.py` × 1) | **PASS** |
| `T-24` | Sécurité réseau locale (`127.0.0.1`, Host, CORS strict) | `pytest -m T24 -q` | `3 passed, 80 deselected` (`test_security.py` ; contrôle SSRF `base_url` prévu en `L4`) | **PASS** |
| `T-25` | Journalisation JSONL avec redaction, `SecretStore` / Keyring Linux *fail-closed* | `pytest -m T25 -q` | `14 passed, 69 deselected` (`test_logging.py` × 8, `test_security.py` × 6 ; test réel desktop `R3` non exécutable ici) | **PASS** *(hors `R3` desktop)* |

Vérifications frontend et lockfile :
- `npm run lint` (`tsc --noEmit` en mode **`strict: true`**) : **PASS**
- `npm run build` (`vite build`) : **PASS** en **`896 ms`** (zéro avertissement `__dirname`)
- `bun install --frozen-lockfile --dry-run` : **PASS** (`7.00 ms`)

### Correctif `L1.8.1` (24/12/2026) — échecs CI reproduits et corrigés localement
1. **Échec initial GitHub Actions** : depuis `working-directory: backend`, `pytest tests -v --strict-markers` retournait `collected 73 items / 1 error` (`tests/test_paths.py:11` : `ModuleNotFoundError: No module named 'tests'`) car `backend/tests/__init__.py` manquait (les exécutions locales précédentes utilisaient `PYTHONPATH=backend`). **Corrigé** par ajout de `backend/tests/__init__.py`.
2. **Second échec masqué découvert en reproduisant exactement le workflow** : `env: ADMINIA_ENVIRONMENT: test` dans `.github/workflows/ci.yml` faisait échouer `tests/test_config.py::test_default_settings_are_strictly_loopback` (`'test' != 'local'`, `1 failed, 82 passed`). **Corrigé** en retirant ce bloc `env:` global (les tests définissent explicitement `environment="test"` quand nécessaire).
3. **Re-vérification locale exacte (`env -C backend -u ADMINIA_ENVIRONMENT .venv/bin/pytest tests -v --strict-markers -p no:cacheprovider`)** : **`83 passed, 1 warning in 6.07s`** ; couverture **`88 %`** (`1800` stmts, `212` miss, `9.25s`).
4. **Distinction important** : ces résultats sont **locaux** ; la **CI distante GitHub Actions** reste **à déclencher et vérifier après synchronisation** (`.git` absent du workspace `/app/applet`).

Vérification de résidus (`grep`) :
- Zéro occurrence active de `GEMINI_API_KEY`, `APP_URL`, `react-example`, `My Google AI Studio App`, `__dirname`, `server.js`.
- `0.0.0.0` présent uniquement dans les tests négatifs de rejet (`test_config.py`, `test_security.py`, `test_health_and_lifespan.py`) et les commentaires/règles d'interdiction (`.env.example`, `.github/copilot-instructions.md`).

---

## 4. Couverture backend par module

| Module | Instructions | Manquantes | Couverture |
|---|---:|---:|---:|
| `app/api/health.py` | 20 | 0 | **100 %** |
| `app/core/config.py` | 72 | 0 | **100 %** |
| `app/core/permissions.py` | 82 | 0 | **100 %** |
| `app/security/secret_store.py` | 27 | 0 | **100 %** |
| `app/core/paths.py` | 62 | 3 | **95 %** |
| `app/security/http_security.py` | 180 | 13 | **93 %** |
| `app/db/migrations.py` | 177 | 15 | **92 %** |
| `app/main.py` | 79 | 7 | **91 %** |
| `app/security/linux_keyring.py` | 92 | 8 | **91 %** |
| `app/core/logging.py` | 232 | 26 | **89 %** |
| `app/core/process_lock.py` | 62 | 7 | **89 %** |
| `app/db/connection.py` | 191 | 26 | **86 %** |
| `app/backup/manifest.py` | 119 | 22 | **82 %** |
| `app/security/file_permissions.py` | 72 | 14 | **81 %** |
| `app/backup/manager.py` | 321 | 71 | **78 %** |
| **TOTAL** | **1800** | **212** | **88 %** |

---

## 5. Réserves et limitations résiduelles

1. **`R1` (risque accepté)** : dépôt GitHub public maintenu temporairement à la demande du propriétaire (`D1`).
2. **`R3` (reporté)** : essai réel du Keyring Linux avec démon `SecretService` ou `KWallet` reporté par décision du propriétaire à la phase finale de création du `.deb` (procédure documentée dans `backend/README.md`).
3. **Synchronisation Git & réserve `R5` (non résolue à l'issue de `L1.8.1`)** : `/app/applet` ne contient pas de répertoire `.git` (aucun commit/push effectué conformément aux consignes) ; la CI `.github/workflows/ci.yml` corrigée en `L1.8.1` devra être confirmée verte sur GitHub après synchronisation manuelle. *(Note de clôture `L2.6.2` du 29/12/2026 : **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`**, Run `#5`, Run ID `52575904237` — voir `docs/rapports/RECETTE_L2.md`.)*
4. **Métadonnée plateforme `metadata.json`** : le champ `majorCapabilities: ["MAJOR_CAPABILITY_SERVER_SIDE_GEMINI_API"]` a été conservé car exigé par l'environnement d'hébergement AI Studio ; il n'est **pas utilisé** par AdminIA.
5. **Avertissement amont bénin** : `StarletteDeprecationWarning` concernant `httpx` / `httpx2` dans `starlette.testclient`.
6. **Hors périmètre `L1`** : `src/App.tsx` minimal (UI complète prévue en `L6`), aucun test frontend unitaire/E2E, `ruff`/`mypy`/`bandit`/`pip-audit` absents (aucune dépendance ajoutée).

---

## 6. Conclusion

Aucune fonctionnalité métier (`L2`), aucun fournisseur IA et aucun connecteur Google n'ont été introduits. Le socle **`L1`** est cohérent, testé (`83/83` pytest, `tsc --noEmit` strict, `vite build` sans warning) et **officiellement validé par le propriétaire** le 24 décembre 2026 (`R3` reporté au packaging `.deb`). Le démarrage de `L2` est désormais déverrouillé sur instruction explicite du propriétaire.
