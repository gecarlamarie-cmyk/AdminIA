# Cadrage technique et architectural — AdminIA `L3` (Gestion documentaire locale)

> **Statut du document** : **CADRAGE VALIDÉ (`L3.0.1`) — décisions `D-L3-01` à `D-L3-08` gelées**
> **Date** : 29 décembre 2026 *(mise à jour `L3.0.1` suite à la validation des 8 arbitrages)*
> **Nature du livrable** : **Exclusivement documentaire** *(aucun code backend/frontend modifié, aucune migration SQL créée, aucune dépendance ajoutée, Tesseract/Poppler non installés, aucun commit/push)*
> **Base technique de référence** : `L1` validé + `L2` validée avec réserves (`L2.6.2`, `101/101` tests `pytest` verts en local à `88 %` de couverture, CI GitHub Actions Run `#5` / `52575904237` verte sur `e0b39ae0c857a84c0c281cdc544df670564d9ff3`)
> **Hypothèse `H-05` (OCR)** : **CONFIRMÉE — Option C** (`D-L3-05`)
> **Formats prioritaires** : `PDF`, `DOCX`, `TXT`, `MD`, `ODT`
> **Statut d'implémentation** : **`L3.1` à `L3.6` — NON DÉMARRÉS** *(attente de validation explicite du maître d'ouvrage)*

---

## 1. Contexte et objectifs de `L3`

AdminIA dispose désormais d'un socle local sécurisé (`L1`) et de services déterministes de tâches, rappels et notifications (`L2`), entièrement exécutés localement sur `127.0.0.1` avec Python 3.11+ / FastAPI, React 19 / Vite / TypeScript et SQLite en mode `WAL` (`PRAGMA foreign_keys = ON`, sans ORM).

Le lot **`L3`** introduit la **gestion documentaire locale** comme module autonome, déterministe et utilisable hors ligne **sans aucun fournisseur IA configuré**.

### Objectifs opérationnels
1. Importer de manière sécurisée des documents personnels (`PDF`, `DOCX`, `TXT`, `MD`, `ODT`) transmis via l'API locale, sans jamais laisser le navigateur transmettre un chemin physique arbitraire.
2. Conserver durablement les fichiers originaux sous identifiants opaques UUID dans le répertoire XDG dédié, avec permissions Linux privées (`0o700`/`0o600`).
3. Détecter les doublons binaires par empreinte cryptographique `SHA-256` sans créer de seconde copie physique ni modifier silencieusement l'existant.
4. Extraire nativement le texte et les métadonnées utiles via des extracteurs modulaires, avec OCR local facultatif (`Tesseract` + `Poppler/pdftoppm`) pour les pages PDF numérisées.
5. Stocker dans SQLite les métadonnées, les textes extraits et l'historique versionné des extractions.
6. Indexer les documents de manière découplée dans **SQLite FTS5** et offrir une recherche plein texte locale, paginée, filtrable et tolérante aux accents français.
7. Permettre la consultation, le téléchargement sûr, l'archivage, la restauration, la réextraction, la réindexation et la suppression auditées.
8. Garantir la sauvegarde et la restauration cohérentes de la base SQLite **et** des fichiers originaux documentaires.

---

## 2. Périmètre fonctionnel

### 2.1 Formats prioritaires confirmés

| Format | Extensions admises | MIME de référence | Traitement attendu |
|---|---|---|---|
| **PDF** | `.pdf` | `application/pdf` | Extraction native page par page (`pypdf`) + OCR local facultatif page par page sur pages sans texte exploitable |
| **DOCX** | `.docx` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | Validation archive ZIP + extraction texte structuré et métadonnées `core.xml` (`zipfile` + `defusedxml`) |
| **TXT** | `.txt` | `text/plain` | Lecture sûre (UTF-8 puis repli contrôlé `cp1252`/`iso-8859-1`), normalisation conservant paragraphes et accents |
| **MD** | `.md`, `.markdown` | `text/markdown` | Lecture fidèle Markdown, extraction légère des titres ATX (sans rendu HTML ni `yaml.load`) |
| **ODT** | `.odt` | `application/vnd.oasis.opendocument.text` | Validation archive ZIP + extraction `content.xml` et métadonnées `meta.xml` (`zipfile` + `defusedxml`) |

### 2.2 Fonctionnalités incluses dans `L3`
- **Import** : réception multipart bornée, détection format par magic bytes, validation structurelle, contrôle doublon SHA-256, stockage atomique.
- **Consultation & gestion** : bibliothèque filtrable, fiche détaillée, métadonnées, édition manuelle `title` et `tags`, téléchargement sûr (`attachment`), archivage logique, restauration d'archive, suppression logique + physique.
- **Extraction & OCR optionnel** : extraction native prioritaire, normalisation Unicode NFC conservative, historique multi-versions des extractions, détection dynamique `Tesseract`/`pdftoppm`, traitement des PDF mixtes, relance d'extraction.
- **Indexation & recherche** : indexation FTS5 indépendante de l'extraction, recherche plein texte BM25, extraits sûrs sans HTML, filtres combinables (`format`, `tag`, statuts, dates, `include_archived`), réindexation unitaire et globale.
- **Intégrité, audit & sauvegarde** : journal opérationnel documentaire, audit de sécurité transverse expurgé, détection des fichiers manquants/orphelins, sauvegarde et restauration cohérentes SQLite + originaux.
- **Interface React 19 / Vite / TypeScript** : écrans de bibliothèque, import, gestion des doublons, recherche, détail/texte extrait, historique et états explicites.

### 2.3 Contrat d'API local prévisionnel (`/api/v1/documents` — non implémenté)

| Méthode & Route | Permission backend | Rôle | Statuts clés |
|---|---|---|---|
| `GET /api/v1/documents/capabilities` | `document.read` | Formats acceptés, limites actives, disponibilité dynamique OCR (`Tesseract`, `pdftoppm`, langues) | `200` |
| `POST /api/v1/documents` | `document.import_manual` | Import multipart borné *(nécessite `python-multipart` en `L3.5`)* | `201`, `409` (doublon SHA-256), `413`, `415`, `422` |
| `GET /api/v1/documents` | `document.read` | Liste paginée + filtres (`lifecycle_status`, `format`, `tag`, `extraction_status`, `indexing_status`, `include_archived`) | `200` |
| `GET /api/v1/documents/search` | `document.read` | Recherche plein texte FTS5 classée BM25 *(déclarée avant `/{document_id}`)* | `200`, `422` |
| `GET /api/v1/documents/integrity-report` | `document.read` | Rapport fichiers manquants / altérés / orphelins *(lecture seule)* | `200` |
| `POST /api/v1/documents/reindex-all` | `document.reindex` | Réindexation FTS5 globale contrôlée *(statique avant `/{document_id}`)* | `202` |
| `GET /api/v1/documents/{document_id}` | `document.read` | Fiche détaillée, métadonnées et statuts orthogonaux | `200`, `404` |
| `PATCH /api/v1/documents/{document_id}` | `document.import_manual` | Mise à jour manuelle `title`/`tags` + synchro FTS5 des métadonnées | `200`, `404`, `422` |
| `GET /api/v1/documents/{document_id}/download` | `document.read` | Téléchargement sûr de l'original (`attachment`, `nosniff`, CSP `sandbox`) | `200`, `404`, `409` (manquant) |
| `GET /api/v1/documents/{document_id}/extractions` | `document.read` | Historique des tentatives d'extraction et bilan par page | `200`, `404` |
| `GET /api/v1/documents/{document_id}/text` | `document.read` | Texte extrait paginé par pages (avec provenance `native`/`ocr` par page) | `200`, `404` |
| `POST /api/v1/documents/{document_id}/extract` | `document.import_manual` | Relancer une extraction (ex. après installation de Tesseract ou MAJ `pypdf`) | `202`, `404`, `409` |
| `POST /api/v1/documents/{document_id}/reindex` | `document.reindex` | Réindexer ce document seul dans FTS5 | `202`, `404`, `409` |
| `POST /api/v1/documents/{document_id}/archive` | `document.archive` | Archivage logique (`lifecycle_status='archived'`) | `200`, `404`, `409` |
| `POST /api/v1/documents/{document_id}/restore` | `document.archive` | Restauration depuis l'archive vers `active` | `200`, `404`, `409` |
| `DELETE /api/v1/documents/{document_id}` | `document.delete` | Suppression logique + retrait FTS5 + suppression physique sûre | `204`, `404` |
| `GET /api/v1/documents/{document_id}/operations` | `document.read` | Historique opérationnel du document | `200`, `404` |

### 2.4 Écrans React 19 / Vite / TypeScript prévus (`L3.5` — non implémentés)
1. **Bibliothèque documentaire** (liste filtrable, états, actions rapides).
2. **Import** (sélecteur / glisser-déposer, formats admis, taille max, état OCR local non bloquant).
3. **Gestion des doublons** (notification explicite du document existant et lien de consultation directe).
4. **Recherche** (barre FTS5, filtres, option « Inclure les archivés », extraits surlignés en nœuds React sûrs).
5. **Détail du document** (métadonnées, texte extrait page par page avec badge `Natif` / `OCR`, historique des extractions, actions `Réextraire`, `Réindexer`, `Archiver`/`Restaurer`, `Supprimer`, journal des opérations).
6. **Indicateurs visuels distincts** : *Document conservé*, *Texte disponible*, *Extraction partielle*, *OCR utilisé*, *OCR indisponible*, *Erreur d'extraction*, *Indexation en attente / échouée*, *Fichier manquant / altéré*.

---

## 3. Exclusions explicites

Sont **strictement hors périmètre** de `L3` (aucune implémentation, aucune table ni colonne anticipée) :
- **Aucune fonctionnalité IA** : aucun appel OpenRouter, aucun modèle LLM local ou distant, aucun résumé automatique, aucune classification IA, aucune extraction structurée par IA.
- **Aucune architecture de chunks IA / RAG** : pas de table `document_chunks`, pas de `token_estimate`, pas d'embeddings, pas de base vectorielle.
- **Aucun étiquetage IA** : `DOCUMENT_TAG_FROM_AI` n'est **pas** utilisé dans `L3` ; pas de colonne `source_approval_id` ni `summary`.
- **Aucune transmission externe** : aucun document ni extrait ne quitte la machine locale ; aucun service OCR distant/cloud.
- **Aucun connecteur Google** : l'import de pièces jointes Gmail relève de `L5+`.
- **Aucun format non prioritaire** : pas de `.doc`, `.xls`, `.xlsx`, `.ppt`, `.pptx`, `.rtf`, `.docm`, `.html`, `.zip`/`.rar`/`.7z`, ni d'exécutables ou scripts.
- **Aucun PyMuPDF** (`fitz`) dans le périmètre initial (licence AGPL écartée par `D-L3-01`).
- **Aucune liaison transversale anticipée** : pas de table `entity_links` ajoutée artificiellement en `L3`.
- **Aucun nettoyage destructeur de documentation `L2`** : aucune suppression ni fusion de fichiers `ADR-012`/`ADR-013`/`docs/11_*` dans `L3.0.1` (`D-L3-08`).

> **Principe d'évolution vers `L4`** : la compatibilité future avec `L4` repose exclusivement sur des **interfaces propres** (`DocumentService`, `DocumentSearchService`, identifiants UUID stables, provenance `native`/`ocr` par page) et non sur des tables, colonnes ou abstractions IA créées prématurément.

---

## 4. Architecture cible

### 4.1 Séparation des responsabilités

| # | Responsabilité | Module cible proposé (`backend/app/`) | Échec isolé ? |
|---|---|---|---|
| 1 | Réception HTTP multipart bornée | `api/documents.py` | Oui (`413`/`415`/`422`) |
| 2 | Détection de format & validation binaire | `services/document_validation.py` | Oui (aucun stockage définitif) |
| 3 | Stockage local atomique des originaux | `storage/document_store.py` | Oui (nettoyage `.staging/`) |
| 4 | Calcul d'empreinte SHA-256 en streaming | `storage/document_store.py` *(réutilise `compute_file_sha256`)* | Oui |
| 5 | Détection des doublons binaires | `services/document_service.py` + contrainte unique SQLite | Oui (`409 Conflict`) |
| 6 | Gestion des métadonnées & cycle de vie | `repositories/document_repository.py` | Oui |
| 7 | Extraction de texte (native + OCR optionnel) | `services/extraction/` (`base`, `registry`, `pdf`, `docx`, `odt`, `text`, `markdown`, `ocr/`) | Oui (original intact) |
| 8 | Normalisation du texte extrait | `services/extraction/normalizer.py` | Oui |
| 9 | Persistance versionnée des extractions | `repositories/document_extraction_repository.py` | Oui (historique préservé) |
| 10 | Indexation FTS5 explicite | `services/document_index_service.py` + `repositories/document_fts_repository.py` | Oui (`indexing_status='failed'`) |
| 11 | Recherche plein texte & extraits sûrs | `services/document_search_service.py` | Oui |
| 12 | Consultation & téléchargement sécurisé | `services/document_service.py` + `api/documents.py` | Oui (`404`/`409`) |
| 13 | Orchestration asynchrone coopérative | `services/document_worker.py` *(patron `ReminderWorker`)* | Oui (reprise idempotente) |
| 14 | Erreurs, opérations & audit expurgé | `services/document_errors.py`, `repositories/document_operation_repository.py`, `audit_repository.py` | Transverse |
| 15 | Sauvegarde & restauration documentaires | `backup/documents_backup.py` *(extension de `app/backup/`)* | Oui (vérification + rollback) |

### 4.2 Arborescence cible (`L3.1` à `L3.5` — non créée en `L3.0.1`)

```text
backend/app/
├── api/documents.py
├── backup/documents_backup.py
├── core/config.py                          # Extension Settings (limites, OCR)
├── core/permissions.py                     # Ajout DOCUMENT_ARCHIVE, DOCUMENT_DELETE, DOCUMENT_REINDEX
├── db/schema/004_init_documents_fts5.sql
├── storage/document_store.py
├── repositories/
│   ├── document_repository.py
│   ├── document_extraction_repository.py
│   ├── document_fts_repository.py
│   └── document_operation_repository.py
├── schemas/documents.py
└── services/
    ├── document_errors.py
    ├── document_validation.py
    ├── document_service.py
    ├── document_index_service.py
    ├── document_search_service.py
    ├── document_worker.py
    └── extraction/
        ├── base.py
        ├── normalizer.py
        ├── registry.py
        ├── pdf_extractor.py
        ├── docx_extractor.py
        ├── odt_extractor.py
        ├── text_extractor.py
        ├── markdown_extractor.py
        └── ocr/
            ├── base.py
            ├── noop.py
            ├── poppler_renderer.py
            └── tesseract_provider.py
```

### 4.3 Permissions applicatives (`D-L3-02`)

| Permission (`PermissionAction`) | État actuel dans le code | Usage en `L3` |
|---|---|---|
| `DOCUMENT_READ` (`document.read`) | **Existante** | Liste, recherche, détail, texte extrait, téléchargement, historique, capacités, intégrité |
| `DOCUMENT_IMPORT_MANUAL` (`document.import_manual`) | **Existante** | Import manuel, édition manuelle `title`/`tags`, relance d'extraction |
| `DOCUMENT_ARCHIVE` (`document.archive`) | **À ajouter (`L3.2`)** | Archivage logique et restauration depuis l'archive |
| `DOCUMENT_DELETE` (`document.delete`) | **À ajouter (`L3.2`)** | Suppression logique et suppression physique |
| `DOCUMENT_REINDEX` (`document.reindex`) | **À ajouter (`L3.4`)** | Réindexation unitaire et globale FTS5 |
| `FILESYSTEM_ARBITRARY` (`filesystem.arbitrary`) | **Existante (INTERDITE)** | Refus absolu maintenu |
| `DOCUMENT_TAG_FROM_AI` (`document.tag_from_ai`) | Existante (validation humaine) | **Non utilisée dans `L3`** |

> Le contrôle de permission est **exclusivement exécuté par le backend** (`PermissionPolicy.require(...)`). Le frontend ne constitue jamais une frontière de sécurité. L'archivage, la suppression et la réindexation sont des opérations distinctes, chacune tracée individuellement dans `document_operations` et `audit_events`.

---

## 5. Composants existants réutilisables

*(Vérifiés directement dans le dépôt réel.)*

| Composant réel | Fichier | Réutilisation en `L3` |
|---|---|---|
| `AdminIAPaths.documents_dir` | `backend/app/core/paths.py` | Racine `${XDG_DATA_HOME}/adminia/documents` déjà créée en `0o700` |
| `Settings` (`ADMINIA_*`) | `backend/app/core/config.py` | Configuration typée (`extra="forbid"`, `frozen=True`) pour limites d'import et OCR |
| `PermissionPolicy` | `backend/app/core/permissions.py` | Politique *fail-closed* existante (`DOCUMENT_READ`, `DOCUMENT_IMPORT_MANUAL`, refus `FILESYSTEM_ARBITRARY`) |
| `DatabaseManager` / `transaction()` | `backend/app/db/connection.py` | Mode `WAL`, `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, `BEGIN IMMEDIATE` |
| `apply_migrations()` | `backend/app/db/migrations.py` | Migration `004_*` atomique, vérification SHA-256, sauvegarde pré-migration *fail-closed* |
| `split_sql_statements()` | `backend/app/db/migrations.py` | Compatible `CREATE VIRTUAL TABLE ... fts5(...)` et triggers *(vérifié en lecture seule)* |
| `compute_file_sha256()` | `backend/app/backup/manifest.py` | Calcul SHA-256 en streaming `64 Kio` avec refus des symlinks |
| `verify_path_permissions()` / `harden_path_permissions()` | `backend/app/security/file_permissions.py` | Inspection `lstat`, refus symlinks/mauvais propriétaire/bits `0o077`, `0o700`/`0o600` |
| `BackupManager` / `BackupManifest` | `backend/app/backup/{manager,manifest}.py` | Réutilisation des primitives (`_hot_sqlite_backup`, `save_manifest`, `load_manifest`, vérification intégrité SQLite) pour la sauvegarde étendue (`D-L3-04`) |
| `append_audit_event()` | `backend/app/repositories/audit_repository.py` | Journal d'audit append-only (`actor` : `'user'`, `'system'`, `'backend_policy'`) |
| `JsonRedactingFormatter` / `get_logger()` | `backend/app/core/logging.py` | Logs JSONL `0o600` redactés |
| `utc_now()` / `format_utc_iso()` | `backend/app/core/time_utils.py` | Horodatages UTC canoniques `YYYY-MM-DDTHH:MM:SSZ` |
| Patron `ReminderWorker` | `backend/app/services/reminder_worker.py` | Cycle de vie `start`/`stop` dans `lifespan`, `asyncio.to_thread` et connexions éphémères |
| `raise_http_for_domain_error()` | `backend/app/api/errors.py` | Traduction centralisée des exceptions métier vers HTTP |
| Middlewares HTTP | `backend/app/security/http_security.py` | `LocalOnlyMiddleware`, `HostValidationMiddleware`, `StrictCORSMiddleware`, `SecurityHeadersMiddleware` |

### Capacités environnementales confirmées (lecture seule)
- Python `3.11.2`, SQLite `3.40.1` avec **`ENABLE_FTS5: True`** et **`unicode61 remove_diacritics 2`** fonctionnel.
- `tesseract`, `pdftoppm` et `pdftotext` : **absents** du conteneur actuel.
- `/usr/bin/file` et `/usr/bin/gs` : présents, mais **non retenus** (privilégier magic bytes Python natifs et éviter la surface d'attaque Ghostscript).

---

## 6. Lacunes constatées

| Domaine | Lacune réelle vérifiée dans le dépôt | Lot de résolution |
|---|---|---|
| Permissions documentaires | `DOCUMENT_ARCHIVE`, `DOCUMENT_DELETE`, `DOCUMENT_REINDEX` absents de `PermissionAction` (`permissions.py`) | `L3.2` / `L3.4` |
| Permissions disque | `file_permissions._sensitive_files()` vérifie `documents_dir` mais pas ses sous-répertoires/fichiers | `L3.2` |
| Sauvegarde des originaux | `BackupManifest` impose `includes_documents: Literal[False]` et `verify_backup()` rejette tout fichier hors `manifest.json`/`database.sqlite` | `L3.2` / `L3.6` |
| Dépendances parsing & upload | `pypdf`, `defusedxml` et `python-multipart` absents de `backend/pyproject.toml` et `backend/.venv` | `L3.3` / `L3.5` |
| OCR / rendu PDF | `tesseract` et `pdftoppm` absents (environnement headless) | Détection dynamique + repli `ocr_unavailable` (`L3.3`) |
| Journalisation | `logging.py` masque `content`/`document_content`/`file_content`, mais pas `extracted_text`, `snippet`, `original_filename` ni `title` | Discipline stricte + durcissement clés (`L3.2`) |
| En-têtes HTTP de téléchargement | `http_security._SECURITY_HEADERS` n'inclut pas `Content-Security-Policy` ni `Content-Disposition` | Routes `/download` (`L3.5`) |
| Warning Starlette `422` | `api/errors.py` utilise encore `HTTP_422_UNPROCESSABLE_ENTITY` | Utiliser `HTTP_422_UNPROCESSABLE_CONTENT` dans les nouveaux routers `L3.5` |
| Thread-safety SQLite | `DatabaseManager._open_connections` non protégé entre threads | Connexions éphémères dans `asyncio.to_thread` (`DocumentWorker`) |
| `audit_events.actor` | `CHECK` limité à `user`, `orchestrator`, `reminder_worker`, `backend_policy`, `system` | Réutiliser `'system'` avec `event_type = 'document.*'` |
| Marqueurs `pytest` | `T18` et `T19` absents de `backend/pyproject.toml` (`--strict-markers`) | `L3.1` |
| Tests couplés à `003` | `test_database.py`, `test_backup.py`, `test_health_and_lifespan.py`, `test_schema_l2.py` assertent `003_init_tasks_reminders_notifications` | MAJ attendue en `L3.1` lors de `004` |
| Frontend | `src/App.tsx` minimal (`<div></div>`), aucun client API ni composant documentaire | `L3.5` |
| Cohérence documentaire `L2` | Doublons `ADR-012`, `ADR-013`, `docs/11_*` et statuts obsolètes dans `docs/adr/README.md` / `01_CAHIER_DES_CHARGES.md` | Audit consigné en §19 (`D-L3-08`), nettoyage hors `L3.0.1` |

---

## 7. Modèle de données proposé (future migration `004`, sans anticipation artificielle de `L4`)

> **Aucune migration n'est créée en `L3.0.1`.** Toutes les tables respectent strictement les besoins **réels de `L3`** : pas de `document_chunks`, pas de `token_estimate`, pas de `summary`, pas de `source_approval_id`, pas de `entity_links`.

### 7.1 États explicites et orthogonaux

| Axe | Colonne | Valeurs | Rôle |
|---|---|---|---|
| **Cycle de vie** | `documents.lifecycle_status` | `active`, `archived`, `deleted` | Visibilité métier et archivage/suppression |
| **Import physique** | `documents.import_status` | `importing`, `imported`, `failed` | Réception et persistance de l'original |
| **Intégrité fichier** | `documents.file_integrity_status` | `ok`, `missing`, `checksum_mismatch` | Cohérence disque constatée |
| **Extraction (synthèse)** | `documents.extraction_status` | `pending`, `running`, `succeeded`, `partial`, `empty`, `ocr_unavailable`, `failed` | Dernier résultat d'extraction applicable |
| **Indexation FTS5** | `documents.indexing_status` | `pending`, `running`, `indexed`, `failed` | État de synchronisation de `document_fts` |
| **Extraction (tentative)** | `document_extractions.status` | `running`, `succeeded`, `partial`, `empty`, `ocr_unavailable`, `failed` | Historique immuable par tentative |
| **Opération** | `document_operations.status` | `started`, `succeeded`, `failed`, `skipped` | Trace opérationnelle individuelle |

### 7.2 Tables proposées

#### `documents`
| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `TEXT` | `PK`, non vide | UUID v4 |
| `original_filename` | `TEXT` | `NOT NULL`, non vide | Nom d'affichage assaini (jamais utilisé comme chemin disque) |
| `stored_relpath` | `TEXT` | `UNIQUE`, `NULL` si `import_status='failed'` | Ex. `originals/3f/<uuid>.pdf` |
| `detected_mime` | `TEXT` | `NOT NULL` | Type MIME réel vérifié par inspection binaire |
| `declared_extension` | `TEXT` | `NOT NULL` | Extension normalisée (`.pdf`, `.docx`, `.txt`, `.md`, `.odt`) |
| `size_bytes` | `INTEGER` | `NOT NULL CHECK (size_bytes >= 0)` | Taille exacte du binaire original |
| `sha256` | `TEXT` | `NOT NULL CHECK (length(sha256) = 64)` | Empreinte SHA-256 hexadécimale minuscule |
| `title` | `TEXT` | `NULL` | Titre extrait ou saisi manuellement |
| `metadata_json` | `TEXT` | `NOT NULL DEFAULT '{}' CHECK (json_valid(...))` | Métadonnées utiles du fichier (auteur, dates source, `page_count`, etc.) |
| `lifecycle_status` | `TEXT` | `NOT NULL` enum | `active`, `archived`, `deleted` |
| `import_status` | `TEXT` | `NOT NULL` enum | `importing`, `imported`, `failed` |
| `file_integrity_status` | `TEXT` | `NOT NULL DEFAULT 'ok'` enum | `ok`, `missing`, `checksum_mismatch` |
| `extraction_status` | `TEXT` | `NOT NULL DEFAULT 'pending'` enum | Cf. §7.1 |
| `indexing_status` | `TEXT` | `NOT NULL DEFAULT 'pending'` enum | Cf. §7.1 |
| `active_extraction_id` | `TEXT` | `NULL` *(référence logique vers `document_extractions.id` pour éviter un cycle FK)* | Extraction actuellement exposée |
| `indexed_extraction_id` | `TEXT` | `NULL` | Extraction actuellement reflétée dans `document_fts` |
| `physical_delete_pending` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (IN (0, 1))` | `1` si la suppression disque doit être reprise |
| `imported_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 |
| `archived_at` | `TEXT` | `NULL` | UTC ISO-8601 |
| `deleted_at` | `TEXT` | `NULL` | UTC ISO-8601 |
| `indexed_at` | `TEXT` | `NULL` | UTC ISO-8601 |
| `updated_at` | `TEXT` | `NOT NULL` | UTC ISO-8601 |

- **Contrainte d'unicité anti-doublon binaire (`D-L3-06`)** :
  ```sql
  CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_sha256_active
      ON documents(sha256)
      WHERE lifecycle_status != 'deleted' AND import_status = 'imported';
  ```
- **Autres index** : `idx_documents_lifecycle_imported(lifecycle_status, imported_at DESC)`, `idx_documents_extraction_status(extraction_status, updated_at)`, `idx_documents_indexing_status(indexing_status, updated_at)`, `idx_documents_mime(detected_mime, lifecycle_status)`.

#### `document_extractions` *(historique versionné des extractions)*
| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `TEXT` | `PK` | UUID v4 |
| `document_id` | `TEXT` | `NOT NULL FK → documents(id) ON DELETE CASCADE` | Document parent |
| `attempt_number` | `INTEGER` | `NOT NULL CHECK (attempt_number >= 1)` | Numéro séquentiel (`UNIQUE(document_id, attempt_number)`) |
| `status` | `TEXT` | `NOT NULL` enum | `running`, `succeeded`, `partial`, `empty`, `ocr_unavailable`, `failed` |
| `extraction_method` | `TEXT` | `NOT NULL` enum | `native`, `ocr`, `mixed`, `none` |
| `extractor_name` | `TEXT` | `NOT NULL` | Ex. `pdf_extractor`, `docx_extractor`, `odt_extractor`, `text_extractor`, `markdown_extractor` |
| `extractor_version` | `TEXT` | `NOT NULL` | Ex. `1.0.0` (permet de détecter les extractions à renouveler) |
| `normalizer_version` | `TEXT` | `NOT NULL` | Version de normalisation texte |
| `ocr_engine` | `TEXT` | `NULL` | Ex. `tesseract` |
| `ocr_engine_version` | `TEXT` | `NULL` | Version détectée |
| `ocr_languages_json` | `TEXT` | `NOT NULL DEFAULT '[]' CHECK (json_valid(...))` | Langues OCR utilisées |
| `page_count` | `INTEGER` | `NULL CHECK (page_count IS NULL OR page_count >= 0)` | Nombre de pages si document paginé |
| `native_pages_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Pages extraites nativement |
| `ocr_pages_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Pages traitées par OCR |
| `failed_pages_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Pages en échec ou `ocr_unavailable` |
| `char_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Longueur totale normalisée |
| `full_text` | `TEXT` | `NULL` *(pour documents non paginés ou concaténation contrôlée ≤ plafond)* | Texte normalisé (voir §9.2) |
| `headings_json` | `TEXT` | `NOT NULL DEFAULT '[]' CHECK (json_valid(...))` | Titres structurants (MD/DOCX/ODT) |
| `error_code` | `TEXT` | `NULL` | Code d'erreur normalisé (sans chemin disque) |
| `error_message` | `TEXT` | `NULL` | Message expurgé pour l'UI |
| `started_at` | `TEXT` | `NOT NULL` | UTC |
| `finished_at` | `TEXT` | `NULL` | UTC |
| `created_at` | `TEXT` | `NOT NULL` | UTC |

- **Index** : `idx_doc_extractions_doc_attempt(document_id, attempt_number DESC)`.

#### `document_extraction_pages` *(justifiée par les besoins réels `L3` : PDF mixtes, OCR sélectif, numéros de page en recherche et pagination)*
| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `TEXT` | `PK` | UUID v4 |
| `extraction_id` | `TEXT` | `NOT NULL FK → document_extractions(id) ON DELETE CASCADE` | Extraction parente |
| `document_id` | `TEXT` | `NOT NULL FK → documents(id) ON DELETE CASCADE` | Document parent (dénormalisation contrôlée pour requêtes simples) |
| `page_number` | `INTEGER` | `NOT NULL CHECK (page_number >= 1)` | Numéro de page (`UNIQUE(extraction_id, page_number)`) |
| `status` | `TEXT` | `NOT NULL` enum | `succeeded`, `empty`, `ocr_unavailable`, `failed` |
| `source_method` | `TEXT` | `NOT NULL` enum | `native`, `ocr`, `none` |
| `char_count` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (>= 0)` | Caractères extraits sur cette page |
| `text` | `TEXT` | `NOT NULL DEFAULT ''` | Texte normalisé de la page (non fiable) |
| `error_code` | `TEXT` | `NULL` | Code d'erreur éventuel isolé à cette page |

- **Index** : `idx_doc_ext_pages_doc_ext(document_id, extraction_id, page_number)`.
- *Note de cohérence mémoire/stockage* : pour les documents paginés (PDF), le texte est stocké par page dans `document_extraction_pages` et **`document_extractions.full_text` reste `NULL`** afin d'éviter toute duplication inutile en base ou en mémoire ; pour les formats non paginés (`TXT`, `MD`, `DOCX`, `ODT`), le texte est stocké directement dans `document_extractions.full_text`.

#### `document_tags` *(tags manuels `L3` — sans champ IA)*
- `document_id TEXT NOT NULL FK → documents(id) ON DELETE CASCADE`
- `tag TEXT NOT NULL CHECK (length(trim(tag)) BETWEEN 1 AND 40)`
- `created_at TEXT NOT NULL`
- `PRIMARY KEY (document_id, tag)` + `INDEX idx_document_tags_tag(tag)`.

#### `document_operations` *(historique opérationnel individuel)*
- `id TEXT PRIMARY KEY`
- `document_id TEXT NULL FK → documents(id) ON DELETE SET NULL` *(préserve la trace d'un import échoué ou d'une suppression)*
- `extraction_id TEXT NULL FK → document_extractions(id) ON DELETE SET NULL`
- `operation_type TEXT NOT NULL CHECK (IN ('import', 'duplicate_detected', 'extract', 'ocr', 'index', 'reindex', 'archive', 'restore', 'delete', 'integrity_check', 'backup', 'restore_backup'))`
- `status TEXT NOT NULL CHECK (IN ('started', 'succeeded', 'failed', 'skipped'))`
- `actor TEXT NOT NULL CHECK (IN ('user', 'system', 'backend_policy'))`
- `error_code TEXT NULL`
- `details_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details_json))` *(jamais de contenu ni de secret)*
- `duration_ms INTEGER NULL CHECK (duration_ms IS NULL OR duration_ms >= 0)`
- `created_at TEXT NOT NULL`
- `INDEX idx_doc_operations_doc_created(document_id, created_at DESC)`.

#### `document_fts` *(table virtuelle SQLite FTS5)*
Détaillée en §10.

---

## 8. Pipeline importation / stockage / extraction / indexation

Les trois phases sont **indépendantes** et peuvent échouer séparément sans jamais perdre ni corrompre l'original.

```text
[1. IMPORT ATOMIQUE] (POST /api/v1/documents)
  • PermissionPolicy.require(DOCUMENT_IMPORT_MANUAL)
  • Lecture multipart en streaming (blocs 64 Kio) vers documents/.staging/<tmp>.part (O_NOFOLLOW, 0o600)
  • Plafond strict de taille pendant la lecture (coupure > 25 Mio → HTTP 413)
  • Calcul SHA-256 à la volée + détection format par magic bytes + validation conteneur (ext/MIME)
  • Contrôle doublon SHA-256 (requête + garde d'unicité idx_documents_sha256_active en base)
      → si doublon : suppression du .staging/<tmp>.part, log operation 'duplicate_detected', HTTP 409
  • fsync() + os.replace(.staging/<tmp>.part → originals/<hh>/<uuid>.<ext>)
  • Transaction SQLite BEGIN IMMEDIATE :
      INSERT documents (import_status='imported', extraction_status='pending', indexing_status='pending')
      INSERT document_operations ('import', 'succeeded')
      INSERT audit_events (actor='user', event_type='document.imported')
    (si échec SQLite ou IntegrityError doublon concurrent : unlink immédiat du fichier déplacé !)
  • Réponse HTTP 201 — le document original est conservé immédiatement.
        │
        ▼  (DocumentWorker asyncio, patron ReminderWorker : asyncio.to_thread + connexion éphémère)
[2. EXTRACTION]
  • Claim conditionnel : extraction_status 'pending' → 'running'
  • Nouvelle ligne document_extractions (attempt_number = max + 1) — n'écrase jamais l'historique ni l'original
  • Dispatch vers l'extracteur selon detected_mime (pypdf / zipfile+defusedxml / stdlib)
  • Si PDF avec pages sans texte exploitable : appel optionnel à OcrProvider/PdfPageRenderer (voir §15)
  • Normalisation Unicode NFC conservative
  • Bilan : succeeded | partial | empty | ocr_unavailable | failed
  • Mise à jour active_extraction_id (si texte utilisable) + indexing_status='pending'
  • INSERT document_operations ('extract', ...) + audit_events (actor='system', 'document.extracted')
        │
        ▼  (indépendant ; relançable seul via POST .../reindex ou reindex-all)
[3. INDEXATION FTS5]
  • Claim conditionnel : indexing_status 'pending' → 'running'
  • Transaction SQLite BEGIN IMMEDIATE :
      DELETE FROM document_fts WHERE document_id = ?
      INSERT ligne métadonnées (titre + tags + nom assaini)
      INSERT lignes de texte (depuis document_extraction_pages ou document_extractions.full_text)
      UPDATE documents SET indexing_status='indexed', indexed_extraction_id=?, indexed_at=?
      INSERT document_operations ('index', 'succeeded')
  • Si échec : indexing_status='failed' (l'original et le texte extrait restent pleinement consultables).
```

Au redémarrage du processus, le `DocumentWorker` identifie les entrées restées en `running` (crash) et les remet en `pending` dans la limite de `max_extraction_attempts` (`3` par défaut) pour éviter toute boucle infinie. Les fichiers `.staging/*.part` orphelins plus vieux que `1 h` sont nettoyés au démarrage.

---

## 9. Stratégie de stockage des originaux et des textes extraits (`D-L3-03`)

### 9.1 Répartition des sources de vérité
- **Fichier original sur disque** = source de vérité exclusive du contenu binaire (jamais modifié, jamais remplacé par de l'OCR).
- **Base SQLite (`adminia.db`)** = source de vérité exclusive des métadonnées, des textes extraits, de l'historique versionné des extractions et de l'index FTS5.

### 9.2 Arborescence XDG des originaux

```text
${XDG_DATA_HOME:-~/.local/share}/adminia/documents/    (0o700)
├── .staging/                                           (0o700 — temporaires d'import, purgés après TTL)
└── originals/                                          (0o700 — fichiers originaux immuables)
    └── <uuid[:2]>/                                     (0o700 — sharding 256 répertoires)
        └── <uuid>.<ext_normalisee>                     (0o600 — nom 100 % opaque, zéro nom utilisateur)
```

- Aucun répertoire `extracted/` sur disque : les textes extraits sont **exclusivement** stockés en SQLite (`document_extractions.full_text` pour `TXT`/`MD`/`DOCX`/`ODT`, `document_extraction_pages.text` pour `PDF`), sans duplication interne.
- **Contrôle de taille et mémoire** : plafond strict `documents_max_extracted_text_bytes` (`5 Mio` de texte UTF-8 par document), lecture streaming à l'import et lecture paginée par page/tranche lors de la consultation API (`GET .../text`).
- **Permissions & confinement** : création `O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW` en `0o600`, `os.lstat()` refusant tout lien symbolique, vérification `resolved_path.is_relative_to(originals_root.resolve())` à chaque accès.

### 9.3 Manquants, orphelins et suppression physique
- **Fichier manquant / altéré** : `audit_storage_integrity()` compare `documents.stored_relpath` et `sha256` au disque → positionne `file_integrity_status` à `missing` ou `checksum_mismatch` sans supprimer la ligne SQLite ni l'historique.
- **Fichiers orphelins** : recense les fichiers de `originals/` sans ligne `documents` active/archivée → rapport en lecture seule par défaut ; aucune purge automatique silencieuse.
- **Suppression** : `PermissionAction.DOCUMENT_DELETE` → transaction SQLite (`lifecycle_status='deleted'`, `deleted_at=UTC`, suppression immédiate des lignes `document_fts`, trace `document_operations` + `audit_events`) puis `unlink()` sécurisé du fichier original (si échec OS transitoire, `physical_delete_pending=1` pour reprise).

---

## 10. Stratégie de recherche FTS5 (`D-L3-07`)

### 10.1 Table virtuelle
```sql
CREATE VIRTUAL TABLE IF NOT EXISTS document_fts USING fts5(
    document_id UNINDEXED,
    page_number UNINDEXED,
    title,
    tags,
    headings,
    content,
    tokenize = 'unicode61 remove_diacritics 2'
);
```
- **Pondération BM25** : `bm25(document_fts, 0.0, 0.0, 5.0, 3.0, 2.0, 1.0)`.
- **Ligne de synthèse métadonnées** (`page_number = 0`) : permet de retrouver un document par titre/tags/nom assaini même si son extraction est vide, en échec ou `ocr_unavailable`.
- **Synchronisation explicite côté repository** (dans `BEGIN IMMEDIATE`), jamais via des triggers implicites masquant les erreurs d'indexation.
- **Cohérence & reconstruction** : `rebuild_index` reconstruit intégralement `document_fts` depuis `documents`, `document_tags`, `document_extractions` et `document_extraction_pages` (uniquement pour `lifecycle_status != 'deleted'`), suivi de `INSERT INTO document_fts(document_fts) VALUES('integrity-check')`.

### 10.2 Recherche française et limites du tokenizer
Vérifié sur SQLite `3.40.1` (`unicode61 remove_diacritics 2`) :
- **Pris en charge** : casse, diacritiques (`Impôts` ↔ `impots`, `Déclaration` ↔ `declaration`), préfixes (`factur*`), expressions exactes.
- **Limites connues du MVP** : pas de lemmatisation/stemming français (`facture` ≠ `factures`/`facturation`), pas de décomposition systématique des ligatures `œ`/`æ`, découpage des élisions françaises (`l'impôt`, `d'assurance`) à couvrir explicitement par les tests `T-19`.

### 10.3 Assainissement des requêtes, extraits et pagination
- **`build_safe_fts_query()`** : neutralise la syntaxe FTS5 hostile (`AND`, `OR`, `NOT`, `NEAR`, `:`, `(`, `)`, `-`, guillemets non appariés) en citant les termes Unicode par défaut (`AND` implicite), avec support d'une phrase exacte échappée (`""`).
- **Extraits (`snippet()`)** : utilise des marqueurs sentinelles texte brut `[[H]]...[[/H]]` (jamais `<mark>` HTML côté SQL). Le frontend convertit ces marqueurs en éléments React sûrs sans `dangerouslySetInnerHTML`.
- **Groupement & ordre déterministe** : un résultat par document unique (`best_snippet`, `match_count`, `matched_pages[]`), `ORDER BY score ASC, d.imported_at DESC, d.id ASC`, pagination bornée (`limit` défaut `20`, max `100`).

---

## 11. Gestion des doublons (`D-L3-06`)

- **Critère unique** : empreinte binaire **`SHA-256`** calculée en streaming sur l'intégralité du fichier importé.
- **Non-confusion** : un doublon binaire (mêmes octets exacts) est distinct de deux documents au contenu textuel similaire (qui sont **tous deux** importés et conservés normalement).
- **Comportement à la détection** :
  1. **Aucune seconde copie physique** n'est conservée (le fichier `.staging/<tmp>.part` est immédiatement supprimé).
  2. Le document existant **n'est ni écrasé ni modifié silencieusement** (métadonnées, titre, tags, extraction inchangés).
  3. L'opération `duplicate_detected` est tracée dans `document_operations` (et `audit_events` sans fuite de contenu).
  4. L'API renvoie **`409 Conflict`** avec un payload structuré contenant l'identifiant du document existant (`existing_document_id`), sa date d'import et son statut (`lifecycle_status` — y compris s'il est archivé) afin que l'UI puisse afficher un message clair et un lien direct.
- **Robustesse face à la concurrence** : la vérification applicative préalable est impérativement doublée par l'index unique partiel SQLite `idx_documents_sha256_active` (`WHERE lifecycle_status != 'deleted' AND import_status = 'imported'`). Si deux imports identiques se terminent simultanément, le second reçoit `sqlite3.IntegrityError`, nettoie son fichier déplacé, et retourne proprement `409 Conflict` avec le document gagnant.
- **Réimport après suppression** : un document précédemment supprimé (`lifecycle_status = 'deleted'`) ne bloque pas le réimport futur du même fichier.

---

## 12. Gestion des documents archivés (`D-L3-07`)

- **Archivage logique uniquement** : `PermissionAction.DOCUMENT_ARCHIVE` positionne `lifecycle_status = 'archived'` et `archived_at = UTC`.
- **Conservation intégrale** : le fichier original sur disque, ses métadonnées, son historique `document_extractions` / `document_extraction_pages`, ses tags et son journal `document_operations` restent **strictement intacts**.
- **Comportement en recherche FTS5** :
  - Par défaut (`include_archived=false`), les résultats excluent `lifecycle_status = 'archived'` (et toujours `deleted`).
  - Sur filtre explicite (`include_archived=true`), la recherche inclut les documents `active` et `archived` (marqués visuellement `Archivé` dans l'UI).
- **Permissions et cycle de vie** : tout accès respecte `DOCUMENT_READ` ; la restauration vers `active` exige `DOCUMENT_ARCHIVE` (`POST /api/v1/documents/{id}/restore`) et est auditée individuellement.

---

## 13. Stratégie de sauvegarde et de restauration (`D-L3-04`)

> **Avertissement technique fondamental** : SQLite et le système de fichiers POSIX **ne partagent pas de transaction atomique commune**. AdminIA ne prétend donc jamais offrir une atomicité matérielle simultanée base/disque ; la fiabilité repose sur une **procédure ordonnée, vérifiable, récupérable et munie d'un retour arrière**.

### 13.1 Contenu et manifeste d'une sauvegarde documentaire complète
La sauvegarde étendue (`backup/documents_backup.py`) coexiste proprement avec le `BackupManager` `L1` (sans casser le contrat `manifest_version=1` vérifié par `T-02`). Un nouveau type de sauvegarde avec `manifest_version=2` (ou `bundle_manifest.json`) regroupe dans un répertoire privé `0o700` :
- `database.sqlite` : copie à chaud cohérente via `sqlite3.Connection.backup()` + `PRAGMA integrity_check` + `PRAGMA foreign_key_check` + `schema_version`.
- `documents/<hh>/<uuid>.<ext>` : copie exacte (en streaming `64 Kio`, refus des symlinks, permissions `0o600`) de **tous** les originaux référencés par `documents` (`lifecycle_status != 'deleted'` et `import_status = 'imported'`).
- `manifest.json` (`0o600`) :
  - `manifest_version: 2`
  - `backup_scope: "full_with_documents"` *(ou `"database_only"` si lancé explicitement sans originaux)*
  - `includes_secrets: false` *(les secrets du `SecretStore` restent strictement exclus)*
  - `includes_documents: true`
  - `database`: `{ filename, size_bytes, sha256, schema_version, applied_migrations }`
  - `documents[]`: liste exhaustive `{ document_id, stored_relpath, size_bytes, sha256 }`
  - `integrity_check: "ok"`

**Règle absolue** : si **un seul** fichier original référencé en base est absent, illisible ou présente un `sha256` divergent pendant la création de la sauvegarde, la sauvegarde **ne peut jamais** être déclarée complète (`full_with_documents`) — elle échoue explicitement (ou doit être étiquetée `incomplete` / refusée selon le mode demandé).

### 13.2 Contrôles avant restauration
1. Arrêt du `DocumentWorker` et du `ReminderWorker` (et verrou exclusif `ProcessLock` vérifié).
2. Vérification des permissions privées (`0o700`/`0o600`) et absence totale de liens symboliques dans le répertoire de sauvegarde.
3. Validation stricte du schéma Pydantic de `manifest.json` (`extra="forbid"`) et absence de fichier inattendu.
4. Contrôle SHA-256 et taille de `database.sqlite` + `PRAGMA integrity_check == ok` + `PRAGMA foreign_key_check` vide + compatibilité `schema_version`.
5. Contrôle SHA-256 et taille de **chaque** fichier listé dans `documents[]` (aucun chemin relatif avec `..`, absolu ou hors `documents/`).
6. Vérification de cohérence **base ↔ fichiers** dans la sauvegarde : chaque document `imported` non supprimé de `database.sqlite` doit correspondre à une entrée exacte de `documents[]` (et réciproquement, aucun fichier non référencé).

### 13.3 Procédure opérationnelle de restauration récupérable (6 étapes)
1. **Préparation en zone temporaire (`staging`)** : sur le **même système de fichiers** que `data_dir`, créer `.restore-bundle-<token>/` (`0o700`) ; y copier et valider `database.sqlite` (initialisation WAL propre puis fermeture des sidecars) et l'arborescence complète `originals/`.
2. **Double vérification sur la zone temporaire** : revérifier les sommes de contrôle SHA-256 des fichiers copiés et la correspondance exacte entre les lignes `documents` de la base stadée et les fichiers de `originals/` stadé. En cas d'échec, supprimer `.restore-bundle-<token>/` et **abandonner sans toucher à l'état actif**.
3. **Instantané de récupération préalable (`pre-restore`)** : sauvegarder l'état actif courant (`database.sqlite` + `originals/` courants) dans `backups/.recovery/pre-restore-<timestamp>-<token>/` (permissions `0o700`/`0o600`). Enregistrer un marqueur de transition `.restore-in-progress` (contenant le chemin de rollback et l'étape atteinte).
4. **Bascule récupérable** :
   - Déplacer `adminia.db` (`-wal`, `-shm`) vers `.rollback-<token>/`.
   - Déplacer `documents/originals/` vers `.rollback-<token>/originals/`.
   - Déplacer atomiquement (`os.replace`) `staged.db` → `adminia.db` et `staged/originals/` → `documents/originals/`.
   - Appliquer `0o700`/`0o600` (`enforce_private_permissions`).
5. **Vérification finale de l'état restauré** :
   - Ouvrir `adminia.db` (WAL, `foreign_keys = ON`), vérifier `integrity_check`, `foreign_key_check`, `schema_version`.
   - Exécuter `audit_storage_integrity()` (0 fichier manquant, 0 mismatch SHA-256).
   - Vérifier la cohérence `document_fts` (`integrity-check`).
6. **Clôture ou retour arrière (`rollback`)** :
   - **Succès** : supprimer `.restore-in-progress` puis nettoyer `.rollback-<token>/` ; tracer `backup.restored` dans `audit_events`.
   - **Échec à toute étape après la bascule** : restaurer immédiatement `adminia.db` (`-wal`, `-shm`) et `documents/originals/` depuis `.rollback-<token>/` (et à défaut depuis `backups/.recovery/pre-restore-.../`), journaliser `backup.restore_failed` et refuser de marquer l'état comme valide.
   - **Crash en plein milieu de la bascule** : au démarrage suivant, la présence de `.restore-in-progress` bloque l'ouverture normale et déclenche une alerte / procédure de récupération explicite vers l'instantané `.rollback-<token>/` ou `pre-restore` — AdminIA **ne démarre jamais** en présentant silencieusement un état incohérent comme valide.

---

## 14. Sécurité des fichiers et des traitements

### 14.1 Menaces et mesures de défense

| Menace | Protection retenue |
|---|---|
| **Path traversal / nom malveillant** | Nom original assaini (retrait `/`, `\`, `\x00`, contrôles, max `200` car.), jamais utilisé sur disque ; stockage `<hh>/<uuid>.<ext>` ; confinement `resolve().is_relative_to(root)`. |
| **Liens symboliques** | `O_NOFOLLOW` + `os.lstat()` + refus `S_ISLNK` dans `DocumentStore`, `file_permissions.py` et `documents_backup.py`. |
| **MIME falsifié / polyglotte** | Double validation : extension autorisée **et** magic bytes/structure réelle (`%PDF-`, `PK\x03\x04` + `[Content_Types].xml` ou `mimetype` ODT, heuristique texte anti-NUL pour TXT/MD). Refus immédiat `415`. |
| **Fichiers volumineux (DoS RAM/disque)** | Lecture HTTP streaming `64 Kio`, coupure stricte `> 25 Mio` (`413`). |
| **Bombes de décompression (DOCX/ODT)** | `safe_open_zip()` : max `500` entrées, max `100 Mio` **réellement lus en streaming**, ratio max `50:1`, rejet symlinks/chemins relatifs `..` et `word/vbaProject.bin` (macros). |
| **XXE / entités XML hostiles** | Utilisation exclusive de `defusedxml.ElementTree` (jamais `xml.etree.ElementTree` brut sur données non fiables). |
| **PDF malformés / chiffrés / pièges** | Extraction via `pypdf` pur Python sans Ghostscript, plafond pages (`200`), timeout (`30 s`), PDF chiffré → `failed` (`encrypted_pdf`), aucun JavaScript exécuté. |
| **Traitements OCR excessifs** | `shell=False` strict, arguments séparés, langues filtrées par regex `^[a-z]{3}(?:_[a-z]+)?$`, sémaphore global `1`, timeouts page (`15 s`) et document (`120 s`), `proc.kill()`. |
| **Contenus HTML / scripts / XSS** | API JSON pure ; `/download` renvoie `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox` ; texte affiché en texte brut React (zéro `dangerouslySetInnerHTML`). |
| **Syntaxe FTS5 hostile** | Assainissement systématique via `build_safe_fts_query()`. |
| **Exécution accidentelle** | Originaux stockés en `0o600` (non exécutables), hors répertoire web statique. |
| **Fuites dans les logs / erreurs HTTP** | Ne jamais loguer `full_text`, `text`, `snippet`, `title`, `original_filename` ni chemins absolus ; loguer uniquement `document_id`, `extraction_id`, `detected_mime`, `size_bytes`, `sha256[:12]`, `status`, `error_code`, `duration_ms`. |

### 14.2 Limites configurables par défaut (`Settings`, préfixe `ADMINIA_`)

| Paramètre | Défaut recommandé |
|---|---|
| `documents_max_upload_bytes` | `26_214_400` (`25 Mio`) |
| `documents_max_pdf_pages` | `200` |
| `documents_max_zip_entries` | `500` |
| `documents_max_zip_uncompressed_bytes` | `104_857_600` (`100 Mio`) |
| `documents_max_zip_compression_ratio` | `50` |
| `documents_max_extracted_text_bytes` | `5_242_880` (`5 Mio`) |
| `documents_extraction_timeout_seconds` | `30` |
| `documents_max_extraction_attempts` | `3` |
| `documents_ocr_enabled` | `True` *(sans effet tant que Tesseract/Poppler sont absents)* |
| `documents_ocr_languages` | `("fra", "eng")` |
| `documents_ocr_min_native_chars_per_page` | `25` |
| `documents_ocr_max_pages_per_doc` | `30` |
| `documents_ocr_page_timeout_seconds` | `15` |
| `documents_ocr_total_timeout_seconds` | `120` |

---

## 15. Stratégie OCR optionnelle (`D-L3-05`)

- **Outils retenus (optionnels, exclusivement locaux)** :
  - Moteur OCR : **`Tesseract`** (`tesseract-ocr`, `tesseract-ocr-fra`, `tesseract-ocr-eng`).
  - Rendu PDF → image : **`Poppler` (`pdftoppm`)**.
- **Abstractions découplées** :
  - `OcrProvider` (`check_availability()`, `extract_page_image()`) → `TesseractOcrProvider` / `NullOcrProvider`.
  - `PdfPageRenderer` (`check_availability()`, `render_page()`) → `PdftoppmRenderer`.
  - Détection dynamique via `shutil.which(...)` + `subprocess.run(..., shell=False, timeout=3.0)` pour version et langues.
- **Priorité absolue au natif & traitement des PDF mixtes** :
  1. Pour chaque page `p`, extraction native d'abord (`pypdf`).
  2. Si la page contient ≥ `25` caractères non-espaces natifs → **conservée telle quelle (`source_method='native'`), jamais envoyée à l'OCR**.
  3. Seules les pages sous ce seuil sont marquées candidates OCR.
  4. Si `Tesseract` ou `pdftoppm` est absent :
     - import et original **non bloqués** ;
     - si au moins une page native existe → statut global **`partial`**, pages scannées marquées `ocr_unavailable` ;
     - sinon → statut global **`ocr_unavailable`**, `extraction_method='none'`.
  5. Si les outils sont présents : OCR exécuté page par page (temp PNG en `0o600` supprimé dans `finally`), sémaphore `1`, timeouts stricts (`15 s`/page, `120 s`/doc, max `30` pages OCR). Erreur isolée d'une page → `failed` sur cette page, conservation des autres pages → statut global **`partial`**.
  6. La combinaison de pages natives et de pages OCR réussies produit `extraction_method = 'mixed'`.

---

## 16. Tests et critères d'acceptation

### 16.1 Stratégie de tests (`T-18`, `T-19`)
- **Marqueurs `pytest`** à déclarer dans `backend/pyproject.toml` (`--strict-markers`) : `T18` (sécurité d'import et validation) et `T19` (déduplication, extraction, OCR optionnel, FTS5, archivage, suppression, sauvegarde/restauration).
- **Corpus synthétique généré dans `tmp_path`** (zéro donnée personnelle dans Git) : PDF natif, PDF mixte (natif + page vide), PDF vide/scanné, PDF chiffré, PDF corrompu, faux PDF HTML ; DOCX/ODT valides, zip bomb, XXE, macros, `../` ; TXT UTF-8/cp1252/binaire NUL ; MD avec titres, front-matter, `<script>`, caractères zero-width/bidi.
- **Fakes déterministes** : `FakeOcrProvider` et `FakePdfPageRenderer` (disponibles, absents, erreur page `2`, timeout) permettant de tester 100 % des chemins OCR sans installer Tesseract ni Poppler en CI.
- **Tests de sauvegarde/restauration étendue** : altération SHA-256 d'un original, original manquant (refus d'annoncer `full_with_documents`), échec simulé en plein milieu de bascule (vérification rollback + `.restore-in-progress`).
- **Tests d'étanchéité** : sentinelles dans le nom et le contenu vérifiées absentes des logs JSONL, `audit_events` et `document_operations`.
- **Non-régression** : maintien des `101` tests `L1`+`L2` existants au vert (MAJ des assertions `schema_version` vers `004` en `L3.1`).

### 16.2 Critères globaux d'acceptation de `L3`
1. Import sécurisé fonctionnel pour `PDF`, `DOCX`, `TXT`, `MD`, `ODT` sans chemin disque transmis par le navigateur.
2. Stockage local XDG opaque (`0o700`/`0o600`), atomicité, intégrité `SHA-256`, détection manquants/orphelins.
3. Doublons binaires `SHA-256` détectés (y compris en concurrence) sans seconde copie ni modification silencieuse.
4. Extraction native (`pypdf`, `zipfile`+`defusedxml`, stdlib) opérationnelle et versionnée en SQLite, sans PyMuPDF.
5. OCR optionnel (`Tesseract` + `pdftoppm`) : absence non bloquante, PDF mixtes, `ocr_unavailable`/`partial` explicites, zéro OCR distant.
6. FTS5 découplé, recherche française tolérante aux accents, archivés exclus par défaut (inclus sur filtre explicite), syntaxe hostile neutralisée.
7. Permissions granulaires (`DOCUMENT_READ`, `DOCUMENT_IMPORT_MANUAL`, `DOCUMENT_ARCHIVE`, `DOCUMENT_DELETE`, `DOCUMENT_REINDEX`) appliquées côté backend et auditées individuellement.
8. Sauvegarde complète (SQLite + originaux + manifeste + SHA-256) refusée comme complète si un original manque, restauration récupérable avec rollback testé.
9. Zéro fonctionnalité IA, zéro RAG, zéro chunks prématurés, zéro fuite dans les logs, zéro XSS.
10. Suite complète `pytest` et `bun run lint && bun run build` verts en local et en CI GitHub Actions.

---

## 17. Découpage prévisionnel des lots `L3.1` à `L3.6`

| Lot | Objectifs | Modules / périmètre | Dépendances | Tests | Critères d'acceptation | Risques | Livrables | Prérequis |
|---|---|---|---|---|---|---|---|---|
| **`L3.1`** | Modèle de données et migration `004` | `004_init_documents_fts5.sql` (`documents`, `document_extractions`, `document_extraction_pages`, `document_tags`, `document_operations`, `document_fts`), repositories socle, marqueurs `T18`/`T19`, MAJ assertions `003→004` | `L2.6.2` | `test_schema_l3.py` (`T01`, `T18`, `T19`) | Migration idempotente, sauvegarde pré-migration *fail-closed*, unicité partielle SHA-256, FTS5 ok, `101` tests antérieurs verts | MAJ assertions `003` | Migration `004`, repositories socle, tests | Validation `L3.0.1` |
| **`L3.2`** | Permissions, stockage sécurisé, import, doublons et sauvegarde | Permissions `DOCUMENT_ARCHIVE`/`DOCUMENT_DELETE`, `storage/document_store.py`, `document_validation.py`, `document_service.py`, `backup/documents_backup.py`, durcissement `file_permissions.py` et `logging.py` | `L3.1` | `test_document_storage.py`, `test_document_import.py`, `test_documents_backup.py` (`T02`, `T18`, `T19`) | Import atomique, doublons SHA-256 concurrents `409`, `0o700`/`0o600`, sauvegarde complète vérifiée + rollback restauration | Concurrence import, simulation crash bascule | Services stockage/import/backup, tests | `L3.1` validé |
| **`L3.3`** | Extraction native, OCR optionnel et worker | Dépendances `pypdf` + `defusedxml`, `services/extraction/*`, `ocr/{base,noop,poppler_renderer,tesseract_provider}.py`, `document_worker.py` | `L3.2` | `test_document_extraction.py`, `test_document_ocr.py` (`T18`, `T19`) | 5 formats extraits nativement, zip bomb/XXE bloqués, PDF mixtes + `ocr_unavailable` testés par fakes, reprise worker | Formats malformés, timeouts | Extracteurs, OCR optionnel, worker, tests | `L3.2` validé |
| **`L3.4`** | Indexation FTS5 et recherche | Permission `DOCUMENT_REINDEX`, `document_fts_repository.py`, `document_index_service.py`, `document_search_service.py` | `L3.3` | `test_document_fts.py` (`T19`) | Accents français, requête sûre, BM25, extraits sentinelles, archivés exclus par défaut, `rebuild_index` | Limites stemming FR, cohérence après crash | Indexeur, recherche, tests `T19` | `L3.3` validé |
| **`L3.5`** | API REST et interface documentaire | Dépendance `python-multipart`, `api/documents.py`, `schemas/documents.py`, en-têtes CSP/`attachment`, écrans React (`src/api/documents.ts`, composants documentaires) | `L3.4` | `test_api_documents.py` (`T18`, `T19`, `T24`, `T25`) + `bun run lint && bun run build` | Toutes routes sécurisées, permissions granulaires, zéro XSS, tous statuts visibles, parcours complet UI ↔ API | Upload multipart borné, ergonomie états OCR | Router API, schémas, UI documentaire, tests | `L3.4` validé |
| **`L3.6`** | Recette, sécurité et clôture `L3` | Audit adversarial, vérification sauvegarde/restauration réelle, `docs/rapports/RECETTE_L3.md`, MAJ docs de référence, CI GitHub | `L3.5` | Suite complète `pytest` + frontend + CI distante | 100 % tests verts, zéro fuite, réserves réelles consignées (ex. test réel Tesseract/Poppler si absent en CI) | Écart headless vs Linux graphique | `RECETTE_L3.md`, clôture documentaire | `L3.5` validé |

---

## 18. Risques et dépendances

### 18.1 Dépendances à introduire (uniquement aux lots concernés — rien en `L3.0.1`)
- **`L3.3`** : `pypdf` (BSD-3, pur Python), `defusedxml` (PSF, pur Python).
- **`L3.5`** : `python-multipart` (Apache-2.0, requis par FastAPI pour `UploadFile`).
- **Optionnelles système (non installées automatiquement)** : `tesseract-ocr`, `tesseract-ocr-fra`, `tesseract-ocr-eng`, `poppler-utils` (`pdftoppm`).

### 18.2 Matrice des risques

| Risque | Probabilité | Impact | Mitigation |
|---|---|---|---|
| **Zip bomb / XXE dans DOCX ou ODT** | Moyenne | Élevé | `safe_open_zip()` streaming + `defusedxml` + rejet symlinks/macros |
| **Fausse extension / polyglotte HTML** | Moyenne | Élevé | Magic bytes + conteneur + `attachment` + `nosniff` + CSP `sandbox` |
| **Crash en plein milieu d'une restauration DB + originaux** | Faible | Élevé | Zone staging, marqueur `.restore-in-progress`, rollback automatique `.rollback-<token>` et `pre-restore` |
| **Sauvegarde partielle annoncée à tort comme complète** | Faible | Élevé | Statut `full_with_documents` strictement conditionné à 100 % des originaux présents et vérifiés SHA-256 |
| **Blocage de l'event-loop FastAPI** | Moyenne | Élevé | `asyncio.to_thread` + connexions SQLite éphémères (`DocumentWorker`) |
| **Indisponibilité Tesseract / Poppler** | Élevée | Moyen | Détection dynamique, repli `ocr_unavailable`/`partial` non bloquant |
| **Course entre deux imports identiques (SHA-256)** | Faible | Moyen | Index unique partiel SQLite `idx_documents_sha256_active` + nettoyage du perdant + `409 Conflict` |
| **Fuite de données personnelles dans les logs** | Moyenne | Élevé | Journalisation expurgée (IDs, taille, hash tronqué, statuts) + tests sentinelles |
| **Limites de recherche française (pluriels/lemmes)** | Moyenne | Faible | `unicode61 remove_diacritics 2` + recherche préfixe `*` documentée |
| **Confusion due aux doublons documentaires `L2`** | Faible | Faible | Documents canoniques identifiés en §19 (`D-L3-08`), nettoyage planifiable séparément |

---

## 19. Registre des décisions validées (`D-L3-01` à `D-L3-08`)

> **Aucune décision ne reste en attente.** Les huit arbitrages ci-dessous ont été explicitement validés par le maître d'ouvrage et sont gelés pour l'ensemble du lot `L3`.

| ID | Intitulé | Statut | Décision retenue | Conséquences techniques | Lots concernés |
|---|---|---|---|---|---|
| **`D-L3-01`** | Bibliothèques d'extraction | **`VALIDÉE`** | Retenir `pypdf` (PDF natif), `defusedxml` (analyse XML sûre) et `zipfile` stdlib (DOCX/ODT avec contrôles stricts). Écarter PyMuPDF (AGPL). | Séparation stricte détection de format / validation / extraction ; zéro dépendance binaire C ; jamais d'appui exclusif sur l'extension ou le nom déclaré. | `L3.2`, `L3.3`, `L3.6` |
| **`D-L3-02`** | Granularité des permissions | **`VALIDÉE`** | Réutiliser `DOCUMENT_READ` et `DOCUMENT_IMPORT_MANUAL`. Ajouter `DOCUMENT_ARCHIVE`, `DOCUMENT_DELETE`, `DOCUMENT_REINDEX`. Maintenir le refus de `FILESYSTEM_ARBITRARY`. Ne **pas** utiliser `DOCUMENT_TAG_FROM_AI` dans `L3`. | Contrôles *fail-closed* exclusivement backend ; archivage, suppression et réindexation distincts et audités individuellement (`document_operations` + `audit_events`). | `L3.2`, `L3.4`, `L3.5`, `L3.6` |
| **`D-L3-03`** | Stockage des textes extraits | **`VALIDÉE`** | Originaux sur le système de fichiers local (`documents/originals/`) ; textes extraits et historique versionné dans SQLite (`document_extractions` / `document_extraction_pages`). | SQLite = source de vérité métadonnées/extractions ; disque = source de vérité binaire ; pas de répertoire `extracted/` ; plafond `5 Mio`/doc sans duplication inutile en mémoire ; original intact si extraction échoue. | `L3.1`, `L3.2`, `L3.3`, `L3.4` |
| **`D-L3-04`** | Sauvegarde des documents | **`VALIDÉE`** | Étendre la stratégie de sauvegarde pour couvrir base SQLite + originaux + manifeste + sommes de contrôle SHA-256, avec vérification avant/après et restauration récupérable munie de rollback. | Jamais de sauvegarde déclarée complète si un original manque ; aucune fausse promesse de transaction atomique commune SQLite/POSIX ; procédure opérationnelle en 6 étapes avec `.restore-in-progress` et `.rollback-<token>` (§13). | `L3.2`, `L3.6` |
| **`D-L3-05`** | OCR local optionnel | **`VALIDÉE`** | Extraction native prioritaire ; OCR local facultatif via `Tesseract` + `Poppler (pdftoppm)`. Aucun service OCR distant. | Détection dynamique ; absence jamais bloquante ; traitement sélectif des pages PDF sans texte ; `shell=False` + timeouts + limites ressources ; statuts `ocr_unavailable` et `partial` explicites ; 5 formats prioritaires inchangés. | `L3.3`, `L3.5`, `L3.6` |
| **`D-L3-06`** | Détection des doublons | **`VALIDÉE`** | Utiliser `SHA-256` pour les doublons binaires uniquement (distincts des textes similaires). Aucune seconde copie physique, aucune modification silencieuse de l'existant. | Contrainte d'unicité partielle SQLite `idx_documents_sha256_active` robuste en concurrence ; retour explicite `409 Conflict` référençant le document existant ; trace `duplicate_detected`. | `L3.1`, `L3.2`, `L3.5`, `L3.6` |
| **`D-L3-07`** | Recherche des documents archivés | **`VALIDÉE`** | Documents archivés exclus des résultats de recherche par défaut (`include_archived=false`), actifs recherchés normalement, filtre explicite pour inclure les archivés. | Respect de `DOCUMENT_READ` et du cycle de vie ; l'archivage conserve intégralement le fichier original et son historique d'extraction. | `L3.4`, `L3.5`, `L3.6` |
| **`D-L3-08`** | Documentation existante et doublons documentaires | **`VALIDÉE`** | Audit documentaire des doublons `ADR-012`, `ADR-013` et `docs/11_*` pour identifier les documents canoniques, redondances et contradictions — **aucune suppression ni fusion dans `L3.0.1`**. | Audit consigné ci-dessous (§19.1) ; toute suppression, fusion ou réorganisation fera l'objet d'une tâche documentaire distincte validée explicitement. | Hors `L3.1`–`L3.6` *(tâche dédiée ultérieure)* |

### 19.1 Audit documentaire des doublons `L2` (`D-L3-08` — lecture seule, aucune modification)

| Famille | Document canonique identifié | Doublon / fichier redondant identifié | Références croisées constatées | Contradictions / écarts relevés |
|---|---|---|---|---|
| **`ADR-012`** (`H-07`) | `docs/adr/ADR-012-ordonnanceur-rappels-asyncio.md` *(27/12/2026 — validée par le propriétaire)* | `docs/adr/ADR-012-ordonnanceur-rappels-asyncio-sqlite.md` *(24/12/2026)* | Canonique référencé par `docs/adr/README.md`, `09_ROADMAP.md`, `01_CAHIER_DES_CHARGES.md`, `CHANGELOG.md`. Doublon référencé par `docs/04_ARCHITECTURE_TECHNIQUE.md` et `docs/11_ARCHITECTURE_L2.md`. | Même décision de fond (`asyncio` + SQLite), mais deux fichiers et deux dates distinctes. `docs/adr/README.md` indique encore le statut obsolète `Proposée (L2.0)` et `01_CAHIER_DES_CHARGES.md` « en attente de validation ». |
| **`ADR-013`** (`H-02`) | `docs/adr/ADR-013-notifications-inapp-et-adaptateur-linux.md` *(27/12/2026 — fidèle au code réel `notify-send` / `NotificationDeliveryAdapter`)* | `docs/adr/ADR-013-notifications-in-app-canal-linux-optionnel.md` *(24/12/2026)* | Canonique référencé par `docs/adr/README.md`, `09_ROADMAP.md`, `01_CAHIER_DES_CHARGES.md`, `CHANGELOG.md`. Doublon référencé par `docs/04_ARCHITECTURE_TECHNIQUE.md` et `docs/11_ARCHITECTURE_L2.md`. | Le doublon du 24/12 mentionne D-Bus `org.freedesktop.Notifications` et `NotificationChannel.deliver(...)`, alors que le code réel (`linux_desktop.py`) utilise `notify-send` sans shell derrière `NotificationDeliveryAdapter`. |
| **`docs/11_*`** | `docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md` *(27/12/2026 — note de clôture `L2.6.2` déjà présente)* | `docs/11_ARCHITECTURE_L2.md` *(24/12/2026)* | Canonique référencé par `CONTEXT.md`, `CHANGELOG.md`, `ADR-012` et `ADR-013` canoniques. Doublon référencé par `docs/04_ARCHITECTURE_TECHNIQUE.md` et `docs/05_MODELE_DONNEES.md`. | `docs/05_MODELE_DONNEES.md` pointe vers `docs/11_ARCHITECTURE_L2.md` §8.1 avec la mention obsolète « L2.1 est reporté » alors que `L2.1`–`L2.6.2` sont terminés. L'en-tête du canonique affiche encore « Proposé pour validation propriétaire (`L2.0`) ». |

*Recommandation pour la future tâche documentaire dédiée (hors `L3.0.1`) : conserver les trois fichiers canoniques du 27/12/2026, rediriger les liens de `04_ARCHITECTURE_TECHNIQUE.md` et `05_MODELE_DONNEES.md`, actualiser les en-têtes/statuts dans `docs/adr/README.md` et `01_CAHIER_DES_CHARGES.md`, puis décider explicitement de l'archivage ou suppression des doublons du 24/12/2026.*

---

*Fin du cadrage validé `L3.0.1`. Aucun code, aucune migration, aucune dépendance, aucun test et aucun workflow CI n'ont été modifiés. **`L3.1` — NON DÉMARRÉ**.*
