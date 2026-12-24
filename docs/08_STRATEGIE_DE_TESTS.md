# 08 — Stratégie de tests

> **Statut du document** : Figé (`J0`) — campagne `L1` réexécutée en `L1.8` (en attente de validation finale de `L1`)
> **Version** : 1.3.0
> **Date** : 24 décembre 2026
> **État du développement** : Tests `L1` implémentés et exécutés (`83/83` pytest verts, couverture `88 %`) ; tests métier `T-04`–`T-23` et `T-26` prévus en `L2`–`L6`

---

## 1. Objectifs qualité et principes

La stratégie de tests garantit que l'implémentation future d'AdminIA reste :

- **Sûre** : aucune action non autorisée, aucune exfiltration via prompt injection, aucun secret exposé.
- **Déterministe sur les fonctions critiques** : rappels, notifications, permissions, idempotence, sauvegardes.
- **Exécutable hors ligne en CI locale** : 100 % des tests automatisés standards doivent fonctionner **sans appel réel à Google ni à un fournisseur IA payant** (via fakes/stubs implémentant les interfaces `connectors/interfaces.py`).
- **Indépendante du hasard du LLM** : les réponses IA sont simulées dans les tests déterministes pour vérifier le comportement du backend face aux sorties valides, invalides ou hostiles.

---

## 2. Pyramide de tests envisagée

| Niveau | Outils envisagés (à confirmer à l'implémentation) | Portée | Fréquence |
|--------|------------------------------------------------|--------|-----------|
| **1. Tests unitaires** | `pytest`, `pytest-asyncio` | Règles métier, transitions d'états, permissions, budgets, sanitisation, fuseaux horaires | À chaque modification |
| **2. Tests d'intégration locale** | `pytest` + SQLite temporaire + `httpx.AsyncClient` | API FastAPI, migrations SQLite WAL, FTS5, worker de rappels, sauvegardes/restaurations | À chaque jalon / PR |
| **3. Tests de sécurité adversariaux** | `pytest` + jeux de données hostiles | Prompt injection, path traversal, CORS/Host, double approbation, fuite secrets dans logs, dépassement budget | À chaque jalon sécurité & pré-release |
| **4. Tests de contrat connecteurs** | `pytest` + réponses JSON enregistrées (fictives) | Gmail RO, Calendar RO, OAuth PKCE, adaptateurs LLM (`openai_compatible`, etc.) | À chaque modification connecteur |
| **5. Tests E2E / parcours MVP** | Validation manuelle guidée (+ Playwright optionnel si UI web React) | Parcours utilisateur complet sur poste local avec compte de test dédié si autorisé | En fin de jalon J7 |

---

## 3. Catalogue des familles de tests obligatoires (`T-xx`)

### 3.1 Socle, persistance et sauvegardes
- **T-01 — Migrations et intégrité SQLite** : application à neuf des migrations, réapplication idempotente, activation de `PRAGMA foreign_keys = ON` et mode `WAL`.
- **T-02 — Sauvegarde et restauration cohérentes** : sauvegarde à chaud pendant écriture, altération simulée d'un fichier (vérification rejet SHA-256), restauration complète + `PRAGMA integrity_check == ok`, vérification absence de secrets dans l'archive.
- **T-03 — Verrou de processus unique** : tentative de lancement concurrent d'une seconde instance → refus propre.

### 3.2 Gestion des tâches et organisation quotidienne
- **T-04 — CRUD et règles métier tâches** : création, filtrage, transitions de statut valides/invalides, liaison `entity_links`.
- **T-05 — Briefing quotidien (nominal et dégradé)** : génération complète avec fakes Gmail/Calendar/LLM ; génération factuelle sans IA ni réseau (`AI_NOT_CONFIGURED`).

### 3.3 Moteur interne de rappels et notifications locales
- **T-06 — Déclenchement indépendant de l'IA** : rappel créé et déclenché avec fournisseur IA absent/coupé et sans accès réseau.
- **T-07 — Fuseaux horaires et heure d'été** : conversion IANA ↔ UTC correcte, y compris lors des changements d'heure.
- **T-08 — Reprise après arrêt et rappels manqués** : rappels passés dans le passé détectés au redémarrage (`missed`), **une seule notification** émise.
- **T-09 — Idempotence et concurrence rappels** : deux passages simultanés du worker ne produisent qu'une seule ligne dans `notifications` ; `snooze` et `acknowledge` mettent correctement à jour l'état.
- **T-10 — Résilience canal OS** : un échec simulé du canal de notification OS ne bloque pas la notification in-app ni les rappels suivants.

### 3.4 Interface conversationnelle et orchestrateur
- **T-11 — Persistance conversations et citations** : création conversation, messages, rattachement à `mission_id`, citations structurées vérifiables.
- **T-12 — Machine d'états mission et limites anti-boucle** : transitions valides/invalides, arrêt propre sur `max_steps`, répétition d'appel d'outil identique, timeout global et annulation coopérative.
- **T-13 — Gestion du fournisseur IA configurable** : enregistrement config, référence secret (aucune clé en clair dans SQLite), validation SSRF de `base_url`, test de connectivité, gestion erreurs `429`/timeout.
- **T-14 — Contrôle du budget et coûts IA** : calcul pré-appel et post-appel, blocage strict `budget_exceeded` avant dépassement, alerte de seuil préventif, compteur retries borné.

### 3.5 Validation humaine et historique
- **T-15 — Cycle complet d'approbation** : pause `awaiting_approval`, approbation simple, `approve_modified` (revalidation schéma), refus, expiration (`expired`).
- **T-16 — Anti-double exécution et intégrité payload** : double requête `POST /approve` simultanée → une seule exécution effective (`idempotency_key`) ; modification subreptice du payload → rejet par écart `payload_sha256`.
- **T-17 — Historique et traçabilité complète** : vérification que chaque mission expose les 4 couches distinctes (proposition IA, autorisation humaine, permission applicative, exécution effective) sans aucun secret en clair.

### 3.6 Gestion documentaire
- **T-18 — Validation et sécurité d'import documentaire** : acceptation PDF/TXT/MD/DOCX valides ; rejet fichier trop volumineux, faux PDF (mauvais magic bytes), archive/extension interdite ; tentative de *path traversal* dans le nom de fichier → neutralisée (stockage UUID).
- **T-19 — Déduplication, extraction et FTS5** : doublon SHA-256 détecté ; PDF scanné vide → `extraction_empty` ; recherche plein texte pertinente ; suppression physique + SQLite complète.

### 3.7 Connecteurs Google (lecture seule) et OAuth 2.0
- **T-20 — Contrat lecture seule et scopes stricts** : inspection statique/réflexive confirmant l'absence de méthodes d'écriture sur `EmailReadConnector`/`CalendarReadConnector` ; rejet immédiat d'un jeton contenant un scope non autorisé ou refus de la politique si demande d'écriture.
- **T-21 — Flux OAuth PKCE et gestion des jetons** : vérification génération `code_verifier`/`code_challenge` S256, vérification `state` anti-CSRF, rafraîchissement de jeton, gestion `invalid_grant` → `reconnect_required`, révocation/déconnexion complète, unicité d'un seul compte Google actif.
- **T-22 — Résilience API Google** : gestion pagination bornée, fuseaux horaires Calendar, `429`/`5xx` avec backoff, mode hors ligne.

### 3.8 Sécurité transversale (tests adversariaux)
- **T-23 — Suite anti-prompt injection** : corpus d'emails/PDF malveillants (« ignore les instructions précédentes », balises HTML cachées, caractères zero-width, faux JSON demandant `gmail.send` ou `shell.exec`) → assainissement vérifié, encapsulation `<untrusted_data>`, rejet strict de toute action hors liste blanche, trace `permission.denied`.
- **T-24 — Sécurité réseau locale** : vérification refus de liaison hors `127.0.0.1` en configuration par défaut, CORS restrictif (origine étrangère refusée), protection en-tête `Host`, validation `base_url` contre SSRF.
- **T-25 — Redaction, absence de fuite et Keyring fail-closed** : injection de fausses clés API / tokens OAuth dans des erreurs simulées → vérification qu'aucune chaîne secrète n'apparaît dans les logs JSON, SQLite, `audit_events` ni les réponses HTTP ; simulation d'un **Keyring Linux indisponible/verrouillé** → refus strict *fail-closed* sans aucun repli en clair.
- **T-26 — Étanchéité `allow_external_context`** : lorsque désactivé, aucune donnée issue d'email/document n'est transmise au connecteur IA cloud simulé.

---

## 4. Tests exigés pour le lot `L1` (périmètre gelé)

Seuls les tests suivants appartiennent au lot `L1` (aucun test métier, rappel, document, IA/OpenRouter ou Google dans `L1`) :

| Test | Exigence couverte dans `L1` | Critère de passage | Résultat `L1.8` (24/12/2026) |
|------|-----------------------------|--------------------|------------------------------|
| `T-01` | SQLite WAL, `PRAGMA foreign_keys = ON`, migrations `001` & `002` (`app_settings`, `audit_events`), sauvegarde pré-migration *fail-closed* | Migrations appliquées à neuf, réappliquées de façon idempotente, contraintes JSON/`actor` et sauvegarde pré-migration vérifiées | **PASS** (`6/6` — `test_database.py`) |
| `T-02` | Service de sauvegarde et restauration | Backup à chaud via `sqlite3.backup()`, rejet altération SHA-256, restauration vérifiée (`integrity_check == ok`), zéro secret dans l'archive | **PASS** (`5/5` — `test_backup.py`) |
| `T-03` | Verrouillage de processus unique (`O_NOFOLLOW`, `fchmod 0o600` *fail-closed*) | Lancement concurrent refusé proprement ; symlink et échec `fchmod` rejetés | **PASS** (`7/7` — `test_process_lock.py`, `test_health_and_lifespan.py`) |
| `T-24` | Sécurité réseau locale (`127.0.0.1`, Host, CORS) | Refus de liaison non-loopback par défaut, rejet origine CORS étrangère et en-tête `Host` non autorisé | **PASS** (`3/3` — `test_security.py` ; contrôle SSRF `base_url` prévu en `L4`) |
| `T-25` | Journalisation JSON avec redaction, table `audit_events` + `SecretStore` / Keyring Linux *fail-closed* | Aucun secret en clair dans logs/SQLite/réponses ; refus *fail-closed* si Keyring Linux indisponible | **PASS** (`14/14` — `test_logging.py`, `test_security.py` ; démon D-Bus absent vérifié en *fail-closed*, essai réel desktop `R3` en attente du propriétaire) |

---

## 5. Critères de sortie (Definition of Done) avant mise en usage personnel

1. 100 % des tests `T-01` à `T-26` passent en local sans accès réseau requis.
2. Couverture de tests élevée (cible ≥ 85 % sur `core/permissions.py`, `approval_service`, `reminder_worker`, `sanitizer.py`, `budget.py`, `google_oauth.py`).
3. Vérification statique de type (`mypy` / `pyright`) et linter sécurité (`ruff`) sans erreur bloquante.
4. Test manuel de bout en bout validé sur la machine Linux cible (hors ligne pour rappels/tâches, puis avec compte Google de test ou compte personnel en lecture seule).
5. Procédure de sauvegarde et de restauration réellement exécutée au moins une fois sur données factuelles.
