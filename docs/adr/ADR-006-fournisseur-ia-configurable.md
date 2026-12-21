# ADR-006 — Fournisseur IA configurable derrière une interface d'abstraction

- **Statut** : Acceptée
- **Date** : 21 décembre 2026
- **Références** : `01_CAHIER_DES_CHARGES.md`, `04_ARCHITECTURE_TECHNIQUE.md`, `07_SECURITE_ET_PERMISSIONS.md`

## Contexte
Les modèles et fournisseurs IA évoluent rapidement (cloud commerciaux, endpoints compatibles OpenAI, modèles locaux type Ollama). L'utilisateur souhaite pouvoir choisir et changer de fournisseur IA sans verrouillage ni refonte, et maîtriser ses coûts et sa confidentialité.

## Décision
1. Encapsuler tous les appels IA derrière une interface interne multi-fournisseurs `LLMProviderConnector` avec configuration persistée (`ai_provider_configs`), clés API conservées exclusivement dans `SecretStore` / **Keyring Linux** (`ADR-011`), plafonds budgétaires (`budget.py`) et interrupteur `allow_external_context`.
2. Retenir **OpenRouter** comme **première intégration fournisseur IA prévue** (`H-06` validée en `J0`), sans verrouillage mono-fournisseur.
3. **Exclure toute intégration IA du lot `L1`** (implémentation prévue en `L4`).

## Alternatives écartées
- **Couplage direct à un unique SDK fournisseur** : crée un verrouillage technique et empêche l'usage d'autres fournisseurs ou de modèles locaux privés.

## Conséquences
- **Positives** : accès multi-modèles rapide via OpenRouter dès `L4`, indépendance vis-à-vis des fournisseurs, passage possible à un modèle local, contrôle strict des dépenses IA, tests unitaires faciles via faux adaptateur.
- **Contraintes** : la prise en charge des sorties structurées doit être normalisée et validée par Pydantic côté backend pour chaque adaptateur. Aucun appel réseau OpenRouter n'est effectué en `L1`.
