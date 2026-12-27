# 04 — Architecture technique

> **Statut du document** : Architecture cible figée (`J0`) — socle `L1` corrigé en `L1.8` (en attente de validation finale de `L1`)
> **Version** : 1.3.0
> **Date** : 24 décembre 2026
> **État du développement** : Socle `L1` implémenté dans `backend/` (`L1.1`–`L1.8`) ; L2.0 est documentaire uniquement, aucun module métier implémenté

---

## 1. Principes et décisions techniques

### 1.1 Décisions validées et gelées (`J0`)
- **Déploiement local mono-poste sur Linux (`H-08`)** : processus exécuté sur l'ordinateur Linux de l'utilisateur, lié strictement à `127.0.0.1` (cf. [ADR-001](./adr/ADR-001-deploiement-local-mono-utilisateur.md)).
- **Frontend local React 19 / Vite / TypeScript (`H-01`)** : interface locale conservée dans `src/`, **sans aucune logique métier sensible ni secret dans le frontend** (cf. [ADR-010](./adr/ADR-010-frontend-react-vite-typescript.md)).
- **Backend unique Python avec FastAPI** : API REST locale asynchrone typée avec Pydantic v2, **sans aucune coexistence avec Express** (cf. [ADR-002](./adr/ADR-002-backend-python-fastapi.md)). Les dépendances Node serveur héritées du gabarit (`express`, `@types/express`, `dotenv`, `@google/genai`) ne doivent pas être utilisées pour le backend.
- **Persistance locale SQLite** : base embarquée fichier unique en mode **WAL**, `PRAGMA foreign_keys = ON`, migrations versionnées, sauvegardes vérifiables et recherche plein texte FTS5 — **sans PostgreSQL prématuré** (cf. [ADR-003](./adr/ADR-003-persistance-locale-sqlite.md)).
- **Secrets via `SecretStore` et Keyring Linux (`H-03`)** : abstraction `SecretStore`, **Keyring Linux** comme implémentation principale, **aucun secret en clair** dans SQLite, les logs ou Git, et comportement strictement **fail-closed** si le Keyring est indisponible (cf. [ADR-011](./adr/ADR-011-coffre-secrets-keyring-linux.md)).
- **Orchestrateur Python interne** : machine d'états explicite légère et déterministe — **sans LangGraph prématuré** (cf. [ADR-004](./adr/ADR-004-orchestrateur-python-interne.md)).
- **IA multi-fournisseurs avec OpenRouter en premier fournisseur prévu (`H-06`)** : derrière `LLMProviderConnector` (**aucune intégration IA dans `L1`** ; cf. [ADR-006](./adr/ADR-006-fournisseur-ia-configurable.md)).
- **Connecteurs Google en lecture seule** (cf. [ADR-007](./adr/ADR-007-connecteurs-google-oauth-lecture-seule.md)).
- **Moteur de rappels interne indépendant de l'IA** (cf. [ADR-008](./adr/ADR-008-moteur-rappels-independant-ia.md)) — **aucune implémentation de rappels dans `L1`**.
- **Gestion documentaire locale** (cf. [ADR-009](./adr/ADR-009-gestion-documentaire-locale.md)).

### 1.2 Options techniques et arbitrages
- **Notifications OS (`H-02`, architecture validée en L2.0)** : notification in-app SQLite de référence et adaptateur Linux D-Bus freedesktop optionnel avec repli non destructeur (cf. [ADR-013](./adr/ADR-013-notifications-in-app-canal-linux-optionnel.md)).
- **Chiffrement au repos (`H-04`, validée en `L1.8`)** : **SQLite standard protégé par permissions OS strictes (`0o700`/`0o600`)** retenu pour le MVP (secrets isolés dans Keyring Linux ; chiffrement complet du disque LUKS recommandé au niveau OS Linux).
- **OCR pour PDF scannés (`H-05`)** : inchangée (non requis au MVP vs OCR local optionnel).
- **Ordonnanceur interne de rappels (`H-07`, validé en L2.0)** : **`asyncio` natif + worker unique + échéances persistées dans SQLite** ; APScheduler écarté pour L2 (cf. [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio-sqlite.md)).
- **Packaging local final (`H-09`)** : inchangée (script de lancement Python/uv vs binaire desktop / Tauri en phase ultérieure).

---

## 2. Vue logique des couches backend

> **Correspondance réelle du socle `L1` (`backend/app/`)** : `main.py`, `api/health.py`, `core/{config,paths,process_lock,permissions,logging}.py`, `db/{connection,migrations}.py`, `db/schema/{001_init_schema_migrations,002_init_settings_and_audit}.sql`, `security/{secret_store,linux_keyring,http_security,file_permissions}.py`, `backup/{manifest,manager}.py`. L'arborescence ci-dessous représente la cible complète MVP (`L1`–`L6`).

```text
adminia/ (arborescence cible indicative MVP — seuls les modules L1 sont créés)
├── app/
│   ├── main.py                  # Point d'entrée FastAPI, cycle de vie lifespan
│   ├── config.py                # Configuration typée (implémentée dans core/config.py)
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
│   │   ├── secrets.py           # Abstraction SecretStore (Keyring Linux, fail-closed)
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
│   │   ├── reminder_worker.py   # Ordonnanceur indépendant IA (H-07 tranché à L2)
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
│       │   ├── openrouter_adapter.py # 1re intégration prévue (L4 — hors L1)
│       │   ├── openai_compat.py # Compatibilité endpoints locaux / API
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

- **Premier fournisseur prévu (`H-06`)** : **OpenRouter** (via un adaptateur dédié s'appuyant sur l'interface `LLMProviderConnector`), **sans aucune intégration IA ni appel OpenRouter dans `L1`**. L'architecture reste strictement multi-fournisseurs.
- La configuration distingue :
  - `provider_type` (ex. `openrouter`, `openai_compatible`, `gemini`, `anthropic`, `ollama_local`),
  - `model_name`,
  - `base_url` (validée strictement : `https://` pour distant, `http://127.0.0.1` / `localhost` autorisé pour serveur local),
  - `api_key_ref` (référence symbolique vers `SecretStore` / Keyring Linux, jamais la clé brute),
  - `max_tokens_per_mission`, `max_output_tokens`, `daily_budget_usd` (ou plafond en jetons si modèle local),
  - `timeout_seconds`, `max_retries`,
  - `allow_external_context` (interrupteur permettant d'interdire l'envoi d'extraits Gmail/documents vers un fournisseur cloud).
- **Normalisation des sorties structurées** : toute proposition d'action retournée par le modèle est validée via Pydantic avec `extra="forbid"`. Les champs inconnus provoquent un rejet immédiat.
- **Mode sans IA** : si aucun fournisseur n'est configuré, les routes déterministes fonctionnent normalement et les routes IA renvoient une erreur structurée explicite (`AI_NOT_CONFIGURED`).

---

## 7. Moteur de rappels et notifications locales

> **Statut L2.0** : aucune implémentation métier. H-07 est tranché par [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio-sqlite.md) (`asyncio` natif + worker unique + échéances SQLite) et H-02 par [ADR-013](./adr/ADR-013-notifications-in-app-canal-linux-optionnel.md) (in-app SQLite de référence, canal Linux D-Bus optionnel). La conception détaillée est dans [11 — Architecture L2](./11_ARCHITECTURE_L2.md).

- **Indépendance totale vis-à-vis de l'IA** : le moteur n'importe aucun module `orchestrator/` ni `connectors/llm/`.
- **Invariants fonctionnels retenus pour L2** :
  1. Récupérer les rappels `scheduled`, `due` ou `missed` à reprendre dont `trigger_at_utc <= now_utc`, par lots bornés ; les rappels futurs restent inchangés.
  2. Réclamer chaque occurrence par une transition atomique conditionnelle (`scheduled -> due` ou `scheduled -> missed`) avec vérification de `rowcount`, puis persister notification, statut et audit dans une transaction distincte et récupérable.
  3. Appliquer un seuil de grâce de 300 secondes au redémarrage pour distinguer `due` et `missed`, sans jamais redéclencher `cancelled` ou `acknowledged`.
  4. Créer la notification in-app avec `idempotency_key = f"reminder:{reminder.id}:{reminder.trigger_at_utc}"` (contrainte `UNIQUE` en SQLite), avant toute tentative OS.
  5. Publier ensuite vers le flux SSE in-app et tenter le canal OS optionnel avec timeout court ; un échec OS ne supprime jamais la notification in-app. Au redémarrage, la livraison OS des rappels de rattrapage est coalescée pour éviter une rafale.
- **Fuseaux horaires et heure d'été** : UTC canonique persisté, conversion avec `zoneinfo` (bibliothèque standard Python), refus des heures locales ambiguës ou inexistantes ; les détails sont dans [11 — Architecture L2](./11_ARCHITECTURE_L2.md).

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
