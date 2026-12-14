Le plugin BunkerNet permet le partage collectif de renseignements sur les menaces entre instances BunkerWeb, créant un puissant réseau de protection contre les acteurs malveillants. En participant à BunkerNet, votre instance bénéficie d'une base mondiale de menaces connues et y contribue, ce qui renforce la sécurité de toute la communauté BunkerWeb.

**Comment ça marche :**

1. Votre instance BunkerWeb s'enregistre automatiquement auprès de l'API BunkerNet afin de recevoir un identifiant unique.
2. Lorsque votre instance détecte et bloque une adresse IP ou un comportement malveillant, elle signale la menace à BunkerNet. Les champs d'un signalement sont listés dans la note « Contenu d'un signalement » ci-dessous.
3. BunkerNet agrège les renseignements sur les menaces provenant de toutes les instances participantes et distribue la base consolidée.
4. Votre instance télécharge régulièrement une base mise à jour des menaces connues depuis BunkerNet.
5. Cette intelligence collective permet à votre instance de bloquer proactivement des adresses IP ayant eu un comportement malveillant sur d'autres instances BunkerWeb.

!!! success "Avantages clés"
    1. **Défense collective :** Exploitez les détections de sécurité de milliers d'autres instances BunkerWeb dans le monde.
    2. **Protection proactive :** Bloquez les acteurs malveillants avant qu'ils ne ciblent votre site, d'après leur comportement ailleurs.
    3. **Contribution communautaire :** Aidez à protéger les autres utilisateurs BunkerWeb en partageant des données sur les attaquants.
    4. **Zéro configuration :** Fonctionne immédiatement avec des valeurs par défaut adaptées et très peu de configuration.
    5. **Partage maîtrisé :** Un signalement contient un ensemble fixe de champs, et `BUNKERNET_FILTER_HEADERS` peut limiter ses en-têtes de requête à une courte liste autorisée (voir ci-dessous).

### Comment l'utiliser

Suivez ces étapes pour configurer et utiliser la fonctionnalité BunkerNet :

1. **Activer la fonctionnalité :** La fonctionnalité BunkerNet est activée par défaut. Si nécessaire, vous pouvez la contrôler avec le paramètre `USE_BUNKERNET`.
2. **Enregistrement initial :** Au premier démarrage, votre instance s'enregistre automatiquement auprès de l'API BunkerNet et reçoit un identifiant unique.
3. **Mises à jour automatiques :** Votre instance télécharge automatiquement la dernière base de menaces selon une planification régulière.
4. **Signalement automatique :** Lorsque votre instance bloque une adresse IP malveillante, elle contribue automatiquement ces données à la communauté.
5. **Surveiller la protection :** Consultez l'[interface web](web-ui.md) pour voir les statistiques des menaces bloquées grâce aux renseignements BunkerNet.

### Paramètres de configuration

| Paramètre                  | Défaut                     | Contexte  | Multiple | Description                                                                                                                                                                                                                                                                       |
| -------------------------- | -------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BUNKERNET`            | `yes`                      | multisite | non      | **Activer BunkerNet :** Mettre à `yes` pour activer le partage de renseignements BunkerNet.                                                                                                                                                                                       |
| `BUNKERNET_FILTER_HEADERS` | `no`                       | multisite | non      | **Filtrer les en-têtes signalés :** Mettre à `yes` pour n'envoyer qu'une courte liste d'en-têtes de requête et vider les valeurs trouvées par ModSecurity dans les en-têtes et les cookies. À `no`, un signalement contient tous les en-têtes de requête sauf `Cookie`, `Authorization` et `Proxy-Authorization`, et les valeurs trouvées sauf celles issues de ces en-têtes et des cookies. |
| `BUNKERNET_SERVER`         | `https://api.bunkerweb.io` | global    | non      | **Serveur BunkerNet :** Adresse du serveur API BunkerNet pour partager les renseignements sur les menaces.                                                                                                                                                                        |
| `USE_BUNKERNET_STATS` | `yes` | global | non | **Statistiques d'efficacité :** conserver en base les statistiques BunkerNet de contribution, taille de liste et connectivité. |
| `BUNKERNET_STATS_RETENTION_DAYS` | `30` | global | non | **Rétention :** âge maximal, en jours, des statistiques BunkerNet persistées. |

!!! tip "Protection réseau"
    Lorsque BunkerNet détecte qu'une adresse IP a été impliquée dans une activité malveillante sur plusieurs instances BunkerWeb, il ajoute cette IP à une blacklist collective. Cela fournit une couche de défense proactive, protégeant votre site contre les menaces avant qu'elles ne vous ciblent directement.

!!! info "Contenu d'un signalement"
    Chaque signalement envoyé à BunkerNet contient ces champs, et rien d'autre :

    - les métadonnées de l'instance envoyées avec chaque requête : l'identifiant de l'instance BunkerNet, la version de BunkerWeb, l'intégration, ainsi que le nom, la version, l'identifiant de version, le nom de code, l'identifiant et l'architecture du système d'exploitation ;
    - l'adresse IP du client, la raison du blocage et la date ;
    - la méthode HTTP, l'URL **y compris sa chaîne de requête** et le nom du service (`server_name`) ;
    - les en-têtes de requête, avec leurs valeurs : tous les en-têtes reçus (dans la limite de `MAX_HEADERS`) sauf `Cookie`, `Authorization` et `Proxy-Authorization`, ou seulement `User-Agent`, `Accept`, `Accept-Encoding`, `Accept-Language`, `Content-Type` et `Content-Length` lorsque `BUNKERNET_FILTER_HEADERS` vaut `yes` ;
    - les détails associés à la raison du blocage. Selon le plugin qui a bloqué le client, ils peuvent inclure les ID et messages des règles ModSecurity déclenchées avec les valeurs de la requête qui les ont déclenchées (parties d'arguments, du corps, des en-têtes ou des cookies, chacune tronquée à 512 octets ; les valeurs trouvées dans les cookies et dans les en-têtes `Cookie`, `Authorization` et `Proxy-Authorization` sont toujours vidées, et avec `BUNKERNET_FILTER_HEADERS` à `yes` celles trouvées dans tout autre en-tête aussi ; seul le nom de la variable est envoyé) ou, pour Bad Behavior, la méthode et l'URL des requêtes récentes qui ont mené au bannissement.

    Par défaut (`BUNKERNET_FILTER_HEADERS` à `no`), un signalement contient tous les en-têtes de requête reçus (dans la limite de `MAX_HEADERS`) sauf `Cookie`, `Authorization` et `Proxy-Authorization`, qui ne sont jamais envoyés, et les valeurs trouvées par ModSecurity sauf celles issues des cookies et de ces en-têtes. Mettez `BUNKERNET_FILTER_HEADERS` à `yes` pour n'envoyer que les six en-têtes listés ci-dessus et vider les valeurs trouvées dans les en-têtes et les cookies. Les signalements encore en attente d'envoi sont nettoyés de la même façon avant leur envoi (les identifiants toujours, la liste autorisée lorsqu'il vaut `yes`).

    L'URL et les valeurs trouvées proviennent de la requête : elles contiennent tout ce que le client a envoyé. Définissez `USE_BUNKERNET` sur `no` pour les services dont les URL portent des valeurs sensibles.

!!! info "Statistiques d'efficacité"
    Avec `USE_BUNKERNET_STATS=yes`, le job `bunkernet-stats` conserve à chaque exécution les métriques de contribution et de santé du déploiement (taille de liste, rapports en attente, état d'enregistrement). `bunkernet-cleanup-stats` supprime les lignes dépassant `BUNKERNET_STATS_RETENTION_DAYS`. Avec `USE_BUNKERNET_STATS=no`, les deux jobs sont entièrement ignorés et journalisent la raison.

### Exemples de configuration

=== "Configuration par défaut (recommandée)"

    La configuration par défaut active BunkerNet avec le serveur API officiel de BunkerWeb :

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://api.bunkerweb.io"
    ```

=== "Configuration désactivée"

    Si vous préférez ne pas participer au réseau de renseignements BunkerNet :

    ```yaml
    USE_BUNKERNET: "no"
    ```

=== "Configuration avec serveur personnalisé"

    Pour les organisations exploitant leur propre serveur BunkerNet (peu courant) :

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://bunkernet.example.com"
    ```

### Intégration CrowdSec Console

Si vous ne connaissez pas encore l'intégration CrowdSec Console, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) utilise le renseignement participatif pour combattre les cybermenaces. Imaginez un "Waze de la cybersécurité" : lorsqu'un serveur est attaqué, d'autres systèmes dans le monde sont alertés et protégés contre les mêmes attaquants. Vous pouvez en savoir plus [ici](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

Grâce à notre partenariat avec CrowdSec, vous pouvez enrôler vos instances BunkerWeb dans votre [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration). Les attaques bloquées par BunkerWeb seront visibles dans votre CrowdSec Console aux côtés des attaques bloquées par les CrowdSec Security Engines, ce qui vous donne une vue unifiée des menaces.

Important : CrowdSec n'a pas besoin d'être installé pour cette intégration, même si nous recommandons fortement de l'essayer avec le [plugin CrowdSec pour BunkerWeb](https://docs.bunkerweb.io/latest/features/#crowdsec) afin de renforcer davantage la sécurité de vos services web. Vous pouvez également enrôler vos CrowdSec Security Engines dans le même compte Console pour encore plus de synergie.

**Étape n°1 : Créer votre compte CrowdSec Console**

Rendez-vous sur la [CrowdSec Console](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration) et inscrivez-vous si vous n'avez pas encore de compte. Une fois terminé, notez la clé d'enrôlement disponible dans "Security Engines" après avoir cliqué sur "Add Security Engine" :

<figure markdown>
  ![Overview](assets/img/crowdity1.png){ align=center }
  <figcaption>Obtenir votre clé d'enrôlement CrowdSec Console</figcaption>
</figure>

**Étape n°2 : Obtenir votre identifiant BunkerNet**

L'activation de la fonctionnalité BunkerNet (activée par défaut) est obligatoire si vous souhaitez enrôler vos instances BunkerWeb dans votre CrowdSec Console. Activez-la en définissant `USE_BUNKERNET` à `yes`.

Pour Docker, obtenez votre identifiant BunkerNet avec :

```shell
docker exec my-bw-scheduler cat /var/cache/bunkerweb/bunkernet/instance.id
```

Pour Linux, utilisez :

```shell
cat /var/cache/bunkerweb/bunkernet/instance.id
```

**Étape n°3 : Enrôler votre instance avec le Panel**

Une fois votre identifiant BunkerNet et votre clé d'enrôlement CrowdSec Console obtenus, [commandez le produit gratuit "BunkerNet / CrowdSec" sur le Panel](https://panel.bunkerweb.io/store/bunkernet?utm_campaign=self&utm_source=doc). Vous pourrez être invité à créer un compte si ce n'est pas déjà fait.

Vous pouvez maintenant sélectionner le service "BunkerNet / CrowdSec" et remplir le formulaire en collant votre identifiant BunkerNet et votre clé d'enrôlement CrowdSec Console :

<figure markdown>
  ![Overview](assets/img/crowdity2.png){ align=center }
  <figcaption>Enrôler votre instance BunkerWeb dans la CrowdSec Console</figcaption>
</figure>

**Étape n°4 : Accepter le nouveau security engine dans la Console**

Retournez ensuite dans votre CrowdSec Console et acceptez le nouveau Security Engine :

<figure markdown>
  ![Overview](assets/img/crowdity3.png){ align=center }
  <figcaption>Accepter l'enrôlement dans la CrowdSec Console</figcaption>
</figure>

**Félicitations, votre instance BunkerWeb est maintenant enrôlée dans votre CrowdSec Console !**

Astuce : Lorsque vous consultez vos alertes, cliquez sur l'option "columns" et cochez la case "context" pour accéder aux données spécifiques à BunkerWeb.

<figure markdown>
  ![Overview](assets/img/crowdity4.png){ align=center }
  <figcaption>Données BunkerWeb affichées dans la colonne context</figcaption>
</figure>
