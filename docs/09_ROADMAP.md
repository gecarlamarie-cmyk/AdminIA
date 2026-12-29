# 09 — Roadmap de développement

> **Statut du document** : Gel d'architecture `J0` validé — `L1` accepté avec réserves (`L1.8.1`), `L2.0`–`L2.6.2` clôturés (**`L2 — VALIDÉE AVEC RÉSERVES`**, `R5 — LEVÉE` sur commit `e0b39ae0c857a84c0c281cdc544df670564d9ff3`)
> **Version** : 2.2.0
> **Date** : 29 décembre 2026
> **État du développement** : **`L1.1`–`L1.8.1` VALIDÉS (`L1` accepté avec réserves), `L2.0`–`L2.6.2` TERMINÉS (`L2 — VALIDÉE AVEC RÉSERVES`, `R5 — LEVÉE`, CI Run `#5` / `52575904237`) — `L3 — NON DÉMARRÉE`**

---

## 1. Principes de séquencement

- **Livraison incrémentale verticale** : chaque jalon produit une base testable et vérifiable avant de passer au suivant.
- **Déterminisme avant IA** : le socle local, la sécurité, les tâches et les rappels indépendants de l'IA sont construits **avant** l'orchestrateur et les connecteurs Google.
- **Sécurité intégrée dès le jour 1** : la politique de permissions, le masquage des secrets et l'idempotence ne sont jamais reportés à la fin.
- **Validation utilisateur à chaque porte de jalon** : GitHub Copilot Agent ne passe pas au jalon suivant sans validation de la sortie et des tests du jalon courant.

---

## 2. Jalons du MVP (J0 à J7 / lots L1 à L7)

### J0 — Validation documentaire et gel de l'architecture *(étape courante)*
- **Décisions figées** : `H-01` (React 19 / Vite / TypeScript comme frontend local), `H-03` (Keyring Linux via `SecretStore`, *fail-closed*), `H-04` (SQLite standard + permissions `0o600`, validée en `L1.8`), `H-06` (OpenRouter premier fournisseur IA prévu, architecture multi-fournisseurs), `H-08` (Linux système cible principal).
- **Décisions validées en `L2.0`** : `H-07` (`asyncio` natif + SQLite, [ADR-012](./adr/ADR-012-ordonnanceur-rappels-asyncio.md)), `H-02` (in-app SQLite + adaptateur Linux `notify-send` sans shell, [ADR-013](./adr/ADR-013-notifications-inapp-et-adaptateur-linux.md)), report de la FK `source_approval_id` à `L4`.
- **Décisions maintenues ouvertes** : `H-05`, `H-09`.
- **Livrable** : documentation cohérente, ADR actualisées/ajoutées, périmètre `L1` gelé, attente de validation explicite de l'utilisateur avant toute implémentation de `L1`.
- **Aucun code produit tant que J0 n'est pas validé.**

### L1 (J1) — Socle local, persistance SQLite et sécurité transverse *(périmètre gelé)*
- **Objectif** : poser les fondations locales fiables et sécurisées, **sans aucune fonctionnalité métier, sans IA et sans rappels**.
- **Contenu exclusif (11 points)** :
  1. Hygiène du dépôt et `.gitignore` (exclusions Python, SQLite, documents, logs, backups, OAuth).
  2. Initialisation Python / FastAPI (backend unique, **sans coexistence Express**, écoute stricte `127.0.0.1`).
  3. Configuration locale Linux (`platformdirs` / conventions XDG, hors dépôt Git).
  4. Verrouillage de processus unique.
  5. SQLite en mode WAL, `PRAGMA foreign_keys = ON`, `busy_timeout` et migrations initiales (`schema_migrations`, `app_settings`, `audit_events`).
  6. `SecretStore` et Keyring Linux (comportement **fail-closed** si indisponible).
  7. Permissions applicatives *fail-closed* (`core/permissions.py`).
  8. Middleware `Host` et `CORS` stricts.
  9. Journalisation JSON avec redaction automatique des secrets.
  10. Service de sauvegarde et restauration (`sqlite3.backup()`, manifeste SHA-256, secrets exclus).
  11. Tests **`T-01`, `T-02`, `T-03`, `T-24` et `T-25`**.
- **Exclusions strictes de `L1`** : aucune tâche, aucun rappel, aucune comparaison/implémentation `asyncio`/`APScheduler`, aucun document, aucune intégration OpenRouter/IA, aucun connecteur Google, aucune vue métier React.
- **Critère de sortie** : tests `T-01`, `T-02`, `T-03`, `T-24`, `T-25` verts et validation explicite avant `L2`.
- **État à l'issue de `L1.8.1` (24/12/2026)** : points 1–11 implémentés, migration `002` (`app_settings`, `audit_events`) ajoutée, sauvegarde pré-migration *fail-closed* active, résidus template nettoyés, CI minimale `.github/workflows/ci.yml` stabilisée (`backend/tests/__init__.py` + retrait `ADMINIA_ENVIRONMENT: test` global). Tests locaux : `83/83` pytest verts (couverture `88 %`), `tsc --noEmit` strict et `vite build` verts. Réserves maintenues dans `docs/rapports/RECETTE_L1.8.md` : `R1` (dépôt public accepté temporairement), `R2` (levée), `R3` (test réel Keyring desktop reporté au `.deb`), `R4` (levée), `R5` (non résolue à l'issue de `L1.8.1` ; **levée ultérieurement en `L2.6.2`**).

### L2 (J2) — Services déterministes : Tâches, Rappels et Notifications locales
- **Prérequis préalable** : validation explicite de `L1` (faite avec réserves) + **validation de `L2.0`** (`ADR-012` / `H-07`, `ADR-013` / `H-02`, arbitrage FK `source_approval_id` — **faite le 27/12/2026**).
- **État `L2.0` (27/12/2026)** : **Validé**.
- **État `L2.1` (27/12/2026)** : **Validé** (migration `003_init_tasks_reminders_notifications.sql` et `backend/tests/test_schema_l2.py`).
- **État `L2.2` (27/12/2026)** : **Validé** (service de tâches déterministe et `backend/tests/test_tasks.py`).
- **État `L2.3` (27/12/2026)** : **Validé** (moteur interne de rappels ponctuels `asyncio` natif, `clock.py`, `reminder_service.py`, `reminder_worker.py`, câblage `lifespan` et `backend/tests/test_reminders.py`).
- **État `L2.4` (27/12/2026)** : **Validé** (service de notifications in-app, adaptateur Linux optionnel `notify-send` sans shell, permissions `NOTIFICATION_READ`/`NOTIFICATION_WRITE`, câblage `lifespan` et `backend/tests/test_notifications.py`).
- **État `L2.5` (27/12/2026)** : **Validé** (22 routes API locales `/api/v1/{tasks,reminders,notifications}`, `api/errors.py`, câblage `lifespan`, marqueurs `pytest` `--strict-markers` et `backend/tests/test_api_l2.py`).
- **État `L2.6` / `L2.6.1` (29/12/2026)** : **Validé**. `backend/.venv` reconstruit, 3 échecs détectés et corrigés (`task_service.py` : `completed_at` sur réouverture et validation des `null` avant transaction ; `test_notifications.py` : assertion `\r`/`\r\n` → `\n`), puis **`101 passed, 0 failed, 0 skipped, 4 warnings in 10.15s`** (couverture **`88 %`**). `bun`/`npm` `lint` + `build` PASS (`583 ms`). Réserve `L2-R1` **levée**.
- **État `L2.6.2` (29/12/2026)** : **Terminé — `L2 — VALIDÉE AVEC RÉSERVES`**. **`R5 — LEVÉE : CI GitHub validée sur le commit e0b39ae0c857a84c0c281cdc544df670564d9ff3`** (branche `main`, https://github.com/gecarlamarie-cmyk/AdminIA/commit/e0b39ae0c857a84c0c281cdc544df670564d9ff3, workflow `CI`, Run `#5`, Run ID `52575904237`, `success`, https://github.com/gecarlamarie-cmyk/AdminIA/actions/runs/52575904237) : Backend `101 passed / 0 failed / 0 skipped / 4 warnings`, Frontend `bun run lint` & `bun run build` PASS. Réserves ouvertes conservées : `L2-R2` (`notify-send` Linux réel), `R1` (`D1`, dépôt public), `R3` (`D5`, Keyring Linux au `.deb`), FK `source_approval_id` (reportée à `L4`). `L3 — NON DÉMARRÉE`. Rapport : [`docs/rapports/RECETTE_L2.md`](./rapports/RECETTE_L2.md).
- **Objectif** : disposer d'un outil personnel utile **même sans IA et sans Internet**.
- **Contenu** : CRUD tâches (`L2.2`), moteur interne de rappels ponctuels indépendant de l'IA (`L2.3`), reprise sur arrêt (`missed`), `snooze`/`acknowledge`, fuseaux horaires IANA/UTC, service de notifications idempotentes (in-app + adaptateur OS selon `H-02`, `L2.4`), routes API (`L2.5`), recette (`L2.6`).
- **Critère de sortie** : tests `T-04`, `T-06`, `T-07`, `T-08`, `T-09`, `T-10` verts.

### L3 (J3) — Gestion documentaire locale
- **Objectif** : importer, sécuriser, extraire et rechercher des documents locaux.
- **Contenu** : pipeline d'import atomique (MIME réel, taille, UUID, SHA-256), extraction texte (TXT, MD, PDF natif, DOCX), découpage `document_chunks`, indexation SQLite FTS5, suppression propre, `entity_links`. (`H-05` reste inchangée.)
- **Critère de sortie** : tests `T-18`, `T-19` verts.

### L4 (J4) — Fournisseur IA (OpenRouter + multi-fournisseurs), budgets et orchestrateur
- **Objectif** : activer le raisonnement IA encadré, traçable et maîtrisé en coût.
- **Contenu** : `ai_provider_configs`, `LLMProviderConnector` avec **OpenRouter comme première intégration prévue** (`H-06` validée, architecture multi-fournisseurs conservée), garde-fou `budget.py` (`ai_usage_logs`), `sanitizer.py` anti-prompt injection, `ToolRegistry`, orchestrateur à machine d'états bornée, validation humaine (`approval_requests`, consommation unique `payload_sha256`), conversations/messages, historique des missions.
- **Critère de sortie** : tests `T-11`, `T-12`, `T-13`, `T-14`, `T-15`, `T-16`, `T-17`, `T-23`, `T-26` verts.

### L5 (J5) — Connecteurs Google en lecture seule (Gmail & Calendar)
- **Objectif** : connecter le compte Google unique en lecture seule stricte.
- **Contenu** : `google_oauth.py` (OAuth 2.0 Desktop + PKCE, validation stricte des scopes, stockage dans `SecretStore` / Keyring Linux, révocation), `gmail_connector.py` (RO), `calendar_connector.py` (RO), agents spécialisés `gmail_agent` et `calendar_agent`.
- **Critère de sortie** : tests `T-20`, `T-21`, `T-22` verts (avec fakes) + validation manuelle contrôlée par l'utilisateur si souhaitée.

### L6 (J6) — Organisation quotidienne (Briefing) et interface React/Vite complète
- **Objectif** : assembler l'expérience utilisateur complète du MVP.
- **Contenu** : `briefing_service` (mode factuel déterministe + synthèse IA optionnelle), interface **React 19 / Vite / TypeScript** (`H-01` validée ; aucune logique métier sensible côté frontend, communication HTTP locale vers `127.0.0.1`), flux temps réel SSE.
- **Critère de sortie** : test `T-05` vert et intégration UI ↔ API complète sans contournement de permissions.

### L7 (J7) — Recette globale MVP, durcissement et documentation utilisateur
- **Objectif** : certifier la qualité, la sécurité et l'exploitabilité locale sur Linux du MVP.
- **Contenu** : exécution complète de la suite `T-01` à `T-26`, revue sécurité finale (audit dépendances, règles CORS/secrets/permissions), test réel de sauvegarde/restauration, guide d'installation et d'exploitation locale Linux.
- **Critère de sortie** : MVP validé pour usage personnel local quotidien.

---

## 3. Dépendances entre jalons

```text
J0 (Validation documentaire & gel d'architecture — H-01, H-03, H-06, H-08 validées)
 └── L1 / J1 (Socle FastAPI unique, Linux, SQLite WAL, Keyring fail-closed, sécurité, backups)
      ├── L2 / J2 (Décision H-07 asyncio/APScheduler + Tâches, rappels indépendants IA, notifications)
      ├── L3 / J3 (Gestion documentaire & FTS5)
      └── L4 / J4 (OpenRouter + multi-fournisseurs, budget, orchestrateur, validations, historique)
           └── L5 / J5 (OAuth 2.0 Google & connecteurs RO Gmail/Calendar)
                └── L6 / J6 (Briefing quotidien & Interface React 19 / Vite / TS)
                     └── L7 / J7 (Recette finale, sécurité, documentation usage Linux)
```

---

## 4. Horizons post-MVP (hors périmètre actuel — à réévaluer uniquement après usage réel)

Ces pistes sont listées pour vision long terme **sans engagement ni implémentation anticipée** :

- **Phase 2 (Confort & lecture avancée)** : OCR local optionnel pour PDF scannés, recherche sémantique locale (embeddings embarqués), rappels récurrents avancés (RRULE), packaging applicatif desktop simplifié.
- **Phase 3 (Actions assistées sous supervision renforcée)** : préparation de *brouillons* Gmail (sans envoi automatique), propositions de création d'événements Calendar avec validation humaine renforcée et audit étendu.
- **Phase 4 (Évolutions conditionnelles si besoin avéré)** : réévaluation éventuelle de multi-comptes Google, d'un framework d'orchestration avancé (type LangGraph) ou d'un SGBD serveur (type PostgreSQL) **uniquement si les limites de l'architecture simple sont atteintes**.
