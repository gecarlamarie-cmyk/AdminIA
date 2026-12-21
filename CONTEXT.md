# CONTEXT — État de reprise AdminIA

> **Dernière mise à jour** : 21 décembre 2026
> **Dépôt cible** : `https://github.com/gecarlamarie-cmyk/AdminIA`
> **Prochaine action attendue** : validation explicite de `L1.4` puis démarrage de **`L1.5`** (journalisation JSON avec redaction automatique des secrets).

---

## 1. Avancement actuel

| Étape | Statut | Résumé |
|---|---|---|
| `J0` | **Validé** | Dossier documentaire figé (`docs/00`–`10`, `ADR-001`–`ADR-011`, `MATRICE_TRACABILITE.md`, `.github/copilot-instructions.md`). Décisions figées : `H-01`, `H-03`, `H-06`, `H-08`. |
| `L1.1` | **Validé** | Hygiène du dépôt : suppression d'`express`, `@types/express`, `@google/genai`, `dotenv` ; Vite verrouillé sur `127.0.0.1` (`3000`/`4173`) ; `.gitignore` durci. |
| `L1.2` | **Validé** | Backend FastAPI unique (`backend/`), Uvicorn sur `127.0.0.1`, config `ADMINIA_*` typée (`extra="forbid"`), chemins Linux XDG (`0o700`), verrou exclusif `fcntl.flock` (`0o600`), route `GET /api/v1/health`. |
| `L1.3` | **Validé** | Couche SQLite stdlib (`sqlite3`, sans ORM), mode `WAL`, `PRAGMA foreign_keys = ON` à chaque connexion, `busy_timeout`, `synchronous`, migrations atomiques SHA-256 (`001_init_schema_migrations`, table technique `schema_migrations` uniquement). |
| `L1.4` | **Livré — en attente de validation** | `SecretStore` + `LinuxKeyringSecretStore` (*fail-closed*, liste blanche `SecretService`/`KWallet`/`libsecret`, `keyring 25.7.0`), `PermissionPolicy` (refus par défaut), middlewares `LocalOnly` / `HostValidation` / `StrictCORS` / `SecurityHeaders`, audit/durcissement `0o700`/`0o600`. |

**Tests vérifiés à ce jour** : `64 passed, 1 warning in 5.67s` — couverture globale **92 %** (`1077` lignes).
- `T-01` (SQLite WAL, `foreign_keys`, migrations idempotentes) : **PASSÉ**.
- `T-03` (verrou d'instance unique) : **PASSÉ**.
- `T-24` (bouclage `127.0.0.1`, `Host`, CORS strict) : **PASSÉ** (contrôle SSRF `base_url` prévu en `L4`).
- `T-25` (Keyring Linux *fail-closed* & zéro secret en clair) : **PARTIEL** — Keyring vérifié (redaction logs JSON restante en `L1.5`).

---

## 2. Ce qu'il reste à faire

### Fin du lot `L1` (socle technique sans fonctionnalité métier)
1. **Validation explicite de `L1.4`** par l'utilisateur.
2. **`L1.5` — Journalisation JSON structurée avec redaction automatique** :
   - Format JSON structuré vers `logs_dir` (`${XDG_STATE_HOME}/adminia/logs/`).
   - Masquage automatique des clés API, jetons Bearer/OAuth et champs sensibles (`authorization`, `cookie`, `secret`, `token`, etc.).
   - Finalisation complète du test **`T-25`**.
3. **`L1.6` — Sauvegarde et restauration SQLite vérifiables** :
   - Sauvegarde à chaud via `sqlite3.Connection.backup()` (jamais de copie brute).
   - Manifeste SHA-256, contrôle de non-altération, restauration avec `PRAGMA integrity_check == ok`, exclusion stricte des secrets.
   - Test **`T-02`**.
   - *(Note : `docs/09_ROADMAP.md` liste aussi `app_settings` et `audit_events` dans `L1` si prévu lors de la clôture `L1`.)*
4. **Clôture `L1`** : tous les tests `T-01`, `T-02`, `T-03`, `T-24`, `T-25` verts et validation explicite avant `L2`.

### Lots suivants (verrouillés jusqu'à validation de `L1`)
- **`L2` (`J2`)** : arbitrage `H-07` (`asyncio` vs `APScheduler`) et `H-02` (canal notification OS), puis tâches, moteur interne de rappels indépendant de l'IA et notifications locales (`T-04`, `T-06`–`T-10`).
- **`L3` (`J3`)** : gestion documentaire locale sécurisée et recherche plein texte SQLite FTS5 (`T-18`, `T-19`). Confirmation `H-05`.
- **`L4` (`J4`)** : `LLMProviderConnector` (**OpenRouter** en 1re intégration), budgets, `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états, validation humaine (`approval_requests`, `payload_sha256`), conversations/historique (`T-11`–`T-17`, `T-23`, `T-26`).
- **`L5` (`J5`)** : OAuth 2.0 Desktop + PKCE, connecteurs **Gmail** et **Google Calendar** strictement en lecture seule (`T-20`–`T-22`).
- **`L6` (`J6`)** : briefing quotidien (factuel + synthèse IA optionnelle) et interface React 19 / Vite / TypeScript complète (`T-05`).
- **`L7` (`J7`)** : recette globale (`T-01`–`T-26`), audit sécurité/dépendances, test réel sauvegarde/restauration et guide utilisateur Linux.

---

## 3. Points d'attention / anomalies ouvertes pour demain

- **Synchronisation Git** : l'environnement local AI Studio n'est pas un dépôt `.git` ; utiliser le panneau GitHub d'AI Studio pour pousser vers `gecarlamarie-cmyk/AdminIA` (ou vérifier les fichiers synchronisés).
- **Virtualenv local (`backend/.venv`)** : déplacé depuis la racine en `L1.2` (les wrappers ont l'ancien shebang). Lancer les tests avec `PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests -c backend/pyproject.toml --cov=app --cov-report=term-missing` — ou recréer `.venv` directement dans `backend/` sur le poste Linux cible.
- **Keyring Linux sur poste cible** : aucun daemon D-Bus/SecretService actif dans le conteneur headless (le refus *fail-closed* réel a été confirmé). Tester un stockage/lecture réel sur une session Linux desktop avec `SecretService` ou `KWallet`.
- **Métadonnées mineures en attente** : quelques en-têtes `v1.0.0` datés dans `docs/00`, `docs/05`, `docs/MATRICE_TRACABILITE.md`, et avertissement upstream `StarletteDeprecationWarning` (`httpx2`).
- **Hypothèses toujours ouvertes** : `H-02`, `H-04`, `H-05`, `H-07` (`L2`), `H-09`.

---

## 4. Commandes rapides de reprise

```bash
# Tests backend complets (avec couverture)
PYTHONPATH=backend backend/.venv/bin/python -m pytest backend/tests -c backend/pyproject.toml --cov=app --cov-report=term-missing

# Vérifier l'installation propre sur la machine Linux cible (depuis backend/)
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
adminia-backend
```
