Le plugin Bad Behavior protège votre site en détectant et bannissant automatiquement les IP qui génèrent trop d’erreurs (codes HTTP « mauvais ») sur une période donnée. Utile contre la force brute, les scrapers, scanners et activités malveillantes.

Les attaquants déclenchent fréquemment des codes « suspects » lors de sondes ou d’exploitation — bien plus qu’un utilisateur normal sur une même période. En détectant ce comportement, BunkerWeb bannit l’IP fautive.

Comment ça marche :

1. Le plugin surveille les réponses HTTP.
2. À chaque code « mauvais » (400, 401, 403, 404, …), le compteur de l’IP augmente.
3. En mode blocage, la réponse qui atteint le seuil déclenche le bannissement. Avec `BAD_BEHAVIOR_THRESHOLD=10`, c’est la dixième réponse comptabilisée pour une même IP pendant la période de comptage.
4. Le bannissement peut être au niveau service (site) ou global (tous les sites).
5. Les bans expirent après la durée configurée (ou sont permanents avec `0`).

!!! success "Avantages clés"

      1. **Protection automatique :** détecte et bloque les clients potentiellement malveillants sans intervention manuelle.
      2. **Règles personnalisables :** adaptez ce qui constitue un « mauvais comportement » à vos besoins.
      3. **Économie de ressources :** empêche les acteurs malveillants de consommer les ressources serveur avec des requêtes invalides répétées.
      4. **Portée flexible :** choisissez si les bans s’appliquent seulement au service courant ou globalement à tous les services.
      5. **Contrôle de durée :** configurez des bans temporaires qui expirent automatiquement ou des bans permanents jusqu’à suppression manuelle.

### Comment l’utiliser

1. Activation : `USE_BAD_BEHAVIOR` (activé par défaut).
2. Codes à compter : `BAD_BEHAVIOR_STATUS_CODES`.
3. Seuil : `BAD_BEHAVIOR_THRESHOLD`.
4. Fenêtre et durée de ban : `BAD_BEHAVIOR_COUNT_TIME`, `BAD_BEHAVIOR_BAN_TIME`.
5. Portée : `BAD_BEHAVIOR_BAN_SCOPE` (`service` ou `global`). Quand le trafic arrive sur le serveur par défaut (nom de serveur `_`), les bans sont toujours appliqués globalement pour bloquer l’IP partout.

!!! tip "Mode stream"
    En mode stream, seul `444` est considéré comme « mauvais ».

### Paramètres

| Paramètre                   | Défaut                        | Contexte  | Multiple | Description                                                    |
| --------------------------- | ----------------------------- | --------- | -------- | -------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | non      | Activer la détection et le bannissement.                       |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | non      | Codes HTTP considérés « mauvais ».                             |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | non      | Nombre de réponses comptabilisées pour une même IP pendant la période de comptage qui déclenche le bannissement. |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | non      | Fenêtre de comptage (secondes). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | non      | Durée du ban en secondes (`0` = permanent). Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | non      | Portée du ban : site courant (`service`) ou global (`global`). Sur le serveur par défaut (`_`), les bans sont toujours globaux. |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | non | Nombre maximal d’événements récents conservés dans les rapports comme preuves du ban, également limité par `BAD_BEHAVIOR_THRESHOLD`. Plage : de `1` à `10000`. |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | non | Nombre maximal d’octets par URL ou méthode dans les preuves du rapport, marqueur `...` compris. Plage : de `4` à `65536`. |
| `BAD_BEHAVIOR_IGNORE_IP` | | multisite | non | IP/CIDR séparés par des espaces dont les « mauvaises » réponses sur ce service ne déclenchent pas de ban. Elles restent comptées et tous les autres contrôles s’appliquent. |

Les preuves du ban conservent les événements correspondants les plus récents. Ces limites concernent uniquement les preuves copiées dans chaque rapport, sans modifier le bannissement ni `MAX_LRU_HISTORY`. La troncature ne coupe pas les caractères UTF-8. Augmenter une limite accroît le stockage des rapports. Le total des requêtes reste le compteur réel du ban, même si moins d’événements sont conservés.

!!! info "IP ignorées"
    Utilisez `BAD_BEHAVIOR_IGNORE_IP` lorsque de nombreux utilisateurs partagent une adresse, par exemple un bureau derrière un NAT. Contrairement à la liste blanche, tous les autres contrôles de sécurité restent actifs. Un ban déjà en place n’est pas levé.

    Avec `BAD_BEHAVIOR_BAN_SCOPE=global`, des erreurs sur un service qui n’ignore pas l’IP peuvent toujours la bannir partout. Les bans du serveur par défaut ne suivent que la valeur globale. Définissez `BAD_BEHAVIOR_IGNORE_IP` globalement pour couvrir les deux cas. Un service qui définit sa propre liste l’utilise à la place de la liste globale : répétez-y l’IP.

!!! warning "Faux positifs"
    Un seuil/fenêtre trop bas peut bannir des utilisateurs légitimes. Démarrez conservateur et ajustez.

!!! tip "Ajuster votre configuration"
    Commencez avec des paramètres prudents (seuil plus élevé, durée de ban plus courte), puis adaptez-les selon vos besoins et vos modèles de trafic. Surveillez vos journaux pour vérifier que les utilisateurs légitimes ne sont pas bannis par erreur.

### Exemples

=== "Défaut"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Strict"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"
    BAD_BEHAVIOR_BAN_SCOPE: "global"
    ```

=== "Tolérant"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Ban permanent"

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"
    BAD_BEHAVIOR_BAN_SCOPE: "global"
    ```
