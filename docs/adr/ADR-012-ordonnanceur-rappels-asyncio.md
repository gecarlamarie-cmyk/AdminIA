# ADR-012 — Ordonnanceur interne de rappels basé sur `asyncio` natif et SQLite (`H-07`)

- **Statut** : Acceptée / Validée (`L2.0` — validée par le propriétaire le 27 décembre 2026)
- **Date** : 27 décembre 2026
- **Décision associée** : `H-07`
- **Références** : `ADR-002`, `ADR-003`, `ADR-008`, `docs/05_MODELE_DONNEES.md`, `docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md`

---

## Contexte

AdminIA exécute un backend unique Python 3.11+ / FastAPI local sur `127.0.0.1`, protégé par un verrou d'instance unique (`ProcessLock`, `fcntl.flock`) et adossé à SQLite en mode `WAL` (`PRAGMA foreign_keys = ON`, sans ORM). Le modèle de données de référence (`docs/05_MODELE_DONNEES.md`) définit des **rappels ponctuels** stockés en UTC (`reminders.trigger_at_utc`) avec fuseau horaire IANA (`reminders.user_timezone`) et des notifications munies d'une clé d'idempotence unique (`notifications.idempotency_key`).

Deux approches étaient en concurrence pour l'hypothèse ouverte **`H-07`** :
1. **`asyncio` natif** : boucle coopérative de scrutation SQLite lancée dans le `lifespan` FastAPI.
2. **`APScheduler`** : ordonnanceur tiers (v3.x / v4.x) embarqué dans le processus.

## Analyse comparative

| Critère | `asyncio` natif + SQLite | `APScheduler` |
|---|---|---|
| **Persistance des échéances** | Source de vérité unique dans la table `reminders` (aucun état mémoire critique). | Double source de vérité (job store APScheduler + table métier `reminders`), risque de désynchronisation. |
| **Redémarrage du processus** | Reprise immédiate par requête indexée `idx_reminders_due` sur `reminders(status, trigger_at_utc)`. | Nécessite synchronisation/reconstitution des jobs ou un `SQLAlchemyJobStore` (contraire à la décision « sans ORM »). |
| **Rattrapage des échéances manquées** | Politique explicite et déterministe (`due` vs `missed`, zéro rafale, 1 notification par occurrence). | Politiques `misfire_grace_time`/`coalesce` implicites, moins transparentes et plus délicates à tester. |
| **Concurrence** | Un seul processus (`ProcessLock`), un seul worker, transactions courtes `BEGIN IMMEDIATE` + `UNIQUE(idempotency_key)`. | Risque d'exécutions concurrentes ou de threads internes supplémentaires face aux verrous SQLite (`SQLITE_BUSY`). |
| **Simplicité de maintenance** | Bibliothèque standard Python, ~150 lignes lisibles, zéro magie cachée. | API divergente entre v3 (stable) et v4 (refonte majeure asynchrone), surface de bug accrue. |
| **Dépendances supplémentaires** | **Aucune** (`asyncio`, `zoneinfo`, `sqlite3` déjà inclus dans Python 3.11+). | Dépendance externe supplémentaire (et potentiellement `SQLAlchemy` pour persistance SQL). |
| **Tests déterministes** | Horloge injectable (`Clock`) + méthode `run_once()` testable sans `sleep()` réel. | Tests plus lourds et couplés au cycle interne de l'ordonnanceur. |
| **Compatibilité FastAPI / SQLite** | Intégration native dans `lifespan` (`create_task` + `Event` d'arrêt + `cancel` coopératif). | Intégration possible mais superflue en mono-instance et hors ORM. |

## Décision

Retenir **`asyncio` natif avec scrutation périodique de SQLite** comme ordonnanceur interne du moteur de rappels (**`H-07`**) :
- **Aucun rappel ne dépend d'un état uniquement en mémoire** : SQLite (`reminders` et `notifications`) est l'unique source de vérité.
- Le worker (`ReminderWorker`) est démarré et arrêté explicitement dans le `lifespan` FastAPI, **jamais à l'import du module**.
- Une instance unique est garantie par `ProcessLock` (`fcntl.flock`) et par une garde interne sur la tâche `asyncio`.
- L'horloge est injectable (`Clock`) et un passage unitaire (`tick()` / `run_once()`) est exposé pour des tests 100 % déterministes sans `sleep()` réel.
- Les accès SQLite bloquants exécutés hors boucle événementielle ouvrent leur propre connexion éphémère (respect strict de `check_same_thread=True`, défaut `sqlite3`).
- **Récurrences avancées (`RRULE`)** : explicitement **exclues** de `L2` (modèle de référence strictement ponctuel ; reportées post-MVP).

## Alternatives écartées

- **`APScheduler` (v3 ou v4)** : ajoute une dépendance, un job store redondant (souvent couplé à SQLAlchemy, contraire à `ADR-003` / sans ORM), et complique le rattrapage déterministe des rappels manqués ainsi que la synchronisation avec les opérations `snooze`/`acknowledge`/`cancel`.
- **`cron` / timers `systemd` externes** : couplage fort à l'environnement utilisateur, perte de contrôle transactionnel, gestion complexe des tests et de la portabilité.

## Conséquences

- **Positives** : zéro nouvelle dépendance, une seule source de vérité SQLite, arrêt propre et coopératif, tests rapides et déterministes (`T-06`, `T-07`, `T-08`, `T-09`).
- **Contraintes** : latence de déclenchement bornée par l'intervalle de scrutation (défaut recommandé : `15 s` — configurable, réveil immédiat possible lors de l'ajout d'un rappel imminent si besoin ultérieur). Toute requête SQLite longue ou opération bloquante est interdite sur la boucle `asyncio`.
- **Évolution future** : si des récurrences complexes (`RRULE`), fuseaux dynamiques multi-occurrences ou des charges massives apparaissaient post-MVP, une réévaluation dédiée pourra être ouverte sans casser le modèle `reminders`.
