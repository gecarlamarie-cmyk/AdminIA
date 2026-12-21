# AdminIA — Backend local (socles `L1.2` et `L1.3`)

Backend unique Python / FastAPI d’AdminIA, exécuté **localement sur Linux** et lié strictement à **`127.0.0.1`**.

> **Périmètre actuel (`L1.2` + `L1.3`)** : socle technique (FastAPI, Uvicorn, configuration typée, chemins Linux XDG, verrouillage d’instance unique, route technique `GET /api/v1/health`) et persistance locale SQLite (bibliothèque standard `sqlite3`, mode WAL, `PRAGMA foreign_keys = ON`, migrations versionnées vérifiées par SHA-256).
> **Hors `L1.3`** : pas de tables métier prématurées, pas d’ORM, pas de `SecretStore`/Keyring ni middleware `Host`/`CORS` (`L1.4`), pas de journalisation JSON redactée (`L1.5`), pas de sauvegarde (`L1.6`), aucune IA/OpenRouter, aucune connexion Google.

---

## Prérequis (Linux)

- Python **3.11+** avec module `venv`, `pip` et `sqlite3` (bibliothèque standard).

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
