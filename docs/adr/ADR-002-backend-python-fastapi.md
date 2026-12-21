# ADR-002 — Backend en Python avec FastAPI

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `04_ARCHITECTURE_TECHNIQUE.md`, `08_STRATEGIE_DE_TESTS.md`

## Contexte
AdminIA doit combiner une API locale typée, un orchestrateur d'agents IA, l'analyse documentaire (PDF/DOCX), un moteur de rappels asynchrone et des connecteurs Google/LLM.

## Décision
Utiliser **Python avec FastAPI** (et Pydantic v2) comme **backend unique** local d'AdminIA, écoutant strictement sur `127.0.0.1`. **Aucune coexistence avec un backend Express / Node.js n'est autorisée.**

## Alternatives écartées
- **Node.js / Express** : écosystème moins mature que Python pour le parsing documentaire et l'orchestration/outillage IA. Les dépendances serveur héritées du gabarit (`express`, `@types/express`, `dotenv`) ne sont pas utilisées pour le backend.
- **Django** : trop lourd (ORM orienté serveur multi-utilisateurs, admin/migrations web non nécessaires ici).
- **Rust / Go** : vitesse de développement et écosystème documentaire/IA plus réduits pour un projet MVP maintenu ultérieurement avec GitHub Copilot Agent.

## Conséquences
- **Positives** : contrats de données stricts (Pydantic `extra="forbid"`), support natif `asyncio`, écosystème riche (Google API, parsing documentaire, pytest), surface d'attaque unique et lisibilité élevée.
- **Contraintes** : le frontend **React 19 / Vite / TypeScript** est acté de façon strictement découplée (cf. [ADR-010](./ADR-010-frontend-react-vite-typescript.md)) et communique exclusivement en HTTP local avec FastAPI.
