# 06 — Moteur d'agent et orchestrateur central

> **Statut du document** : Figé (`J0`) — aligné sur l'état du socle `L1.8`
> **Version** : 1.1.0
> **Date** : 24 décembre 2026
> **État du développement** : Non démarré (prévu à partir du lot `L4`, après validation finale de `L1`)

---

## 1. Philosophie de conception

Le moteur d'agent d'AdminIA repose sur un **orchestrateur Python léger, explicite et déterministe** (machine d'états finie), **sans recours prématuré à LangGraph** ou à des frameworks multi-agents autonomes lourds (cf. [ADR-004](./adr/ADR-004-orchestrateur-python-interne.md)).

### Pourquoi ce choix pour le MVP ?
- **Contrôlabilité totale** : chaque transition d'état, vérification de permission, décompte de budget et pause de validation humaine est codée explicitement en Python et testable unitairement.
- **Surface d'attaque réduite** : pas de graphe magique ni de boucle récursive incontrôlable cachée dans une dépendance externe.
- **Transparence** : l'historique d'une mission reflète fidèlement les étapes exécutées.
- **Portabilité** : si un besoin complexe (sous-graphes massifs, agents collaboratifs parallèles) apparaît après le MVP, les interfaces d'agents restent compatibles avec une migration ultérieure.

---

## 2. Architecture de l'orchestrateur

```text
Requête utilisateur / Briefing
            |
            v
+--------------------------------------+
| 1. Validation & création de mission  | (statut: queued -> running)
+--------------------------------------+
            |
            v
+--------------------------------------+
| 2. Qualification / Routage           | (déterministe d'abord, IA si ambigu)
+--------------------------------------+
            |
            v
+--------------------------------------+
| 3. Boucle d'orchestration bornée     | <-- Limites : max_steps, max_duration,
|    a) Vérif. budget & annulation     |     max_tokens, max_retries, max_tool_calls
|    b) Vérif. permission backend      |
|    c) Exécution outil (RO uniquement)|
|    d) Sanitisation données externes  |
|    e) Appel LLM (si requis)          |
|    f) Validation schéma Pydantic     |
+--------------------------------------+
        |                     |
        | (réponse finale)    | (proposition d'action avec effet de bord)
        v                     v
+------------------+   +---------------------------------------+
| 4. Finalisation  |   | 4bis. Création approval_request       |
| (completed)      |   |       Mission -> awaiting_approval    |
+------------------+   +---------------------------------------+
                                       |
                                       v (décision humaine + contrôle backend)
                       +---------------------------------------+
                       | 5. Exécution effective idempotente    |
                       |    Reprise mission -> completed       |
                       +---------------------------------------+
```

---

## 3. Rôles des agents spécialisés (MVP)

| Agent | Responsabilité | Outils autorisés | Permissions requises | Limites spécifiques |
|-------|---------------|------------------|---------------------|---------------------|
| **Agent Gmail (RO)** | Rechercher, lister, lire et résumer des emails | `gmail.search_messages`, `gmail.list_messages`, `gmail.get_message`, `gmail.get_thread` | `gmail.read` | Fenêtre bornée (ex. max 20 messages/requête), lecture seule stricte, pas de téléchargement auto de PJ |
| **Agent Calendar (RO)** | Lister agendas/événements, détecter conflits, trouver créneaux libres | `calendar.list_calendars`, `calendar.list_events`, `calendar.get_event`, `calendar.find_free_slots` | `calendar.read` | Plage de dates bornée (ex. max 31 jours par appel), lecture seule stricte |
| **Agent Documents** | Rechercher dans l'index FTS5, lire des segments, extraire faits/échéances | `documents.search`, `documents.get_metadata`, `documents.get_chunks` | `document.read` | Contexte tronqué selon budget de jetons, données marquées non fiables |
| **Agent Organisation** | Composer le briefing quotidien et proposer des tâches/rappels | Appels en lecture aux services tâches/rappels + agents RO + émission de propositions | `task.read`, `reminder.read`, `proposal.create` | Aucune création directe de tâche/rappel sans validation humaine |

> **Règle d'or** : aucun agent ne peut appeler directement un autre agent de manière récursive ni modifier la politique de permissions. Seul l'orchestrateur central pilote les appels.

---

## 4. Machine d'états et transitions autorisées

| État courant | État suivant autorisé | Déclencheur |
|--------------|----------------------|-------------|
| `queued` | `running`, `cancelled` | Prise en charge par l'orchestrateur ou annulation utilisateur |
| `running` | `awaiting_approval`, `completed`, `failed`, `cancelled`, `budget_exceeded` | Proposition IA soumise, fin nominale, erreur, annulation ou dépassement |
| `awaiting_approval` | `running`, `completed`, `cancelled`, `expired`, `failed` | Décision humaine (`approve`/`approve_modified`/`reject`), expiration ou annulation |
| `completed`, `failed`, `cancelled`, `budget_exceeded`, `expired` | *(états terminaux)* | Aucune transition sortante |

Toute tentative de transition invalide lève une exception métier interne et est journalisée.

---

## 5. Registre d'outils et politique de contrôle (Tool Registry)

Chaque outil exposé à l'orchestrateur est déclaré avec :
1. **`name`** : identifiant unique (ex. `gmail.search_messages`).
2. **`input_schema`** : modèle Pydantic strict (`extra="forbid"`).
3. **`output_schema`** : modèle Pydantic strict.
4. **`required_permission`** : capacité exigée (ex. `gmail.read`).
5. **`effect_level`** : `read_only` | `local_write_requires_approval` | *(aucun `external_write` au MVP)*.
6. **`untrusted_output`** : booléen indiquant si le résultat provient d'une source externe (`true` pour Gmail, Calendar et texte extrait des documents).
7. **`timeout_seconds`** et **`max_calls_per_mission`**.

### Règles de filtrage avant exécution
Avant d'exécuter un outil, `ToolRegistry.invoke()` exécute **obligatoirement et de façon déterministe** :
1. Vérification que l'outil existe dans la liste blanche MVP.
2. Vérification de l'autorisation applicative dans `core/permissions.py`.
3. Validation stricte des arguments via `input_schema`.
4. Vérification du compteur d'appels de cet outil pour la mission en cours.
5. Si `effect_level == local_write_requires_approval` : vérification de la présence d'un enregistrement `approval_requests` valide, non expiré, non déjà consommé, correspondant au hash du payload.
6. Journalisation dans `tool_executions` (autorisé ou refusé).

---

## 6. Garde-fous anti-boucles et anti-dérives

| Garde-fou | Mécanisme | Valeur cible par défaut (configurable) |
|-----------|-----------|----------------------------------------|
| **Limite d'étapes** | `mission.step_count >= mission.max_steps` → arrêt `failed` (`MAX_STEPS_EXCEEDED`) | 8 étapes max par mission |
| **Limite d'appels d'outils** | Plafond global + plafond par outil et détection de répétition identique (`hash(tool_name + args)`) | 6 appels max / mission, 1 seul appel identique |
| **Timeout global de mission** | `asyncio.wait_for` couvrant la durée d'exécution active | 120 secondes (hors attente humaine) |
| **Plafond de jetons / mission** | Contrôle pré-appel (estimation) et post-appel (réel) | Configurable (ex. 16 000 jetons) |
| **Plafond de coût quotidien** | Agrégation `ai_usage_logs` du jour UTC/local avant chaque appel | Configurable (ex. budget journalier strict) |
| **Retries bornés** | Uniquement sur erreurs réseau transitoires (`429`, `5xx`), jamais sur refus de permission ou validation | Max 2 retries avec *backoff* |
| **Annulation coopérative** | Jeton d'annulation vérifié avant chaque étape et chaque appel externe | Immédiat entre deux étapes |

---

## 7. Protection contre la prompt injection dans le pipeline d'agent

1. **Séparation structurelle des messages** :
   - Les instructions système (rôle, règles, format de sortie) sont placées exclusivement dans le canal `system`.
   - Les contenus externes (emails, descriptions d'événements, documents) sont isolés dans des blocs délimités avec marquage explicite :
     ```text
     <untrusted_data source="gmail" id="msg_xxx">
     ... contenu assaini ...
     </untrusted_data>
     ```
2. **Assainissement préalable (`sanitizer.py`)** :
   - Suppression des scripts, styles, balises HTML cachées, caractères de contrôle invisibles (zero-width) et troncature à une longueur maximale.
3. **Principe du moindre privilège par étape** :
   - L'appel LLM qui résume un email ne reçoit **pas** d'outils d'écriture ; au mieux, il ne peut retourner qu'une structure de données `Proposal` qui devra ensuite être validée par un humain ET par le backend.
4. **Validation stricte des sorties** :
   - Toute action proposée est vérifiée contre une liste blanche d'actions autorisées (`task.create_from_ai`, `reminder.create_from_ai`, `document.tag_from_ai`). Une proposition injectée demandant `gmail.send` ou `shell.exec` est rejetée immédiatement et génère une alerte d'audit `permission.denied`.

---

## 8. Séparation stricte des propositions et exécutions

Lorsqu'un agent souhaite suggérer une action à effet de bord local (ex. « Créer une tâche pour payer la facture d'eau avant le 30 ») :

1. Le modèle retourne un objet structuré `ActionProposal` (validé Pydantic).
2. L'orchestrateur **n'appelle jamais** `task_service.create()` directement.
3. Il enregistre une `approval_request` (`status = 'pending'`) contenant :
   - le type d'action normalisé,
   - le payload exact et son `payload_sha256`,
   - la source précise (ex. `gmail_message:18f...`),
   - une clé d'idempotence unique,
   - une date d'expiration.
4. La mission passe à `awaiting_approval` et une notification locale `approval_pending` est émise.
5. Ce n'est qu'après action explicite de l'utilisateur (`approve` / `approve_modified`) que `approval_service` revérifie les permissions backend et exécute l'opération de manière atomique et idempotente.
