# ADR-013 — Notifications in-app prioritaires et adaptateur Linux desktop optionnel (`H-02`)

- **Statut** : Acceptée / Validée (`L2.0` — validée par le propriétaire le 27 décembre 2026)
- **Date** : 27 décembre 2026
- **Décision associée** : `H-02`
- **Références** : `ADR-001`, `ADR-008`, `ADR-011`, `docs/05_MODELE_DONNEES.md`, `docs/11_ARCHITECTURE_L2_TACHES_RAPPELS.md`

---

## Contexte

Le moteur interne de rappels et, ultérieurement, l'orchestrateur et les connecteurs doivent notifier l'utilisateur localement (`EF-05`). Sur Linux desktop, la disponibilité d'un service de notification varie fortement (GNOME, KDE, XFCE, Wayland, sessions sans serveur de notifications, conteneurs CI headless).

L'hypothèse ouverte **`H-02`** devait déterminer la stratégie de livraison et le canal système Linux.

## Analyse comparative

| Option | Fiabilité / Perte de notification | Dépendances | Sécurité | Compatibilité Linux |
|---|---|---|---|---|
| **Notification in-app persistée dans SQLite (`notifications`)** | **Source de vérité** : persistée atomiquement, consultable à tout moment, clé `idempotency_key` unique. | Aucune (`sqlite3`). | Totale (aucun IPC/subprocess externe). | **100 %** (desktop, TTY, headless, CI). |
| **Bibliothèque Python tiers (`desktop-notifier`, `plyer`, `dbus-fast`)** | Dépend d'un service D-Bus actif et des libs système (`dbus`, GLib/PyGObject). | Nouvelle dépendance Python (+ parfois bibliothèques C système). | Bonne si maintenue, mais surface supplémentaire et risque de build CI headless. | Variable selon distribution / session. |
| **Commande `notify-send` (`libnotify-bin`) en `exec` sans shell** | Meilleur effort (*best-effort*) si binaire + démon D-Bus présents. | **Aucune dépendance Python** (binaire système optionnel). | Sûre **à condition stricte** d'utiliser `create_subprocess_exec` avec liste d'arguments (`shell=False`), séparateur `--` et timeout borné. | Large sur GNOME/KDE/XFCE/Sway (`mako`/`dunst`). |
| **Canal OS obligatoire (sans repli)** | **Inacceptable** : crash ou perte de notification hors session graphique. | Variable. | — | Incompatible avec headless / CI / arrêt démon. |

## Décision

Retenir une architecture en **deux niveaux découplés** (**`H-02`**) :

1. **Canal primaire (source de vérité obligatoire)** : **notification in-app persistée dans SQLite** (`notifications`).
   - Toute notification est d'abord enregistrée en base avec une clé `idempotency_key` unique (`os_delivery_status = 'pending'`).
   - **Aucun échec ou indisponibilité du canal OS ne peut annuler, retarder ni faire perdre une notification in-app.**
2. **Canal secondaire (adaptateur Linux desktop optionnel)** : interface abstraite `NotificationDeliveryAdapter` (protocole Python), avec une implémentation par défaut `LinuxDesktopNotificationAdapter` basée sur **`notify-send` invoqué sans shell** (`asyncio.create_subprocess_exec`, `shell=False`, timeout borné ex. `3 s`) :
   - Avant tentative, vérifie la présence du binaire (`shutil.which("notify-send")`) et de la session D-Bus (`DBUS_SESSION_BUS_ADDRESS`).
   - Si indisponible : **aucune erreur bloquante**, statut mis à jour en `os_delivery_status = 'skipped'`.
   - **Interdiction absolue de construction de commande shell** (`shell=True` ou `os.system` strictement proscrits) ; arguments passés explicitement avec séparateur `--` afin d'empêcher l'injection d'options (`-u`, etc.) depuis un titre/message utilisateur :
     `["notify-send", "--app-name=AdminIA", "--", safe_title, safe_body]`.
   - Titre et corps tronqués à une longueur sûre (ex. `120` / `500` caractères) avant envoi OS.
   - Si le binaire échoue ou expire (timeout) : capture de l'exception, journalisation redactée (sans `body` ni texte personnel), mise à jour `os_delivery_status = 'failed'`, poursuite normale du worker.
   - Si le binaire retourne `0` : mise à jour `os_delivery_status = 'sent'`.
3. **Neutralité des logs et tests** :
   - Dans `L2.3`, aucune notification OS réelle n'est déclenchée (testée en `L2.4` via faux adaptateur / mock + `T-10`).
   - Les données utilisateur (`title`, `body`) ne sont jamais journalisées en clair dans les logs JSONL (respect de `backend/app/core/logging.py`).

## Limites de compatibilité Linux documentées

- **Sessions headless / SSH sans D-Bus / CI** : `DBUS_SESSION_BUS_ADDRESS` absent → `os_delivery_status = 'skipped'` (comportement nominal attendu).
- **Binaire `notify-send` (`libnotify-bin`) absent** : `os_delivery_status = 'skipped'` ; AdminIA démarre et fonctionne normalement sans lui.
- **Démon de notification absent ou planté (ex. WM minimal sans `dunst`/`mako`)** : échec ou timeout borné → `os_delivery_status = 'failed'`, notification in-app intacte.
- **Évolution future** : grâce au protocole `NotificationDeliveryAdapter`, un adaptateur D-Bus natif (`org.freedesktop.Notifications` via `dbus-fast` ou `desktop-notifier`) pourra être ajouté ultérieurement (ex. boutons d'action `Snooze`/`Acknowledge` dans la toast) sans modifier le service métier.

## Alternatives écartées

- **`plyer`** : maintenance irrégulière et abstraction trop générique avec dépendances système opaques.
- **`desktop-notifier` / `dbus-fast` dès `L2`** : alourdit les dépendances et la CI pour une fonctionnalité strictement secondaire (à réévaluer si des actions interactives OS sont demandées post-MVP).
- **`shell=True` ou invocation `sh -c`** : risque critique d'injection de commandes depuis des titres ou messages issus de tâches/rappels.

## Conséquences

- **Positives** : zéro nouvelle dépendance Python, zéro perte de notification garantie, démarrage garanti même sans environnement graphique, sécurité stricte contre l'injection de commandes.
- **Contraintes** : pas de boutons d'action interactifs (`Snooze` / `OK`) directement dans la popup OS au MVP (l'utilisateur agit dans l'interface in-app).
