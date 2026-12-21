# ADR-010 — Frontend local React 19 / Vite / TypeScript

- **Statut** : Acceptée (`J0`)
- **Date** : 21 décembre 2026
- **Références** : `01_CAHIER_DES_CHARGES.md` (`H-01`), `04_ARCHITECTURE_TECHNIQUE.md`, `07_SECURITE_ET_PERMISSIONS.md`, `ADR-002`

## Contexte
L'audit du dépôt a confirmé la présence d'un gabarit React 19 / Vite / TypeScript initialisé dans `src/`. L'hypothèse `H-01` devait être arbitrée entre conserver ce frontend ou basculer vers une interface serveur Python (Jinja2 / HTMX).

## Décision
Conserver **React 19 / Vite / TypeScript** (`H-01` validée) comme **frontend local** d'AdminIA :
- Le frontend est strictement dédié à la présentation et aux interactions utilisateur.
- **Aucune logique métier sensible, aucune règle de permission et aucun secret** ne doit résider dans le frontend.
- Toute communication vers le backend passe en HTTP local vers le backend unique **Python / FastAPI** écoutant sur `127.0.0.1` (**aucune coexistence avec Express**).
- Aucune vue métier React n'est implémentée dans `L1` (intégration UI complète prévue en `L6`).

## Alternatives écartées
- **Jinja2 + HTMX** : nécessiterait de supprimer le gabarit React/Vite déjà présent et offrirait une ergonomie moins riche pour le fil conversationnel et les validations interactives.

## Conséquences
- **Positives** : réutilisation directe du gabarit déjà initialisé, séparation nette présentation / backend, excellente ergonomie conversationnelle et temps réel (SSE).
- **Contraintes** : lors du câblage local, le script de développement frontend ne doit pas être exposé sur `0.0.0.0` (utilisation locale sur `127.0.0.1`), et les dépendances serveur Node inutilisées du gabarit (`express`, `@types/express`, `dotenv`, `@google/genai`) ne doivent pas être exploitées.
