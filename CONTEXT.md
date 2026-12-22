# CONTEXT — État de reprise AdminIA

> **Dernière mise à jour** : 22 décembre 2026
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA`
> **Prochaine action attendue** : validation explicite du lot **`L1`** (recette `L1.7` rendue `ACCEPTABLE AVEC RÉSERVES`) et arbitrages avant tout démarrage de `L2`.

---

## 1. Avancement actuel

| Étape | Statut | Résumé |
|---|---|---|
| `J0` | **Validé** | Dossier documentaire figé (`docs/00`–`10`, `ADR-001`–`ADR-011`, `MATRICE_TRACABILITE.md`, `.github/copilot-instructions.md`). Décisions figées : `H-01`, `H-03`, `H-06`, `H-08`. |
| `L1.1` | **Validé** | Hygiène du dépôt : suppression d'`express`, `@types/express`, `@google/genai`, `dotenv` ; Vite verrouillé sur `127.0.0.1` (`3000`/`4173`) ; `.gitignore` durci. |
| `L1.2` | **Validé** | Backend FastAPI unique (`backend/`), Uvicorn sur `127.0.0.1`, config `ADMINIA_*` typée (`extra="forbid"`), chemins Linux XDG (`0o700`), verrou exclusif `fcntl.flock` (`0o600`), route `GET /api/v1/health`. |
| `L1.3` | **Validé** | Couche SQLite stdlib (`sqlite3`, sans ORM), mode `WAL`, `PRAGMA foreign_keys = ON` à chaque connexion, `busy_timeout`, `synchronous`, migrations atomiques SHA-256 (`001_init_schema_migrations`, table technique `schema_migrations` uniquement). |
| `L1.4` | **Livré (vérifié `L1.7`)** | `SecretStore` + `LinuxKeyringSecretStore` (*fail-closed*, liste blanche `SecretService`/`KWallet`/`libsecret`, `keyring 25.7.0`), `PermissionPolicy` (refus par défaut), middlewares `LocalOnly` / `HostValidation` / `StrictCORS` / `SecurityHeaders`, audit/durcissement `0o700`/`0o600`. |
| `L1.5` | **Livré (vérifié `L1.7`)** | Journalisation JSONL structurée (`backend/app/core/logging.py`), niveaux `DEBUG`–`CRITICAL`, redaction récursive et par motifs (clés API, OAuth, headers, PEM, emails, exceptions imbriquées), rotation privée `0o600` (`O_NOFOLLOW`) sous XDG `logs/`. |
| `L1.6` | **Livré (vérifié `L1.7`)** | Sauvegarde à chaud `sqlite3.Connection.backup()` et restauration atomique contrôlée (`backend/app/backup/manager.py`, `manifest.py`), manifeste strict + SHA-256, `integrity_check`/`foreign_key_check`, instantané `.recovery/` et rollback automatique, zéro secret/document. |
| `L1.7` | **Recette réalisée — en attente de validation `L1`** | Audit fonctionnel, exécution de `T-01`, `T-02`, `T-03`, `T-24`, `T-25`, audit sécurité/qualité et mise à jour documentaire. Verdict : **`ACCEPTABLE AVEC RÉSERVES`**. |

**Tests vérifiés à ce jour (`L1.7`)** :
- Backend : **`79 passed, 1 warning in 7.95s`** — couverture globale **88 %** (`1757` instructions).
- Frontend : **`npm run lint` (`tsc --noEmit`) PASS**, **`npm run build` (`vite build`) PASS** (569 ms). Aucun test unitaire/E2E frontend présent à ce stade.
- `T-01` (4/4), `T-02` (5/5), `T-03` (5/5), `T-24` périmètre `L1` (3/3), `T-25` (14/14) : **PASS**.

---

## 2. Ce qu'il reste à faire

### Clôture `L1` (avant tout démarrage `L2`)
1. **Validation explicite de `L1`** par l'utilisateur (incluant confirmation des livrables `L1.4`, `L1.5`, `L1.6`, `L1.7`).
2. **Synchronisation Git** depuis un dépôt `.git` local ou le panneau GitHub AI Studio (`.git` absent dans `/app/applet`).
3. **Arbitrages mineurs éventuels avant `L2`** : création de `app_settings` et `audit_events` (listées dans `docs/09_ROADMAP.md` §L1 point 5), nettoyage des placeholders `.env.example`/`index.html`/`metadata.json`/`package.json`, installation des outils `ruff`/`mypy`/`bandit`/`pip-audit` sur le poste Linux cible, et essai réel sur session desktop Linux avec démon `SecretService` ou `KWallet`.

### Lots suivants (verrouillés jusqu'à validation de `L1`)
- **`L2` (`J2`)** : arbitrage `H-07` (`asyncio` vs `APScheduler`) et `H-02` (canal notification OS), puis tâches, moteur interne de rappels indépendant de l'IA et notifications locales (`T-04`, `T-06`–`T-10`).
- **`L3` (`J3`)** : gestion documentaire locale sécurisée et recherche plein texte SQLite FTS5 (`T-18`, `T-19`). Confirmation `H-05`.
- **`L4` (`J4`)** : `LLMProviderConnector` (**OpenRouter** en 1re intégration), contrôle SSRF `base_url` (`T-13`/`T-24` étendu), budgets, `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états, validation humaine (`approval_requests`, `payload_sha256`), conversations/historique (`T-11`–`T-17`, `T-23`, `T-26`).
- **`L5` (`J5`)** : OAuth 2.0 Desktop + PKCE, connecteurs **Gmail** et **Google Calendar** strictement en lecture seule (`T-20`–`T-22`).
- **`L6` (`J6`)** : briefing quotidien (factuel + synthèse IA optionnelle) et interface React 19 / Vite / TypeScript complète (`T-05`).
- **`L7` (`J7`)** : recette globale (`T-01`–`T-26`), audit sécurité/dépendances, test réel sauvegarde/restauration et guide utilisateur Linux.

---

## 3. Points d'attention / anomalies ouvertes

- **ÉLEVÉE — Dépôt Git local absent** : `/app/applet` ne contient pas `.git`. Aucun commit/push ni `git diff`/`git log` possible localement.
- **MOYENNE — Keyring Linux headless** : aucun démon D-Bus/`SecretService` actif dans le conteneur (refus *fail-closed* réel vérifié : `SecretStoreUnavailableError`). À valider sur session Linux desktop.
- **MOYENNE — Tables `app_settings` / `audit_events` différées** : mentionnées dans `docs/09_ROADMAP.md` §L1 point 5 mais non créées en `L1.3` (seule `schema_migrations` existe).
- **MOYENNE — Validation formelle `L1.4`–`L1.6`** : à confirmer explicitement avec la validation globale de `L1`.
- **FAIBLE** : `src/App.tsx` vide (aucun appel frontend → `/api/v1/health` avant `L6`), aucun test frontend, `ruff`/`mypy`/`bandit`/`pip-audit` absents du conteneur, placeholders gabarit (`.env.example`, `index.html`, `metadata.json`, `package.json`), warning Vite `__dirname` et warning `StarletteDeprecationWarning` (`httpx2`).
- **Hypothèses toujours ouvertes** : `H-02`, `H-04`, `H-05`, `H-07` (`L2`), `H-09`.

---

## 4. Commandes rapides de vérification

```bash
# Tests backend complets (avec couverture)
PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests -c backend/pyproject.toml --cov=app --cov-report=term-missing

# Vérification et build frontend
npm run lint && npm run build

# Installation propre sur la machine Linux cible (depuis backend/)
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
adminia-backend
```
