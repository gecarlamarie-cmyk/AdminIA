# AdminIA — Backend local (socles `L1.2`, `L1.3` et `L1.4`)

Backend unique Python / FastAPI d’AdminIA, exécuté **localement sur Linux** et lié strictement à **`127.0.0.1`**.

> **Périmètre actuel (`L1.2` + `L1.3` + `L1.4`)** : socle FastAPI/Uvicorn local, chemins XDG, verrou d’instance unique, route `GET /api/v1/health`, persistance SQLite WAL/`foreign_keys=ON` avec migrations SHA-256, `SecretStore` adossé au Keyring Linux (*fail-closed*), moteur central de permissions (refus par défaut), validation `Host`, CORS strict, accès local uniquement et vérification des permissions fichiers (`0o700`/`0o600`).
> **Hors `L1.4`** : pas de journalisation JSON redactée (`L1.5`), pas de sauvegarde (`L1.6`), pas d’OAuth, pas de Gmail/Calendar, pas d’OpenRouter ni de fonctionnalités métier.

---

## Prérequis (Linux)

- Python **3.11+** avec `venv`, `pip` et `sqlite3` (bibliothèque standard).
- Un trousseau **Keyring Linux** compatible (`SecretService` / `libsecret` / `KWallet`) est requis pour toute opération manipulant un secret (aucun repli en clair).

## Installation locale

Depuis le répertoire `backend/` :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

*(Le répertoire `.venv/` est ignoré par `.gitignore`.)*

## Configuration (`ADMINIA_*`, sans secrets)

Toutes les variables sont optionnelles et validées au démarrage par Pydantic Settings (`extra="forbid"`). **Aucun secret ne doit être placé dans ces variables.**

| Variable | Défaut | Contrainte |
|----------|--------|------------|
| `ADMINIA_APP_NAME` | `adminia` | `^[a-z0-9][a-z0-9_-]{1,31}$` |
| `ADMINIA_ENVIRONMENT` | `local` | `local` ou `test` |
| `ADMINIA_HOST` | `127.0.0.1` | **Strictement `127.0.0.1`** (toute autre valeur est refusée) |
| `ADMINIA_PORT` | `8000` | Entier entre `1` et `65535` |
| `ADMINIA_ALLOWED_HOSTS` | `["127.0.0.1","localhost"]` | Liste non vide d’hôtes de bouclage uniquement |
| `ADMINIA_CORS_ALLOWED_ORIGINS` | `["http://127.0.0.1:3000","http://localhost:3000"]` | Origines locales exactes `http://`/`https://` uniquement (jamais `*`) |
| `ADMINIA_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `ADMINIA_DATA_DIR` | *(vide)* | Chemin absolu optionnel surchargeant les répertoires XDG (ex. tests isolés) |

## Chemins Linux XDG utilisés

Respect strict de `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME` et `XDG_RUNTIME_DIR` (chemins absolus obligatoires ; repli automatique privé dans `state_dir/run` si `XDG_RUNTIME_DIR` est absent). Les répertoires sont créés avec les permissions **`0o700`** :

- Config : `${XDG_CONFIG_HOME:-~/.config}/adminia/`
- Données : `${XDG_DATA_HOME:-~/.local/share}/adminia/` (`documents/`, `backups/`)
- Base SQLite : `${XDG_DATA_HOME:-~/.local/share}/adminia/adminia.db` (`0o600`, fichiers auxiliaires `-wal` / `-shm` en `0o600`)
- État / logs : `${XDG_STATE_HOME:-~/.local/state}/adminia/` (`logs/`)
- Cache : `${XDG_CACHE_HOME:-~/.cache}/adminia/`
- Verrou d’instance : `${XDG_RUNTIME_DIR:-$STATE_DIR/run}/adminia/adminia.lock` (`0o600`, `fcntl.flock`)

## Persistance SQLite et migrations (`L1.3`)

- **Moteur** : `sqlite3` de la bibliothèque standard Python (aucun ORM).
- **Paramètres vérifiés à chaque connexion** (`app/db/connection.py`) :
  - `PRAGMA foreign_keys = ON` (systématique et vérifié sur chaque ouverture) ;
  - `PRAGMA journal_mode = WAL` (activé à l’initialisation et vérifié à chaque réouverture) ;
  - `PRAGMA busy_timeout = 5000` (5 s par défaut, borné entre `1` et `60000` ms) ;
  - `PRAGMA synchronous = NORMAL` (`NORMAL`, `FULL` ou `EXTRA` uniquement ; `OFF` interdit).
- **Migrations versionnées** (`app/db/migrations.py` & `app/db/schema/`) :
  - Format strict `NNN_description_snake_case.sql` (ex. `001_init_schema_migrations.sql`).
  - Table technique `schema_migrations` (`version`, `applied_at` UTC ISO-8601, `checksum` SHA-256).
  - Exécution atomique (`BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`) sans `executescript()`.
  - Idempotence garantie : une migration déjà appliquée est ignorée uniquement si son empreinte SHA-256 est identique (rejet *fail-closed* en cas d’altération ou de migration orpheline).
  - Interdiction explicite de désactiver `PRAGMA foreign_keys` dans une migration.
- **Initialisation manuelle (optionnelle)** :

```bash
source .venv/bin/activate
python -c "from app.core.config import load_settings; from app.core.paths import ensure_dirs, resolve_paths; from app.db import initialize_database; s = load_settings(); p = resolve_paths(s.app_name, s.data_dir); ensure_dirs(p); print(initialize_database(p.database_file))"
```

*(Au démarrage normal du backend, le contexte `lifespan` FastAPI exécute automatiquement l’initialisation SQLite et les migrations, puis ferme proprement les connexions à l’arrêt.)*

## Sécurité, permissions et Keyring (`L1.4`)

- **Coffre de secrets** (`app/security/secret_store.py`, `app/security/linux_keyring.py`) :
  - Interface abstraite `SecretStore` (`get_secret`, `set_secret`, `delete_secret`, `exists`).
  - Backend Linux Keyring strictement filtré par liste blanche (`SecretService`, `KWallet`, `libsecret`) ; tout backend `fail`, `null` ou en clair est refusé.
  - Comportement *fail-closed* : si le Keyring est absent, verrouillé ou en erreur, l’opération échoue explicitement (`SecretStoreUnavailableError`) sans aucun repli vers SQLite, un fichier ou l’environnement.
- **Permissions applicatives** (`app/core/permissions.py`) :
  - Liste blanche immuable, refus par défaut pour toute action inconnue, interdiction stricte des actions sensibles hors MVP même après approbation, et refus automatique en cas d’erreur interne d’évaluation.
- **Protection HTTP locale** (`app/security/http_security.py`) :
  - `LocalOnlyMiddleware` : refuse toute IP cliente non-loopback (`403`).
  - `HostValidationMiddleware` : rejette les en-têtes `Host` manquants, multiples, malformés ou non autorisés (`403`).
  - `StrictCORSMiddleware` : liste blanche d’origines exactes locales uniquement, jamais `*`, rejet `403` des origines étrangères.
  - `SecurityHeadersMiddleware` : `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`.
- **Permissions fichiers** (`app/security/file_permissions.py`) :
  - Audit et durcissement au démarrage (`0o700` répertoires, `0o600` fichiers sensibles), rejet des liens symboliques et des propriétaires étrangers.

## Lancement

```bash
source .venv/bin/activate
adminia-backend
```

Ou explicitement via Uvicorn (toujours sur `127.0.0.1`) :

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Vérification rapide :

```bash
curl http://127.0.0.1:8000/api/v1/health
```

Une seconde instance simultanée utilisant le même répertoire d’exécution est refusée proprement par le verrou `adminia.lock` (`ProcessLockError`).

## Arrêt propre

- En avant-plan : `Ctrl+C` (`SIGINT`).
- En processus géré : `kill -TERM <pid>` (`SIGTERM`).

Le contexte `lifespan` FastAPI ferme proprement les connexions SQLite suivies puis libère automatiquement le verrou exclusif `fcntl.flock`.

## Exécution des tests

```bash
source .venv/bin/activate
pytest --cov=app --cov-report=term-missing
```
