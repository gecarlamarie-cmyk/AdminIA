# 04 — Architecture technique

> **Statut du document** : Finalisé pour validation (Phase de conception uniquement)
> **Version** : 1.0.0
> **Date** : 21 décembre 2026
> **État du développement** : Non démarré (en attente de validation explicite)

---

## 1. Principes et décisions techniques

### 1.1 Décisions validées (fermes)
- **Déploiement local mono-poste** : processus exécuté sur l'ordinateur de l'utilisateur, lié strictement à `127.0.0.1` (cf. [ADR-001](./adr/ADR-001-deploiement-local-mono-utilisateur.md)).
- **Backend Python avec FastAPI** : API REST locale asynchrone typée avec Pydantic v2 (cf. [ADR-002](./adr/ADR-002-backend-python-fastapi.md)).
- **Persistance locale SQLite** : base embarquée fichier unique avec mode WAL, contraintes d'intégrité et recherche plein texte FTS5 — **sans PostgreSQL prématuré** (cf. [ADR-003](./adr/ADR-003-persistance-locale-sqlite.md)).
- **Orchestrateur Python interne** : machine d'états explicite légère et déterministe — **sans LangGraph prématuré** (cf. [ADR-004](./adr/ADR-004-orchestrateur-python-interne.md)).
- **Abstraction des connecteurs et fournisseur IA configurable** (cf. [ADR-006](./adr/ADR-006-fournisseur-ia-configurable.md), [ADR-007](./adr/ADR-007-connecteurs-google-oauth-lecture-seule.md)).
- **Moteur de rappels interne indépendant de l'IA** (cf. [ADR-008](./adr/ADR-008-moteur-rappels-independant-ia.md)).
- **Gestion documentaire locale** (cf. [ADR-009](./adr/ADR-009-gestion-documentaire-locale.md)).

### 1.2 Options techniques envisagées (non figées — à valider avant implémentation)
- **Interface utilisateur (H-01)** :
  - *Option A (recommandée)* : Frontend web léger (React + TypeScript + Vite) compilé et servi en local par FastAPI (ou via proxy local en dev) pour une ergonomie conversationnelle riche et un suivi temps réel (SSE).
  - *Option B* : Interface serveur légère (templates Jinja2 + HTMX) si l'on souhaite une stack 100 % Python sans outillage Node.js.
  - *Note* : quel que soit le choix retenu, l'API FastAPI reste strictement découplée de la couche de présentation.
- **Bibliothèque de notifications OS (H-02)** : adaptateur abstrait permettant de brancher une implémentation native (ex. `desktop-notifier` / `plyer` / notification système) avec repli garanti vers le centre in-app.
- **Coffre de secrets local (H-03)** : `keyring` OS en option prioritaire ; repli à arbitrer si un environnement sans keyring est utilisé.
- **Chiffrement au repos (H-04)** : SQLite standard avec permissions OS strictes (`0600` / ACL utilisateur) vs SQLCipher + chiffrement applicatif des documents.
- **Ordonnanceur de rappels (H-07)** : boucle asynchrone `asyncio` dédiée dans le processus FastAPI (interrogation SQLite toutes les 5–15 secondes) vs `APScheduler`. La boucle `asyncio` persistée en SQLite est préférée pour sa sobriété et son absence d'état caché.

---

## 2. Vue logique des couches backend

```text
adminia/ (arborescence cible indicative — non créée à ce stade)
├── app/
│   ├── main.py                  # Point d'entrée FastAPI, cycle de vie lifespan
│   ├── config.py                # Configuration typée (chemins locaux, limites, port)
│   ├── api/                     # Routeurs HTTP / SSE (versionnés /api/v1)
│   │   ├── chat.py
│   │   ├── missions.py
│   │   ├── tasks.py
│   │   ├── reminders.py
│   │   ├── notifications.py
│   │   ├── documents.py
│   │   ├── approvals.py
│   │   ├── briefing.py
│   │   ├── history.py
│   │   ├── settings.py
│   │   └── google_auth.py
│   ├── core/                    # Socle transverse
│   │   ├── permissions.py       # Politique déterministe (allowlist, fail-closed)
│   │   ├── security.py          # Jeton session local, CORS strict, CSRF, redaction
│   │   ├── secrets.py           # Abstraction SecretStore (keyring / env local)
│   │   ├── budget.py            # Comptabilisation jetons et garde-fous de coûts
│   │   ├── idempotency.py       # Gestion des clés d'idempotence
│   │   └── logging.py           # Journaux JSON structurés avec masquage
│   ├── db/                      # Persistance SQLite
│   │   ├── connection.py        # Connexion WAL, PRAGMA foreign_keys, busy_timeout
│   │   ├── migrations/          # Migrations SQL versionnées et ordonnées
│   │   └── repositories/        # Accès aux données typés par entité
│   ├── orchestrator/            # Moteur d'agent Python léger
│   │   ├── engine.py            # Machine d'états de mission, limites étapes/temps
│   │   ├── router.py            # Sélection d'intentions et agents autorisés
│   │   ├── sanitizer.py         # Neutralisation prompt injection / HTML
│   │   ├── tool_registry.py     # Registre des outils + contrôle permissions
│   │   └── agents/              # Agents spécialisés bornés
│   │       ├── gmail_agent.py
│   │       ├── calendar_agent.py
│   │       ├── document_agent.py
│   │       └── briefing_agent.py
│   ├── services/                # Services métier déterministes
│   │   ├── task_service.py
│   │   ├── reminder_service.py
│   │   ├── reminder_worker.py   # Boucle déterministe indépendante de l'IA
│   │   ├── notification_service.py
│   │   ├── approval_service.py
│   │   ├── document_service.py
│   │   ├── briefing_service.py
│   │   └── backup_service.py
│   └── connectors/              # Adaptateurs externes découplés
│       ├── interfaces.py        # Protocoles abstraits (EmailRO, CalendarRO, LLM...)
│       ├── google_oauth.py      # OAuth 2.0 Desktop + PKCE, refresh & révocation
│       ├── gmail_connector.py   # Lecture seule stricte
│       ├── calendar_connector.py# Lecture seule stricte
│       ├── llm/                 # Adaptateurs fournisseurs IA configurables
│       │   ├── base.py
│       │   ├── openai_compat.py # Compatibilité endpoints locaux (ex. Ollama) / API
│       │   ├── gemini_adapter.py
│       │   └── anthropic_adapter.py
│       └── notifications/       # Adaptateurs in-app et OS
└── tests/                       # Suite pytest (unitaire, intégration, sécurité)
```

---

## 3. Architecture d'exécution locale

### 3.1 Processus et liaison réseau
- Le serveur Uvicorn/FastAPI est démarré **uniquement sur `127.0.0.1`** avec un port local configurable (par défaut ex. `8000` ou port choisi à l'installation).
- Aucune écoute sur `0.0.0.0` ou `::`.
- Un mécanisme de verrou de processus (`pidfile` / lock file) empêche le lancement simultané de deux instances concurrentes d'AdminIA qui dupliqueraient les rappels ou conflicteraient sur SQLite.

### 3.2 Communication Interface ↔ Backend
- **API REST JSON** sous `/api/v1/...` pour toutes les opérations CRUD, validations, configuration et historique.
- **Server-Sent Events (SSE)** (option recommandée) pour pousser en temps réel vers l'interface :
  - l'avancement des missions (étapes, passage en `awaiting_approval`),
  - les notifications locales et rappels déclenchés,
  - le streaming optionnel des réponses textuelles.
  - *Avantage* : plus simple à sécuriser et maintenir localement que des WebSockets bidirectionnels.

### 3.3 Répertoire de données local (hors dépôt Git)
Tous les fichiers générés résident dans le répertoire utilisateur standard de l'OS (ex. `platformdirs`) :
- `adminia.db` (base SQLite principale + fichiers `-wal` / `-shm`)
- `documents/` (fichiers importés stockés sous `<uuid>.<ext_sanitized>`)
- `logs/` (journaux JSON avec rotation)
- `backups/` (archives locales horodatées, configurables vers un second dossier local)
- `config.json` (préférences non sensibles uniquement ; **jamais** de clés API ni de jetons OAuth)

---

## 4. Persistance locale SQLite

### 4.1 Paramétrage obligatoire à l'ouverture
- `PRAGMA journal_mode = WAL;` (lectures concurrentes non bloquantes pendant les écritures)
- `PRAGMA synchronous = NORMAL;` (bon équilibre durabilité/performance en WAL)
- `PRAGMA foreign_keys = ON;` (intégrité référentielle stricte)
- `PRAGMA busy_timeout = 5000;` (attente propre en cas de contention brève)
- `PRAGMA temp_store = MEMORY;`

### 4.2 Pourquoi pas PostgreSQL au MVP ?
- Un déploiement personnel mono-utilisateur local génère une charge faible (quelques requêtes par seconde au plus).
- SQLite ne requiert aucun serveur externe à installer, démarrer, sécuriser ou sauvegarder séparément.
- Le mode WAL + FTS5 couvre le MVP (tâches, rappels, audit, recherche plein texte documentaire).
- **Critère de réévaluation post-MVP** : PostgreSQL ne sera envisagé que si le projet évolue vers du multi-utilisateurs, du déploiement serveur ou des volumes concurrents incompatibles avec SQLite.

### 4.3 Stratégie de migrations
- Migrations SQL versionnées, incrémentales et idempotentes (`001_init.sql`, `002_...`).
- Une table `schema_migrations` suit la version courante.
- Sauvegarde automatique préalable de `adminia.db` avant l'application d'une migration.

---

## 5. Abstraction des connecteurs

Chaque intégration externe implémente un `Protocol` Python (interface stricte) dans `connectors/interfaces.py` :

| Interface | Méthodes autorisées (MVP) | Interdictions structurelles |
|-----------|--------------------------|----------------------------|
| `EmailReadConnector` | `list_messages`, `get_message`, `get_thread`, `search_messages`, `list_labels`, `health_check` | Aucune méthode `send`, `reply`, `draft`, `trash`, `delete`, `modify_labels` |
| `CalendarReadConnector` | `list_calendars`, `list_events`, `get_event`, `find_free_slots`, `health_check` | Aucune méthode `create_event`, `update_event`, `delete_event` |
| `LLMProviderConnector` | `generate_text`, `generate_structured`, `estimate_tokens`, `test_connection` | Aucun accès direct aux outils, fichiers ou jetons Google |
| `SecretStore` | `get_secret`, `set_secret`, `delete_secret`, `exists` | Aucune exposition brute dans les réponses API ou journaux |
| `NotificationChannel` | `deliver(notification) -> DeliveryResult` | Ne doit jamais lever d'exception fatale bloquant le moteur de rappels |

Bénéfices directs :
- **Testabilité** : injection immédiate de *fakes/mocks* pour 100 % des tests automatisés.
- **Sécurité par conception** : une capacité d'écriture Gmail/Calendar est littéralement absente de l'interface du connecteur MVP.
- **Évolutivité** : ajout ultérieur d'un nouveau fournisseur IA ou connecteur sans réécrire l'orchestrateur.

---

## 6. Fournisseur IA configurable

- La configuration distingue :
  - `provider_type` (ex. adaptateur compatible OpenAI/local Ollama, Gemini, Anthropic),
  - `model_name`,
  - `base_url` (validée strictement : `https://` pour distant, `http://127.0.0.1` / `localhost` autorisé pour serveur local),
  - `api_key_ref` (référence symbolique vers `SecretStore`, jamais la clé brute),
  - `max_tokens_per_mission`, `max_output_tokens`, `daily_budget_usd` (ou plafond en jetons si modèle local),
  - `timeout_seconds`, `max_retries`,
  - `allow_external_context` (interrupteur permettant d'interdire l'envoi d'extraits Gmail/documents vers un fournisseur cloud).
- **Normalisation des sorties structurées** : toute proposition d'action retournée par le modèle est validée via Pydantic avec `extra="forbid"`. Les champs inconnus provoquent un rejet immédiat.
- **Mode sans IA** : si aucun fournisseur n'est configuré, les routes déterministes fonctionnent normalement et les routes IA renvoient une erreur structurée explicite (`AI_NOT_CONFIGURED`).

---

## 7. Moteur de rappels et notifications locales

- **Worker dédié** lancé au démarrage FastAPI (`lifespan`) avec arrêt propre (`graceful shutdown`).
- **Indépendance totale** : n'importe aucun module `orchestrator/` ni `connectors/llm/`.
- **Algorithme d'exécution (cycle court, ex. 10 s)** :
  1. Récupérer les rappels `scheduled` dont `trigger_at_utc <= now_utc` (par lots bornés).
  2. Pour chaque rappel, exécuter une mise à jour atomique conditionnelle (`UPDATE reminders SET status = 'due' WHERE id = ? AND status = 'scheduled'`). Si `rowcount == 0`, passer (évite toute double exécution).
  3. Détecter les rappels dont le retard dépasse le seuil de grâce (ex. 5 min) pour les marquer comme `missed` lors de la reprise après arrêt.
  4. Créer la notification persistée avec `idempotency_key = f"reminder:{reminder.id}:{reminder.trigger_at_utc}"` (contrainte `UNIQUE` en SQLite).
  5. Publier l'événement vers le flux SSE in-app et tenter la notification système OS (avec timeout court et journalisation non bloquante en cas d'échec).
- **Fuseaux horaires et heure d'été** : calcul à l'aide de `zoneinfo` (bibliothèque standard Python) avant conversion en UTC.

---

## 8. Gestion documentaire locale

- **Formats supportés (MVP)** : `.txt`, `.md`, `.pdf` (texte natif uniquement), `.docx`.
- **Pipeline d'importation** :
  1. Vérification taille max (ex. 25 Mo configurable).
  2. Vérification extension autorisée + inspection du type MIME réel (magic bytes).
  3. Calcul SHA-256 ; si doublon existant, retour immédiat vers la fiche existante.
  4. Écriture atomique (fichier temporaire puis `os.replace`) dans `documents/<uuid>.<ext>`.
  5. Extraction de texte bornée (timeout, limite mémoire/caractères extraits).
  6. Découpage simple en segments (`document_chunks`) + indexation dans la table virtuelle **SQLite FTS5** (pas de base vectorielle externe requise au MVP ; l'ajout d'embeddings reste une évolution post-MVP).
- **Protection contre l'analyse non fiable** : le contenu extrait est marqué `is_untrusted = true` et encapsulé lors de tout passage au modèle IA.

---

## 9. Stratégie de sauvegarde et restauration

- **Sauvegarde cohérente à chaud** :
  - Utilisation de l'API native `sqlite3.Connection.backup()` (jamais une simple copie de fichier pendant une écriture WAL).
  - Copie synchronisée du dossier `documents/`.
  - Génération d'un `manifest.json` contenant la version de schéma, la date UTC, les tailles et les empreintes SHA-256 de chaque fichier sauvegardé.
  - Les secrets (clés API, jetons OAuth) sont **exclus par défaut** des archives de sauvegarde afin d'éviter leur dissémination.
- **Restauration vérifiée** :
  - Vérification des empreintes SHA-256 du manifeste.
  - Vérification de compatibilité de la version de schéma.
  - Arrêt du worker de rappels et verrouillage, sauvegarde préventive de l'état courant, restauration dans un répertoire temporaire puis bascule atomique, exécution de `PRAGMA integrity_check;`.
