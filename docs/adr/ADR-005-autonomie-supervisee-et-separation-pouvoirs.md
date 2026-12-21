# ADR-005 — Autonomie supervisée et séparation des 4 niveaux de contrôle

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `03_ARCHITECTURE_FONCTIONNELLE.md`, `06_MOTEUR_AGENT.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
Un assistant IA connecté à des emails, un calendrier et des documents personnels est exposé à des erreurs de raisonnement (hallucinations) et à des attaques par *prompt injection*. Confier directement des permissions d'exécution au modèle IA est inacceptable.

## Décision
Imposer dans toute l'architecture d'AdminIA une séparation stricte entre **4 niveaux** :
1. **Proposition IA** (aucune autorité d'exécution).
2. **Autorisation humaine** (validation explicite `approve` / `approve_modified` / `reject` sur un payload figé par SHA-256).
3. **Permission applicative** (contrôle déterministe *fail-closed* côté backend `core/permissions.py`, indépendant du modèle IA).
4. **Exécution effective** (idempotente, atomique, auditée).

## Alternatives écartées
- **Agents autonomes avec exécution directe et simple journalisation** : contraire à la décision fonctionnelle d'autonomie supervisée et vulnérable à la prompt injection.
- **Garde-fous uniquement basés sur le prompt système** : contournables par prompt injection ; ne constituent pas une frontière de sécurité.

## Conséquences
- **Positives** : protection robuste contre la prompt injection et les actions indésirables, traçabilité claire pour l'utilisateur, impossibilité pour le LLM d'étendre ses propres droits.
- **Contraintes** : ajoute un cycle d'approbation utilisateur pour les créations/modifications locales initiées par l'IA, assumé et centralisé dans la file `approval_requests`.
