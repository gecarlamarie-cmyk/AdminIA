# ADR-009 — Gestion documentaire locale avec indexation SQLite FTS5

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `04_ARCHITECTURE_TECHNIQUE.md`, `05_MODELE_DONNEES.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
AdminIA doit permettre l'importation locale, l'extraction de texte, la recherche et l'analyse de documents personnels (PDF natifs, TXT, Markdown, DOCX) sans ajouter une infrastructure serveur externe complexe dès le MVP.

## Décision
Stocker les fichiers importés localement sous un **nom opaque UUID** (après validation MIME réel, taille et empreinte SHA-256 pour déduplication), extraire le texte en segments (`document_chunks`) et indexer localement avec **SQLite FTS5**. Ne pas imposer de base vectorielle externe au MVP.

## Alternatives écartées
- **Base vectorielle externe (Qdrant, Chroma serveur, pgvector)** : surcharge d'installation et de maintenance prématurée pour le volume documentaire personnel d'un MVP.
- **Stockage sous le nom de fichier d'origine** : expose à des collisions et au *path traversal*.

## Conséquences
- **Positives** : zéro service supplémentaire, sauvegardes unifiées, recherche rapide hors ligne, sécurité renforcée contre les attaques sur chemins de fichiers.
- **Contraintes** : recherche lexicale au MVP ; l'ajout d'une recherche sémantique locale (embeddings embarqués) et de l'OCR pour PDF scannés (`H-05`) pourra être évalué en phase 2.
