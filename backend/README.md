# AdminIA — Backend local (socle `L1` : `L1.2` à `L1.8`)

Backend unique Python / FastAPI d’AdminIA, exécuté **localement sur Linux** et lié strictement à **`127.0.0.1`**.

> **Périmètre actuel (`L1.2` à `L1.8`)** : socle FastAPI/Uvicorn local, chemins XDG, verrou d’instance unique (`O_NOFOLLOW`, `0o600`), route `GET /api/v1/health`, persistance SQLite WAL/`foreign_keys=ON` avec migrations SHA-256 (`schema_migrations`, `app_settings`, `audit_events`) et sauvegarde automatique pré-migration (*fail-closed*), `SecretStore` adossé au Keyring Linux (*fail-closed*), moteur central de permissions (refus par défaut), validation `Host`, CORS strict, accès local uniquement, vérification des permissions fichiers (`0o700`/`0o600`), journalisation JSON redactée et sauvegarde/restauration SQLite locale (`sqlite3.backup()`, manifeste SHA-256).
> **Hors `L1`** : pas de sauvegarde distante ni synchronisation, pas d’export de secrets, pas d’OAuth, pas de Gmail/Calendar, pas d’OpenRouter, aucune fonctionnalité métier.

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
- Sauvegardes : `${XDG_DATA_HOME:-~/.local/share}/adminia/backups/<backup_id>/` (`database.sqlite` + `manifest.json` en `0o600`)
- État / logs : `${XDG_STATE_HOME:-~/.local/state}/adminia/logs/adminia.jsonl` (`0o600`, rotation locale 5 Mo × 3)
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
  - Format strict `NNN_description_snake_case.sql` :
    - `001_init_schema_migrations.sql` (`schema_migrations`) ;
    - `002_init_settings_and_audit.sql` (`app_settings`, `audit_events` — tables techniques minimales, aucun secret).
  - Sauvegarde automatique pré-migration (*fail-closed*) : si une base déjà initialisée possède des migrations en attente, un snapshot vérifié `pre-migration-*` est créé via `BackupManager` dans `backups/` avant d’appliquer la moindre migration.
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
  - Audit et durcissement au démarrage (`0o700` répertoires, `0o600` fichiers sensibles incluant les logs), rejet des liens symboliques et des propriétaires étrangers.
- **Protocole de validation manuelle Keyring Linux desktop (`R3`, valeur factice uniquement)** :
  - Ne jamais utiliser de vrai secret ni de clé API. Exécuter sur une session Linux disposant d’un démon `SecretService` (`gnome-keyring` / `libsecret`) ou `KWallet` actif :

```bash
source .venv/bin/activate
python -c "
from app.security.linux_keyring import LinuxKeyringSecretStore
store = LinuxKeyringSecretStore(service_name='adminia-selftest')
key = 'selftest_dummy_key'
expected = 'dummy-non-secret-value-12345'
store.check_availability()
store.set_secret(key, expected)
assert store.exists(key) is True
assert store.get_secret(key) == expected
store.delete_secret(key)
assert store.exists(key) is False
print('KEYRING_DESKTOP_SELFTEST=OK')
"
```

  - Vérifier également qu’en l’absence de bus D-Bus (`DBUS_SESSION_BUS_ADDRESS="" python ...`) ou trousseau verrouillé, `check_availability()` / `get_secret()` lève explicitement `SecretStoreUnavailableError` (*fail-closed*). Ne transmettre que le retour binaire `OK` / `KO`.

## Journalisation sécurisée (`L1.5`)

- **Module** : `backend/app/core/logging.py` (bibliothèque standard uniquement, zéro télémétrie ni envoi distant).
- **Format JSONL uniforme** : `timestamp` (UTC ISO-8601), `level` (`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`), `logger`, `service`, `version`, `environment`, `event`, `message`, `pid`, `thread`, `module`, `function`, `line`, `context` (+ `exception` si erreur).
- **Emplacement & rotation** : `${XDG_STATE_HOME:-~/.local/state}/adminia/logs/adminia.jsonl` (`0o600`, liens symboliques refusés, rotation locale 5 Mo × 3 backups également en `0o600`).
- **Redaction centralisée** : masquage récursif des clés sensibles (mots de passe, clés API, tokens OAuth, secrets Keyring, en-têtes `Authorization`/`Cookie`, contenus d’emails/documents/prompts, données personnelles), filtrage regex sur tous les textes libres, messages d’exceptions et tracebacks (`sk-...`, `AIza...`, `ya29...`, `1//...`, `gh*_`, `AKIA...`, `xox*_`, JWT, blocs PEM, identifiants d’URL, adresses e-mail), protection anti-cycles et profondeur bornée. Les compteurs techniques sûrs (`input_tokens`, `content_type`, etc.) restent lisibles.

## Sauvegarde et restauration SQLite (`L1.6`)

- **Modules** : `backend/app/backup/manager.py` et `backend/app/backup/manifest.py` (100 % local, zéro secret du Keyring, zéro document personnel).
- **Contenu d’une sauvegarde** (`${XDG_DATA_HOME:-~/.local/share}/adminia/backups/<backup_id>/`, dossier `0o700`) :
  - `database.sqlite` (`0o600`) créée à chaud via `sqlite3.Connection.backup()`.
  - `manifest.json` (`0o600`) contenant `manifest_version`, `backup_id`, `created_at`, `database_filename`, `size_bytes`, `sha256`, `schema_version`, `applied_migrations`, `integrity_check="ok"`, `includes_secrets=false`, `includes_documents=false`.
- **Créer une sauvegarde à chaud** :

```bash
source .venv/bin/activate
python -c "from app.core.config import load_settings; from app.core.paths import resolve_paths; from app.backup import BackupManager; s = load_settings(); p = resolve_paths(s.app_name, s.data_dir); r = BackupManager(p.backups_dir).create_backup(p.database_file); print(r.backup_dir)"
```

- **Vérifier puis restaurer (arrêter le backend au préalable)** :

```bash
source .venv/bin/activate
python -c "from pathlib import Path; from app.core.config import load_settings; from app.core.paths import resolve_paths; from app.backup import BackupManager; s = load_settings(); p = resolve_paths(s.app_name, s.data_dir); m = BackupManager(p.backups_dir); b = p.backups_dir / '<BACKUP_ID>'; print(m.restore_backup(b, p.database_file))"
```

- **Récupération en cas d’échec** : aucune base valide n’est écrasée avant validation complète de la sauvegarde (permissions, manifeste, contenu strict, taille, SHA-256, `PRAGMA integrity_check == ok`, `foreign_key_check`, version de schéma). Avant remplacement, un instantané de récupération est écrit dans `backups/.recovery/pre-restore-*.db` (`0o600`) et un rollback automatique replace la base initiale (ainsi que `-wal`/`-shm`) en cas d’erreur lors du basculement.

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
