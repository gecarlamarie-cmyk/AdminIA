# ADR-002 — Backend en Python avec FastAPI

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `04_ARCHITECTURE_TECHNIQUE.md`, `08_STRATEGIE_DE_TESTS.md`

## Contexte
AdminIA doit combiner une API locale typée, un orchestrateur d'agents IA, l'analyse documentaire (PDF/DOCX), un moteur de rappels asynchrone et des connecteurs Google/LLM.

## Décision
Utiliser **Python avec FastAPI** (et Pydantic v2) pour le backend local d'AdminIA.

## Alternatives écartées
- **Node.js / Express** : écosystème moins mature que Python pour le parsing documentaire et l'orchestration/outillage IA.
- **Django** : trop lourd (ORM orienté serveur multi-utilisateurs, admin/migrations web non nécessaires ici).
- **Rust / Go** : vitesse de développement et écosystème documentaire/IA plus réduits pour un projet MVP maintenu ultérieurement avec GitHub Copilot Agent.

## Conséquences
- **Positives** : contrats de données stricts (Pydantic `extra="forbid"`), support natif `asyncio` (adapté au worker de rappels et SSE), écosystème riche (Google API, parsing documentaire, pytest), lisibilité élevée.
- **Contraintes** : la technologie d'interface utilisateur reste découplée et encore ouverte (H-01).
