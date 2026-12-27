# CONTEXT — État de reprise AdminIA

> **Dernière mise à jour** : 24 décembre 2026
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA` (public maintenu — risque accepté `D1`)
> **Prochaine action attendue** : **L2.1 est reporté sur décision du propriétaire** en raison des FK `approval_requests` absentes ; attendre une nouvelle instruction explicite (`L1` validé le 24/12/2026 ; test réel Keyring `R3` reporté à la création du `.deb`).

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
| `L1.8.1` | **Validé localement — CI distante en attente** | Correction de deux échecs CI : ajout de `backend/tests/__init__.py` (`ModuleNotFoundError: No module named 'tests'`) et retrait de `ADMINIA_ENVIRONMENT: test` global dans `.github/workflows/ci.yml` (`test_default_settings_are_strictly_loopback`). CI distante non vérifiable localement (`.git` absent). |
| `L2.0` | **Documenté — L2.1 reporté** | Audit L1, ADR-012 (`asyncio` natif + SQLite), ADR-013 (in-app SQLite + canal Linux D-Bus optionnel) et architecture L2 ; L2.1 reporté sur décision du propriétaire en raison des FK `approval_requests` absentes. |

**Tests locaux vérifiés à ce jour (`L1.8.1` — 24/12/2026)** :
- Backend (commande CI exacte depuis `backend/`) : **`83 passed, 1 warning in 6.07s`** — couverture globale **88 %** (`1800` instructions, `212` manquantes, `9.25s`).
- Frontend : **`npm run lint` (`tsc --noEmit`, `strict: true`) PASS**, **`npm run build` (`vite build`) PASS** en `896 ms` (zéro avertissement `__dirname`), `bun install --frozen-lockfile --dry-run` **PASS** (`7.00 ms`).
- CI GitHub Actions distante : **en attente de synchronisation et de vérification** (`.git` absent de `/app/applet`).

---

## 2. Ce qu'il reste à faire

### Clôture `L1` (effectuée le 24/12/2026)
1. **Validation finale de `L1`** : **validée** par le propriétaire.
2. **Test réel Keyring Linux (`R3`)** : **reporté** à la phase finale lors de la création du paquet `.deb` (procédure dans `backend/README.md`).
3. **Synchronisation Git** : à effectuer depuis un dépôt `.git` local ou le panneau GitHub AI Studio (`.git` absent de `/app/applet`), puis vérifier la première exécution de `.github/workflows/ci.yml`.

### Lots suivants (déverrouillés — en attente d'instruction explicite)
- **`L2` (`J2`)** : L2.0 est documenté (ADR-012/013 et `docs/11_ARCHITECTURE_L2.md`). **L2.1 est reporté sur décision du propriétaire** en raison des FK `approval_requests` absentes ; les tâches, rappels et notifications (`T-04`, `T-06`–`T-10`) ne sont pas démarrés.
- **`L3` (`J3`)** : gestion documentaire locale sécurisée et recherche plein texte SQLite FTS5 (`T-18`, `T-19`). Confirmation `H-05`.
- **`L4` (`J4`)** : `LLMProviderConnector` (**OpenRouter** en 1re intégration), contrôle SSRF `base_url` (`T-13`/`T-24` étendu), budgets, `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états, validation humaine (`approval_requests`, `payload_sha256`), conversations/historique (`T-11`–`T-17`, `T-23`, `T-26`).
- **`L5` (`J5`)** : OAuth 2.0 Desktop + PKCE, connecteurs **Gmail** et **Google Calendar** strictement en lecture seule (`T-20`–`T-22`).
- **`L6` (`J6`)** : briefing quotidien (factuel + synthèse IA optionnelle) et interface React 19 / Vite / TypeScript complète (`T-05`).
- **`L7` (`J7`)** : recette globale (`T-01`–`T-26`), audit sécurité/dépendances, test réel sauvegarde/restauration et guide utilisateur Linux.

---

## 3. Points d'attention / réserves ouvertes

- **ACCEPTÉE (`R1` / `D1`)** : dépôt GitHub public maintenu temporairement (passage en privé prévu ultérieurement par le propriétaire).
- **REPORTÉE (`R3` / `D5`)** : Keyring Linux non testable en environnement headless (refus *fail-closed* réel vérifié : `SecretStoreUnavailableError`) ; test réel desktop reporté à la phase finale lors de la création du `.deb`.
- **ÉLEVÉE — Dépôt Git local absent** : `/app/applet` ne contient pas `.git` ; aucun commit/push possible localement.
- **FAIBLE** : `metadata.json` conserve `majorCapabilities: ["MAJOR_CAPABILITY_SERVER_SIDE_GEMINI_API"]` (champ plateforme AI Studio non utilisé par AdminIA), `src/App.tsx` minimal avant `L6`, aucun test frontend, `ruff`/`mypy`/`bandit`/`pip-audit` absents, warning amont `StarletteDeprecationWarning` (`httpx2`).
- **Hypothèses tranchées** : `H-01`, `H-03`, `H-04` (SQLite standard + `0o700`/`0o600`, LUKS recommandé), `H-06`, `H-08`.
- **Hypothèses encore ouvertes** : `H-05`, `H-09`. `H-02` et `H-07` sont arbitrées en L2.0 (ADR-013/012).
- **DÉCISION L2.1 REPORTÉ** : `tasks.source_approval_id` et `reminders.source_approval_id` référencent `approval_requests`, absente après L1 ; toute insertion échouerait avec ces FK. Le propriétaire a choisi de reporter L2.1 plutôt que d'introduire une divergence (voir `docs/11_ARCHITECTURE_L2.md` §8.1).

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
