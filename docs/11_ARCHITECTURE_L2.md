# 11 — Architecture L2 : tâches, rappels et notifications locales

> **Statut du document** : Conception L2.0 rédigée — aucune implémentation métier
> **Version** : 1.0.0
> **Date** : 24 décembre 2026
> **Périmètre** : audit L1, arbitrages H-07/H-02 et conception uniquement. Aucun code applicatif, aucune migration SQL, aucune dépendance et aucun commit/push.

---

## 1. Audit du socle L1 réel

### 1.1 `DatabaseManager` et SQLite

Le code réel est dans `backend/app/db/connection.py` :

- le chemin doit être absolu, ne pas être un lien symbolique et résider dans un répertoire privé (`0o700`) ; la base et ses fichiers auxiliaires sont restreints (`0o600`) ;
- chaque connexion utilise `sqlite3.connect(..., isolation_level=None)`, `row_factory = sqlite3.Row`, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000` par défaut et `synchronous = NORMAL` ;
- `initialize()` active et vérifie le mode WAL puis ferme sa connexion ; `connect()` ouvre une nouvelle connexion suivie et vérifie que WAL est actif ;
- `connection()` est un context manager qui ferme et retire la connexion du registre ; `close()` ferme les connexions restantes ;
- `transaction()` utilise `BEGIN IMMEDIATE`, annule en cas d'exception et valide à la fin. Une transaction imbriquée est refusée.

Conséquences pour L2 : SQLite reste synchrone et les écritures sont sérialisées. WAL permet les lectures concurrentes mais un seul écrivain à la fois. Il faut des transactions courtes, des connexions non partagées entre threads et un déport des appels bloquants hors de la boucle `asyncio`. Le registre des connexions de `DatabaseManager` n'est pas une primitive de synchronisation inter-threads.

### 1.2 Migrations

Le mécanisme réel est dans `backend/app/db/migrations.py` :

- découverte des fichiers `NNN_slug.sql`, tri par numéro, refus des doublons, liens symboliques et noms invalides ;
- SHA-256 du contenu exact du fichier, comparaison avec `schema_migrations`, refus d'une migration altérée ou orpheline ;
- découpage avec `sqlite3.complete_statement`, sans `executescript`, pour éviter un commit implicite ;
- chaque migration nouvelle est exécutée dans sa propre transaction `BEGIN IMMEDIATE`, avec insertion de sa ligne `schema_migrations` dans la même transaction ;
- `PRAGMA foreign_keys = OFF` est refusé et l'état des clés étrangères est revérifié ;
- une sauvegarde préalable est créée si un répertoire de sauvegarde est fourni et si la base existe déjà ; son échec est *fail-closed*.

Une migration en échec est annulée, mais les migrations précédentes déjà validées dans le même appel ne sont pas annulées. L2.1 devra tester ce comportement précis plutôt que supposer un rollback global du lot.

### 1.3 Lifespan FastAPI

`backend/app/main.py` ne démarre aucun worker à l'import. Dans le lifespan :

1. résolution et durcissement des chemins XDG, configuration de la journalisation ;
2. acquisition de `ProcessLock` ;
3. initialisation SQLite et application des migrations avec sauvegarde préalable ;
4. initialisation de `application.state` ;
5. `yield` ;
6. à la sortie : fermeture de `DatabaseManager`, libération du verrou et fermeture de la journalisation.

L2 ajoutera un worker dans ce cycle de vie, après les migrations et avant le `yield`, avec arrêt et attente du worker **avant** `db_manager.close()`. Un échec de démarrage du worker doit provoquer un arrêt propre du lifespan.

### 1.4 Journalisation et audit

- `backend/app/core/logging.py` expose `get_logger(name)`, `configure_logging(...)` et `shutdown_logging(...)`. Les logs sont JSONL locaux, avec rotation privée et redaction récursive des clés, valeurs, messages et exceptions.
- Les événements strukturés utilisent notamment `extra={"event": ..., "context": {...}}`.
- La table `audit_events` existe depuis la migration `002`, avec `actor` limité notamment à `reminder_worker`, `metadata_json` validé par `json_valid()` et index sur `created_at`.
- **Il n'existe actuellement aucun service ou repository d'audit Python et aucun écrivain applicatif vers `audit_events`.** La table ne doit pas être recréée. L2 devra définir un petit service d'insertions append-only, sans titre/corps de notification ni secret dans `metadata_json`.
- Les logs JSON et `audit_events` sont deux canaux distincts ; aucun ne doit être supposé automatisé par l'autre.

### 1.5 Conventions Pydantic et API

- Pydantic v2 est utilisé avec `ConfigDict(extra="forbid")` ; les champs énumérés sont typés avec `Literal` et les validations avec `Field`/`field_validator`.
- Les routes actuelles utilisent `APIRouter(prefix="/api/v1")`, des fonctions async et `Request.app.state`.
- La route santé est minimale et ne contient aucun accès SQL. Il n'existe pas encore de gestion d'erreurs métier globale ni de routes métier.
- Les futures routes L2 seront minces : validation Pydantic, appel au service, conversion d'erreurs métier en HTTP ; aucun SQL ou calcul métier dans les routes.
- `backend/pyproject.toml` ne contient pas `pytest-asyncio`, malgré sa mention dans la stratégie de tests. L2.0 n'ajoute pas de dépendance ; les tests async pourront utiliser `asyncio.run` en tests pytest synchrones, ou une dépendance devra être validée séparément avant L2.3.

### 1.6 Contraintes de concurrence SQLite

- `BEGIN IMMEDIATE` sérialise les écrivains et `busy_timeout` attend une contention brève.
- Le verrou `ProcessLock` empêche deux processus AdminIA, mais pas deux workers dans un même processus ni un accès concurrent depuis des tests.
- La sécurité contre les doubles traitements repose donc sur trois mécanismes cumulés : un seul worker par application, des transitions conditionnelles avec vérification de `rowcount`, et l'unicité de `notifications.idempotency_key`.
- Une connexion SQLite ne doit pas être partagée entre des tâches async ou des threads. Chaque transaction courte sera ouverte, utilisée et fermée dans le même contexte d'exécution.

---

## 2. Arbitrage H-07 — `asyncio` contre APScheduler

Le tableau complet est dans [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio-sqlite.md).

**Décision : `asyncio` natif + worker unique + échéances persistées dans SQLite.** APScheduler est écarté pour L2 : ses jobstores et politiques de *misfire* ajouteraient une dépendance et une seconde source de planification sans améliorer la garantie fondamentale, qui repose sur SQLite.

---

## 3. Arbitrage H-02 — notifications

La décision complète est dans [ADR-013](./adr/ADR-013-notifications-in-app-canal-linux-optionnel.md).

**Décision : la notification in-app SQLite est le canal de référence ; le canal Linux D-Bus freedesktop est un adaptateur secondaire optionnel.**

L'ordre obligatoire est :

```text
transaction SQLite (notification + statut du rappel + audit)
    -> commit
    -> adaptation OS optionnelle, avec timeout
    -> mise à jour du statut OS sans annuler la notification in-app
```

Si D-Bus ou le service desktop est absent, la notification reste en base avec `os_delivery_status = skipped` ou `failed`. Aucune erreur OS ne peut supprimer la notification ou bloquer les rappels suivants. La liaison D-Bus concrète et toute dépendance éventuelle seront arbitrées avant L2.4.

---

## 4. Architecture cible L2 (conception seulement)

Les modules suivants sont des **cibles**, pas des fichiers créés en L2.0 :

```text
backend/app/
├── services/
│   ├── task_service.py          # règles métier des tâches
│   ├── reminder_service.py      # création, modification, snooze, acknowledge
│   ├── reminder_worker.py       # scan asyncio, reprise, transactions
│   └── notification_service.py  # persistance in-app et adaptation OS
├── connectors/notifications/
│   ├── interfaces.py            # NotificationChannel / DeliveryResult
│   └── linux_dbus.py            # adaptateur Linux optionnel, à implémenter en L2.4
└── api/                         # routes minces, uniquement en L2.5
```

Les repositories SQLite suivront les conventions L1 et ne seront pas dupliqués entre services. Les routes ne contiendront aucun SQL. Le worker n'importe ni orchestrateur, ni connecteur IA, ni connecteur Google, ni module réseau.

---

## 5. Politique temporelle

### 5.1 Stockage UTC

- Les instants métier sont stockés en `TEXT` ISO-8601 UTC canonique : **`YYYY-MM-DDTHH:MM:SSZ`** (précision à la seconde, suffixe `Z`).
- Toute valeur entrante est convertie en datetime conscient en UTC avant normalisation. Les datetime naïfs sont refusés pour les instants persistés.
- Les comparaisons métier se font sur des instants UTC, pas sur l'heure locale. Les index sur `trigger_at_utc` supposent ce format canonique.
- Les horodatages techniques L1 existants ne sont pas réécrits. Si une précision subseconde est nécessaire plus tard, elle fera l'objet d'une migration et d'une ADR, pas d'un changement implicite.

### 5.2 Fuseaux IANA et `zoneinfo`

- `user_timezone` stocke un identifiant IANA valide (`ZoneInfo`, par exemple `Europe/Paris`).
- Une heure locale saisie est convertie en UTC avant persistance. Les heures **ambiguës** (retour d'heure d'été) et **inexistantes** (passage à l'heure d'été) sont refusées avec une erreur de validation ; l'utilisateur doit choisir un instant non ambigu ou fournir explicitement un instant UTC.
- La conversion UTC -> local pour l'affichage utilise toujours le fuseau IANA courant. Un changement d'heure ne modifie pas `trigger_at_utc` : l'instant persisté reste le même, seule la représentation locale peut changer.
- Les tests T-07 couvrent les deux transitions DST, les heures ambiguës/inexistantes et les conversions UTC -> local.

### 5.3 Échéances passées au redémarrage

- Au premier scan après démarrage, les rappels `scheduled` dont `trigger_at_utc <= now_utc` sont détectés.
- Une échéance en retard de **300 secondes ou moins** est traitée comme `due` ; au-delà, comme `missed`. Ce seuil est une constante de conception injectable dans les tests.
- Un rappel déjà `due` ou `missed` mais sans notification persistée est repris : le crash entre la transition et la notification ne le perd pas.
- Les rappels futurs restent `scheduled`. Les rappels `cancelled` ou `acknowledged` ne sont jamais redéclenchés.

### 5.4 Rattrapage sans rafale

- Pour un rappel ponctuel, une occurrence est identifiée par `reminder.id` et son `trigger_at_utc` canonique. La clé est `reminder:{id}:{trigger_at_utc}` ; la contrainte unique de `notifications.idempotency_key` est l'ultime garde-fou.
- Au maximum **une notification in-app par occurrence**, même après plusieurs redémarrages ou deux scans concurrents.
- Les rappels distincts en retard sont persistés en lots bornés. Pour éviter une rafale OS au redémarrage, **au plus une notification OS est tentée par lot de rattrapage** (la plus récente) ; les autres notifications restent disponibles in-app avec `os_delivery_status = skipped`. Cette limitation OS est assumée et documentée ; elle ne supprime aucune notification in-app.
- Les récurrences ne sont pas expansées en L2 : il n'y a donc pas de génération de toutes les occurrences passées.

### 5.5 Horloge et tests déterministes

- L'horloge métier est injectée et retourne un datetime UTC conscient. `time.monotonic()` est réservé au rythme de surveillance, jamais aux échéances métier.
- Les tests appellent le scan avec une horloge factice et une attente contrôlée ; aucun `sleep()` réel ne conditionne les règles métier.
- Les tests de reprise simulent un crash avant/après commit et vérifient l'absence de doublons.

---

## 6. Cycle de vie et conception du worker

### 6.1 Cycle de vie

```text
import du module (aucun worker)
    -> lifespan : migrations terminées
    -> création d'un seul ReminderWorker
    -> démarrage de la tâche asyncio
    -> scan immédiat puis surveillance périodique
    -> signal d'arrêt : arrêt coopératif et attente de la tâche
    -> fermeture SQLite et verrou
```

- Fréquence de surveillance proposée : **1 seconde**, avec un scan initial immédiat et des lots bornés (100 rappels par scan). Ces valeurs sont injectables pour les tests.
- Un `asyncio.Lock` et une référence unique à la tâche empêchent deux workers dans le processus. Le verrou de processus L1 et les transactions SQLite protègent les autres cas.
- L'arrêt positionne un événement de stop, attend la tâche avec un timeout borné, puis annule coopérativement si nécessaire. Aucun worker ne doit survivre à la fermeture du lifespan.
- Les erreurs SQLite transitoires (`locked`/`busy`) entraînent un rollback et une nouvelle tentative au prochain cycle, avec un backoff borné. Les exceptions inattendues sont journalisées avec redaction et ne doivent pas provoquer une boucle serrée. Une erreur de configuration irrécupérable arrête proprement le worker et le lifespan.

### 6.2 Transactions et idempotence

Pour chaque occurrence, le worker suit une séquence récupérable :

1. **Transition de réclamation** dans `BEGIN IMMEDIATE` : `scheduled -> due` ou `scheduled -> missed` avec condition sur le statut et vérification de `rowcount == 1`. Si la transition est impossible, un autre worker a traité ou annulé le rappel.
2. **Transaction de persistance** : nouvelle lecture du rappel, insertion de la notification avec `INSERT ... ON CONFLICT DO NOTHING`, mise à jour du statut final (`notified` ou `missed`) et `last_notified_at`, insertion de l'audit dans la même transaction.
3. **Commit atomique** : si une étape échoue, tout est annulé et le scan suivant reprendra depuis `due`/`missed` sans notification.
4. **Canal OS après commit** : son succès ou son échec ne change pas la transaction in-app.

La notification est insérée avec `os_delivery_status = 'pending'`, puis ce statut devient `sent`, `skipped` ou `failed` après la tentative OS. L'audit n'est inséré que si une transition effective ou une nouvelle notification est constatée, afin de ne pas dupliquer les événements lors d'une reprise.

Les transitions `snooze`, `acknowledge` et `cancel` sont elles aussi conditionnées au statut courant. Un snooze exige une nouvelle échéance UTC strictement future, borne la durée, incrémente `snooze_count` et conserve les notifications existantes ; il n'est possible que sur un rappel non `cancelled` et non `acknowledged`. Un acquittement est idempotent et interdit tout nouveau déclenchement de l'occurrence ponctuelle. Les historiques de snooze/acknowledge sont écrits dans `audit_events`, sans recréer cette table.

### 6.3 Récupération après crash

| Point de crash | État SQLite après redémarrage | Comportement |
|---|---|---|
| Avant commit de la réclamation | Rappel toujours `scheduled` | Nouveau scan normal. |
| Après réclamation, avant notification | `due`/`missed`, `last_notified_at` nul | Reprise de la persistance de la notification. |
| Après commit notification/statut, avant OS | Notification in-app présente | Aucun doublon in-app ; livraison OS au mieux, sans retry automatique implicite. |
| Échec D-Bus | Notification in-app présente, statut OS `failed`/`skipped` | Continuer les autres rappels. |

---

## 7. Récurrences

**Décision : reporter les récurrences, y compris les récurrences simples, à une phase post-L2.** Aucun RRULE ni moteur de récurrence n'est prévu dans L2.

Le coût serait disproportionné avant la stabilisation du moteur ponctuel : stockage des règles, instances ou table d'occurrences, fuseaux/DST, annulation et snooze par occurrence, clés d'idempotence, migrations et tests de reprise. Ces éléments compromettraient la fiabilité du moteur ponctuel. Une évolution future exigera une ADR et une décision documentaire distincte ; la roadmap conserve les RRULE avancés en phase 2.

---

## 8. Décisions ouvertes et risques

### 8.1 Décision de report de L2.1 — clé étrangère vers `approval_requests`

`docs/05_MODELE_DONNEES.md` définit `tasks.source_approval_id` et `reminders.source_approval_id` comme des FK vers `approval_requests(id)`, mais cette table est prévue pour L4 et **n'existe pas après L1**.

Un test SQLite isolé a confirmé le comportement : `CREATE TABLE child (... REFERENCES parent(id))` réussit si `parent` est absent, mais **toute insertion dans `child` échoue ensuite avec `OperationalError: no such table: main.parent`**, même lorsque la valeur de la FK est `NULL`.

L2.1 ne peut donc pas créer exactement ces FK sans table `approval_requests`. Le propriétaire a arbitré le **report de L2.1** le 24 décembre 2026, sans divergence de schéma. Les options examinées étaient :

| Option | Conséquence | Avis |
|---|---|---|
| Créer `approval_requests` en L2.1 | Respecte les FK du modèle, mais avance une table L4 hors périmètre. | Non recommandé. |
| Conserver les colonnes sans FK temporairement, puis ajouter la FK en L4 | Permet L2.1, mais exige une divergence documentée et une migration de reconstruction ultérieure. | Solution possible **uniquement avec validation explicite**. |
| Reporter L2.1 | Respecte strictement le modèle gelé. | **Choisi par le propriétaire le 24 décembre 2026.** |

**Verdict L2.0 : L2.1 est reporté sur décision du propriétaire.** Les arbitrages H-07/H-02 sont documentés ; aucune implémentation L2.1 ne doit commencer sans nouvelle instruction explicite.

### 8.2 Autres points ouverts

- **L2.4, non bloquant pour L2.1** : choisir la liaison D-Bus concrète et valider toute dépendance avant implémentation du canal Linux.
- **L2.3, non bloquant pour L2.1** : choisir entre tests async avec `asyncio.run` ou ajout validé de `pytest-asyncio`.
- `H-05` (OCR) et `H-09` (packaging) restent ouvertes hors périmètre L2.
- La table `audit_events` est append-only par convention applicative ; aucune contrainte SQL n'empêche aujourd'hui une modification ou suppression manuelle.

### 8.3 Risques principaux à couvrir par les tests L2

| Risque | Parade conception |
|---|---|
| Perte après arrêt brutal | Statuts persistés, reprise `due`/`missed`, transactions atomiques. |
| Doublons après deux scans | Transition conditionnelle + `idempotency_key` unique + relecture dans la transaction. |
| Contention SQLite | Transactions courtes, `BEGIN IMMEDIATE`, busy timeout, pas de connexion partagée. |
| Blocage de la boucle async | Déport des appels SQLite/OS bloquants, timeouts et backoff borné. |
| Changement d'heure | UTC persisté, `zoneinfo`, refus des locales ambiguës/inexistantes. |
| Rafale après redémarrage | Lots bornés, une occurrence = une notification in-app, coalescence OS. |
| Perte via canal OS | In-app commité avant OS ; échec OS non destructeur. |
| Fuite dans logs/audit | IDs et codes uniquement, redaction JSON, métadonnées expurgées. |

---

## 9. Livrables L2.0 et verdict

- [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio-sqlite.md) : H-07.
- [ADR-013](./adr/ADR-013-notifications-in-app-canal-linux-optionnel.md) : H-02.
- Présent document : audit, architecture, politique temporelle, worker, idempotence, récurrences et risques.
- Roadmap et contexte actualisés pour refléter L2.0, sans démarrer L2.1.

**Verdict : L2.0 est documenté ; L2.1 est reporté sur décision explicite du propriétaire en raison des FK `approval_requests`. Aucun début de L2.1, aucune modification du code applicatif, aucune migration, aucune dépendance, aucun commit/push.**
