# ADR-006 — Fournisseur IA configurable derrière une interface d'abstraction

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `01_CAHIER_DES_CHARGES.md`, `04_ARCHITECTURE_TECHNIQUE.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
Les modèles et fournisseurs IA évoluent rapidement (cloud commerciaux, endpoints compatibles OpenAI, modèles locaux type Ollama). L'utilisateur souhaite pouvoir choisir et changer de fournisseur IA sans verrouillage ni refonte, et maîtriser ses coûts et sa confidentialité.

## Décision
Encapsuler tous les appels IA derrière une interface interne `LLMProviderConnector` avec configuration persistée (`ai_provider_configs`), clés API conservées exclusivement dans `SecretStore`, plafonds budgétaires (`budget.py`) et interrupteur `allow_external_context`.

## Alternatives écartées
- **Couplage direct à un unique SDK fournisseur** : crée un verrouillage technique et empêche l'usage de modèles locaux privés.

## Conséquences
- **Positives** : indépendance vis-à-vis des fournisseurs, passage possible à un modèle local hors ligne, contrôle strict des dépenses IA, tests unitaires faciles via faux adaptateur.
- **Contraintes** : la prise en charge des sorties structurées doit être normalisée et validée par Pydantic côté backend pour chaque adaptateur. Le fournisseur initial par défaut reste une hypothèse ouverte (`H-06`).
