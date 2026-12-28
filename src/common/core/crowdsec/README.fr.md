<figure markdown>
  ![Overview](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

Le plugin CrowdSec intègre BunkerWeb avec le moteur de sécurité CrowdSec, fournissant une couche de protection supplémentaire contre diverses cybermenaces. Ce plugin agit comme un bouncer [CrowdSec](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs), refusant les requêtes en fonction des décisions de l'API CrowdSec.

CrowdSec est un moteur de sécurité moderne et open-source qui détecte et bloque les adresses IP malveillantes en se basant sur l'analyse comportementale et l'intelligence collective de sa communauté. Vous pouvez également configurer des [scénarios](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios) pour bannir automatiquement les adresses IP en fonction de comportements suspects, bénéficiant ainsi d'une liste noire participative.

**Comment ça marche :**

1. Le moteur CrowdSec analyse les journaux et détecte les activités suspectes sur votre infrastructure.
2. Lorsqu'une activité malveillante est détectée, CrowdSec crée une décision pour bloquer l'adresse IP incriminée.
3. BunkerWeb, agissant comme un bouncer, interroge l'API locale de CrowdSec pour obtenir des décisions concernant les requêtes entrantes.
4. Si l'adresse IP d'un client fait l'objet d'une décision de blocage active, BunkerWeb refuse l'accès aux services protégés.
5. En option, le composant de sécurité applicative (Application Security Component) peut effectuer une inspection approfondie des requêtes pour une sécurité renforcée.

!!! success "Bénéfices clés"

      1. **Sécurité communautaire :** Bénéficiez des renseignements sur les menaces partagés par la communauté des utilisateurs de CrowdSec.
      2. **Analyse comportementale :** Détectez les attaques sophistiquées basées sur des modèles de comportement, et non uniquement sur des signatures.
      3. **Intégration légère :** Impact minimal sur les performances de votre instance BunkerWeb.
      4. **Protection multi-niveaux :** Combinez la défense périmétrique (blocage d'IP) avec la sécurité applicative pour une protection en profondeur.

### Prérequis

- Une API locale CrowdSec accessible par BunkerWeb (généralement l’agent exécuté sur la même machine ou dans le même réseau Docker).
- L’accès aux journaux d’accès de BunkerWeb (`/var/log/bunkerweb/access.log` par défaut) pour que l’agent CrowdSec puisse analyser les requêtes.
- L’accès à `cscli` sur l’hôte CrowdSec afin d’enregistrer la clé du bouncer BunkerWeb.

### Parcours d’intégration

1. Préparer l’agent CrowdSec pour ingérer les journaux BunkerWeb.
2. Configurer BunkerWeb pour interroger l’API locale CrowdSec.
3. Valider le lien via l’API `/crowdsec/ping` ou la carte CrowdSec dans l’interface d’administration.

Les sections suivantes détaillent chacune de ces étapes.

### Investigation et suppression des décisions

Ouvrez **Pages supplémentaires → CrowdSec** dans l’interface Web pour consulter chaque connexion configurée, le service concerné, la connectivité à l’API locale et la synchronisation des décisions. La carte d’état du plugin CrowdSec et les actions **Examiner l’IP** des pages Rapports et Bannissements ouvrent cette même page. Les liens d’investigation préremplissent l’adresse. Sélectionnez la connexion lorsque plusieurs services ou instances utilisent CrowdSec.

Une investigation regroupe les décisions CrowdSec actuelles, les alertes CrowdSec disponibles, les rapports BunkerWeb conservés et les bannissements locaux de BunkerWeb. Les décisions actuelles et les éléments capturés dans les rapports sont présentés séparément. Les nouveaux rapports CrowdSec conservent les identifiants de décision, origines, scénarios, cibles, mesures de remédiation et dates d’expiration disponibles, même après l’expiration ou la suppression des décisions. Les rejets AppSec et les blocages dus à une politique de gestion des échecs AppSec ont des sources distinctes. L’historique suit les paramètres existants de conservation des rapports ; les anciens rapports et les métadonnées facultatives évincées du cache peuvent ne contenir aucun détail supplémentaire. La consultation des alertes expose des métadonnées d’événement limitées, sans corps de requête brut, cookies ni en-têtes d’authentification.

Les rapports locaux et les bannissements propres à un service sont limités au périmètre de la connexion sélectionnée ; les bannissements globaux de BunkerWeb sont également inclus. Si ce périmètre ne peut plus être établi à partir de la configuration chargée par l’instance, l’investigation s’arrête pour éviter de renvoyer les données d’autres services. Les rapports conservés restent accessibles lorsque l’API locale est indisponible et que la configuration de la connexion est toujours chargée.

La section **Listes d’autorisation CrowdSec** affiche les listes natives du moteur, leurs entrées, commentaires, dates d’expiration et leur mode de gestion, local ou via la Console CrowdSec. Les investigations IP vérifient l’état actuel des listes d’autorisation du moteur et affichent le motif de correspondance. Leur lecture et leur vérification nécessitent les identifiants de gestion décrits ci-dessous. Une vérification indisponible est distinguée d’une IP absente des listes. Ces exceptions s’appliquent à l’ensemble du moteur CrowdSec ; elles ne suppriment pas les bannissements locaux de BunkerWeb. CrowdSec 1.8.0 expose les opérations de lecture et de vérification via la LAPI, tandis que les modifications natives nécessitent `cscli` sur son hôte ou un accès de gestion distinct à la Console.

Le paramètre existant `CROWDSEC_API_KEY` est une **clé de bouncer** : il permet de lire les décisions, mais pas de les supprimer ni de consulter les alertes. Pour activer ces opérations, enregistrez une machine dédiée sur le moteur CrowdSec concerné et configurez ces deux paramètres multisites facultatifs :

- `CROWDSEC_MANAGEMENT_LOGIN` : l’identifiant de la machine dédiée.
- `CROWDSEC_MANAGEMENT_PASSWORD` : le mot de passe de cette machine.

Enregistrez la machine en suivant la [procédure d’authentification à l’API locale](https://doc.crowdsec.net/docs/local_api/authentication/) de CrowdSec. Conservez les identifiants de manière confidentielle. Si l’un des deux paramètres reste vide, la gestion demeure indisponible. La même configuration s’applique aux moteurs intégrés et externes : les requêtes passent par l’instance BunkerWeb sélectionnée, ce qui permet à une API locale intégrée de continuer à écouter sur localhost. Les requêtes HTTPS de gestion vérifient le certificat du serveur avec la configuration de confiance TLS de BunkerWeb, indépendamment du paramètre de vérification AppSec ; seul `CROWDSEC_API_SSL_VERIFY=no` désactive cette vérification.

L’action **Supprimer la décision CrowdSec** est distincte du débannissement BunkerWeb. Dans l’interface Web, elle nécessite un administrateur disposant d’un accès en écriture, des identifiants de gestion configurés et la confirmation de la décision sélectionnée ; l’API ne doit pas être en lecture seule. Supprimer une décision portant sur une plage affecte toute cette plage. Sur un moteur partagé, la suppression affecte aussi les autres bouncers qui consomment cette décision. L’identifiant, la portée, la cible et la mesure de remédiation sélectionnés sont vérifiés de nouveau avant la suppression ; les autres décisions et les bannissements locaux sont conservés.

Une réponse réussie confirme la suppression dans l’API locale et affiche les décisions correspondantes restantes. Les bouncers prennent en compte le changement lors de leur actualisation du flux ou à l’expiration de leur cache en mode live ; l’interface indique que la propagation est en attente, sans affirmer que tous les clients sont déjà autorisés. Une autre décision, un bannissement local, une nouvelle détection ou une règle AppSec peut encore bloquer une requête. Le résultat de chaque suppression est journalisé avec l’acteur authentifié, la connexion et la décision sélectionnées.

L’API publique expose les mêmes opérations :

- `GET /crowdsec` : connexions, état de synchronisation et erreurs par instance.
- `GET /crowdsec/{connection_id}/decisions` : filtrage par `ip`, `origin` ou `scenario` ; pagination avec `offset` et `limit` (200 au maximum).
- `GET /crowdsec/{connection_id}/ips/{ip}` : investigation comprenant jusqu’à 200 décisions, 50 alertes et 50 rapports, avec les totaux ou limites et des sections explicitement signalées comme indisponibles.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}` : détails d’alerte filtrés pour exclure les données sensibles.
- `GET /crowdsec/{connection_id}/allowlists` : listes d’autorisation natives, avec pagination par `offset` et `limit` ; jusqu’à 200 entrées par liste, avec affichage du nombre total d’entrées.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}` : présence actuelle dans une liste d’autorisation native et motif de correspondance.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}` : inclure les valeurs sélectionnées de `scope`, `value` et `decision_type` dans le corps JSON.

Utilisez l’identifiant de connexion renvoyé sans le modifier. Il inclut l’identité de l’instance, afin de distinguer les URL localhost identiques sur des instances différentes. Les administrateurs de l’API peuvent utiliser ces opérations. Les utilisateurs délégués de l’API doivent disposer de la permission indépendante `crowdsec_read` ou `crowdsec_delete` sous la ressource existante `bans`, pour un identifiant de connexion renvoyé ou `*`. La liste des connexions avec `GET /crowdsec` nécessite la permission sur `*`. Une permission ordinaire `ban_delete` n’autorise pas la suppression CrowdSec. Aucune migration de base de données n’est nécessaire.

Le moteur d’exécution conserve les décisions individuelles par cible : en supprimer une ne peut donc pas effacer un autre bannissement sur la même IP ou plage. Les métadonnées facultatives des rapports utilisent un cache distinct de 24 Mio (`CROWDSEC_METADATA_CACHE_SIZE=24m`) et ne peuvent pas évincer les entrées servant au blocage. Les actualisations du flux utilisent un verrou de processus non bloquant dans `/var/run/bunkerweb`, conservé jusqu’à la publication de la mise à jour et libéré automatiquement si le worker s’arrête.

Le mode stream conserve au plus deux emplacements d’instantané et ne bascule qu’après le stockage complet du nouvel instantané. Un rechargement nginx sans changement conserve l’instantané et demande les différences. Un instantané absent, une configuration de décisions modifiée, un démarrage incomplet ou une dernière synchronisation réussie plus ancienne que le maximum de 300 secondes et de 30 fois `CROWDSEC_UPDATE_FREQUENCY` impose un instantané complet. Les échecs produisent au plus une erreur par minute et par préfixe de cache, puis une notification de rétablissement. Si le cache des décisions est plein, augmentez `CROWDSEC_CACHE_SIZE` pour contenir deux instantanés et rechargez BunkerWeb. Redimensionner la zone des décisions lors d’un rechargement crée une zone vide et déclenche une synchronisation complète ; redimensionner seulement celle des métadonnées efface les métadonnées facultatives.

Lors d’une mise à niveau sur place depuis une version antérieure, les anciennes entrées actives conservent leur TTL initial pour que les anciens workers en cours d’arrêt les appliquent encore, même si le nouveau délai d’arrêt est plus court. Les générations obsolètes sont libérées avant d’allouer un instantané. Prévoyez de la place pour ces entrées en plus des deux emplacements ; si l’allocation échoue, la protection précédente reste active et la synchronisation signale une erreur. Dimensionnez le cache des décisions avec ces chiffres, mesurés avec des cibles IPv4 distinctes synthétiques et un TTL d’une heure : prévoyez environ 1,1 Kio par décision en régime établi (deux emplacements d’instantané) et environ 1,4 Kio par décision pendant une mise à niveau tant que des entrées anciennes sont actives, arrondis au supérieur pour garder de la marge. Par exemple, 100 000 décisions demandent environ `120m` en régime établi et `150m` pendant une mise à niveau. Avec ces chiffres, la valeur par défaut `100m` permet de contenir environ 90 000 décisions en régime établi et environ 70 000 pendant une mise à niveau. D’autres types de cibles, comme IPv6 ou les plages, peuvent consommer davantage ; réglez donc `CROWDSEC_CACHE_SIZE` selon la taille de votre liste, idéalement avant la mise à niveau.

Une requête de flux interrompue ou échouée impose un instantané complet au prochain sondage. Une réconciliation complète intervient aussi après 3600 secondes depuis la dernière synchronisation complète réussie. Pendant l’amorçage, les réponses directes de l’API locale utilisent un cache distinct par identifiants et politique effectifs. Si une recherche échoue, seule cette politique suspend ses recherches pendant `CROWDSEC_UPDATE_FREQUENCY` ; les IP inconnues sont autorisées pendant la panne. Les bannissements et captchas connus restent appliqués jusqu’à leur propre expiration. Ni les réponses d’amorçage ni les décisions restaurées ne remplacent un instantané publié plus récent.

Le mode stream sauvegarde chaque instantané complet et chaque différence modifiée dans `/var/lib/bunkerweb/crowdsec-state-*.json`, avec l’expiration absolue des décisions et les associations de services dans `crowdsec-binding-*.json`. Ces fichiers survivent aux envois du cache du scheduler, aux redimensionnements, aux changements de politique (dont la rotation d’URL ou de clé API), aux rechargements nginx et aux redémarrages du même conteneur conservant son système de fichiers. Jusqu’à la publication du nouvel instantané, l’ancien instantané publié ou sa sauvegarde restaurée reste appliqué. La restauration s’effectue à l’initialisation. Les workers partagent une révision de sauvegarde ; un worker dont la copie est obsolète la relit dans une tâche planifiée avant de l’utiliser pendant une panne. Les écritures passent aussi uniquement par ces tâches. Si une sauvegarde ne peut pas être lue ou est corrompue, y compris au démarrage d’un worker ou après une mise à jour interrompue, le contrôle de secours refuse les requêtes jusqu’à ce qu’elle redevienne lisible ou qu’une synchronisation réussie la réécrive. Les sauvegardes sont immédiates, mais un plantage pendant une écriture peut faire perdre la sauvegarde, y compris lors d’une coupure de courant. Une sauvegarde appartenant à une autre configuration est ignorée ; les deux cas sont signalés par des erreurs limitées en fréquence. Recréer un conteneur avec un système de fichiers neuf démarre sans décisions ; les IP inconnues restent autorisées si LAPI est indisponible.

### Bannissements CrowdSec

Par défaut, BunkerWeb interroge CrowdSec pour chaque requête. Réglez `CROWDSEC_BAN_REFRESH` sur une durée, par exemple `5m`, pour transformer un blocage CrowdSec en **bannissement CrowdSec** : un bannissement BunkerWeb court, appelé bail (*lease*), qui est renouvelé tant que la décision CrowdSec dure. Les requêtes suivantes de l'IP sont arrêtées au contrôle des bannissements, avant les autres plugins et avant la consultation de CrowdSec. Le bannissement apparaît sur la page Bannissements avec un badge **Bail CrowdSec** et l'action **Investiguer**. La valeur par défaut `0` conserve le comportement précédent et ne crée aucun bannissement.

Un bail est un bannissement BunkerWeb ordinaire : il a pour motif `crowdsec`, il est stocké dans la même table de la base de données que tous les autres bannissements, et l'API le signale par `kind: "crowdsec_lease"`. Il n'y a ni magasin distinct à dimensionner ni changement de schéma. L'instance qui a bloqué la requête crée le bail, et le job `sync-bans`, exécuté chaque minute, l'apprend dans la base de données. Un bail n'est jamais restauré sur une instance après un redémarrage : la prochaine requête bloquée le crée de nouveau.

- **Quand un bail est créé :** uniquement lorsque BunkerWeb a lui-même bloqué la requête à cause d'une décision `ban` de l'API locale, avec `SECURITY_MODE` réglé sur `block` et une décision qui n'a pas expiré. Les rejets AppSec, les politiques d'échec et les autres remédiations, comme un captcha ou un défi, ne créent jamais de bail.
- **Combien de temps il dure :** le plus court entre `CROWDSEC_BAN_REFRESH` et la durée restante de la plus longue décision de bannissement active, avec un minimum d'une seconde. Quand le bail se termine, la requête suivante est de nouveau vérifiée auprès de CrowdSec, et un nouveau bail est créé si une décision s'applique toujours.
- **Les bannissements explicites l'emportent :** un bail ne remplace jamais un bannissement actif ajouté à la main, depuis l'interface web, depuis l'API, par Bad behavior ou par un autre plugin, et un bannissement de l'un de ces types est signalé avant un bail pour la même IP.
- **Fraîcheur :** lorsqu'une décision est retirée directement dans CrowdSec (avec `cscli`, dans la Console, par une actualisation de liste ou par une allowlist), l'IP est autorisée à passer au bout d'au plus la somme de `CROWDSEC_BAN_REFRESH`, du délai du cache CrowdSec (`CROWDSEC_UPDATE_FREQUENCY` en mode flux, `CROWDSEC_CACHE_EXPIRATION` en mode direct) et, lorsque Redis est activé, d'au plus 30 secondes pour les copies locales des autres instances. En mode flux, aucun nouveau bail n'est créé tant que la dernière synchronisation réussie date de plus de deux fois `CROWDSEC_UPDATE_FREQUENCY`.
- **Emplacements exclus :** tout `CROWDSEC_EXCLUDE_LOCATION` sur un service désactive les bannissements CrowdSec pour ce service, car un bannissement bloquerait aussi les chemins exclus. CrowdSec continue d'y vérifier chaque requête. Il en va de même lorsque le plugin exclut son propre emplacement de défi.
- **Portée :** en mode multisite, un bail s'applique uniquement au service dont la requête a été bloquée ; en mode mono-site, il s'applique globalement. Le serveur par défaut n'interroge jamais CrowdSec, il ne crée donc jamais de bail.
- **Négociation TLS :** indiquez `crowdsec` dans `BANS_TLS_DROP_REASONS` pour fermer la connexion d'une IP qui détient un bail dès le début de la négociation TLS au lieu de servir la page 403 (voir [Rejeter les bannis dès la négociation TLS](#bans-tls-drop)).

**Débannissement et CrowdSec.** Retirer un bannissement CrowdSec supprime aussi les décisions CrowdSec qui le fondent, car l'IP serait sinon bannie de nouveau à la prochaine vérification. L'interface web, l'API et `bwcli unban` suivent le même parcours :

- Il exige les identifiants de gestion (`CROWDSEC_MANAGEMENT_LOGIN` et `CROWDSEC_MANAGEMENT_PASSWORD`) pour chaque connexion où se trouve une décision sélectionnée. Avec l'API, il exige aussi la permission `crowdsec_delete` sur chaque connexion concernée, en plus de `ban_delete`.
- Vous devez confirmer la liste des décisions (IP ou plage, type, origine et scénario) avant qu'une décision CrowdSec soit supprimée. `bwcli unban` prend `-confirm` pour cela : sans lui, la commande se contente d'afficher la liste et ne change rien, ni dans CrowdSec ni dans BunkerWeb. La commande ne fonctionne que sur un hôte qui a accès à la base de données, en général l'hôte du scheduler. Ailleurs, utilisez l'interface web ou l'API.
- Si la connexion qui a vu le blocage est hors service ou a disparu, le débannissement est refusé. Le bail expire de lui-même dans le délai de `CROWDSEC_BAN_REFRESH`.
- Les décisions sont supprimées en premier. BunkerWeb demande ensuite à chaque connexion qui dessert l'IP de l'actualiser, retire le bail de chaque instance et de Redis, puis révoque l'enregistrement en base de données en dernier. Si une décision ne peut pas être supprimée, les autres décisions sélectionnées sont tout de même supprimées, mais les étapes restantes sont ignorées et le bail est conservé. Le résultat est signalé comme partiel et liste les décisions supprimées et celles qui ont échoué. L'IP reste bloquée tant que les décisions en échec ne sont pas supprimées. Réessayer est sans danger : une décision déjà disparue compte comme supprimée.
- Si une instance est hors service pendant le retrait du bail, le résultat est signalé comme partiel, mais l'enregistrement en base de données est révoqué, et le retrait est rejoué sur cette instance, grâce à l'identifiant du bail, quand elle revient.
- Si le bail est renouvelé, ou remplacé par un bannissement explicite, pendant le débannissement, rien n'est retiré et le résultat est signalé comme modifié. Réessayez.
- Les décisions issues de l'API centrale ou de listes (origines `CAPI` et `lists`) peuvent revenir à la prochaine actualisation. Créez une allowlist CrowdSec pour une exception permanente.
- Retirer une décision de plage affecte toute la plage. Les baux déjà créés pour d'autres IP de cette plage restent jusqu'à la fin de leur durée, au plus `CROWDSEC_BAN_REFRESH`.
- Seul le bail est retiré. Un bannissement explicite sur la même IP, quelle que soit sa portée, est une ligne distincte : il reste, et il est débanni séparément.

**Limites acceptées.**

- Un bail est construit à partir de la décision telle qu'elle était au moment où la requête a été bloquée : une décision retirée dans la même seconde peut donc encore produire un bail. Il dure au plus `CROWDSEC_BAN_REFRESH`, et jamais plus longtemps que ce qu'il restait à la décision à ce moment-là.
- Lorsque les données d'identification d'un bail (instance, connexion, portée du service) dépassent 1024 caractères une fois stockées, aucun bail n'est créé et la requête est refusée comme auparavant. Les détails conservés avec un bail se limitent aux dix premières décisions et à 4096 caractères stockés ; les détails facultatifs sont supprimés en premier, jamais les données d'identification.
- Sans Redis, chaque instance crée et conserve son propre bail. La page Bannissements affiche une seule fois un bail appliqué par plusieurs instances, et un débannissement le retire de chacune d'elles.
- Les tuiles de statistiques de la page Bannissements comptent les bannissements stockés dans la base de données. Un bail de moins d'une minute apparaît dans le tableau, depuis les instances, avant d'y être compté.

### Étape&nbsp;1 – Préparer CrowdSec à ingérer les journaux BunkerWeb

=== "Docker"
    **Fichier d'acquisition**

    Vous devrez exécuter une instance de CrowdSec et la configurer pour analyser les journaux de BunkerWeb. Utilisez la valeur dédiée `bunkerweb` pour le paramètre `type` dans votre fichier d'acquisition (en supposant que les journaux de BunkerWeb sont stockés tels quels sans données supplémentaires) :

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    Si la collection n'apparaît pas dans le conteneur CrowdSec, exécutez `docker exec -it <crowdsec-container> cscli hub update`, puis redémarrez ce conteneur (`docker restart <crowdsec-container>`) afin que les nouveaux artefacts soient disponibles. Remplacez `<crowdsec-container>` par le nom de votre conteneur CrowdSec.

    **Composant de sécurité applicative (*optionnel*)**

    CrowdSec fournit également un [Composant de sécurité applicative](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) qui peut être utilisé pour protéger votre application contre les attaques. Si vous souhaitez l'utiliser, vous devez créer un autre fichier d'acquisition pour le composant AppSec :

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs` (au pluriel) est une liste et s’ajoute : les configurations AppSec supplémentaires étendent `appsec-default` au lieu de le remplacer. La forme au singulier `appsec_config` n’accepte qu’un seul nom et ne peut pas être combinée avec la clé plurielle — utilisez la forme plurielle si vous comptez activer la détection de bots.

    **Syslog**

    Pour les intégrations basées sur des conteneurs, nous recommandons de rediriger les journaux du conteneur BunkerWeb vers un service syslog afin que CrowdSec puisse y accéder facilement. Voici un exemple de configuration pour syslog-ng qui stockera les journaux bruts provenant de BunkerWeb dans un fichier local `/var/log/bunkerweb.log` :

    ```syslog
    @version: 4.10

    source s_net {
        udp(
            ip("0.0.0.0")
        );
    };

    template t_imp {
        template("$MSG\n");
        template_escape(no);
    };

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    Voici le modèle docker-compose que vous pouvez utiliser (n'oubliez pas de mettre à jour la clé du bouncer) :

    ```yaml
    x-bw-env: &bw-env
      # Nous utilisons une ancre pour éviter de répéter les mêmes paramètres pour les deux services
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Assurez-vous de définir la bonne plage IP pour que le planificateur puisse envoyer la configuration à l'instance
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Your own secret, never a shared value: export BW_API_TOKEN="$(openssl rand -hex 32)" before starting the stack
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # N'oubliez pas de définir un mot de passe plus fort pour la base de données

    services:
      bunkerweb:
        # C'est le nom qui sera utilisé pour identifier l'instance dans le planificateur
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Pour le support QUIC / HTTP3
        environment:
          <<: *bw-env # Nous utilisons l'ancre pour éviter de répéter les mêmes paramètres pour tous les services
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # Envoyer les journaux à syslog
          options:
            syslog-address: "udp://10.20.30.254:514" # L'adresse IP du service syslog

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Assurez-vous de définir le nom correct de l'instance
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # C'est l'adresse de l'API du conteneur CrowdSec dans le même réseau
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # Commentez si vous ne voulez pas utiliser le composant AppSec
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # N'oubliez pas de définir une clé plus forte pour le bouncer
        volumes:
          - bw-storage:/data # Ceci est utilisé pour persister le cache et d'autres données comme les sauvegardes
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        volumes:
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction et appendonly : un broker qui évince ou redémarre ne doit pas perdre les jobs en file.
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-db:
        image: mariadb:11
        # Nous définissons la taille maximale des paquets autorisés pour éviter les problèmes avec les grosses requêtes
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # N'oubliez pas de définir un mot de passe plus fort pour la base de données
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # Utilisez la dernière version mais épinglez toujours la version pour une meilleure stabilité/sécurité
        volumes:
          - cs-data:/var/lib/crowdsec/data # Pour persister les données de CrowdSec
          - bw-logs:/var/log:ro # Les journaux de BunkerWeb à analyser par CrowdSec
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # Le fichier d'acquisition pour les journaux de BunkerWeb
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # Commentez si vous ne voulez pas utiliser le composant AppSec
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # N'oubliez pas de définir une clé plus forte pour le bouncer
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # Si vous ne voulez pas utiliser le composant AppSec, utilisez plutôt cette ligne
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Lier aux ports bas
          - NET_BROADCAST  # Envoyer des diffusions
          - NET_RAW  # Utiliser des sockets brutes
          - DAC_READ_SEARCH  # Lire les fichiers en contournant les autorisations
          - DAC_OVERRIDE  # Outrepasser les autorisations de fichiers
          - CHOWN  # Changer le propriétaire
          - SYSLOG  # Écrire dans les journaux système
        volumes:
          - bw-logs:/var/log/bunkerweb # C'est le volume utilisé pour stocker les journaux
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # C'est le fichier de configuration de syslog-ng
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      bw-logs:
      cs-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Assurez-vous de définir la bonne plage IP pour que le planificateur puisse envoyer la configuration à l'instance
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Linux"

    Vous devez installer CrowdSec et le configurer pour analyser les journaux de BunkerWeb. Suivez la [documentation officielle](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios).

    Pour permettre à CrowdSec d'analyser les journaux de BunkerWeb, ajoutez les lignes suivantes à votre fichier d'acquisition situé à `/etc/crowdsec/acquis.yaml` :

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    Mettez à jour le hub CrowdSec et installez la collection BunkerWeb :

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    Maintenant, ajoutez votre bouncer personnalisé à l'API CrowdSec en utilisant l'outil `cscli` :

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "Clé API"
        Conservez la clé générée par la commande `cscli` ; vous en aurez besoin plus tard.

    Ensuite, redémarrez le service CrowdSec :

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Composant de sécurité applicative (*optionnel*)**

    Si vous souhaitez utiliser le composant AppSec, vous devez créer un autre fichier d'acquisition pour celui-ci, situé à `/etc/crowdsec/acquis.d/appsec.yaml` :

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    Vous devrez également installer les collections du composant AppSec :

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    Enfin, redémarrez le service CrowdSec :

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Paramètres**

    Configurez le plugin en ajoutant les paramètres suivants à votre fichier de configuration BunkerWeb :

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<La clé fournie par cscli>
    # Commentez si vous ne voulez pas utiliser le composant AppSec
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    Enfin, rechargez le service BunkerWeb :

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"

    L'image Docker BunkerWeb All-In-One (AIO) est livrée avec CrowdSec entièrement intégré. Vous n'avez pas besoin de configurer une instance CrowdSec séparée ou de configurer manuellement les fichiers d'acquisition pour les journaux de BunkerWeb lorsque vous utilisez l'agent CrowdSec interne.

    Référez-vous à la [documentation d'intégration de l'image All-In-One (AIO)](integrations.md#crowdsec-integration).

### Étape&nbsp;2 – Configurer les paramètres de BunkerWeb

Appliquez les variables d’environnement suivantes (ou leurs équivalents via le scheduler) pour permettre à votre instance BunkerWeb de communiquer avec l’API locale CrowdSec. Au minimum, `USE_CROWDSEC`, `CROWDSEC_API` et `CROWDSEC_API_KEY` avec une clé valide générée via `cscli bouncers add` sont nécessaires.

Les paramètres de connexion sont `multisite` : une valeur sans préfixe s’applique à tous les services, et un préfixe de nom de serveur la remplace pour ce service. `CROWDSEC_CACHE_SIZE` et `CROWDSEC_METADATA_CACHE_SIZE` sont `global` ; définissez-les sans préfixe de serveur.

| Paramètre                   | Valeur par défaut      | Contexte  | Multiple | Description                                                                                                                                    |
| --------------------------- | ---------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | no       | **Activer CrowdSec :** Mettre à `yes` pour activer le bouncer CrowdSec.                                                                        |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | no       | **URL de l'API CrowdSec :** L'adresse du service de l'API locale de CrowdSec.                                                                  |
| `CROWDSEC_API_KEY`          |                        | multisite    | no       | **Clé API CrowdSec :** La clé API pour s'authentifier auprès de l'API CrowdSec, obtenue avec `cscli bouncers add`.                             |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **Vérification SSL de l'API CrowdSec :** Vérifie le certificat TLS de l'API locale CrowdSec lorsque `CROWDSEC_API` est une URL `https` (`yes` ou `no`). Laissez vide pour suivre `CROWDSEC_APPSEC_SSL_VERIFY`. Les requêtes de gestion (`CROWDSEC_MANAGEMENT_LOGIN`) le vérifient sauf si la valeur est `no`. Le certificat doit remonter à une autorité que BunkerWeb approuve.                                                                                                                                                                 |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **Authentification client TLS :** S'authentifie auprès de l'API locale avec un certificat client TLS (TLS mutuel) au lieu de la clé API. Nécessite un `CROWDSEC_API` en `https` ainsi que le certificat et la clé ci-dessous. AppSec utilise toujours la clé API.                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Priorité du certificat client :** Source du certificat client et de sa clé : `file` (chemins) ou `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Chemin du certificat client :** Certificat client PEM présenté à l'API locale (priorité `file`, lisible par le scheduler, qui le met en cache et le distribue).                                                                                                                                                                                                                                                                                 |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Données du certificat client :** Certificat client en base64 ou en PEM brut (priorité `data`).                                                                                                                                                                                                                                                                                                                                                  |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Chemin de la clé client :** Clé privée PEM correspondant au certificat (priorité `file`, lisible par le scheduler). La clé ne doit pas être chiffrée.                                                                                                                                                                                                                                                                                           |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Données de la clé client :** Clé privée cliente en base64 ou en PEM brut (priorité `data`).                                                                                                                                                                                                                                                                                                                                                     |
| `CROWDSEC_MODE`             | `live`                 | multisite    | no       | **Mode de fonctionnement :** Soit `live` (interroge l'API pour chaque requête) ou `stream` (met en cache périodiquement toutes les décisions). |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | no       | **Trafic interne :** Mettre à `yes` pour vérifier le trafic interne par rapport aux décisions de CrowdSec.                                     |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | no       | **Délai d'attente de la requête :** Délai d'attente en millisecondes pour les requêtes HTTP vers l'API locale de CrowdSec en mode live. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Délai d'attente des requêtes stream :** Délai d'attente des requêtes qui récupèrent les décisions auprès de l'API locale en mode stream. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre seul est en millisecondes.                                                                                                                                                                                                           |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | no       | **Emplacements exclus :** Liste d'emplacements (URI) séparés par des virgules à exclure des vérifications de CrowdSec.                         |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Scénarios contenant :** N'applique que les décisions dont le scénario contient l'une de ces sous-chaînes séparées par des virgules (ex. `http-,wordpress`). La correspondance est faite par l'API locale. Vide : toutes les décisions sont appliquées.                                                                                                                                                                                          |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Scénarios ne contenant pas :** Ignore les décisions dont le scénario contient l'une de ces sous-chaînes séparées par des virgules (ex. `ssh-bf`). Vide : aucune n'est ignorée.                                                                                                                                                                                                                                                                  |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | no       | **Taille du cache des décisions :** Mémoire partagée entre services ; deux instantanés en mode stream. Mégaoctets entiers positifs (`m`/`M`), minimum `1m`. Un redimensionnement vide la zone ; les décisions connues sont restaurées jusqu’à réconciliation. Les IP inconnues interrogent LAPI et sont autorisées en cas de panne.                                                                                                               |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | no       | **Taille du cache des métadonnées :** Mémoire partagée distincte pour les métadonnées facultatives des rapports de tous les services. Nombre entier positif de mégaoctets (`m`/`M`), minimum `1m`. Le redimensionnement au rechargement efface ces métadonnées.                                                                                                                                                                                   |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | no       | **Expiration du cache :** Le temps d'expiration du cache en secondes pour les décisions IP en mode live. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | no       | **Fréquence de mise à jour :** À quelle fréquence (en secondes) récupérer les décisions nouvelles/expirées de l'API CrowdSec en mode stream. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | no       | **Renouvellement des bannissements CrowdSec:** Transforme les blocages CrowdSec en bannissements BunkerWeb courts, renouvelés tant que la décision CrowdSec dure. La valeur est la durée maximale d'un bannissement avant de redemander à CrowdSec. 0 désactive la fonction. Un service avec `CROWDSEC_EXCLUDE_LOCATION` ne reçoit jamais de bannissement CrowdSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Métriques d'usage :** Envoie des métriques d'usage (requêtes vérifiées et bloquées, décisions actives, version du bouncer et système d'exploitation) à l'API CrowdSec toutes les 15 minutes, pour qu'elles apparaissent dans `cscli metrics`. Mettre à `no` pour ne rien envoyer.                                                                                                                                                               |

!!! info "Comment `CROWDSEC_EXCLUDE_LOCATION` compare"
    Chaque entrée séparée par une virgule exclut l’URI elle-même **et tout ce qui se trouve en dessous** : `/health` ignore `/health` et `/health/live`, mais pas `/healthcheck` — un séparateur est toujours exigé avant le reste du chemin. L’exclusion est totale : une requête exclue n’atteint ni la Local API ni le composant AppSec, n’excluez donc pas un chemin que vous voulez continuer à inspecter. En particulier, n’excluez jamais `/crowdsec-internal` : la détection de bots y sert les ressources de son défi et l’exclure le désactive silencieusement.

#### Paramètres du composant de sécurité applicative

| Paramètre                         | Valeur par défaut | Contexte | Multiple | Description                                                                                                                      |
| --------------------------------- | ----------------- | -------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_APPSEC_URL`             |                   | multisite   | no       | **URL AppSec :** L'URL du composant de sécurité applicative de CrowdSec. Laisser vide pour désactiver AppSec.                    |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough`     | multisite   | no       | **Action en cas d'échec :** Action à entreprendre lorsque AppSec renvoie une erreur. Peut être `passthrough` ou `deny`.          |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`           | multisite | no       | **Délai de connexion :** Le délai d'attente en millisecondes pour se connecter au composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`           | multisite | no       | **Délai d'envoi :** Le délai d'attente en millisecondes pour envoyer des données au composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`           | multisite | no       | **Délai de traitement :** Le délai d'attente en millisecondes pour traiter la requête dans le composant AppSec. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en millisecondes. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`              | multisite   | no       | **Toujours envoyer :** Mettre à `yes` pour toujours envoyer les requêtes à AppSec, même s'il y a une décision au niveau de l'IP. |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`              | multisite | no       | **Rejeter un corps illisible :** Mettre à `yes` pour refuser une requête dont le corps ne peut pas être lu (gRPC, ou HTTP/2+ sans `Content-Length` avec lua-nginx-module 0.10.26) au lieu de l'envoyer à AppSec sans corps. |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`              | multisite   | no       | **Vérification SSL :** Mettre à `yes` pour vérifier le certificat SSL du composant AppSec.                                       |

!!! info "À propos des modes de fonctionnement"
    - Le **mode Live** interroge l'API CrowdSec pour chaque requête entrante, offrant une protection en temps réel au prix d'une latence plus élevée.
    - Le **mode Stream** télécharge un instantané initial, puis interroge les décisions nouvelles et supprimées pour actualiser son cache local, réduisant la latence avec un léger retard dans l'application des nouvelles décisions.

#### TLS mutuel et filtres de décisions

- **TLS vers l'API locale :** `CROWDSEC_API_SSL_VERIFY` vérifie le certificat d'un `CROWDSEC_API` en `https` auprès des autorités que BunkerWeb approuve. Vide par défaut, il suit `CROWDSEC_APPSEC_SSL_VERIFY` (défaut `no`). Les requêtes de gestion (`CROWDSEC_MANAGEMENT_LOGIN`) le vérifient sauf si la valeur est `no`. Mettez `yes` ou `no` pour décider pour l'API locale seule ; `no` convient à une API locale à certificat auto-signé.
- **Certificat client :** avec `CROWDSEC_API_TLS_AUTH=yes`, le bouncer présente un certificat client à l'API locale au lieu de la clé API. Fournissez le certificat et sa clé non chiffrée sous forme de fichiers lisibles par le scheduler (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) ou de données base64/PEM (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`) ; `CROWDSEC_API_TLS_CERT_PRIORITY` choisit la paire utilisée. Le scheduler vérifie que les deux vont ensemble et les met en cache pour les instances. Si la paire est absente ou invalide, l'erreur est journalisée et les requêtes vers l'API locale de ce service échouent comme face à une API locale injoignable, tandis qu'AppSec continue de contrôler : il ne retombe jamais sur la clé API. Modifier un paramètre CrowdSec régénère la copie en cache. Le composant AppSec continue d'utiliser la clé API.
- **Filtres de scénarios :** `CROWDSEC_SCENARIOS_CONTAINING` et `CROWDSEC_SCENARIOS_NOT_CONTAINING` limitent les décisions récupérées (mode stream) ou demandées (mode live) à celles dont le scénario contient, ou ne contient pas, l'une des sous-chaînes séparées par des virgules. Les deux sont vides par défaut : toutes les décisions sont appliquées. La Local API conserve une position de stream par clé et par adresse : des services qui partagent une clé mais utilisent des filtres différents téléchargent toutes les décisions à chaque synchronisation. Donnez à chaque jeu de filtres sa propre `CROWDSEC_API_KEY` pour garder des synchronisations incrémentales.

#### Points de terminaison par service

Comme les points de terminaison sont `multisite`, des services sur la même instance peuvent utiliser des composants CrowdSec différents, ou seulement certains d'entre eux. Les deux fonctionnalités sont indépendantes :

- Les **recherches de décisions** sont actives quand `CROWDSEC_API` est défini. Mettez-le à une chaîne vide pour qu'un service ignore entièrement la Local API.
- L'**inspection AppSec** est active quand `CROWDSEC_APPSEC_URL` est défini. Mettez-le à une chaîne vide pour qu'un service ignore l'inspection approfondie des requêtes.

Un service avec `USE_CROWDSEC` à `yes` et les deux URL vides ne vérifie rien, et l'instance journalise qu'aucun des deux points de terminaison n'est défini.

!!! warning "Un seul cache de décisions par instance"
    Les décisions mises en cache vivent dans une unique zone de mémoire partagée pour toute l'instance, indexée par la Local API dont elles proviennent. Les services pointant vers la même `CROWDSEC_API` réutilisent les décisions mises en cache les uns des autres, ce qui garde la recherche peu coûteuse. Les services pointant vers des Local API différentes ne voient jamais les décisions les uns des autres. Le dimensionnement de cette zone se fait à l'échelle de l'instance, donc une flotte avec de nombreuses Local API distinctes et de grandes listes de décisions partage un seul budget.

!!! info "Une clé de bouncer par Local API"
    `CROWDSEC_API_KEY` est résolue par service comme tout autre paramètre. Quand des services ciblent des Local API différentes, donnez à chacun la clé enregistrée avec `cscli bouncers add` sur son propre hôte CrowdSec, sinon les recherches sont rejetées comme non authentifiées.

### Détection de bots (CrowdSec 1.8+)

CrowdSec 1.8 ajoute la détection de bots au composant AppSec. Plutôt que de bannir directement un client suspect, le composant AppSec peut répondre par un **défi** : une page autonome qui prend l’empreinte du navigateur et lui fait résoudre une preuve de travail, dont le résultat est ensuite noté côté CrowdSec. BunkerWeb sert cette page exactement telle que CrowdSec l’a produite — même statut, mêmes en-têtes, même cookie, sur l’URI d’origine — et ne transmet jamais la requête à votre application. Un client qui échoue reste refusé par la page de bannissement propre à BunkerWeb : l’expérience de blocage ne change donc pas.

La détection de bots **n’est pas activée par défaut** : le bouncer relaie un défi dès que le moteur en émet un, mais le moteur n’en émet un qu’une fois la collection installée et sa configuration chargée.

**L’activer sur un moteur CrowdSec autonome**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

Ajoutez ensuite les configurations installées au fichier d’acquisition AppSec, à côté d’`appsec-default` :

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

Redémarrez CrowdSec, puis confirmez les rejets avec `cscli alerts list --kind bot-detection`.

Trois lots prêts à l’emploi fixent le seuil de rejet : `crowdsecurity/appsec-bot-challenge` rejette à partir d’un score de 75, `crowdsecurity/appsec-bot-challenge-strict` à partir de 45 et `crowdsecurity/appsec-bot-challenge-permissive` à partir de 100. Installez celui que vous voulez : ce sont des alternatives, pas des couches.

**L’activer sur l’image All-In-One**

Définissez `CROWDSEC_EXTRA_COLLECTIONS` sur le conteneur et redémarrez-le ; le point d’entrée installe la collection et ajoute ses configurations au fichier d’acquisition AppSec à votre place :

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

L'entrypoint dérive également un `master_secret` stable lors de la première activation de la détection de bots et le conserve sous `/var/lib/bunkerweb`. Sans cette persistance, CrowdSec génère un secret à chaque redémarrage et invalide les cookies des défis en cours. Montez un volume persistant sur `/data` pour conserver ce secret et l'identité de l'instance lors d'une recréation.

!!! warning "Les clients défiés ont besoin de JavaScript et des cookies"
    La page du défi exécute un script et enregistre son résultat dans un cookie. Tout client légitime qui n’a ni l’un ni l’autre — consommateurs d’API, sondes de supervision, lecteurs de flux, la plupart des outils en ligne de commande — ne peut pas le résoudre et sera défié en boucle. Excluez-les ou autorisez-les **côté CrowdSec** (le lot fournit des exclusions pour les moteurs de recherche, la supervision, les flux, les fichiers statiques et les chemins d’API), et non avec `CROWDSEC_EXCLUDE_LOCATION`, qui coupe toute vérification CrowdSec sur ce chemin et pas seulement le défi.

!!! warning "L’hôte CrowdSec a besoin de mémoire exécutable"
    Le défi est obfusqué côté serveur par un runtime WebAssembly que CrowdSec n’exécute qu’en mode compilateur — il n’existe pas de repli interprété. L’**hôte qui fait tourner CrowdSec** a donc besoin de SSE4.1 sur amd64 (arm64 n’a pas cette exigence) et d’un noyau autorisant une zone mémoire inscriptible à devenir exécutable. Sur un hôte durci en W^X, ou sous une politique seccomp ou SELinux restrictive, CrowdSec journalise `failed to create wasm runtime in compiler mode` ou `the kernel likely denied an executable memory mapping` au démarrage et la détection de bots reste inactive. C’est une exigence de l’hôte du moteur, pas des navigateurs de vos visiteurs.

!!! tip "Conservez la Content-Security-Policy de la page de défi"
    CrowdSec attache toujours une Content-Security-Policy à la page de défi, et la page en a besoin pour s’exécuter. BunkerWeb la conserve parce que `Content-Security-Policy` figure dans la valeur par défaut de `KEEP_UPSTREAM_HEADERS`. Deux réglages contournent cette liste et casseraient le défi : un `CUSTOM_HEADER` qui définit lui-même `Content-Security-Policy`, et son inscription dans `REMOVE_HEADERS`. Si vous utilisez l’un des deux, l’instance journalise un avertissement au démarrage en nommant le réglage.

**Lire le verdict de CrowdSec dans la page Rapports**

Chaque remédiation CrowdSec est enregistrée comme un rapport, et le rapport nomme désormais le verdict au lieu de se contenter de `crowdsec`. La page **Rapports** le lit comme une phrase — *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* — et le détail du rapport conserve dessous les champs bruts : `source` (`appsec` ou `lapi`), `action` (`ban`, `captcha` ou `challenge`), `http_status` (le statut que la remédiation a *déclaré*, pas toujours celui qui est servi : un ban LAPI n’en porte aucun, et un ban AppSec déclare 403 alors que BunkerWeb répond avec `DENY_HTTP_STATUS`), ainsi que `scenario`, `origin` et `duration` lorsque la décision vient de l’API locale.

Un défi servi répond avec un 200 et non avec un code de blocage, et le filtre des rapports conserve les lignes 4xx, `detect` et stream : sur son seul statut, le défi serait donc écarté. Le filtre conserve désormais une remédiation CrowdSec sur son **motif**, quel que soit le statut sur lequel elle s’est terminée, si bien que le défi est affiché. Avec `SECURITY_MODE=detect`, rien n’est servi et le verdict nomme la remédiation qui *aurait* été appliquée, invisible autrement : les lignes d’alerte du bouncer ne sont émises que sur les chemins qui produisent une réponse.

!!! info "Le scénario n’est présent que sur une décision fraîche"
    Une décision de l’API locale ne transporte son scénario que lors d’une requête en direct. Une fois la remédiation mise en cache, le cache ne conserve que la remédiation, si bien que les requêtes suivantes du même client rapportent l’action sans scénario. Les verdicts AppSec n’en portent jamais : ils ne proviennent pas d’une décision.

### Remédiation captcha (rendue par l’antibot de BunkerWeb)

Une décision CrowdSec de type `captcha` veut dire *prouve que tu es humain*, pas *va-t’en*. BunkerWeb y répond avec son **propre challenge antibot** plutôt qu’avec la page captcha de CrowdSec : une seule apparence pour tous les challenges servis par votre site, pas de second jeu de clés captcha à gérer, et les fournisseurs que CrowdSec ne propose pas — `javascript`, `cookie`, `mcaptcha`, `capjs` — deviennent disponibles pour une décision CrowdSec aussi.

| Paramètre                   | Défaut    | Contexte  | Multiple | Description                                                                                                                            |
| --------------------------- | --------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | non      | **Challenge captcha :** quel challenge antibot afficher lorsque CrowdSec demande un captcha. Mettre `no` pour ignorer les décisions captcha. |

Il accepte les mêmes valeurs que `USE_ANTIBOT` : `cookie`, `javascript`, `captcha`, `recaptcha`, `hcaptcha`, `turnstile`, `mcaptcha`, `capjs`. Les fournisseurs tiers lisent leurs clés dans les réglages `ANTIBOT_*` de l’antibot : il n’y a rien à configurer deux fois.

!!! warning "L’antibot doit être activé sur le service"
    La page de challenge n’existe que sur un service dont `USE_ANTIBOT` vaut autre chose que `no` (ou qui a une règle de challenge de workflow). Sur un service sans cela, une décision `captcha` est **bannie** au lieu d’être challengée, et l’instance journalise une ligne nommant les deux réglages. `USE_ANTIBOT: "cookie"` est la façon la moins coûteuse de l’activer : un visiteur ordinaire passe en un aller-retour, tandis qu’un client signalé par CrowdSec se voit présenter le challenge de `CROWDSEC_CAPTCHA_PROVIDER`.

!!! warning "Cela change le comportement lors de la mise à jour"
    Jusqu’ici BunkerWeb ne réagissait qu’aux décisions `ban` : une décision `captcha` de votre Local API n’était jamais récupérée et n’avait aucun effet. Elle est désormais récupérée, mise en cache et honorée, et rend le challenge décrit ci-dessus. Pour conserver le comportement précédent, mettez `CROWDSEC_CAPTCHA_PROVIDER: "no"` : les décisions captcha sont alors ignorées exactement comme avant. Notez que le filtre élargi est `BOUNCING_ON_TYPE=all` et non un couple `ban`+`captcha` — le bouncer n’accepte qu’une seule valeur —, si bien qu’une décision de **tout autre** type émis par vos profils CrowdSec est désormais honorée elle aussi et, inconnue du bouncer, appliquée comme un bannissement. Et l’option de retrait ne rétablit le comportement précédent **complètement que si tous les services partageant la même Local API CrowdSec la positionnent** : le cache de décisions est partitionné par Local API, pas par service (`cache_partition.lua`), si bien qu’un service voisin resté au défaut met la décision captcha en cache et que le service qui se retire la relit et bannit dessus.

!!! tip "`cookie` ne prouve rien ici"
    Le fournisseur `cookie` se résout tout seul, sans rien demander au visiteur. C’est une valeur peu coûteuse et sensée pour `USE_ANTIBOT`, mais en tant que `CROWDSEC_CAPTCHA_PROVIDER` il coûte deux redirections et accorde un laissez-passer valable toute la session face à une décision qui veut dire *prouve que tu es humain*. Préférez `captcha`, `javascript` ou `capjs`.

!!! info "CrowdSec n’apprend jamais que le captcha a été résolu"
    Le challenge est résolu face à BunkerWeb, pas face au moteur : `cscli metrics` ne compte donc aucun captcha, `CAPTCHA_EXPIRATION` ne s’applique pas, et un autre bouncer sur la même Local API continuera de challenger le même client. Ce qui retient la réponse, c’est la session BunkerWeb du visiteur : une fois résolu, ce navigateur n’est plus challengé pendant toute la durée de sa session — y compris si une **nouvelle** décision captcha arrive entre-temps pour la même adresse. Tout client sans cette session (un autre navigateur, un autre appareil, un stockage de cookies vidé) est challengé normalement.

### Confier le verdict à un workflow de sécurité

Un verdict CrowdSec peut être traité par vos propres **workflows de sécurité** plutôt que par la remédiation de CrowdSec : une règle portant une condition *verdict CrowdSec* peut défier, rediriger ou bloquer une requête signalée selon vos propres termes.

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                    |
| ----------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`   | multisite | non      | **Laisser les workflows de sécurité décider :** confier le verdict aux workflows attachés à ce service au lieu de l'appliquer ici. |

La condition lit deux faits : la **source** du verdict (`appsec` ou `lapi`) et la **remédiation** demandée par CrowdSec (`ban` ou `captcha` ; un `challenge` est servi par CrowdSec lui-même avant l'exécution des workflows, il n'est donc pas proposé). Une requête que CrowdSec n'a pas jugée laisse la condition indécise, ce qui ne correspond jamais ; une requête que CrowdSec a jugée sans rien lui reprocher la rend fausse.

!!! warning "Rien n'est ouvert par défaut"
    Avec `no` — la valeur par défaut — CrowdSec applique son verdict lui-même, exactement comme avant. Avec `yes`, le verdict est appliqué tel quel dès qu'aucune règle de workflow ne correspond, et l'instance journalise une ligne nommant les deux paramètres lorsque le service n'a aucun workflow attaché.

!!! info "Trois réponses viennent toujours de BunkerWeb pendant que le verdict attend"
    Le préflight CORS (`204`), `/robots.txt` et `/security.txt` sont générés par BunkerWeb avant l'exécution des workflows : un client signalé peut donc encore les recevoir. Aucune n'atteint votre application, et toute requête qui l'atteindrait passe d'abord par l'échelle de workflows.

### Exemples de configurations

=== "Configuration de base"

    C'est une configuration simple pour lorsque CrowdSec s'exécute sur le même hôte :

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "Configuration avancée avec AppSec"

    Une configuration plus complète incluant le composant de sécurité applicative :

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # Configuration AppSec
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "Configuration par service"

    AppSec sur chaque service public, recherches de décisions sur un sous-ensemble seulement, et un service entièrement exclu. Les valeurs sans préfixe forment la base commune à toute la flotte, et chaque service ne surcharge que ce qui diffère :

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Base pour chaque service
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # Pas de recherche de décision sauf si un service la demande
    CROWDSEC_API_KEY: ""

    # app1 ajoute la recherche de décision via la Local API en plus d'AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 ne garde qu'AppSec, en héritant de la base CROWDSEC_API vide

    # intranet n'est pas vérifié du tout
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    Un service peut aussi pointer vers un hôte CrowdSec complètement différent, avec sa propre clé de bouncer :

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Étape&nbsp;3 – Valider l’intégration

- Dans les journaux du planificateur, recherchez les entrées `CrowdSec configuration successfully generated` et `CrowdSec bouncer denied request` afin de vérifier que le plugin est actif.
- Côté CrowdSec, surveillez `cscli metrics show` ou la console CrowdSec pour vous assurer que les décisions BunkerWeb apparaissent comme prévu.
- Dans l’interface BunkerWeb, ouvrez la page du plugin CrowdSec pour voir l’état de l’intégration.
