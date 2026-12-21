# Instructions pour GitHub Copilot Agent — Projet AdminIA

> **RÈGLE ABSOLUE N°0 : L'IMPLÉMENTATION EST BLOQUÉE.**
> **AUCUN DÉVELOPPEMENT, AUCUNE INSTALLATION DE DÉPENDANCE, AUCUNE CRÉATION D'API OU DE CONNEXION GOOGLE NE DOIT COMMENCER TANT QUE L'UTILISATEUR N'A PAS FORMELLEMENT VALIDÉ LE DOSSIER DE CONCEPTION (JALON `J0`) ET AUTORISÉ EXPLICITEMENT LE JALON DEMANDÉ.**

---

## 1. Source de vérité documentaire

Avant toute action future, consulte systématiquement :
- `docs/00_VISION_PROJET.md`
- `docs/01_CAHIER_DES_CHARGES.md` (notamment les hypothèses ouvertes `H-01` à `H-09`)
- `docs/04_ARCHITECTURE_TECHNIQUE.md`
- `docs/05_MODELE_DONNEES.md`
- `docs/06_MOTEUR_AGENT.md`
- `docs/07_SECURITE_ET_PERMISSIONS.md`
- `docs/08_STRATEGIE_DE_TESTS.md`
- `docs/09_ROADMAP.md`
- `docs/10_CONNECTEURS_GOOGLE.md`
- `docs/MATRICE_TRACABILITE.md`
- `docs/adr/ADR-001` à `ADR-009`

En cas de doute entre une hypothèse ouverte (`H-xx`) et une décision validée (`ADR-xxx`), **demande arbitrage à l'utilisateur** avant d'écrire du code. Ne transforme jamais une hypothèse ouverte en décision implicite.

---

## 2. Contraintes d'architecture obligatoires (MVP)

- **Déploiement** : strictement local (`127.0.0.1`), mono-utilisateur. Jamais `0.0.0.0`.
- **Backend** : Python + FastAPI + Pydantic v2 (`extra="forbid"` sur tous les schémas d'outils et propositions IA).
- **Persistance** : SQLite 3 (mode `WAL`, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, `FTS5`). **Ne pas introduire PostgreSQL.**
- **Orchestrateur** : machine d'états Python explicite avec `ToolRegistry`. **Ne pas introduire LangGraph** ni de framework multi-agents lourd.
- **Moteur de rappels** : 100 % déterministe et **totalement indépendant de l'IA**. Ne doit jamais importer l'orchestrateur ni un connecteur LLM.
- **Connecteurs Google** :
  - **Un seul compte Google actif** (index unique partiel `google_accounts(is_active) WHERE is_active = 1`).
  - **Lecture seule structurelle** (`EmailReadConnector`, `CalendarReadConnector`) : aucune méthode d'envoi, brouillon, création, modification ou suppression.
  - OAuth 2.0 Desktop + PKCE (`S256`) + `state` anti-CSRF. Scopes autorisés uniquement : `openid`, `email`, `gmail.readonly`, `calendar.readonly`.
- **Fournisseur IA** : toujours derrière `LLMProviderConnector`, configurable, avec contrôle budgétaire dur (`core/budget.py`) et interrupteur `allow_external_context`.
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

### Prompt J1 — Socle local, SQLite et sécurité transverse
```text
PRÉREQUIS : Confirmation explicite que J0 est validé et arbitrage de H-03 (SecretStore) et H-08 (OS cible).

Implémente uniquement le jalon J1 défini dans docs/09_ROADMAP.md, en respectant strictement docs/04_ARCHITECTURE_TECHNIQUE.md, docs/05_MODELE_DONNEES.md et docs/07_SECURITE_ET_PERMISSIONS.md :
- Structure backend Python/FastAPI liée uniquement à 127.0.0.1 avec verrou de processus unique.
- Configuration typée (platformdirs) hors dépôt Git.
- Connexion SQLite WAL, PRAGMA foreign_keys = ON, busy_timeout, et système de migrations versionnées (schema_migrations, app_settings, audit_events).
- Journalisation JSON avec redaction automatique des secrets.
- Abstraction SecretStore, contrôleur core/permissions.py (allowlist fail-closed), protection CORS/Host et backup_service (sqlite3.backup() + manifeste SHA-256 sans secrets).
- Tests T-01, T-02, T-03, T-24, T-25.

Ne pas implémenter LangGraph, PostgreSQL, connecteurs Google ni d'appels IA dans ce jalon.
Arrête-toi après exécution des tests et attends validation explicite avant J2.
```

### Prompt J2 — Tâches, moteur de rappels indépendant IA et notifications locales
```text
PRÉREQUIS : Validation explicite de J1 et arbitrage de H-02 (canal notification OS) et H-07 (ordonnanceur asyncio vs APScheduler).

Implémente uniquement le jalon J2 défini dans docs/09_ROADMAP.md :
- Tables et repositories tasks, reminders, notifications, entity_links.
- Services task_service, reminder_service, reminder_worker (100 % indépendant de l'IA et du réseau), notification_service (idempotency_key unique, in-app + adaptateur OS résilient).
- Gestion UTC / fuseaux IANA, reprise des rappels manqués (missed), snooze, acknowledge.
- Endpoints FastAPI /api/v1/tasks, /api/v1/reminders, /api/v1/notifications.
- Tests T-04, T-06, T-07, T-08, T-09, T-10.

N'importe aucun module IA ou orchestrateur dans reminder_worker.
Arrête-toi après les tests et attends validation explicite avant J3.
```

### Prompt J3 — Gestion documentaire locale
```text
PRÉREQUIS : Validation explicite de J2 et confirmation de H-05 (OCR hors MVP par défaut).

Implémente uniquement le jalon J3 défini dans docs/09_ROADMAP.md :
- Tables documents, document_chunks et table virtuelle SQLite FTS5.
- Pipeline d'import atomique : vérification taille, extension + MIME réel, empreinte SHA-256 (détection doublons), stockage sous UUID (protection path traversal).
- Extraction texte bornée (TXT, MD, PDF texte natif, DOCX), statut extraction_empty pour PDF scanné.
- Recherche plein texte FTS5 et suppression physique + SQLite complète.
- Endpoints FastAPI /api/v1/documents et tests T-18, T-19.

Aucune base vectorielle externe ni appel IA dans ce jalon.
Arrête-toi après les tests et attends validation explicite avant J4.
```

### Prompt J4 — Fournisseur IA configurable, budgets, orchestrateur et validation humaine
```text
PRÉREQUIS : Validation explicite de J3 et arbitrage de H-06 (fournisseur IA initial par défaut).

Implémente uniquement le jalon J4 défini dans docs/09_ROADMAP.md en respectant docs/06_MOTEUR_AGENT.md et docs/07_SECURITE_ET_PERMISSIONS.md :
- Tables conversations, messages, missions, mission_steps, tool_executions, approval_requests, ai_provider_configs, ai_usage_logs.
- Interface LLMProviderConnector + adaptateurs configurables (clés via SecretStore uniquement, validation SSRF de base_url, interrupteur allow_external_context).
- Garde-fou budgétaire dur (core/budget.py), sanitizer.py anti-prompt injection (<untrusted_data>), ToolRegistry avec validation Pydantic extra="forbid".
- Orchestrateur interne à machine d'états (sans LangGraph) avec limites anti-boucles.
- Service approval_service imposant la séparation en 4 niveaux, payload_sha256, expiration et idempotency_key.
- Agent Documents en lecture locale + endpoints chat, missions, approvals, history, settings IA.
- Tests T-11, T-12, T-13, T-14, T-15, T-16, T-17, T-23, T-26 (tous hors ligne avec faux LLM).

Arrête-toi après les tests et attends validation explicite avant J5.
```

### Prompt J5 — Connecteurs Google en lecture seule (Gmail & Calendar)
```text
PRÉREQUIS : Validation explicite de J4. Ne demande ni ne stocke aucun identifiant réel dans le code ou les commits.

Implémente uniquement le jalon J5 défini dans docs/09_ROADMAP.md en respectant docs/10_CONNECTEURS_GOOGLE.md :
- Table google_accounts (contrainte unique d'un seul compte actif).
- Interfaces EmailReadConnector et CalendarReadConnector strictement en lecture seule (aucune méthode d'écriture).
- Flux OAuth 2.0 Desktop + PKCE (S256) + state anti-CSRF, vérification stricte des scopes (openid, email, gmail.readonly, calendar.readonly uniquement), stockage dans SecretStore, refresh verrouillé, gestion invalid_grant et révocation.
- Connecteurs Gmail RO (sanitisation HTML/texte, pagination bornée, pas de téléchargement auto de PJ) et Calendar RO (UTC/all-day, créneaux libres déterministes).
- Agents bornés gmail_agent et calendar_agent intégrés à ToolRegistry.
- Tests T-20, T-21, T-22 (100 % avec fakes).

Interdiction absolue d'ajouter gmail.send, gmail.modify ou calendar.events (écriture).
Arrête-toi après les tests et attends validation explicite avant J6.
```

### Prompt J6 — Organisation quotidienne (Briefing) et interface utilisateur complète
```text
PRÉREQUIS : Validation explicite de J5 et arbitrage de H-01 (stack frontend locale).

Implémente uniquement le jalon J6 défini dans docs/09_ROADMAP.md :
- Service briefing_service + table daily_briefings (mode factuel déterministe sans IA + synthèse IA optionnelle).
- Interface utilisateur retenue en H-01 couvrant : Conversation, Briefing quotidien, Tâches, Rappels, Documents, File de validations humaines, Historique des missions, Centre de notifications, Paramètres IA et Connexion Google.
- Flux SSE temps réel sécurisé en local (127.0.0.1 uniquement) pour progression des missions et notifications.
- Test T-05 et vérification d'intégration complète sans contournement backend.

Arrête-toi après les tests et attends validation explicite avant J7.
```

### Prompt J7 — Recette finale MVP, durcissement et guide utilisateur local
```text
PRÉREQUIS : Validation explicite de J6.

Finalise le jalon J7 défini dans docs/09_ROADMAP.md :
- Exécute et vérifie l'intégralité des tests T-01 à T-26, le typage statique et l'analyse sécurité/dépendances.
- Exécute et documente un test réel de sauvegarde/restauration locale.
- Rédige le guide d'installation, de configuration OAuth locale et d'utilisation quotidienne (sans jamais inclure d'identifiants réels).
- Fournis un rapport de conformité final face au cahier des charges et aux exclusions du MVP.
```
