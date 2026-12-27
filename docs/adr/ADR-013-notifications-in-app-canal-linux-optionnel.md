# ADR-013 — Notifications : in-app SQLite de référence et canal Linux optionnel (`H-02`)

- **Statut** : Acceptée pour l'architecture L2 (L2.0)
- **Date** : 24 décembre 2026
- **Références** : `ADR-003`, `ADR-008`, `docs/01_CAHIER_DES_CHARGES.md` (`EF-05`), `docs/04_ARCHITECTURE_TECHNIQUE.md`, `docs/11_ARCHITECTURE_L2.md`

## Contexte

L'hypothèse `H-02` opposait une notification persistée in-app, une notification desktop Linux via D-Bus et un repli lorsque le service OS est indisponible. Les notifications sont un canal de continuité : leur perte ne doit jamais dépendre de la présence d'un environnement desktop.

## Décision

1. **La notification in-app persistée dans SQLite est le canal de référence et obligatoire.** La ligne `notifications` est commitée avant toute tentative de livraison OS.
2. **Le canal OS est un adaptateur secondaire.** Sur Linux, la cible est le service freedesktop `org.freedesktop.Notifications` via D-Bus, lorsqu'il est disponible. Il ne doit jamais être requis pour démarrer AdminIA ou pour traiter un rappel.
3. **Le repli est explicite et non destructeur.** Si D-Bus, le service de notification ou la session desktop est indisponible, la notification in-app reste lisible et `os_delivery_status` prend `skipped` ou `failed` selon le cas. Aucun rollback SQLite n'est effectué à cause de ce canal.
4. **L'interface d'adaptateur reste indépendante du service métier** (`NotificationChannel.deliver(...) -> DeliveryResult`). Les tests injectent des doubles ; aucun appel OS réel n'est nécessaire aux tests standards.
5. **Aucune commande shell construite à partir de données utilisateur n'est utilisée.** L'implémentation Linux devra passer par une API D-Bus ou un adaptateur système sûr, avec arguments séparés, timeout et journalisation expurgée.
6. **La garantie d'idempotence porte sur la notification in-app.** La livraison OS est *best-effort* : un crash entre l'envoi OS et la mise à jour de `os_delivery_status` peut laisser une livraison OS incertaine, mais ne peut pas faire perdre la notification in-app.

## Comparaison

| Possibilité | Apport | Limite | Décision |
|---|---|---|---|
| Notification in-app SQLite | Persistance, consultation, lecture, idempotence, fonctionnement hors ligne et headless. | Ne remplace pas une alerte desktop instantanée. | **Canal de référence.** |
| Notification Linux D-Bus | Alerte native sur les sessions freedesktop disponibles. | Dépend de la session, du service et des permissions ; aucune garantie d'exactitude en cas de crash. | **Adaptateur secondaire optionnel.** |
| Repli en cas d'indisponibilité | Préserve la notification et le traitement des rappels suivants. | Le statut OS doit refléter `skipped`/`failed` sans exposer de détails sensibles. | **Obligatoire.** |

## Limites de compatibilité Linux

- Le service freedesktop n'est pas garanti sur tous les Linux, notamment en session headless, dans certains conteneurs ou sans bus de session.
- GNOME, KDE et les autres environnements peuvent exposer des implémentations ou des restrictions différentes ; Wayland/X11 et les politiques de sandbox peuvent influencer la livraison.
- L'absence de `notify-send`, d'un service D-Bus ou d'un environnement graphique ne doit pas empêcher le démarrage ni la persistance in-app.
- Les erreurs D-Bus sont converties en codes non sensibles et journalisées sans titre, corps ou données utilisateur.

## Conséquences et point ouvert

- **Positives** : aucune notification perdue côté in-app, moteur indépendant de l'OS, adaptateur testable et compatibilité dégradée propre.
- **Contraintes** : la livraison OS ne doit pas être présentée comme une garantie de livraison exacte ; elle ne fait pas partie du socle de fiabilité des rappels.
- **Point ouvert non bloquant pour L2.1** : la liaison D-Bus concrète et l'éventuelle dépendance à ajouter seront arbitrées avant L2.4. L2.0 n'ajoute aucune dépendance et n'implémente aucun canal OS.
