# Instructions pour GitHub Copilot Agent — Projet AdminIA

> **RÈGLE ABSOLUE N°0 : SEUL LE LOT `L1` POURRA ÊTRE DÉMARRÉ APRÈS VALIDATION EXPLICITE DE `J0` PAR L'UTILISATEUR.**
> **TANT QUE L'UTILISATEUR N'A PAS DONNÉ SON FEU VERT EXPLICITE POUR `L1`, AUCUN DÉVELOPPEMENT, AUCUNE INSTALLATION DE DÉPENDANCE, AUCUNE CRÉATION D'API OU DE CONNEXION GOOGLE NE DOIT COMMENCER. LES LOTS `L2` À `L7` RESTENT STRICTEMENT INTERDITS.**

---

## 1. Source de vérité documentaire

Avant toute action future, consulte systématiquement :
- `docs/00_VISION_PROJET.md`
- `docs/01_CAHIER_DES_CHARGES.md` (décisions validées `H-01`, `H-03`, `H-06`, `H-08` et hypothèses encore ouvertes `H-02`, `H-04`, `H-05`, `H-07`, `H-09`)
- `docs/04_ARCHITECTURE_TECHNIQUE.md`
- `docs/05_MODELE_DONNEES.md`
- `docs/06_MOTEUR_AGENT.md`
- `docs/07_SECURITE_ET_PERMISSIONS.md`
- `docs/08_STRATEGIE_DE_TESTS.md`
- `docs/09_ROADMAP.md`
- `docs/10_CONNECTEURS_GOOGLE.md`
- `docs/MATRICE_TRACABILITE.md`
- `docs/adr/ADR-001` à `ADR-011`

En cas de doute entre une hypothèse encore ouverte (`H-02`, `H-04`, `H-05`, `H-07`, `H-09`) et une décision validée (`H-01`, `H-03`, `H-06`, `H-08` / `ADR-001` à `ADR-011`), **demande arbitrage à l'utilisateur** avant d'écrire du code. Ne transforme jamais une hypothèse ouverte en décision implicite.

---

## 2. Contraintes d'architecture obligatoires (gelées `J0`)

- **Système cible principal (`H-08`)** : **Linux**.
- **Déploiement** : strictement local (`127.0.0.1`), mono-utilisateur. Jamais `0.0.0.0`.
- **Frontend (`H-01`)** : **React 19 / Vite / TypeScript** conservé comme interface locale. **Aucune logique métier sensible, aucune règle de permission et aucun secret dans le frontend.**
- **Backend unique** : Python + FastAPI + Pydantic v2 (`extra="forbid"` sur tous les schémas d'outils et propositions IA). **Aucune coexistence avec Express.** Les dépendances serveur héritées du gabarit (`express`, `@types/express`, `dotenv`, `@google/genai`) ne doivent pas être utilisées pour le backend.
- **Persistance** : SQLite 3 (mode `WAL`, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, migrations versionnées, sauvegardes vérifiables, `FTS5`). **Ne pas introduire PostgreSQL.**
- **Secrets (`H-03`)** : abstraction `SecretStore` avec **Keyring Linux** comme implémentation principale. **Aucun secret en clair** dans SQLite, les logs ou Git. **Comportement strictement fail-closed** si le Keyring Linux est indisponible.
- **Orchestrateur** : machine d'états Python explicite avec `ToolRegistry`. **Ne pas introduire LangGraph** ni de framework multi-agents lourd.
- **Moteur de rappels** : 100 % déterministe et **totalement indépendant de l'IA**. Ne doit jamais importer l'orchestrateur ni un connecteur LLM. La comparaison **`asyncio` / `APScheduler` (`H-07`)** est reportée à la conception de `L2` (**aucun rappel dans `L1`**).
- **Connecteurs Google** :
  - **Un seul compte Google actif** (index unique partiel `google_accounts(is_active) WHERE is_active = 1`).
  - **Lecture seule structurelle** (`EmailReadConnector`, `CalendarReadConnector`) : aucune méthode d'envoi, brouillon, création, modification ou suppression.
  - OAuth 2.0 Desktop + PKCE (`S256`) + `state` anti-CSRF. Scopes autorisés uniquement : `openid`, `email`, `gmail.readonly`, `calendar.readonly`.
- **Fournisseur IA (`H-06`)** : architecture multi-fournisseurs derrière `LLMProviderConnector`, avec **OpenRouter** comme première intégration prévue (dès `L4`, **aucune intégration IA dans `L1`**), contrôle budgétaire dur (`core/budget.py`) et interrupteur `allow_external_context`.
- **Documents** : stockage local sous nom opaque UUID, validation MIME réel + taille, SHA-256 pour déduplication, protection *path traversal*, indexation FTS5.

---

## 3. Périmètre interdit au MVP (ne jamais implémenter)

- Envoi automatique ou manuel d'emails via API (`EX-01`).
- Modification ou suppression d'événements Google Calendar (`EX-02`).
- Agents autonomes exécutant des effets de bord sans supervision humaine (`EX-03`).
- Gestion de plusieurs comptes Google (`EX-04`).
- Automatisations financières / paiements (`EX-05`).
- Hébergement public ou exposition réseau distante (`EX-06`).

---

## 4. Règles de sécurité non négociables

1. **Séparation stricte en 4 niveaux** :
   - **Proposition IA** (aucune autorité) →
   - **Autorisation humaine** (`approval_requests`, `payload_sha256`, expiration, consommation unique) →
   - **Permission applicative** (`core/permissions.py`, allowlist *fail-closed* appliquée côté backend **indépendamment du LLM**) →
   - **Exécution effective** (atomique, idempotente, auditée).
2. **Zéro secret en clair** : aucune clé API ni jeton OAuth dans SQLite, `config.json`, les logs, les tests ou le dépôt Git. Utiliser `SecretStore`.
3. **Protection prompt injection** : assainir tout texte externe (Gmail, Calendar, documents), l'encapsuler dans `<untrusted_data>`, et ne jamais permettre à une sortie LLM d'appeler un service d'écriture directement.
4. **Anti-double exécution** : `idempotency_key` unique en base + transitions SQLite atomiques (`UPDATE ... WHERE status = ...` avec vérification `rowcount == 1`) + verrou de processus unique.
5. **Budget & anti-boucles** : limiter `max_steps`, `max_tool_calls`, répétition d'outils identiques, `timeout`, `retries` (max 2), jetons et coût journalier.
6. **Sécurité réseau locale** : bind `127.0.0.1`, CORS strict (jamais `*`), contrôle en-tête `Host`, validation SSRF de `base_url`.
7. **Redaction logs** : masquer automatiquement tout token/secret/header d'autorisation dans les journaux JSON.
8. **Sauvegarde sûre** : utiliser `sqlite3.Connection.backup()`, jamais une copie brute à chaud ; exclure les secrets des archives.

---

## 5. Conventions de qualité et de tests

- Toute nouvelle fonctionnalité doit inclure ses tests `pytest` correspondants (`T-01` à `T-26` dans `docs/08_STRATEGIE_DE_TESTS.md`).
- **100 % des tests standards doivent tourner hors ligne** avec des fakes/mocks des connecteurs Google et LLM.
- Ne jamais commiter de données personnelles réelles, de jetons ou d'identifiants.
- Exécuter typage statique, lint et tests avant de conclure chaque jalon.
- S'arrêter à la fin de chaque jalon et attendre la validation explicite de l'utilisateur avant d'entamer le suivant.

---

## 6. Prompts de développement alignés (À N'EXÉCUTER QU'APRÈS VALIDATION EXPLICITE DE `J0`)

> Chaque prompt ci-dessous correspond à un jalon de `docs/09_ROADMAP.md`. **Ne pas exécuter automatiquement.**

### Prompt L1 (J1) — Socle local, SQLite et sécurité transverse *(SEUL LOT AUTORISABLE APRÈS VALIDATION DE `J0`)*
```text
PRÉREQUIS : Validation explicite de J0 par l'utilisateur (décisions H-01, H-03, H-06, H-08 déjà figées).

Implémente EXCLUSIVEMENT les 11 éléments du lot L1 définis dans docs/09_ROADMAP.md :
1. Hygiène du dépôt et .gitignore (exclusions Python, .venv, *.db*, documents/, logs/, backups/, credentials.json, token.json).
2. Initialisation Python / FastAPI (backend unique, AUCUNE coexistence avec Express, écoute stricte sur 127.0.0.1).
3. Configuration locale Linux (conventions XDG / platformdirs, hors dépôt Git).
4. Verrouillage de processus unique.
5. SQLite en mode WAL, PRAGMA foreign_keys = ON, busy_timeout = 5000 et migrations initiales (schema_migrations, app_settings, audit_events).
6. Abstraction SecretStore et implémentation Keyring Linux avec comportement strictement fail-closed si le Keyring est indisponible.
7. Permissions applicatives fail-closed (core/permissions.py).
8. Middleware Host et CORS stricts (jamais *).
9. Journalisation JSON avec redaction automatique des secrets.
10. Service de sauvegarde et restauration (sqlite3.backup(), manifeste SHA-256, secrets exclus).
11. Tests T-01, T-02, T-03, T-24 et T-25 (hors ligne, avec stub SecretStore pour le scénario fail-closed).

INTERDICTIONS DANS L1 : aucune fonctionnalité métier, aucune tâche, aucun rappel, aucune implémentation asyncio/APScheduler, aucun document, aucune intégration OpenRouter/IA, aucun connecteur Google, aucune vue métier React, aucun LangGraph, aucun PostgreSQL.
Arrête-toi après exécution des tests et attends validation explicite avant L2.
```

### Prompt L2 (J2) — Tâches, moteur de rappels indépendant IA et notifications locales *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L1 + comparaison documentée asyncio / APScheduler et décision définitive sur H-07 + arbitrage H-02.

Implémente uniquement le jalon L2 défini dans docs/09_ROADMAP.md :
- Tables et repositories tasks, reminders, notifications, entity_links.
- Services task_service, reminder_service, reminder_worker (100 % indépendant de l'IA et du réseau, selon le choix H-07 arrêté), notification_service (idempotency_key unique, in-app + adaptateur OS selon H-02).
- Gestion UTC / fuseaux IANA, reprise des rappels manqués (missed), snooze, acknowledge.
- Endpoints FastAPI /api/v1/tasks, /api/v1/reminders, /api/v1/notifications.
- Tests T-04, T-06, T-07, T-08, T-09, T-10.

N'importe aucun module IA ou orchestrateur dans reminder_worker.
Arrête-toi après les tests et attends validation explicite avant L3.
```

### Prompt L3 (J3) — Gestion documentaire locale *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L2 et confirmation de H-05 (OCR hors MVP par défaut, statut inchangé).

Implémente uniquement le jalon L3 défini dans docs/09_ROADMAP.md :
- Tables documents, document_chunks et table virtuelle SQLite FTS5.
- Pipeline d'import atomique : vérification taille, extension + MIME réel, empreinte SHA-256 (détection doublons), stockage sous UUID (protection path traversal).
- Extraction texte bornée (TXT, MD, PDF texte natif, DOCX), statut extraction_empty pour PDF scanné.
- Recherche plein texte FTS5 et suppression physique + SQLite complète.
- Endpoints FastAPI /api/v1/documents et tests T-18, T-19.

Aucune base vectorielle externe ni appel IA dans ce jalon.
Arrête-toi après les tests et attends validation explicite avant L4.
```

### Prompt L4 (J4) — Fournisseur IA (OpenRouter + multi-fournisseurs), budgets, orchestrateur et validation humaine *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L3 (H-06 déjà validée : OpenRouter en 1re intégration prévue, architecture multi-fournisseurs).

Implémente uniquement le jalon L4 défini dans docs/09_ROADMAP.md en respectant docs/06_MOTEUR_AGENT.md et docs/07_SECURITE_ET_PERMISSIONS.md :
- Tables conversations, messages, missions, mission_steps, tool_executions, approval_requests, ai_provider_configs, ai_usage_logs.
- Interface LLMProviderConnector + adaptateur OpenRouter en 1re intégration prévue (clés via SecretStore / Keyring Linux uniquement, validation SSRF de base_url, interrupteur allow_external_context).
- Garde-fou budgétaire dur (core/budget.py), sanitizer.py anti-prompt injection (<untrusted_data>), ToolRegistry avec validation Pydantic extra="forbid".
- Orchestrateur interne à machine d'états (sans LangGraph) avec limites anti-boucles.
- Service approval_service imposant la séparation en 4 niveaux, payload_sha256, expiration et idempotency_key.
- Agent Documents en lecture locale + endpoints chat, missions, approvals, history, settings IA.
- Tests T-11, T-12, T-13, T-14, T-15, T-16, T-17, T-23, T-26 (tous hors ligne avec faux LLM).

Arrête-toi après les tests et attends validation explicite avant L5.
```

### Prompt L5 (J5) — Connecteurs Google en lecture seule (Gmail & Calendar) *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L4. Ne demande ni ne stocke aucun identifiant réel dans le code ou les commits.

Implémente uniquement le jalon L5 défini dans docs/09_ROADMAP.md en respectant docs/10_CONNECTEURS_GOOGLE.md :
- Table google_accounts (contrainte unique d'un seul compte actif).
- Interfaces EmailReadConnector et CalendarReadConnector strictement en lecture seule (aucune méthode d'écriture).
- Flux OAuth 2.0 Desktop + PKCE (S256) + state anti-CSRF, vérification stricte des scopes (openid, email, gmail.readonly, calendar.readonly uniquement), stockage dans SecretStore / Keyring Linux, refresh verrouillé, gestion invalid_grant et révocation.
- Connecteurs Gmail RO (sanitisation HTML/texte, pagination bornée, pas de téléchargement auto de PJ) et Calendar RO (UTC/all-day, créneaux libres déterministes).
- Agents bornés gmail_agent et calendar_agent intégrés à ToolRegistry.
- Tests T-20, T-21, T-22 (100 % avec fakes).

Interdiction absolue d'ajouter gmail.send, gmail.modify ou calendar.events (écriture).
Arrête-toi après les tests et attends validation explicite avant L6.
```

### Prompt L6 (J6) — Organisation quotidienne (Briefing) et interface React/Vite complète *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L5 (H-01 déjà validée : React 19 / Vite / TypeScript comme frontend local).

Implémente uniquement le jalon L6 défini dans docs/09_ROADMAP.md :
- Service briefing_service + table daily_briefings (mode factuel déterministe sans IA + synthèse IA optionnelle).
- Interface React 19 / Vite / TypeScript (aucune logique métier sensible ni secret côté frontend) couvrant : Conversation, Briefing quotidien, Tâches, Rappels, Documents, File de validations humaines, Historique des missions, Centre de notifications, Paramètres IA et Connexion Google.
- Communication HTTP locale vers FastAPI unique sur 127.0.0.1 (aucune coexistence Express) et flux SSE local.
- Test T-05 et vérification d'intégration complète sans contournement backend.

Arrête-toi après les tests et attends validation explicite avant L7.
```

### Prompt L7 (J7) — Recette finale MVP, durcissement et guide utilisateur Linux *(VERROUILLÉ)*
```text
PRÉREQUIS : Validation explicite de L6.

Finalise le jalon L7 défini dans docs/09_ROADMAP.md :
- Exécute et vérifie l'intégralité des tests T-01 à T-26, le typage statique et l'analyse sécurité/dépendances.
- Exécute et documente un test réel de sauvegarde/restauration locale sur Linux.
- Rédige le guide d'installation Linux, de configuration OAuth locale et d'utilisation quotidienne (sans jamais inclure d'identifiants réels).
- Fournis un rapport de conformité final face au cahier des charges et aux exclusions du MVP.
```
