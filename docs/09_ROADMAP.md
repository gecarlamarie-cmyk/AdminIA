# 09 — Roadmap de développement

> **Statut du document** : Finalisé pour validation (Phase de conception uniquement)
> **Version** : 1.0.0
> **Date** : 21 décembre 2026
> **État du développement** : **BLOQUÉ — En attente de validation explicite du dossier de conception**

---

## 1. Principes de séquencement

- **Livraison incrémentale verticale** : chaque jalon produit une base testable et vérifiable avant de passer au suivant.
- **Déterminisme avant IA** : le socle local, la sécurité, les tâches et les rappels indépendants de l'IA sont construits **avant** l'orchestrateur et les connecteurs Google.
- **Sécurité intégrée dès le jour 1** : la politique de permissions, le masquage des secrets et l'idempotence ne sont jamais reportés à la fin.
- **Validation utilisateur à chaque porte de jalon** : GitHub Copilot Agent ne passe pas au jalon suivant sans validation de la sortie et des tests du jalon courant.

---

## 2. Jalons du MVP (J0 à J7)

### J0 — Validation de conception et arbitrages ouverts *(étape préalable)*
- **Contenu** : revue et validation explicite du présent dossier (`docs/00` à `docs/10`, `ADR-001` à `ADR-009`, `MATRICE_TRACABILITE.md`, `.github/copilot-instructions.md`) et levée des hypothèses ouvertes prioritaires (`H-01` UI, `H-03` secrets, `H-06` fournisseur IA initial, `H-08` OS cible).
- **Livrable** : accord écrit de l'utilisateur autorisant le démarrage de `J1`.
- **Aucun code produit tant que J0 n'est pas validé.**

### J1 — Socle local, persistance SQLite et sécurité transverse
- **Objectif** : poser les fondations locales fiables et sécurisées.
- **Contenu** : structure projet Python/FastAPI liée à `127.0.0.1`, verrou de processus unique, configuration typée, migrations SQLite WAL + `PRAGMA foreign_keys`, `audit_events`, journalisation JSON avec redaction, abstraction `SecretStore`, `core/permissions.py` (fail-closed), protection CORS/Host, `backup_service`.
- **Critère de sortie** : tests `T-01`, `T-02`, `T-03`, `T-24`, `T-25` verts.

### J2 — Services déterministes : Tâches, Rappels et Notifications locales
- **Objectif** : disposer d'un outil personnel utile **même sans IA et sans Internet**.
- **Contenu** : CRUD tâches, moteur interne de rappels indépendant de l'IA (`reminder_worker`), reprise sur arrêt (`missed`), `snooze`/`acknowledge`, fuseaux horaires IANA/UTC, service de notifications idempotentes (in-app + adaptateur OS selon H-02).
- **Critère de sortie** : tests `T-04`, `T-06`, `T-07`, `T-08`, `T-09`, `T-10` verts.

### J3 — Gestion documentaire locale
- **Objectif** : importer, sécuriser, extraire et rechercher des documents locaux.
- **Contenu** : pipeline d'import atomique (MIME réel, taille, UUID, SHA-256), extraction texte (TXT, MD, PDF natif, DOCX), découpage `document_chunks`, indexation SQLite FTS5, suppression propre, `entity_links`.
- **Critère de sortie** : tests `T-18`, `T-19` verts.

### J4 — Fournisseur IA configurable, budgets et orchestrateur de base
- **Objectif** : activer le raisonnement IA encadré, traçable et maîtrisé en coût.
- **Contenu** : `ai_provider_configs`, adaptateurs `LLMProviderConnector`, garde-fou `budget.py` (`ai_usage_logs`), `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états bornée, validation humaine (`approval_requests`, consommation unique `payload_sha256`), conversations/messages, historique des missions.
- **Critère de sortie** : tests `T-11`, `T-12`, `T-13`, `T-14`, `T-15`, `T-16`, `T-17`, `T-23`, `T-26` verts.

### J5 — Connecteurs Google en lecture seule (Gmail & Calendar)
- **Objectif** : connecter le compte Google unique en lecture seule stricte.
- **Contenu** : `google_oauth.py` (OAuth 2.0 Desktop + PKCE, validation stricte des scopes, stockage dans `SecretStore`, révocation), `gmail_connector.py` (RO), `calendar_connector.py` (RO), agents spécialisés `gmail_agent` et `calendar_agent`.
- **Critère de sortie** : tests `T-20`, `T-21`, `T-22` verts (avec fakes) + validation manuelle contrôlée par l'utilisateur si souhaitée.

### J6 — Organisation quotidienne (Briefing) et interface utilisateur complète
- **Objectif** : assembler l'expérience utilisateur complète du MVP.
- **Contenu** : `briefing_service` (mode factuel déterministe + synthèse IA optionnelle), interface utilisateur retenue en `H-01` (Conversation, Briefing, Tâches, Rappels, Documents, Validations, Historique, Notifications, Paramètres IA & Google), flux temps réel SSE.
- **Critère de sortie** : test `T-05` vert et intégration UI ↔ API complète sans contournement de permissions.

### J7 — Recette globale MVP, durcissement et documentation utilisateur
- **Objectif** : certifier la qualité, la sécurité et l'exploitabilité locale du MVP.
- **Contenu** : exécution complète de la suite `T-01` à `T-26`, revue sécurité finale (audit dépendances, règles CORS/secrets/permissions), test réel de sauvegarde/restauration, guide d'installation et d'exploitation locale.
- **Critère de sortie** : MVP validé pour usage personnel local quotidien.

---

## 3. Dépendances entre jalons

```text
J0 (Validation conception & arbitrages)
 └── J1 (Socle FastAPI, SQLite, sécurité, backups)
      ├── J2 (Tâches, rappels indépendants IA, notifications)
      ├── J3 (Gestion documentaire & FTS5)
      └── J4 (Fournisseur IA, budget, orchestrateur, validations, historique)
           └── J5 (OAuth 2.0 Google & connecteurs RO Gmail/Calendar)
                └── J6 (Briefing quotidien & Interface complète)
                     └── J7 (Recette finale, sécurité, documentation usage)
```

---

## 4. Horizons post-MVP (hors périmètre actuel — à réévaluer uniquement après usage réel)

Ces pistes sont listées pour vision long terme **sans engagement ni implémentation anticipée** :

- **Phase 2 (Confort & lecture avancée)** : OCR local optionnel pour PDF scannés, recherche sémantique locale (embeddings embarqués), rappels récurrents avancés (RRULE), packaging applicatif desktop simplifié.
- **Phase 3 (Actions assistées sous supervision renforcée)** : préparation de *brouillons* Gmail (sans envoi automatique), propositions de création d'événements Calendar avec validation humaine renforcée et audit étendu.
- **Phase 4 (Évolutions conditionnelles si besoin avéré)** : réévaluation éventuelle de multi-comptes Google, d'un framework d'orchestration avancé (type LangGraph) ou d'un SGBD serveur (type PostgreSQL) **uniquement si les limites de l'architecture simple sont atteintes**.
