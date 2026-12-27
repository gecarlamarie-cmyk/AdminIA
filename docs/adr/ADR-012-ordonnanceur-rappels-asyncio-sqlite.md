# ADR-012 — Ordonnanceur des rappels : `asyncio` natif et échéances SQLite (`H-07`)

- **Statut** : Acceptée (L2.0)
- **Date** : 24 décembre 2026
- **Références** : `ADR-002`, `ADR-003`, `ADR-008`, `docs/04_ARCHITECTURE_TECHNIQUE.md`, `docs/11_ARCHITECTURE_L2.md`

## Contexte

Le moteur de rappels doit être déterministe, indépendant de l'IA et du réseau, et capable de reprendre des échéances après un arrêt du backend ou de la machine. L'hypothèse `H-07` opposait une boucle `asyncio` native à `APScheduler`. Le socle L1 utilise Python 3.11+, FastAPI, SQLite stdlib en WAL et un lifespan FastAPI ; il ne contient aucun ordonnanceur métier.

## Décision

Retenir **`asyncio` natif avec un worker de rappels unique et des échéances persistées dans SQLite**.

1. SQLite est la seule source de vérité pour les rappels, leurs statuts et leurs notifications. Aucun état d'échéance ou de file de travail ne doit exister uniquement en mémoire.
2. Le worker est créé et démarré par le lifespan FastAPI après les migrations, puis arrêté avant la fermeture de `DatabaseManager`.
3. Le worker interroge périodiquement les échéances dues, avec des transactions SQLite courtes et idempotentes. Les opérations SQLite bloquantes sont isolées de la boucle événementielle (par exemple via `asyncio.to_thread`, sans partage de connexion entre threads).
4. `APScheduler` n'est pas retenu pour L2. Son apport pour les rappels ponctuels ne justifie ni une dépendance supplémentaire ni une persistance de jobs distincte.
5. Le verrou de processus L1 reste obligatoire, mais ne remplace pas les transitions conditionnelles SQLite et les clés d'idempotence.

## Comparaison des options

| Critère | `asyncio` natif + SQLite | `APScheduler` |
|---|---|---|
| Persistance des échéances | Les rappels et leurs statuts sont déjà dans SQLite ; aucune table de jobs à synchroniser. | Un jobstore persistant serait nécessaire pour restaurer les jobs ; avec SQLite stdlib, cela demanderait un adaptateur personnalisé et des conventions nouvelles. |
| Redémarrage du processus | Un scan au démarrage reconstruit immédiatement l'état à traiter depuis SQLite. | La restauration dépend du jobstore, de la sérialisation et des politiques de *misfire*. |
| Rattrapage des échéances manquées | La classification `due`/`missed` est calculée depuis `trigger_at_utc` et l'horloge injectée. | Les politiques *misfire* existent, mais leur interaction avec SQLite et les notifications doit être reconstruite. |
| Concurrence | Une tâche unique dans le processus, un verrou `asyncio` et des `UPDATE ... WHERE status = ...` dans `BEGIN IMMEDIATE`. | Des verrous de jobs/exécuteurs s'ajoutent ; SQLite reste le goulot d'étranglement des écritures. |
| Maintenance | Peu de composants, cycle de vie visible dans le lifespan. | Bibliothèque à configurer, executors, jobstores et politiques à maintenir. |
| Dépendances | Aucune dépendance supplémentaire. | Dépendance externe ; un jobstore relationnel usuel entraînerait aussi une couche ORM non prévue par L1. |
| Tests déterministes | Horloge et attente injectables, scan unitaire sans ordonnanceur temps réel. | Les tests temporels sont plus difficiles à isoler du planificateur. |
| FastAPI et SQLite | Intégration naturelle au lifespan et aux conventions SQLite L1. | Intégration possible, mais avec une deuxième abstraction de cycle de vie. |

## Conséquences

- **Positives** : moins de dépendances, reprise fondée sur les données persistées, tests hors ligne simples, cycle de vie FastAPI explicite et absence d'état caché.
- **Contraintes** : SQLite reste synchrone ; les accès bloquants ne doivent pas monopoliser la boucle `asyncio`. La concurrence entre workers est limitée par les transactions et les contraintes uniques, pas seulement par le verrou de processus.
- **Limites assumées** : une machine éteinte ne déclenche rien pendant son arrêt ; la reprise se fait au prochain démarrage. Le rattrapage ne doit pas produire de rafale de notifications OS.
- **Critère de réévaluation** : réexaminer un ordonnanceur uniquement si des besoins ultérieurs de planification complexe (récurrences avancées, files distribuées ou multi-processus) apparaissent, avec une nouvelle ADR et une décision explicite sur les dépendances.
