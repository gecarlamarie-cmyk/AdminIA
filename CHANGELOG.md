# CHANGELOG — AdminIA

Toutes les évolutions notables du projet sont consignées ici par ordre chronologique inverse.

---

## [Non publié] — 2026-12-22

### Ajouté
- **`L1.7` — Recette finale et audit du socle `L1`** *(en attente de validation explicite)* :
  - Exécution vérifiée des tests obligatoires `T-01` (4/4), `T-02` (5/5), `T-03` (5/5), `T-24` périmètre `L1` (3/3) et `T-25` (14/14).
  - Suite backend complète : **79/79 tests passés**, couverture **88 %** ; frontend `tsc --noEmit` et `vite build` **PASS**.
  - Actualisation de la documentation (`README.md`, `CONTEXT.md`, `CHANGELOG.md`, `docs/04`, `docs/07`, `docs/08`, `docs/09`, `docs/MATRICE_TRACABILITE.md`) alignée sur les chemins réels de `backend/app/` sans modification des décisions gelées.
  - Verdict : **`ACCEPTABLE AVEC RÉSERVES`** (réserves documentées dans le rapport de recette).
- **`L1.6` — Sauvegarde et restauration SQLite** *(vérifié `L1.7`, en attente de validation explicite)* :
  - Modules `backend/app/backup/manifest.py` et `backend/app/backup/manager.py` : sauvegarde à chaud `sqlite3.Connection.backup()`, manifeste strict JSON + SHA-256 (`0o600`), vérification d'intégrité/schéma/permissions, restauration atomique avec instantané `.recovery/` et rollback automatique, exclusion stricte des secrets et documents.
  - Suite `backend/tests/test_backup.py` (`T-02`).
- **`L1.5` — Journalisation sécurisée** *(vérifié `L1.7`, en attente de validation explicite)* :
  - Module `backend/app/core/logging.py` : logs JSONL structurés (`DEBUG`–`CRITICAL`), redaction centralisée récursive et par motifs (secrets, tokens, en-têtes, PEM, emails, exceptions imbriquées), rotation privée `0o600` (`O_NOFOLLOW`) sous XDG `logs/`.
  - Suite `backend/tests/test_logging.py` (complète `T-25`).

---

## [Non publié] — 2026-12-21

### Ajouté
- **`L1.4` — Sécurité, permissions et Keyring** *(vérifié `L1.7`, en attente de validation explicite)* :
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
