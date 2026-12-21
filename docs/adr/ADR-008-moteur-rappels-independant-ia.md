# ADR-008 — Moteur interne de rappels et notifications indépendant de l'IA

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `01_CAHIER_DES_CHARGES.md`, `04_ARCHITECTURE_TECHNIQUE.md`, `05_MODELE_DONNEES.md`

## Contexte
Un rappel personnel est une fonctionnalité critique dont la fiabilité ne doit jamais dépendre de la disponibilité d'Internet, d'un fournisseur IA externe, d'un quota de jetons ou de la pertinence d'un prompt.

## Décision
Implémenter le **moteur interne de rappels** (`reminder_worker.py`) comme un sous-système **100 % déterministe**, persisté en UTC dans SQLite, **sans aucune dépendance** vis-à-vis de l'orchestrateur ou des connecteurs LLM. Les notifications locales utilisent une clé d'idempotence unique et s'affichent d'abord dans le centre in-app, puis via un adaptateur OS optionnel.

## Alternatives écartées
- **Rappels délégués à Google Calendar** : contredit la décision fonctionnelle D4 et couplait les rappels au réseau et aux droits d'écriture Calendar (exclus du MVP).
- **Déclenchement piloté par agent IA** : non fiable, lent, coûteux et sujet aux pannes réseau.

## Conséquences
- **Positives** : fiabilité déterministe, fonctionnement hors ligne et sans clé IA, reprise maîtrisée des rappels manqués (`missed`) sans doublons.
- **Contraintes** : l'option exacte d'ordonnanceur (`asyncio` intégré vs `APScheduler`, `H-07`) et la bibliothèque de notification OS (`H-02`) restent à valider avant implémentation.
