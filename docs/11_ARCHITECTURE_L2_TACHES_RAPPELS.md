# 11 — Architecture technique L2 : Tâches, Rappels et Notifications locales

> **Statut du document** : Proposé pour validation propriétaire (`L2.0`)
> **Version** : 1.0.0
> **Date** : 27 décembre 2026
> **Références** : `ADR-002`, `ADR-003`, `ADR-008`, `ADR-012` (`H-07`), `ADR-013` (`H-02`), `docs/05_MODELE_DONNEES.md`, `docs/08_STRATEGIE_DE_TESTS.md`, `docs/09_ROADMAP.md`

---

## 1. Résumé de l'audit du socle `L1` (vérifié dans le code réel)

| Composant vérifié | Fichier réel | Contrats et contraintes observés | Impact sur `L2` |
|---|---|---|---|
| **Gestionnaire SQLite** | `backend/app/db/connection.py` | `DatabaseManager(db_path, config)` : `initialize()`, `connect()`, `release(conn)`, `connection()`, `close()`, `open_connection_count`. `isolation_level=None`, `row_factory=sqlite3.Row`, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, `synchronous = NORMAL`, mode `WAL`, permissions `0o700`/`0o600`, rejet symlinks. `transaction(conn)` utilise `BEGIN IMMEDIATE`. | **`_open_connections` est une `list` non protégée par `threading.Lock`** et `sqlite3.connect` utilise `check_same_thread=True`. Toute exécution dans `asyncio.to_thread()` devra ouvrir/fermer sa propre connexion éphémère sans partager de connexion ni manipuler `DatabaseManager._open_connections` depuis un autre thread. |
| **Migrations SQLite** | `backend/app/db/migrations.py` | Format strict `NNN_slug_snake_case.sql`. Migrations actuelles : `001_init_schema_migrations.sql`, `002_init_settings_and_audit.sql`. Exécution atomique via `split_sql_statements()` (sans `executescript()`), empreinte SHA-256 vérifiée, rejet désactivation `foreign_keys`, sauvegarde pré-migration *fail-closed* via `BackupManager`. | La migration `L2.1` portera le numéro **`003_...sql`**. Aucune migration existante ne doit être modifiée. |
| **Cycle de vie FastAPI** | `backend/app/main.py` | `create_app(settings)` ne démarre rien à l'import. `lifespan` exécute : `resolve_paths` → `ensure_dirs` → `enforce_private_permissions` → `configure_logging` → `lock.acquire()` → `db_manager.initialize()` → `apply_migrations(pre_migration_backup_dir=...)` → `enforce_private_permissions` → `application.state.*` → `yield` → `finally`: `db_manager.close()` → `lock.release()` → `shutdown_logging()`. | En `L2.3`, `ReminderWorker.start()` sera appelé **après** les migrations et `application.state`, et `await ReminderWorker.stop()` sera appelé **avant** `db_manager.close()` dans `finally:`. |
| **Journalisation & audit** | `backend/app/core/logging.py`, migration `002` | `get_logger(name)` écrit du JSONL redacté (`0o600`). `SENSITIVE_KEY_EXACT` masque notamment **`body`**, `content`, `email`, etc. La table SQLite `audit_events` existe déjà et autorise `actor = 'reminder_worker'`. **Aucun helper Python `AuditRepository`/`AuditService` n'existe encore.** | Ne jamais placer de texte utilisateur (`body`, `notes`, `title`) dans les logs structurés. Un helper interne minimal pour insérer dans `audit_events` pourra être mutualisé sans créer de nouvelle table. |
| **Permissions & API** | `backend/app/core/permissions.py`, `backend/app/api/health.py` | `APIRouter(prefix="/api/v1")`, Pydantic v2 `BaseModel` avec `ConfigDict(extra="forbid")`, `Literal[...]`. `PermissionAction` contient déjà `TASK_READ`, `TASK_WRITE_MANUAL`, `REMINDER_READ`, `REMINDER_WRITE_MANUAL`. **Aucune permission `NOTIFICATION_*` n'existe encore.** | Conserver `extra="forbid"` et `/api/v1`. En `L2.5`, définir proprement le contrôle d'accès des notifications (sans affaiblir le comportement *fail-closed* de `PermissionPolicy`). |
| **Dépendances SQLite (`05`)** | `docs/05_MODELE_DONNEES.md` | `tasks.source_approval_id` et `reminders.source_approval_id` référencent `approval_requests(id)`, **table non encore créée avant `L4`**. `reminders` ne possède **pas** de colonne `is_enabled` ni de colonnes de récurrence (`rrule`). | **Risque identifié pour `L2.1`** : avec `PRAGMA foreign_keys = ON`, une contrainte `REFERENCES approval_requests(id)` doit être arbitrée avant `L2.1` (voir §7 Risques). Ne pas créer prématurément `approval_requests` ni inventer de colonne `is_enabled`/`rrule`. |
| **Environnement Linux** | Conteneur vérifié | `zoneinfo` natif fonctionnel (`/usr/share/zoneinfo/Europe/Paris`, `America/New_York`, `UTC`). Aucun binaire `notify-send`, `gdbus` ni `dbus-send` dans le conteneur headless. | Aucun paquet `tzdata` requis sur Linux standard. Le canal OS doit gérer gracieusement l'absence de `notify-send` / D-Bus (`skipped`). |

---

## 2. Conception temporelle (`RM-07`)

1. **Stockage canonique UTC** :
   - Toutes les colonnes d'instant (`due_at`, `trigger_at_utc`, `last_notified_at`, `acknowledged_at`, `completed_at`, `read_at`, `created_at`, `updated_at`) sont persistées en **UTC ISO-8601 normalisé** : `YYYY-MM-DDTHH:MM:SSZ` (sans fraction variable afin de garantir la fiabilité de l'ordre lexicographique SQLite dans les index).
   - Toute chaîne d'entrée avec décalage horaire (`+02:00`, `Z`, etc.) est convertie en UTC via `datetime.astimezone(timezone.utc)` ; les dates naïves ne sont acceptées que si un `user_timezone` IANA valide est explicitement fourni pour conversion préalable.
2. **Fuseaux horaires IANA (`zoneinfo`)** :
   - Chaque rappel conserve `user_timezone` validé strictement par `ZoneInfo(tz_name)` (`ZoneInfoNotFoundError` → erreur de validation explicite, refus des noms vides ou invalides).
   - Les conversions UTC ↔ heure locale utilisent exclusivement `zoneinfo.ZoneInfo` de la bibliothèque standard Python.
3. **Changements d'heure (DST)** :
   - **Heure ambiguë (passage à l'heure d'hiver, ex. `Europe/Paris` `02:30` répété)** : politique déterministe documentée :
     - Par défaut : **première occurrence (`fold=0`)**, avec option de rejet/avertissement si l'appelant demande le mode strict lors de la création.
     - Une fois converti en `trigger_at_utc`, l'instant UTC est unique et non ambigu : le rappel se déclenche **une seule fois**.
   - **Heure inexistante (passage à l'heure d'été, ex. `Europe/Paris` `02:30` sauté)** :
     - Détection par aller-retour `dt.astimezone(UTC).astimezone(tz)` comparé à la composante locale d'origine.
     - **Rejet explicite** recommandé avec erreur de validation métier claire (ou décalage explicite uniquement si demandé par l'utilisateur — jamais de glissement silencieux).
4. **Horloge injectable pour tests déterministes** :
   - Protocole `Clock` (`def now_utc(self) -> datetime`) avec `SystemClock` en production et `FakeClock` en test (avance contrôlée sans `sleep()` réel).
5. **Échéances passées au redémarrage & anti-rafale** :
   - Seuil de grâce configurable : `DEFAULT_GRACE_WINDOW_SECONDS = 120` (2 minutes).
   - Lors d'un cycle de scrutation avec instant courant `now`:
     - `trigger_at_utc > now` : rappel futur conservé en `scheduled`.
     - `now - grace_window <= trigger_at_utc <= now` : rappel **dû** (`due`) → notification `reminder_due`.
     - `trigger_at_utc < now - grace_window` : rappel **manqué** (`missed`) → notification `reminder_missed` (marquée « En retard »).
   - **Politique sans rafale** : comme le modèle `L2` est strictement **ponctuel**, un rappel manqué ne génère **au plus qu'une seule notification** `reminder_missed` pour son `trigger_at_utc` courant, puis passe en `notified`. Un rappel déjà en `notified`, `acknowledged` ou `cancelled` n'est jamais re-déclenché.

---

## 3. Architecture du worker asynchrone (`H-07` — `ADR-012`)

### 3.1 Cycle de vie
- **Instanciation** : `ReminderWorker(db_path=..., clock=..., poll_interval_seconds=15.0, grace_window_seconds=120, notification_adapter=...)`.
- **Import neutre** : aucun démarrage automatique à l'import du module.
- **Démarrage (`start()`)** : vérifie qu'aucune tâche interne n'est déjà active (garde idempotente / refus de double démarrage), crée un `asyncio.Event` d'arrêt et une tâche nommée `asyncio.create_task(self._run_loop(), name="adminia-reminder-worker")`.
- **Exécution initiale immédiate** : un premier `run_once()` s'exécute dès le démarrage pour détecter et rattraper sans délai les rappels échus ou manqués pendant l'arrêt.
- **Boucle périodique** : attend `asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval_seconds)` — arrêt quasi immédiat dès que `stop_event.set()` est appelé.
- **Arrêt propre (`stop()`)** : positionne `_stop_event`, attend la tâche avec timeout borné (`5 s`), annule coopérativement (`CancelledError`) si nécessaire, purge la référence `_task = None`, sans laisser de tâche orpheline.

### 3.2 Intégration dans `lifespan` FastAPI (`backend/app/main.py` — prévu en `L2.3`)
1. `lock.acquire()` (garantit l'absence de second processus AdminIA).
2. `db_manager.initialize()` + `apply_migrations(..., pre_migration_backup_dir=paths.backups_dir)`.
3. `await worker.start()` (enregistré sur `application.state.reminder_worker`).
4. `yield`.
5. `finally:` : **`await worker.stop()`** (en premier, avant fermeture de la base et libération du verrou) → `db_manager.close()` → `lock.release()` → `shutdown_logging()`.

### 3.3 Prévention de la concurrence & exécution non bloquante
- **Inter-processus** : assurée par `ProcessLock` (`fcntl.flock`, `0o600`, `O_NOFOLLOW`).
- **Intra-processus** : une seule tâche `ReminderWorker._task` active, refus d'un second `start()`.
- **Transactions SQLite courtes et thread-safety** :
  - Chaque appel `run_once()` exécute une fonction synchrone bornée via `asyncio.to_thread(...)` qui ouvre **sa propre connexion SQLite éphémère** (`open_connection(db_path, ...)` avec `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, `WAL`), traite un lot borné (ex. `LIMIT 50`), commite et **ferme immédiatement** la connexion.
  - Aucune opération réseau, IA, Google ou `sleep()` bloquant n'intervient dans la transaction ni dans la boucle `asyncio`.

### 3.4 Stratégie transactionnelle et idempotence (`RM-08`)
- **Clé d'idempotence déterministe** :
  ```text
  idempotency_key = f"reminder:{reminder_id}:{trigger_at_utc}"
  ```
  - Survit aux redémarrages et aux crashs.
  - Empêche strictement toute double notification (`reminder_due` ET `reminder_missed` partagent la même clé pour une même occurrence `trigger_at_utc`).
  - Lors d'un **`snooze`**, `trigger_at_utc` est remplacé par la nouvelle échéance future → nouvelle clé d'idempotence légitime pour la nouvelle occurrence.
- **Séquence atomique par rappel (dans `with transaction(conn):` — `BEGIN IMMEDIATE`)** :
  1. Sélectionner les rappels candidats :
     `WHERE status IN ('scheduled', 'snoozed') AND trigger_at_utc <= ? ORDER BY trigger_at_utc ASC LIMIT ?` (exploite `idx_reminders_due`).
  2. Pour chaque candidat, tenter une transition conditionnelle (`UPDATE ... SET status = ?, last_notified_at = ?, updated_at = ? WHERE id = ? AND status IN ('scheduled', 'snoozed') AND trigger_at_utc = ?`).
     - Si `rowcount == 0` : un autre traitement concurrent (ex. `cancel`/`snooze`/`acknowledge` ou second worker en test de concurrence) a déjà agi → **ignorer silencieusement**.
  3. Insérer la notification in-app avec `INSERT OR IGNORE INTO notifications (..., idempotency_key, os_delivery_status) VALUES (..., ?, 'pending')`.
     - La contrainte `UNIQUE(idempotency_key)` interdit tout doublon même en cas de concurrence directe.
  4. Insérer une trace minimale dans `audit_events` (`actor='reminder_worker'`, `event_type='reminder.due'` ou `'reminder.missed'`, sans texte sensible dans `metadata_json`).
  5. `COMMIT` (libération immédiate du verrou d'écriture SQLite).
- **Livraison OS *hors transaction* (`L2.4`)** :
  - Seulement **après** le `COMMIT`, appeler `NotificationDeliveryAdapter.deliver(...)` avec timeout borné.
  - Mettre à jour `notifications.os_delivery_status` en `sent`, `skipped` ou `failed` dans une seconde transaction minuscule.
  - En cas de crash entre le `COMMIT` et l'envoi OS : la notification in-app est **déjà persistée** (zéro perte).

### 3.5 Gestion des erreurs et récupération après crash
- Une exception sur **un rappel** est attrapée, annulée par `ROLLBACK`, journalisée (ID du rappel + type d'erreur redacté, sans titre/corps), et ne bloque **pas** le traitement des autres rappels ni la boucle du worker.
- Une erreur transitoire `sqlite3.OperationalError` (`locked` / `busy`) est journalisée en `WARNING` et retentée automatiquement au cycle suivant (les rappels restent `scheduled`/`snoozed`, aucune perte).

---

## 4. Machine d'états des rappels et règles `snooze` / `acknowledge`

Alignée sur `docs/02_ANALYSE_FONCTIONNELLE.md` (§4.2) et `docs/05_MODELE_DONNEES.md` (§3.4) :
- **Statuts valides** : `scheduled`, `due`, `missed`, `notified`, `snoozed`, `acknowledged`, `cancelled`.
- **Transitions principales** :
  - Création → `scheduled`
  - Worker à l'échéance (dans la grâce) → transition logique `due` puis émission notification → `notified`
  - Worker après la grâce → transition logique `missed` puis émission notification → `notified`
  - `snooze` (depuis `due`, `missed`, `notified`, `scheduled` ou `snoozed`) → met à jour `trigger_at_utc`, incrémente `snooze_count`, passe en `scheduled` (ou `snoozed` transitoire puis `scheduled` selon contrat API `L2.4`) ; **refusé** sur `acknowledged` et `cancelled`.
  - `acknowledge` (idempotent) → renseigne `acknowledged_at` (UTC), passe en `acknowledged` (état terminal ; stoppe tout déclenchement futur).
  - `cancel` → passe en `cancelled` (état terminal ; refusé sur `acknowledged`).
- **Tâche liée terminée/annulée** : la décision explicite sera appliquée dans le service de rappels (`L2.3`), sans anticiper cette logique dans le service de tâches (`L2.2`). Par défaut recommandé : **ne pas supprimer ni annuler silencieusement** les rappels existants (les conserver lisibles avec le statut de leur tâche, et laisser l'utilisateur décider).

---

## 5. Décision sur les récurrences

- **Constat** : `docs/05_MODELE_DONNEES.md` ne prévoit **aucune colonne de récurrence** (`rrule`, fréquence, fin, occurrences générées). Tous les rappels du MVP sont **ponctuels**.
- **Coût d'ajout des récurrences simples** : exigerait au minimum de nouvelles colonnes de schéma, une gestion d'exceptions par occurrence, des règles DST dédiées à la génération répétée (`Europe/Paris` 02:30 quotidien), une politique de rafale/regroupement après arrêt prolongé de la machine (ex. 30 jours éteint), et une modification des clés d'idempotence et tests.
- **Décision (`L2.0`)** : **reporter les récurrences (simples et `RRULE`) post-MVP (Phase 2)**. Le moteur `L2` se concentre exclusivement sur les rappels ponctuels avec une fiabilité maximale.

---

## 6. Architecture de fichiers cible pour `L2` (sans modification en `L2.0`)

| Lot | Fichiers prévus | Tests obligatoires |
|---|---|---|
| `L2.1` | `backend/app/db/schema/003_init_tasks_reminders_notifications.sql` | Tests schéma, contraintes, FK, index, idempotence |
| `L2.2` | `backend/app/schemas/tasks.py`, `backend/app/services/task_service.py` (et repo si pertinent) | `T-04` |
| `L2.3` | `backend/app/core/clock.py`, `backend/app/schemas/reminders.py`, `backend/app/services/reminder_service.py`, `backend/app/services/reminder_worker.py`, câblage `lifespan` dans `main.py` | `T-06`, `T-07`, `T-08` |
| `L2.4` | `backend/app/schemas/notifications.py`, `backend/app/services/notification_service.py`, `backend/app/connectors/notifications/base.py`, `linux_desktop.py` | `T-09`, `T-10` |
| `L2.5` | `backend/app/api/tasks.py`, `backend/app/api/reminders.py`, `backend/app/api/notifications.py` | Tests API HTTP/contrats/erreurs |
| `L2.6` | Recette finale `docs/rapports/RECETTE_L2.md` | Non-régression `L1` + `T-04`, `T-06`–`T-10` |

---

## 7. Risques identifiés et mitigations

| Risque | Sévérité | Mitigation prévue |
|---|---|---|
| **FK `source_approval_id REFERENCES approval_requests(id)` avant `L4`** | **Élevée** | `approval_requests` n'existe pas encore en `L2.1`. Deux choix propres à arbitrer au démarrage de `L2.1` : (a) conserver la colonne `source_approval_id TEXT NULL` **sans clause `REFERENCES`** jusqu'à la migration `L4` (recommandé en SQLite car `ALTER TABLE` ne rajoute pas facilement de FK — ou recréation contrôlée en `L4` avec sauvegarde pré-migration), ou (b) créer `approval_requests` dès `L2.1` (non souhaité car hors périmètre `L2`). **Option (a) recommandée** (avec `CHECK (origin = 'manual' OR source_approval_id IS NOT NULL)` pour protéger l'invariant). |
| **Thread-safety de `DatabaseManager._open_connections`** | Moyenne | Dans `L2.3`, `ReminderWorker` ouvre et ferme une connexion locale éphémère à l'intérieur de sa fonction exécutée via `asyncio.to_thread()` (`check_same_thread=True` respecté). |
| **Absence de permission `NOTIFICATION_*` dans `PermissionPolicy`** | Faible | Traiter explicitement la règle d'autorisation des notifications lors de `L2.4`/`L2.5` sans contourner le mode *fail-closed*. |
| **Fuite de contenu personnel dans les logs** | Moyenne | Ne jamais loguer `body`, `notes` ni `title` d'un rappel ou d'une notification ; loguer uniquement `reminder_id`, `notification_id`, `kind`, `status`, `os_delivery_status`. |
| **Injection de commandes via `notify-send`** | Critique (mitigée) | `asyncio.create_subprocess_exec` strictement (`shell=False`), séparateur `--`, troncature longueur, timeout borné (`ADR-013`). |
| **Déclenchement double lors de concurrence `worker`/`snooze`** | Élevée (mitigée) | `BEGIN IMMEDIATE` + `UPDATE ... WHERE status IN (...) AND trigger_at_utc = ?` + `UNIQUE(idempotency_key)` sur `notifications`. |
| **Heure locale inexistante ou ambiguë (DST)** | Moyenne (mitigée) | `zoneinfo` + détection d'aller-retour UTC (`fold=0` documenté pour heure ambiguë ; rejet explicite pour heure inexistante). |
| **Couverture `L1` / CI distante `R5`** | Faible *(levée en `L2.6.2`)* | Confirmer la CI GitHub `.github/workflows/ci.yml` verte sur `main` *(clôture : `R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`, Run `#5` / `52575904237`)*. |
