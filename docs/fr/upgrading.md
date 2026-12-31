# Mise à niveau

!!! warning "Recréer le conteneur de l'interface sans `/data` persistant fait perdre la 2FA"
    `docker compose down` puis `up` remplace le système de fichiers du conteneur `bw-ui`, et c'est là que vivent les clés qui déchiffrent chaque secret TOTP stocké. Sans volume monté sur `/data`, l'enrôlement administrateur est perdu et chaque utilisateur doit se réenrôler. Vérifiez **avant** la mise à niveau que votre service `bw-ui` en possède un — voir [La 2FA disparaît après une recréation du conteneur](web-ui.md).

## Mise à niveau à partir de la version 1.6.X

!!! info "Quelles bases 1.6 peuvent être mises à niveau"

    Une base écrite par la 1.6.16, l'une de ses versions candidates (1.6.16~rc1 à 1.6.16~rc4), la 1.6.17~rc1, la 1.6.17~rc2, la 1.6.17, les versions 1.6.18~rc1 à 1.6.18~rc5, la 1.6.18, la 1.6.19~rc1, la 1.6.19~rc2, la 1.6.19, la 1.6.20 ou la 1.6.21~rc1 passe en 1.7 comme n'importe quelle base 1.6 : la chaîne de migration contient chacune de ces révisions, et les migrations s'exécutent au premier démarrage. La 1.6.20 est la dernière version stable depuis laquelle mettre à niveau.

### Changements majeurs {#breaking-changes}

!!! warning "`REDIS_SSL_VERIFY` vaut désormais `yes` par défaut"

    Le client Redis/Valkey acceptait **n'importe quel** certificat lorsque `REDIS_SSL` était activé : la valeur par défaut documentée pour `REDIS_SSL_VERIFY` était `yes`, mais la valeur par défaut livrée était `no`, si bien que le TLS était négocié sans jamais vérifier le serveur. Le code correspond désormais à la documentation.

    Cela ne vous concerne que si **toutes** ces conditions sont réunies : `REDIS_SSL: "yes"`, le serveur Redis ou Valkey présente un certificat auto-signé ou non fiable, et vous n'avez jamais défini `REDIS_SSL_VERIFY` explicitement. Dans ce cas, la connexion échoue après la mise à niveau.

    Faites confiance à l'autorité de certification du serveur, ou rétablissez explicitement le comportement précédent :

    ```yaml
    REDIS_SSL_VERIFY: "no"
    ```

!!! warning "`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` fonctionne désormais comme documenté"

    En 1.6, ce paramètre était appliqué à l’envers ; les opérateurs qui avaient défini `no` pour activer le contrôle de la Public Suffix List doivent définir `yes` (la valeur par défaut). Avec la valeur par défaut `yes`, le contrôle s’exécute désormais réellement : un certificat dont le nom est lui-même un suffixe public n’est donc plus demandé.

!!! warning "Le broker de jobs est désormais une instance distincte du datastore de la WAF"

    BunkerWeb utilise Redis/Valkey pour deux tâches sans rapport, qui exigent des réglages contradictoires :

    | Rôle | Réglage | Pourquoi |
    |------|---------|-----|
    | **Broker de jobs** (`CELERY_BROKER_URL`) | `maxmemory-policy noeviction` | Il détient les baux de correction qui empêchent deux workers de pousser des configurations en même temps. Ce sont des clés *avec* TTL, donc toute politique `volatile-*` peut les supprimer en plein vol. |
    | **Datastore du WAF** (`USE_REDIS` / `REDIS_*`) | `maxmemory-policy volatile-lru` *(recommandé)* | Plafonnez sa mémoire et autorisez l’éviction : perdre des compteurs transitoires coûte moins que refuser les écritures. Un Redis sans plafond ne fait aucune éviction et convient aussi ; le broker ne doit toutefois pas utiliser une politique d’éviction. |

    `maxmemory-policy` est un réglage par serveur, jamais par base de données, donc une seule instance
    ne peut assumer les deux rôles — pointer les deux rôles vers des numéros de base de données
    différents sur le même serveur ne les sépare pas. Les stacks multiconteneurs exécutent un
    `bw-jobs-broker` dédié ; l'image AIO supervise un broker séparé sur sa boucle locale au port
    `6380`, et l'installeur Linux peut provisionner `bunkerweb-broker` à partir du port `6380`.

    **Si vous mettez à niveau avec l'installeur, c'est géré pour vous.** Il provisionne le broker,
    écrit `CELERY_BROKER_URL` dans `/etc/bunkerweb/variables.env` et laisse intact un Redis de la
    distribution non modifié (sans `maxmemory` défini, rien n'est jamais évincé, donc il n'a jamais
    été cassé).

    **Si vous mettez à niveau avec `apt`/`dnf` classique et que vous avez défini un mot de passe Redis
    à la main**, vous êtes concerné et les jobs en arrière-plan échouent déjà — silencieusement. Le
    worker et l'API utilisent par défaut un `redis://127.0.0.1:6379/0` non authentifié, donc un
    serveur protégé par mot de passe répond `NOAUTH` : `POST /jobs/dispatch` renvoie 502 et le worker
    reste `active` sans rien consommer. Dans cet état, aucun renouvellement de certificat, aucune
    actualisation de liste de blocage et aucune sauvegarde n'ont lieu. Vérifiez-le avec :

    ```bash
    journalctl -u bunkerweb-worker | grep -i 'NOAUTH\|AuthenticationError'
    ```

    **Vérifiez qu'il s'agit d'un broker de jobs dédié, sans éviction, avant de corriger l'authentification.**
    Si le port `6379` dessert un stockage WAF avec éviction, provisionnez un broker séparé avec
    l'[installeur Linux](integrations.md#script-dinstallation-facile) ou configurez-le vous-même avec
    `maxmemory-policy noeviction`. Utilisez son adresse et son port réels. L'exemple sur `6379`
    ci-dessous concerne uniquement un Redis de distribution dédié aux jobs : ajouter un mot de
    passe à un stockage avec éviction ne le transforme pas en broker sûr.

    Donnez ensuite au broker ses propres identifiants dans `/etc/bunkerweb/variables.env` —
    une seule écriture couvre les deux composants, car le worker et l'API lisent tous deux ce fichier
    avant le leur :

    ```bash
    CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0
    ```

    ```bash
    systemctl restart bunkerweb-worker bunkerweb-api
    ```

    Le TLS est pris en charge via le schéma `rediss://`. **Définissez `ssl_cert_reqs` explicitement**
    — une URL `rediss://` nue négocie le TLS sans vérifier le certificat du serveur :

    ```bash
    CELERY_BROKER_URL=rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required
    ```

!!! warning "Le worker Celery n'était pas activé sur certaines installations"

    `bunkerweb-worker` et `bunkerweb-worker-heavy` exécutent chaque job envoyé par le scheduler, sur
    les files `default` et `heavy` respectivement — voir
    [Isolation des files de workers](concepts.md#worker-queue-isolation). Sur les installations où
    l'installeur différait le démarrage des services — `--redis`, une base de données externe,
    CrowdSec, des résolveurs DNS personnalisés, et toute installation `--manager` — ils n'étaient
    jamais activés, si bien que la stack démarrait saine sans exécuter le moindre job en arrière-plan.
    L'installeur active désormais les deux unités aux côtés du scheduler sur ces chemins, et les deux
    doivent être redémarrées après une mise à niveau qui touche leur configuration. Vérifiez après la
    mise à niveau :

    ```bash
    systemctl is-enabled bunkerweb-worker bunkerweb-worker-heavy
    systemctl is-active bunkerweb-worker bunkerweb-worker-heavy
    ```

Si l'une des deux est absente ou inactive, consultez [Les jobs ne s'exécutent jamais](troubleshooting.md#background-jobs), également applicable aux conteneurs.

!!! warning "Docker, autoconf et Kubernetes nécessitent trois composants supplémentaires"

    Une stack 1.6 contient `bunkerweb` et `bw-scheduler`. En 1.7, ajoutez l'**API**, le **Worker** et le **broker de jobs** : `bw-api`, `bw-worker`, `bw-jobs-broker` dans Compose ; `bunkerweb-api`, `bunkerweb-worker`, `bunkerweb-jobs-broker` dans Kubernetes. Le Worker exécute les jobs auparavant lancés dans le Scheduler. Chaque composant BunkerWeb reçoit `API_URL`, `API_TOKEN`, `CELERY_BROKER_URL`, et l'instance reçoit un volume `bw-instance-data` monté sur `/data`.

    Changer uniquement les tags laisse une stack saine qui n'exécute **aucun job** : ni renouvellement de certificat, ni actualisation des listes, ni sauvegarde. Redéployez depuis les références [Docker](integrations.md#docker), [autoconf](integrations.md#docker-autoconf), [Kubernetes](integrations.md#kubernetes) ou [Swarm](integrations.md#swarm), disponibles dans [`misc/integrations`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations), avec une variante par moteur de base de données.

    **L'image All-In-One contient déjà ces composants** : elle supervise API et Worker dans le même conteneur, avec un Redis dédié aux jobs. Remplacez simplement le conteneur en conservant `/data`.

!!! danger "Les espaces, `;`, `{` et `}` dans une location sont refusés, avec repli sur `/`"

    `REVERSE_PROXY_URL`, `GRPC_URL` et `REDIRECT_FROM` acceptaient toute valeur jusqu'à la 1.6.14 ; la 1.6.15 et les suivantes refusent déjà les mêmes valeurs. Ils refusent les caractères permettant de sortir du bloc `location`. Un préfixe `~ `, `~* `, `^~ ` ou `= ` reste accepté comme modificateur NGINX, avec cette seule espace autorisée. Tout autre blanc, même final, et tout `;`, `{` ou `}` est interdit.

    Une valeur refusée ne bloque pas le rendu : BunkerWeb journalise un avertissement (`Ignoring variable REVERSE_PROXY_URL_1 : ...`) et conserve la valeur par défaut `/` commune aux trois paramètres. La règle se déplace donc à la racine du site. Le cas courant est un quantificateur regex tel que `^/v[0-9]{1,3}/`.

    Recherchez ces valeurs avant la mise à niveau dans Compose, `variables.env`, les labels ou les annotations Kubernetes :

    ```bash
    grep -rInE '(REVERSE_PROXY_URL|GRPC_URL|REDIRECT_FROM)[A-Z_0-9]*[:=].*[;{}]' .
    ```

    Cette commande trouve `;`, `{` et `}`. Vérifiez visuellement les valeurs contenant des espaces : seule celle qui suit un modificateur initial `~`, `~*`, `^~` ou `=` est permise.

    Cette recherche ne couvre pas les valeurs enregistrées en base par l'UI ou l'API. Elles ne sont revalidées ni au rendu ni lorsqu'un autre paramètre change : elles continuent donc de fonctionner après la mise à niveau **sans avertissement**. Ensuite :

    - **Les corps JSON sont validés en entier.** `POST`/`PATCH /services` et `PATCH /global_settings` vérifient chaque clé envoyée, même inchangée. Renvoyer une valeur invalide lue en base entraîne `400` avec le nom de la clé. Ces routes attendent des clés non préfixées : `REVERSE_PROXY_URL_1`, pas `www.example.com_REVERSE_PROXY_URL_1`. Avec `MULTISITE=no`, ces paramètres sont globaux et passent par `PATCH /global_settings`.
    - **Les enregistrements de configuration complète ignorent les valeurs inchangées**, après comparaison avec la base : pages services et paramètres globaux de l'UI, autoconf, réconciliation du Scheduler et `PUT /global_settings/config`. Ouvrir puis enregistrer une page service sans modifier ce champ ne révèle donc pas le problème. En revanche, autoconf et Configurator relisent entièrement les labels et `variables.env` : une valeur invalide provenant de ces sources est écartée et revient à la valeur par défaut, avec une ligne de journal.
    - **Lorsque vous modifiez ce champ dans l'UI**, celle-ci rétablit sa valeur enregistrée, affiche `Variable <key> is not valid.`, sauvegarde les autres paramètres et affiche désormais, pour l'enregistrement lui-même, un message orange indiquant le nombre de valeurs refusées, à la place d'une confirmation de succès inconditionnelle.

    Inspectez donc manuellement `REVERSE_PROXY_URL`, `GRPC_URL` et `REDIRECT_FROM` sur les services gérés par l'UI.

!!! warning "`GET /bans` lit désormais la base de données"

    Les bannissements persistent en base en 1.7 et survivent aux redémarrages. `GET /bans` renvoie cette liste durable. L'ancien résultat, les bannissements actuellement appliqués dans la mémoire de chaque instance, est désormais disponible via `GET /bans/instances`. Une automatisation 1.6 utilisant `GET /bans` ne reçoit aucune erreur, mais le sens du résultat change : adaptez explicitement son endpoint.

!!! info "`HTTP_PORT` et `HTTPS_PORT` deviennent des paramètres par service"

    Leur contexte passe de `global` à `multisite` : `www.example.com_HTTPS_PORT=9443` est désormais accepté. Les configurations existantes gardent le même rendu : une valeur globale reste la valeur par défaut des services. Une liste déclarée sur un service **remplace** la liste globale pour ce service, sans s'y ajouter.

!!! warning "Swarm : `NAMESPACES` filtre désormais aussi les configurations personnalisées"

    Avant 1.7, `NAMESPACES` filtrait le flux d'événements du contrôleur Swarm et sa découverte de
    services, mais **pas** sa découverte de configurations : un objet `docker config` global était
    collecté par chaque autoconf du daemon, quel que soit son namespace. 1.7 applique désormais le
    filtre aux configurations aussi, ce que l'intégration Docker a toujours fait. Si vous définissez
    `NAMESPACES` et que vos objets de configuration ne portent pas le label `bunkerweb.NAMESPACE`,
    ces configurations **cessent d'être appliquées après la mise à niveau, sans aucune erreur** —
    un snippet personnalisé contenant un bloc allow/deny disparaît simplement de la configuration
    générée.

    Étiquetez chaque objet de configuration que vous attendez voir appliqué. Les configurations
    Swarm sont immuables — `docker config` n'a pas de verbe `update` — chacune doit donc être
    recréée sous un nouveau nom et réassociée avec `docker service update --config-rm/--config-add`.
    Repérez les objets concernés avant la mise à niveau avec :

    ```bash
    docker config ls -q | xargs -r docker config inspect --format '{{.Spec.Name}} {{.Spec.Labels}}'
    ```

!!! info "Docker Swarm est de nouveau pris en charge dans 1.7"

    L'intégration Swarm avait été marquée comme dépréciée dans 1.6 ; elle est de nouveau prise en
    charge dans 1.7. La pile publiée pour 1.6 ne démarre **pas** sous 1.7 : elle ne contient ni
    `bw-api` ni `bw-worker`, si bien que `bw-autoconf` attend indéfiniment une API qui ne démarre
    jamais et qu'aucun job d'arrière-plan ne s'exécute. Redéployez depuis la [pile de référence
    1.7](integrations.md#swarm) plutôt que de modifier l'ancienne, et notez les trois nouvelles
    exigences qu'elle comporte : un label de nœud `bw-state=true` pour les services propriétaires
    de volumes, `mode: global` sur le service `bunkerweb`, et une publication des ports en
    `mode: host`.

!!! warning "Les identifiants HTTP Basic de chaque appel API comptent désormais dans `API_RATE_LIMIT_AUTH`"

    Une requête qui porte des identifiants HTTP Basic est désormais comptée dans `API_RATE_LIMIT_AUTH` (`10r/m` par défaut) sur chaque route, dans un budget unique par client, en plus de la limite de la route. Un script qui envoie des identifiants Basic à chaque appel est limité à `10r/m` au lieu de `100r/m` et commence à recevoir `429`.

    Augmentez `API_RATE_LIMIT_AUTH`, ou appelez `POST /auth` une seule fois et envoyez le jeton Biscuit renvoyé comme jeton `Bearer` dans les appels suivants. Les requêtes qui utilisent l'`API_TOKEN` administrateur sont exemptées : l'interface web, le Scheduler et le Worker ne sont donc pas concernés. Voir [Limitation de débit](api.md#rate-limiting).

!!! warning "Une connexion sans « Se souvenir de moi » prend fin avec le navigateur"

    Le cookie de session de l'interface web d'une connexion où « Se souvenir de moi » n'est pas coché (et où `ALWAYS_REMEMBER` vaut `no`) ne porte plus de date d'expiration : le navigateur le supprime à sa fermeture et l'utilisateur doit se reconnecter. La durée de vie côté serveur (`SESSION_LIFETIME_HOURS`, `SESSION_ABSOLUTE_HOURS`) ne change pas. Les sessions stockées avant la mise à niveau et les connexions SSO PRO conservent leur cookie. L'identifiant de session est également renouvelé une fois le code TOTP ou la clé de sécurité accepté.

!!! warning "Les défis antibot résolus sont redemandés, et les verdicts de la liste blanche sont reconstruits"

    Un défi antibot résolu est désormais lié au service, au fournisseur et aux paramètres du vérificateur (difficulté JavaScript, ou identifiants et URL du fournisseur) qui l'ont émis. Une session résolue avant la mise à niveau n'en porte aucun : chaque visiteur résout donc le défi une fois de plus. Il en va de même après la modification de l'un de ces paramètres, ou lorsqu'un visiteur présente la session à un autre service.

    Les caches d'ignorance de la liste blanche et de l'antibot utilisent désormais comme clé, séparément, le nom du service, le type de vérification et la valeur. Les verdicts mis en cache avant la mise à niveau ne sont pas réutilisés : chaque client est de nouveau comparé aux listes.

!!! warning "`WHITELIST_COUNTRY` refuse l'accès quand la recherche du pays échoue"

    Avec `WHITELIST_COUNTRY` défini, une requête dont le pays ne peut pas être déterminé (base GeoIP illisible, adresse inconnue) est désormais refusée au lieu de passer la liste d'autorisation, et la réponse n'est pas mise en cache. Un service qui n'utilise que `BLACKLIST_COUNTRY` reste inchangé. Vérifiez que les bases GeoIP se chargent (voir le plugin [GeoIP](features.md#geoip)) avant de vous appuyer sur une liste d'autorisation.

!!! warning "ModSecurity passe en v3.0.19 et inspecte dans la phase d'accès"

    BunkerWeb fournit ModSecurity v3.0.19 avec le connecteur ModSecurity-nginx v1.0.6, deux versions de sécurité publiées en amont. Le connecteur inspecte une requête dans la phase d'accès, après les plugins Lua, au lieu de la phase de réécriture. Vérifiez ces changements avant de vous appuyer sur des règles ou des locations personnalisées :

    - Un `return` de la phase de réécriture qui répond directement n'est pas inspecté. Une requête que NGINX rejette avant la phase d'accès est inspectée lorsque NGINX sert une `error_page` pour elle.
    - Une redirection interne (`try_files`, `index`, `X-Accel-Redirect`) est de nouveau inspectée, dans une nouvelle transaction, avec les règles de sa location cible. Les règles que les deux locations héritent s'exécutent deux fois : les compteurs des collections persistantes sont mis à jour deux fois et le journal d'audit reçoit deux enregistrements.
    - Les fichiers statiques et les réponses en cache que sert BunkerWeb ignorent `Range` et `If-Range` et perdent `Accept-Ranges` : le client reçoit la réponse complète (200 au lieu de 206). Une requête proxifiée non mise en cache transmet toujours `Range` au backend. Pour un chemin qui a besoin de plages d'octets, voir [Requêtes Range](features.md#modsecurity).
    - Un téléversement multipart dont un en-tête de partie est mal formé ou dupliqué est rejeté avec un code 400 (`REQBODY_ERROR`, règle 200002), et aucune partie d'un tel corps n'atteint `ARGS`, `ARGS_POST` ni `FILES`.
    - Dans les règles personnalisées, une exclusion par regex (`!ARGS:/re/`) ne retire que les cibles de la collection qu'elle nomme, et les règles de la phase 2 s'exécutent même avec `SecRequestBodyAccess Off` : un service qui avait désactivé l'accès au corps voit pour la première fois le blocage par score d'anomalie du CRS (règle 949110).

    Ces deux versions changent aussi ce qui passe et ce que reçoit un client :

    - Refusés avec un 400 (raison `modsecurity-body` dans les rapports ; journalisés et laissés passer en mode détection) :
        - Un XML avec un sous-ensemble interne `DOCTYPE`, une version autre que `1.0`, ou un encodage incompatible avec l'ASCII (Shift_JIS, Big5, GBK, UTF-7).
        - Un corps `multipart/form-data` avec une frontière sans guillemets contenant des caractères comme `=`, `:` ou `/` (la forme JavaMail `----=_Part_...`, déjà refusée entre guillemets), une partie elle-même multipart (un fichier `.mht`), la frontière au milieu d'une ligne d'une partie, un `;` après le nom de fichier, une barre oblique inverse dans un nom de champ, ou `filename=` dans un nom de champ entre guillemets (règle `9800205`).
        - Un JSON dont les noms d'arguments dépassent 64 Kio et 8 fois la taille du corps, et les formulaires multipart aux nombreux noms de champs longs : les noms comptent désormais dans `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`.
    - Une `error_page` personnalisée qui désigne une location nommée (`@nom`) sans `modsecurity off;` est remplacée par la page de NGINX lors d'un refus de ModSecurity. Si cette location sert elle-même la page, ajoutez-y `modsecurity off;`. Ne l'ajoutez pas à une location qui transmet la requête à un backend (`proxy_pass`) : les requêtes refusées atteindraient ce backend. Une location `post_action` sans `modsecurity off;` ne reçoit plus les requêtes refusées. Les pages définies avec `ERRORS` ne sont pas concernées.
    - Certaines requêtes obtiennent un score plus élevé qu'avant (entités HTML sans `;`, règles `multiMatch`).
    - Règles personnalisées : `SERVER_NAME` est en minuscules sans point final, `REQUEST_URI` et `REQUEST_FILENAME` retirent le schéma et l'hôte d'une cible absolue, `FULL_REQUEST` commence par la ligne de requête et `FILES_TMPNAMES` est indexé par le nom du champ de formulaire. Certaines formes d'opérateur, de `SecArgumentSeparator` et de sélecteur de collection se chargent différemment ou ne se chargent plus.
    - Un programme externe `@inspectFile` qui ne rend pas de verdict (il ne démarre pas, sa sortie est illisible ou il n'écrit rien) compte désormais comme une correspondance : une règle `deny` bloque la requête.
    - Avec `SecParseXmlIntoArgs`, les attributs XML deviennent des arguments, et un corps qui utilise une entité nommée d'une DTD externe (comme `&nbsp;` en XHTML) est refusé avec un 400.
    - Parmi les directives `modsecurity_rules` et `modsecurity_rules_file` d'un même bloc, la dernière valeur de `SecRuleEngine`, de `SecDefaultAction` ou d'une limite l'emporte désormais. ModSecurity 3.0.17 et 3.0.18 gardaient le premier `SecRuleEngine` et la première limite. Vérifiez vos propres directives :
        - Dans une configuration personnalisée de type `server-http`, votre directive est lue avant les règles de BunkerWeb. Un `SecRuleEngine` ou un `SecRequestBodyLimit` écrit à cet endroit ne l'emporte plus sur la valeur définie par BunkerWeb : `modsecurity_rules 'SecRuleEngine Off';` n'y désactive plus l'inspection, et les requêtes qui y passaient peuvent désormais être bloquées. Pour la limite du corps de requête, utilisez le paramètre `MODSECURITY_SEC_REQUEST_BODY_LIMIT`. Vous pouvez aussi placer l'une ou l'autre directive dans une configuration personnalisée de type `modsec`.
        - Dans une configuration personnalisée de type `http` avec le CRS global, votre directive est lue après les règles de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` y était ignoré. Il désactive désormais l'inspection sur le serveur par défaut : les requêtes qui y étaient bloquées passent.

!!! warning "OWASP CRS 4.32.0 change les listes de méthodes et de versions HTTP"

    OWASP CRS 4.32.0 attend chaque entrée de `tx.allowed_methods` et `tx.allowed_http_versions` entre barres verticales (`|GET| |POST|`). BunkerWeb écrit la liste des méthodes à partir d'`ALLOWED_METHODS` : seules vos propres configurations personnalisées `modsec-crs` et `crs-plugins-before` sont concernées. Une liste séparée par des espaces reste lue : vous n'avez pas à réécrire la vôtre. Tant que les composants sont en versions différentes, les requêtes restent inspectées avec la configuration que BunkerWeb a générée avant la mise à niveau. Si vous avez des configurations ModSecurity personnalisées, mettez à niveau le scheduler et les instances en même temps. La version 3 du CRS garde l'ancien format.

    - `ALLOWED_METHODS` l'emporte désormais sur votre propre `tx.allowed_methods`, avec `USE_MODSECURITY_GLOBAL_CRS=yes` aussi, comme c'était déjà le cas par service. Cela vaut aussi pour une règle qui change la liste pour un seul chemin. Supprimez votre réglage et utilisez `ALLOWED_METHODS`. La règle de BunkerWeb est désormais la `9800400` : un `SecRuleRemoveById 900200` existant n'a plus d'effet sur elle.
    - Si vous avez exclu la règle `942190` pour corriger un faux positif, excluez aussi `942570` : une partie de ses contrôles y a été déplacée.
    - Nouveaux blocages : les URL qui finissent par `.lock` (règle `920440`), un User-Agent valant exactement `useragent` (`913100`), une réponse contenant le message PHP `Session object destruction failed` (`953100`), un chemin contenant un terminateur de ligne Unicode (`921290`) et la page produite par `phpinfo()` (`953130`). Pour servir un fichier `.lock`, ajoutez cette configuration personnalisée `modsec-crs` (la règle `930130` refusait déjà `yarn.lock` et `composer.lock`, et cette configuration ne la retire pas) :

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

!!! info "SAML PRO avec sessions Redis"

    Une connexion en cours pendant la mise à niveau échoue une fois et doit être relancée.

!!! warning "TLS mutuel : le Worker lit le bundle d'AC client et la CRL"

    Le Worker lit désormais `MTLS_CA_CERTIFICATE` et `MTLS_CRL`. Il valide les fichiers et les distribue à chaque instance. Ce qui change dépend de la version depuis laquelle vous mettez à niveau :

    | Vous mettez à niveau depuis | Les fichiers étaient lus par | Ce qui est nouveau pour vous                       |
    | --------------------------- | ---------------------------- | -------------------------------------------------- |
    | 1.6.19 ou 1.6.20            | le Scheduler                 | Un fichier qui contient une clé privée est refusé. |
    | 1.6.14 à 1.6.18             | le Scheduler                 | Idem, plus les nouvelles valeurs par défaut.       |
    | 1.6.13 ou antérieure        | chaque instance BunkerWeb    | Idem, plus les nouvelles valeurs par défaut.       |

    Avant la mise à niveau, montez les fichiers dans le Worker, ou passez leur contenu avec `MTLS_CA_CERTIFICATE_DATA` et `MTLS_CRL_DATA`. Quand un chemin et des données sont définis, `MTLS_CA_CERTIFICATE_PRIORITY` et `MTLS_CRL_PRIORITY` tranchent (`file` par défaut). Avec l'image all-in-one et les paquets Linux, vérifiez que l'utilisateur `nginx` peut lire les fichiers.

    Tant qu'aucun bundle valide n'a été distribué, un service avec `MTLS_VERIFY_CLIENT=on` refuse tous les clients. Le journal du job `client-cert` nomme un fichier qu'il n'a pas pu lire. Un bundle ou une CRL qui contient une clé privée est refusé : ne gardez que des certificats et des CRL dans ces fichiers.

    Nouvelles valeurs par défaut :

    - Une requête HTTP en clair vers un service ou un chemin protégé par mTLS est redirigée vers HTTPS (`MTLS_HTTP_POLICY=redirect`). Derrière un proxy qui termine TLS et transmet du HTTP en clair, cette redirection boucle : définissez `MTLS_HTTP_POLICY=allow` sur ce service. BunkerWeb sert alors ces requêtes sans certificat client, c'est donc au proxy de vérifier les certificats. Les chemins `MTLS_URL` restent refusés en HTTP en clair.
    - `mtls` s'exécute avant `whitelist` : un client en liste blanche a besoin d'un certificat là où mTLS en exige un. Si vous définissez vous-même `PLUGINS_ORDER_ACCESS`, placez `mtls` juste après `ssl`.
    - Un certificat client absent ou invalide ne compte plus dans les bannissements de Bad Behavior (`MTLS_COUNT_BAD_BEHAVIOR=no`).

!!! warning "Le journal d'accès par défaut affiche le nom de connexion accepté, pas le nom envoyé par le client"

    Le `LOG_FORMAT` par défaut affiche `$bw_log_user` là où il affichait `$remote_user`. La ligne garde les mêmes champs. La valeur est le nom accepté par un plugin de connexion BunkerWeb (authentication basic, plugins de connexion PRO), ou `-`. Une connexion échouée, un service sans authentification, et une authentification faite par votre application, par un `auth_basic` personnalisé ou par un `auth_request` externe affichent désormais `-`. Les noms des connexions PRO arrivent maintenant dans vos journaux d'accès, vos destinations syslog et vos chaînes SIEM. Un `LOG_FORMAT` personnalisé est inchangé : gardez-y `$remote_user` si vous voulez le texte envoyé par le client. Une mise à niveau depuis 1.6.19 ou 1.6.20 ne change rien sur ce point.

!!! info "Autres changements de comportement de la ligne 1.7"

    - `USE_LIMIT_REQ=no` est respecté lorsque `USE_LIMIT_REQ_GLOBAL=yes` : les règles d'URL globales par défaut ne limitent plus un service qui les a désactivées. Seul le plafond agrégé de `USE_LIMIT_REQ_GLOBAL` s'applique encore.
    - `COOKIE_AUTO_SECURE_FLAG` ajoute `Secure` à un cookie qui mentionne seulement « secure » dans son nom, sa valeur, son `Path` ou son `Domain`, et ne double plus un attribut `SECURE` en majuscules.
    - `LETS_ENCRYPT_PASSTHROUGH` n'exempte qu'une requête exacte `/.well-known/acme-challenge/<token>` sans chaîne de requête. Une requête avec chaîne de requête passe par les contrôles d'accès habituels.
    - Un enregistrement dont la configuration a changé après la lecture de son jeton répond `409` et n'enregistre rien. Les routes de services de l'API (`POST`, `PATCH`, `DELETE`, `convert`) lisent elles-mêmes le jeton et font d'abord jusqu'à trois tentatives (deux nouvelles tentatives) ; `PUT /global_settings/config` ne vérifie que si le client envoie `config_token`, donc un client qui n'en envoie pas n'est pas protégé. Le formulaire de service de l'interface web, la conversion en masse et la suppression en masse lisent le jeton au début de la requête d'enregistrement : une page ouverte avant un autre enregistrement n'est donc pas refusée pour cette raison. Répétez l'appel ou l'enregistrement. Voir [API](api.md#api-surface-capability-map).
    - Un identifiant de service qui partage un préfixe de paramètres avec un autre (`app` et `app_api`) est refusé à sa création, lors du renommage d'un service (`PATCH /services/{id}` ou l'interface web) et lorsqu'un enregistrement de configuration l'ajoute (`PUT /global_settings/config`). Autoconf se contente de journaliser le conflit. Une paire qui entre déjà en conflit continue de s'enregistrer.
    - Les plugins téléversés dans l'interface web sont désormais conservés par identifiant d'administrateur. Une archive laissée dans l'ancien dossier de téléversement partagé n'est pas reprise : téléversez-la de nouveau. L'ouverture de `/plugins` ne vide plus les téléversements en attente.
    - Un renouvellement Let's Encrypt forcé continue de servir le certificat actuel jusqu'à l'installation du nouveau.
    - Dans l'image all-in-one, CrowdSec démarre sans AppSec lorsque `CROWDSEC_APPSEC_URL` est vide ou ne commence pas par `http://127.0.0.1…` ou `http://localhost…`. L'acquisition fournie dans le paquet est mise de côté sous `/etc/crowdsec/acquis.d/appsec.yaml.bw-disabled` et restaurée lorsqu'une URL locale est de nouveau définie.
    - Le cache local démarre à froid une fois après la mise à niveau : lua-resty-mlcache 2.8.0 nomme autrement ses clés de mémoire partagée, donc les entrées stockées par la version précédente ne sont pas retrouvées et sont reconstruites à la demande.
    - Un service ne peut plus être enregistré avec un fournisseur de défi (reCAPTCHA, hCaptcha, Turnstile, mCaptcha ou Cap.js) sélectionné et ses clés manquantes : l'API refuse l'enregistrement et l'interface web affiche son message. Un service dont les paramètres antibot ne changent pas continue de s'enregistrer, et une requête qui atteint un fournisseur incomplet est refusée.
    - `IGNORE_FAIL_SENDING_CONFIG=yes` fonctionne de nouveau dans `push-configs`, mais une exécution qui a laissé une instance de côté ne marque plus le changement comme appliqué : le prochain envoi atteint l'instance manquée dès son retour, et seule une exécution qui atteint chaque instance clôt le changement. Une instance qui a reçu l'envoi et refuse son rechargement fait toujours échouer l'exécution.
    - `CROWDSEC_USAGE_METRICS` vaut `yes` par défaut : chaque service doté d'une Local API envoie des métriques d'usage à l'API CrowdSec toutes les 15 minutes. Définissez-le sur `no` pour ne rien envoyer.
    - Les compteurs de `limit` et les caches de verdicts de `blacklist`, `greylist` et `country` utilisent de nouvelles clés : après la mise à niveau, les compteurs repartent de zéro et chaque client est de nouveau comparé aux listes.
    - Au démarrage, le scheduler attend jusqu'à 60 secondes que l'API indique si la base de données est en lecture seule avant d'enregistrer la configuration. Si aucune réponse n'arrive, il s'arrête avec une erreur, de sorte qu'une politique de redémarrage le relance, au lieu d'ignorer l'enregistrement.
    - `POST /jobs/dispatch` exige la permission `job_run` sur `*`. Un utilisateur d'API sans le rôle admin et sans cette permission reçoit `403`.
    - Sous SQLite, MariaDB et MySQL, les dates sont désormais enregistrées en UTC. Sur les quatre moteurs, les dates renvoyées par l'API portent leur décalage UTC : `+00:00`, sauf qu'une API exécutée avec une autre `TZ` renvoie les dates des instances, de l'historique des jobs, des fichiers de cache, des services, des utilisateurs et des codes d'enrôlement dans son propre fuseau (`+01:00` à Paris), pour le même instant. Une date enregistrée avant la mise à niveau par un composant dont la `TZ` n'était pas UTC reste décalée d'autant : les dates de création, l'historique des jobs, les sessions et les codes d'enrôlement en attente gardent ce décalage, tandis que les champs réécrits (dernière vue, dernière mise à jour) sont justes après la prochaine écriture. Là où tous les composants fonctionnaient en UTC, aucune date ne bouge. PostgreSQL enregistrait déjà la bonne heure et la relit toujours correctement, quel que soit le fuseau du serveur de base de données. Une base PostgreSQL créée avant la 1.6 conserve quelques horodatages sans fuseau (expiration et dernière vérification PRO, et marqueurs internes de changement). Ils sont exprimés dans le fuseau du serveur de base de données : ne changez pas son réglage `timezone` pour une telle base ; une heure écrite pendant l'heure répétée à la fin de l'heure d'été peut y être relue avec une heure de retard.
    - Un appel d'API envoyé à toutes les instances (ping, reload, stop, ban, unban) répond désormais par une erreur quand la liste des instances est vide ou qu'une instance est écartée, là où il répondait par un succès. Vérifiez les scripts qui appellent ces routes avant qu'une instance soit enregistrée. Voir [API](api.md#broadcasts-to-the-instances).

!!! info "`BISCUIT_PUBLIC_KEY` et `BISCUIT_PRIVATE_KEY` font aussi autorité dans l'interface web"

    Comme dans l'API, une paire `BISCUIT_PUBLIC_KEY` et `BISCUIT_PRIVATE_KEY` dans l'environnement remplace les fichiers de clés stockés par l'interface web. Définissez les deux ou aucune : une seule, ou deux clés qui ne correspondent pas, arrête l'interface web avec une erreur dans son journal. Si aucune n'est définie, les fichiers de clés existants continuent d'être utilisés. Pour faire une rotation des clés, définissez la nouvelle paire sur l'API et sur l'interface web, puis redémarrez les deux. Tout jeton signé avec l'ancienne clé est alors refusé.

    Une valeur `TOTP_ENCRYPTION_KEYS` rejetée (aucune clé de 43 caractères) est désormais signalée dans le journal de l'interface web. Un secret d'authentification à deux facteurs que les clés actuelles ne peuvent pas lire ne bloque plus les codes de récupération.

!!! warning "Fedora 43 n'est plus prise en charge, et NGINX passe à 1.30.9"

    BunkerWeb 1.7 ne fournit aucun paquet pour Fedora 43 : ses dépôts ne proposent pas NGINX 1.30.8 ou une version ultérieure. Passez à Fedora 44 avant de mettre à niveau. NGINX est en 1.30.9 dans les images et dans tous les paquets Linux. Sur Fedora 44, le paquet exige le NGINX des dépôts de Fedora. Une mise à niveau depuis une version antérieure remplace donc NGINX et le redémarre.

    | Version de BunkerWeb | NGINX | NGINX sur Fedora |
    | -------------------- | ----- | ---------------- |
    | 1.6.17               | 1.30.6 | 1.30.5          |
    | 1.6.18               | 1.30.7 | 1.30.6          |
    | 1.6.19               | 1.30.8 | 1.30.7          |
    | 1.6.20               | 1.30.9 | 1.30.8          |
    | 1.7.0                | 1.30.9 | 1.30.9          |

!!! warning "Paquets Linux : contrôle des liens et marqueurs de mise à niveau déplacés"

    Les scripts de service et les scripts de paquet ne suivent plus les liens symboliques dans `/etc/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` et `/var/log/bunkerweb`. Un répertoire d'exécution peut encore être un lien, mais ce lien doit appartenir à root et pointer vers un répertoire appartenant à `nginx` : tout autre lien fait refuser le démarrage au script de service, qui nomme le lien. `/var/tmp/bunkerweb/tmp.env` est désormais `nginx:nginx` avec le mode `660`.

    Pendant une mise à niveau, un fichier d'environnement ou `db.sqlite3` qui est un lien est ignoré dans l'instantané, avec un avertissement. Les marqueurs de mise à niveau ont quitté `/var/tmp` (`/var/tmp/bunkerweb_upgrade`, `/var/tmp/bunkerweb_enable_scheduler`) pour `/var/backups/bunkerweb`, réservé à root ; les restes dans `/var/tmp` sont supprimés et jamais lus.

!!! info "Nouveau `DNS_RESOLVERS` par défaut pour les nouvelles configurations Linux"

    Lorsque les scripts de paquet et l'installateur écrivent une configuration pour la première fois, `DNS_RESOLVERS` vaut désormais `86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1` (DNS4EU et Cloudflare) au lieu de `9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4` (Quad9 et Google). Un `variables.env` existant conserve sa valeur. L'invite de l'installateur permet de choisir DNS4EU, Quad9, Cloudflare, Google ou une liste personnalisée. La valeur par défaut `127.0.0.11` des images de conteneurs ne change pas.

!!! info "Changements de comportement de l'installateur"

    - Une mise à niveau native installe la version de NGINX exigée par le nouveau paquet même lorsque NGINX est figé (hold) ou verrouillé (versionlock), vérifie que les deux paquets se téléchargent avant d'arrêter un service, et refuse une version plus ancienne que celle installée.
    - L'installateur ne demande plus l'IP du serveur. Passez `--server-ip` (une adresse IPv4 ou un nom d'hôte) pour choisir l'adresse affichée dans les URL ; elle n'est pas lue depuis l'environnement.
    - Une installation Docker remplace un `TOTP_ENCRYPTION_KEYS` que l'interface web ne peut pas utiliser lorsqu'elle est relancée sur la même version. Les utilisateurs avec authentification à deux facteurs se connectent une fois avec un code de récupération et s'enrôlent de nouveau.
    - Le `bw-db` fourni avec une pile Docker reçoit un healthcheck et `bw-scheduler` l'attend. La première relance sur une pile générée auparavant recrée `bw-db` sur son volume de données.
    - `.env.bak` conserve l'ancien `DATABASE_URI` et les anciens mots de passe : protégez-le ou supprimez-le après la mise à niveau.

### Après la mise à niveau

Ces changements ne bloquent pas la mise à niveau et n'exigent aucune action pour la terminer.

!!! warning "Changements de comportement à vérifier"

    - **`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`** : consultez l’avertissement ci-dessus pour connaître le comportement en 1.7 et le réglage requis.
    - **`ALLOWED_METHODS`** : la valeur par défaut est `GET|POST|HEAD|QUERY` depuis 1.6.14 et, en 1.7, le serveur par défaut l’applique également : un `Host` inconnu ou une requête par IP utilisant toute autre méthode reçoit 405. Définissez-la explicitement si vous venez de 1.6.13 ou d’une version antérieure et devez conserver l’ancienne liste de méthodes.
    - **`KEEP_CONFIG_ON_RESTART`** : la valeur par défaut passe de `no` à `yes`, de sorte que la configuration existante est conservée au redémarrage au lieu de générer une configuration temporaire à chaque fois. Définissez `no` pour conserver le comportement de réinitialisation de 1.6.
    - **`ANTIBOT_IGNORE_URI` et `COUNTRY_IGNORE_URI`** : la 1.6 comparait un motif au chemin normalisé et à l'URI de la requête telle que le client l'avait envoyée. La 1.7 ne le compare plus qu'au chemin normalisé, seul ou suivi de la chaîne de requête. Revoyez les motifs écrits pour la forme brute.
    - **Noms des fichiers envoyés dans les règles ModSecurity personnalisées** (depuis la 1.6.15 ou une version antérieure) : les entrées de `MULTIPART_FILENAME` sont indexées par le nom du champ de formulaire. Une règle qui sélectionne un fichier par une autre clé doit le sélectionner par le nom du champ (par exemple `MULTIPART_FILENAME:upload`).
    - **TLS amont en stream** : un service stream avec `REVERSE_PROXY_SSL_VERIFY: "yes"`, ou un `REVERSE_PROXY_SSL_PROTOCOLS`/`REVERSE_PROXY_SSL_CIPHERS` non vide, active désormais TLS vers le backend (`proxy_ssl on`) même sans paire de certificat client. Auparavant, ces paramètres pouvaient être acceptés tandis que la connexion restait en clair. Vérifiez que le port amont parle TLS, ou retirez le paramètre pour conserver un backend en clair.
    - **gRPC obtient sa propre identité amont** : gRPC ne lit plus `REVERSE_PROXY_SSL_CLIENT_*` pour le TLS mutuel ; il possède ses propres `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` (ou leurs variantes `_DATA`), sélectionnées par `GRPC_SSL_CLIENT_CERT_PRIORITY`. Les valeurs 1.6.15 enregistrées de `GRPC_SSL_CERT[_DATA/_PRIORITY]` et `GRPC_SSL_KEY[_DATA]` sont automatiquement migrées vers ces noms (voir la note sur le renommage ci-dessous).
    - **Les en-têtes personnalisés remplacent désormais les valeurs générées par défaut (#3936)** : une entrée `REVERSE_PROXY_HEADERS` ou `GRPC_HEADERS` portant le même nom qu'un en-tête généré (Host, informations client transmises, en-têtes mTLS transmis, `TE` gRPC, `Upgrade`/`Connection` du reverse proxy) le remplace sans distinction de casse au lieu de le dupliquer ; une valeur explicitement vide supprime cet en-tête. Vérifiez les surcharges destinées à compléter, plutôt qu'à remplacer, la valeur générée.
    - **`underscores_in_headers` n'est émis qu'une seule fois** : `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` et `GRPC_UNDERSCORES_IN_HEADERS` partagent désormais une seule directive `underscores_in_headers` à l'échelle du serveur, rendue par le plugin misc. Si l'une des deux familles la demande, elle s'applique à tout le service ; vérifiez les configurations personnalisées qui émettent la même directive. Les services reverse proxy ne forcent plus non plus la directive à désactivée, si bien qu'une configuration personnalisée `http` définissant `underscores_in_headers on;` s'applique désormais aussi à eux.
    - **Les paramètres de certificat client amont ont été renommés dans les deux familles** : `REVERSE_PROXY_SSL_CERT[_DATA/_PRIORITY]` / `REVERSE_PROXY_SSL_KEY[_DATA]` deviennent `REVERSE_PROXY_SSL_CLIENT_CERT*` / `REVERSE_PROXY_SSL_CLIENT_KEY*`, et `GRPC_SSL_CERT[_DATA/_PRIORITY]` / `GRPC_SSL_KEY[_DATA]` deviennent `GRPC_SSL_CLIENT_CERT*` / `GRPC_SSL_CLIENT_KEY*`. Les valeurs globales et de service enregistrées migrent automatiquement ; le renommage est **à sens unique** — un downgrade contrôlé n'a pas de correspondance inverse, les valeurs `CLIENT_*` sont donc supprimées en cascade.

      Les valeurs définies ailleurs — fichiers Compose, `variables.env`, labels de conteneur, annotations Kubernetes — ne sont **pas** migrées : BunkerWeb les ignore avec un avertissement et l'amont ne reçoit alors plus le certificat client. Renommez-les avant la mise à niveau ; cette commande retrouve les anciens noms :

      ```bash
      grep -rInE '(REVERSE_PROXY|GRPC)_SSL_(CERT|KEY)(_DATA|_PRIORITY)?[:=]' .
      ```
    - **Un processus worker heavy dédié** : `WORKER_QUEUES` vaut désormais `default` par défaut ; les jobs longs s'exécutent dans un second processus contrôlé par les nouveaux paramètres `WORKER_HEAVY_*`. Une surcharge explicite `WORKER_QUEUES=default,heavy` conserve l'ancienne disposition à processus unique — changez-la en `default` pour obtenir l'isolation, ou définissez `WORKER_HEAVY_QUEUES=` pour conserver délibérément un seul processus. Redémarrez le conteneur worker, le conteneur All-In-One, ou les deux unités Linux `bunkerweb-worker` et `bunkerweb-worker-heavy` après avoir modifié ces paramètres.
    - **`EXTERNAL_PLUGIN_URLS` supprime désormais ce qu'il a installé** : les plugins téléchargés depuis ce paramètre portent une nouvelle méthode `download`, et retirer une URL désinstalle les plugins qu'elle fournissait, avec leurs paramètres enregistrés, dès que toutes les URL restantes se téléchargent. Les plugins ajoutés à la main ou téléversés dans l'interface web ne sont jamais supprimés. Les plugins installés avant la mise à niveau sont réétiquetés la première fois que leur URL est traitée ; un plugin dont vous aviez retiré l'URL avant la mise à niveau n'est pas supprimé automatiquement.
    - **Les modèles conservent vos valeurs ModSecurity** : les modèles `low`, `medium` et `high` ne remplacent plus un seuil CRS ni un niveau de paranoïa que vous avez défini. Une valeur d'une configuration `modsec` qu'un modèle masquait jusqu'ici prend effet : vérifiez-la. Un modèle créé à partir d'une copie de `low`, `medium` ou `high` garde la règle qu'il a copiée et continue d'écraser vos valeurs. Si vous copiez les nouvelles règles d'un modèle dans une autre configuration, changez leurs identifiants de règle. Les règles `900110` et `900001` des modèles disparaissent, et les nouveaux identifiants vont de `9803000` à `9803003` (`medium` n'a plus de règle) : mettez à jour tout `SecRuleRemoveById` qui nomme les anciens.
    - **Modèles avec `MULTISITE=no`** : les configurations personnalisées de `USE_TEMPLATE` s'appliquent désormais. `low` relève les seuils d'anomalie CRS à 6 et 5, `high` relève le niveau de paranoïa de détection à 2 et `api` ajoute ses exclusions CRS.
    - **Un modèle défini sur un service** : un service avec son propre `USE_TEMPLATE` utilise désormais les valeurs du modèle dans NGINX aussi, lorsqu'un paramètre global diffère (par exemple `MAX_CLIENT_SIZE` ou `ALLOWED_METHODS`). Son `variables.env` contient déjà ces valeurs avant la mise à niveau. Pour garder la valeur globale, définissez-la sur le service. Avec un `USE_TEMPLATE` global, une valeur que vous définissez globalement l'emporte désormais sur le modèle pour tout service sans modèle propre, où que vous la définissiez : vérifiez ces valeurs avant la mise à niveau.
    - **Fichiers de modèle inutilisés** : la 1.6 peut enregistrer comme configurations personnalisées `manual` les fichiers d'un modèle qu'un service n'utilise plus, et la 1.7 importe encore à la mise à niveau un tel fichier resté dans `/etc/bunkerweb/configs`. Supprimez à la main ces fichiers et ces configurations.
    - **`SECURITY_MODE=detect` et authentification basique** : le mode détection ne lève plus l'authentification basique. Une requête sans identifiants valides reçoit toujours un 401.
    - **`SEND_FILES_MIN_TIMEOUT` n'est plus lu** : supprimez-le. Le worker envoie les fichiers avec des délais de lecture fixes : 60 secondes pour la configuration, les configurations personnalisées et les plugins, et pour le cache 3 secondes par service, au moins 30 secondes (60 pour un envoi complet) et au plus 120.
    - **`IGNORE_REGEX_CHECK` sur le scheduler fonctionne désormais** : les valeurs que la regex d'un paramètre refusait jusqu'ici sont acceptées. Une mauvaise valeur peut alors faire échouer le test de configuration, et la dernière configuration fonctionnelle reste en place.
    - **CrowdSec** : en mode stream, un bannissement est désormais levé dès que toutes les décisions de son IP ou de sa plage sont supprimées. Les services qui utilisent des filtres de scénarios différents (`CROWDSEC_SCENARIOS_CONTAINING`, `CROWDSEC_SCENARIOS_NOT_CONTAINING`) devraient avoir chacun leur `CROWDSEC_API_KEY` : avec une clé partagée, chaque synchronisation télécharge toutes les décisions.
    - **Kubernetes avec `NAMESPACES`** : le contrôleur ne liste et ne surveille plus que ces namespaces. Un namespace de la liste que son compte de service ne peut pas lire met le contrôleur en mauvaise santé. Rien n'est lu en dehors de `NAMESPACES`. Si un certificat de Gateway, ou le Service BunkerWeb (dans `BUNKERWEB_NAMESPACE`), se trouve dans un namespace non listé, le certificat n'est plus servi (son listener affiche `RefNotPermitted`) et aucune adresse n'est publiée. Avant la mise à niveau, ajoutez ces namespaces à `NAMESPACES` et donnez-y son Role au compte de service.

!!! info "Un service réservé `default-server` apparaît en multisite"

    Avec `MULTISITE=yes`, le serveur répondant aux noms d'hôte, IP ou en-têtes `Host` inconnus devient un service permanent. L'UI et `GET /services` l'affichent avec `reserved: true`. Il ne peut pas être supprimé, renommé ni passé en brouillon et ne compte jamais dans le quota PRO. Configurez son certificat, TLS, ses en-têtes et pages d'erreur : voir [API](api.md#api-surface-capability-map) et [interface Web](web-ui.md#the-default-server-entry).

    Avec `MULTISITE=no`, aucune ligne n'est créée et le rendu reste celui de 1.6.

!!! info "L'enrôlement des instances est disponible et facultatif"

    Une instance peut échanger un code à usage unique et limité dans le temps contre son propre identifiant. Sans enrôlement, l'`API_TOKEN` global fonctionne comme en 1.6. Après enrôlement, l'instance n'accepte que son identifiant propre, sans repli. Une rétrogradation sur place détruit les identifiants stockés. Rétablissez l’utilisation de l’`API_TOKEN` partagé sur l’instance avant de revenir en arrière, ou réenregistrez-la après la rétrogradation. Voir [Enrôlement](web-ui.md#instance-enrollment) et [Instance enrôlée refusant de démarrer](troubleshooting.md#lost-instance-credential) : si son fichier d'identifiant disparaît mais son marqueur subsiste, elle refuse de démarrer jusqu'à réenrôlement.

!!! info "`REDIS_KEEPALIVE_POOL` vaut désormais 64 par défaut (au lieu de 10 jusqu'à la 1.6.14)"

    `REDIS_KEEPALIVE_POOL` s'applique par worker NGINX : le nombre de connexions en régime établi
    est environ `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x instances` ; ce même réglage plafonne
    aussi le pool Redis propre au limiteur de débit de l'API. Une valeur déjà définie explicitement
    n'est pas affectée — vérifiez que `maxclients` sur votre Redis/Valkey dépasse ce total avant de
    mettre à jour une flotte importante.

!!! info "Nouveautés à découvrir en 1.7"

    - **Règles composites ET** : `BLACKLIST_RULE_1`, `GREYLIST_RULE_1`, `WHITELIST_RULE_1` et leurs suivantes exigent tous les termes (`country:FR AND NOT ua:GoodBot`).
    - **Plugin GeoIP dédié** : les bases pays et ASN restent fournies par DB-IP Lite gratuitement. Les nouveautés sont l'abonnement MaxMind (`MAXMIND_LICENSE_KEY`, `MAXMIND_ACCOUNT_ID`), la base ville (`GEOIP_CITY`) et vos fichiers `.mmdb`. Voir [GeoIP](features.md#geoip).
    - **`BACKUP_ROTATION_STRATEGY`** choisit quelles sauvegardes conserver. La valeur `hanoi` préserve des points plus anciens en espaçant les récents ; `fifo` conserve la sélection 1.6. `BACKUP_ROTATION` ne change pas.
    - **Plusieurs modèles par service** : `USE_TEMPLATE` devient une liste ordonnée séparée par des espaces ; un modèle ultérieur remplace les valeurs d'un précédent.
    - **UI traduite côté serveur**, avec sélecteur de langue : voir [Traductions](web-ui.md#traductions-i18n).

<!-- L'ancre reste figée sur #rolling-back-to-1614 : elle est référencée depuis cette page,
     depuis les quatre traductions et depuis la doc publiée. Le titre ne nomme plus de version
     afin de survivre au prochain changement de N-1. -->
### Rétrogradation vers une version 1.6 {#rolling-back-to-1614}

Une rétrogradation n'est pas l'inverse d'une mise à niveau. Deux voies existent, et BunkerWeb vous
indique celle qui s'applique à votre installation plutôt que de vous laisser deviner.

**Restaurer depuis une sauvegarde** fonctionne partout et constitue la voie prise en charge. Elle
rejoue une sauvegarde effectuée *avant* la mise à niveau sur une base de données vidée, de sorte
que tout ce qui a été écrit depuis la mise à niveau est perdu. Voir [Rollback](#rollback)
ci-dessous pour la procédure manuelle par moteur de base de données.

Avant de migrer, une rétrogradation sur place affiche le nom de sa sauvegarde de sécurité et la commande `bwcli plugin backup restore` correspondante. Si la commande s'arrête avant d'annoncer un résultat, lancez cette restauration avant de démarrer quoi que ce soit.

Lorsqu'une restauration MariaDB ou MySQL échoue, la commande indique si la base de données a été remise en l'état. Si ce n'est pas le cas, lancez la commande `bwcli plugin backup restore` affichée avant de démarrer BunkerWeb.

**La rétrogradation sur place** n'est proposée que pour les couples version/moteur mesurés comme
sans perte, et uniquement sur **SQLite et PostgreSQL**. Sur MariaDB et MySQL, la migration 1.7 ne
peut pas être rejouée à l'envers — elle s'interrompt en cours de route et laisse un schéma qui ne
correspond à aucune des deux versions — ces installations doivent donc être restaurées depuis une
sauvegarde, quelle que soit la cible choisie.

Trois cibles sont mesurées et proposées :

| Cible | Quand l'utiliser |
| ----- | ---------------- |
| **1.6.16** | La cible mesurée la plus récente, et le chemin le plus court. |
| **1.6.15** | Mesurée et proposée, pour une installation qui doit y revenir. |
| **1.6.14** | Toujours mesurée et toujours proposée, pour une installation qui doit y revenir. Quatre étapes de migration de plus que vers la 1.6.15, et l'une d'elles **refuse purement et simplement** si vous avez créé des brouillons de paramètres individuels sous 1.6.15~rc3 ou plus récent : ces lignes ne sont pas représentables en 1.6.14. La commande de rétrogradation le détecte et refuse avant de modifier quoi que ce soit. Activez ou supprimez les brouillons dans l'éditeur RAW puis relancez-la, ou revenez à la 1.6.16 ou à la 1.6.15, qui les conservent. |

Les versions antérieures à 1.6.14, ainsi que la 1.6.17 et les suivantes, n'ont pas de couple mesuré : la commande ne peut alors que vous demander
de restaurer depuis une sauvegarde.

Trois commandes, dans cet ordre :

```bash
# 1. Cette installation peut-elle revenir en arrière ? Lecture seule : ne crée aucune base et n'écrit rien.
bwcli plugin backup preflight 1.6.15

# 2. Immobilisez les écritures. Reste au premier plan jusqu'à ce que vous appuyiez sur Ctrl-C.
bwcli plugin backup quiesce 1.6.15

# 3. Dans un second shell, pendant que l'étape 2 tient toujours :
bwcli plugin backup downgrade 1.6.15            # rapporte ; ne change rien
bwcli plugin backup downgrade 1.6.15 --execute  # demande confirmation, puis migre
```

Remplacez `1.6.15` par `1.6.16` ou `1.6.14` dans les trois commandes pour viser une autre version ;
la version doit être identique à chaque étape, car le gel de l'étape 2 est pris pour cette cible
précise.

L'étape 3 refuse tant que la retenue de l'étape 2 n'est pas en place pour cette même version, que
le préflight qu'elle relance elle-même ne ressort pas propre, et que le manifeste de compatibilité
ne marque pas le couple comme testé. Elle prend ensuite immédiatement sa propre sauvegarde avant de
migrer et la restaure si quelque chose se passe mal.

Avant de commencer, arrêtez ou bloquez par pare-feu tout ce qui écrit directement dans l'API. La
retenue fait *déclarer* à l'API à la flotte qu'elle est en lecture seule, ce sur quoi s'appuient le
scheduler, l'autoconf et l'UI ; elle ne bloque pas une écriture faite directement à l'API par un
détenteur de jeton.

!!! danger "Ce qu'une rétrogradation sur place détruit"
    Chaque certificat stocké de manière centralisée, chaque ressource attachable (redirections,
    pools d'upstream, workflows, groupes de ressources), toutes les métriques de requêtes et la
    carte des menaces, chaque passkey enregistrée et chaque identifiant d'instance stocké — les
    instances enrôlées devront être réenregistrées contre le `API_TOKEN` global ensuite. Les
    préférences d'interface par utilisateur survivent mais perdent leur sens : 1.6.x les lit toutes
    comme des dispositions de colonnes par tableau. Les bans sont la seule perte partielle : le job
    `sync-bans` les réapprend depuis les instances, ne perdant que leur durée restante.

    Le préflight compte ce que votre installation contient réellement et refuse une rétrogradation
    sur place tant que quelque chose d'irremplaçable est encore présent, de sorte que la réponse
    obtenue porte sur vos données plutôt que sur la version dans l'abstrait.

**En dehors de la base de données.** Les caches de jobs et les plugins PRO sont reconstruits à la
prochaine exécution. Les configurations personnalisées, le contenu `www`, l'état Let's Encrypt et
les archives de sauvegarde restent inchangés entre les deux versions. Les plugins externes qui
nécessitent une API 1.7 sont inutilisables sous 1.6.x et doivent être supprimés ou rétrogradés eux
aussi.

!!! warning "Quand le retour arrière passe toujours par une restauration"

    Quel que soit le moteur de base de données, le contrôle préalable répond *restaurez depuis une sauvegarde* au lieu de proposer une rétrogradation sur place tant que l'un de ces éléments existe, car aucune version antérieure ne sait les lire :

    - les plugins installés depuis `EXTERNAL_PLUGIN_URLS`, qui portent la nouvelle méthode `download` ;
    - les archives de plugins, pages de plugins ou caches de jobs stockés en morceaux : sous MySQL et MariaDB au-delà de `max_allowed_packet`, et sur tous les moteurs dans le cas rare où leur contenu commence par les octets que BunkerWeb utilise pour signaler une valeur découpée en morceaux.

    Aucune conversion n'est tentée dans ces deux cas.

### Procédure

=== "Docker"

    === "Mise à niveau simplifiée avec le script d'installation"

        Le script qui crée les installations Docker met également à niveau une pile
        qu'il a générée. Lancez-le depuis le répertoire contenant vos fichiers
        `docker-compose.yml` et `.env` (ou indiquez-le avec `--compose-dir`) :

        ```bash
        LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

        # Téléchargez le script et sa somme de contrôle
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

        # Vérifiez la somme de contrôle
        sha256sum -c install-bunkerweb.sh.sha256

        # Si la vérification réussit, exécutez le script
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh --docker --compose-dir /path/to/your/stack
        ```

        !!! danger "Avis de sécurité"
            **Vérifiez toujours l'intégrité du script d'installation avant de l'exécuter.**

            Téléchargez le fichier de somme de contrôle et utilisez un outil comme `sha256sum` pour confirmer que le script n'a pas été modifié ni altéré.

            Si la vérification échoue, **n'exécutez pas le script** : il peut être dangereux.

        !!! warning "Uniquement pour les piles créées par ce script"
            La mise à niveau reconnaît une pile grâce à l'en-tête
            `generated by install-bunkerweb.sh` de son fichier `.env`. Un
            `docker-compose.yml` écrit à la main, un conteneur All-In-One ou un
            déploiement Swarm/Kubernetes n'est pas mis à niveau par le script :
            utilisez l'onglet **Manuel** dans ces cas.

        * **Fonctionnement**:

            1. Détection
                * Relit le type d'installation (full, manager, worker, scheduler, ui, api) depuis le `.env`, vous n'avez donc jamais à redéclarer votre topologie.
                * Récupère les secrets, les ports de l'hôte, la liste des workers et le nom de projet Compose depuis le `.env` : une mise à niveau ne peut donc ni changer le mot de passe de la base, ni invalider les secrets 2FA enregistrés, ni déplacer vos ports publiés.
                * Lit la version réellement en cours d'exécution depuis le conteneur plutôt que de se fier au tag de l'image : un tag flottant (`latest`, `testing`) comme une mise à niveau précédente interrompue sont ainsi correctement détectés.
            2. Décision de mise à niveau
                * Même version déjà en cours : l'état de la pile est affiché et le script s'arrête.
                * Version cible plus ancienne : **refus**. L'installeur n'a pas d'automatisation de rétrogradation propre, et démarrer le scheduler contre un paquet plus ancien avec une base de données déjà migrée échoue et redémarre en boucle. Voir [Rétrogradation vers une version 1.6](#rolling-back-to-1614) pour restaurer d'abord la base de données, puis relancez l'installeur sur l'ancienne version.
                * Sinon : demande de confirmation (ou exécution directe avec `-y`).
            3. Sauvegarde préalable
                * Exécute `bwcli plugin backup save` dans le conteneur du planificateur et copie l'archive sur l'hôte.
                * Destination : `--backup-dir`, ou un chemin généré du type `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Interrompt la mise à niveau si la sauvegarde échoue, sauf si vous passez `--no-auto-backup`.
                * Ignorée pour les piles `worker`, `ui` et `api`, qui n'ont pas de base de données.
            4. Mise à jour des fichiers
                * Le `.env` est réécrit avec le nouveau tag d'image ; toute entrée que vous avez ajoutée à la main est conservée.
                * Le `docker-compose.yml` n'est régénéré que s'il correspond encore à ce que le script avait produit : vos modifications locales survivent donc. Utilisez `--overwrite-compose` pour le régénérer malgré tout. Une copie `.bak.<horodatage>` est conservée dans les deux cas.
            5. Application et vérification
                * `docker compose pull`, puis `docker compose up -d` : seuls les conteneurs dont l'image a changé sont recréés, l'interruption est donc plus courte qu'avec un cycle `down`/`up` complet.
                * Si le téléchargement échoue, rien n'est recréé, le tag précédent est restauré dans le `.env` et la pile en cours reste intacte.
                * Ensuite, le script relit la version depuis le conteneur et vérifie que le planificateur n'est pas entré dans une boucle de redémarrage, signe d'un échec de migration de la base de données.

        * **Options utiles**:

            | Option                  | Effet                                                                                             |
            | ----------------------- | ------------------------------------------------------------------------------------------------- |
            | `--compose-dir PATH`    | Répertoire contenant la pile (par défaut : le répertoire courant)                                 |
            | `-v, --version VERSION` | Version cible ; le tag d'image en est déduit                                                      |
            | `--image-tag TAG`       | Tag d'image cible directement, au lieu de le déduire                                              |
            | `--backup-dir PATH`     | Emplacement de la sauvegarde préalable                                                            |
            | `--no-auto-backup`      | Ignorer la sauvegarde automatique (la sauvegarde manuelle devient votre responsabilité)           |
            | `--overwrite-compose`   | Régénérer `docker-compose.yml` même s'il a été modifié localement                                 |
            | `--force-type-change`   | Autoriser le changement de topologie de la pile (destructif)                                      |
            | `--no-pull`             | Ne pas télécharger les images avant de recréer la pile                                            |
            | `-y, --yes`             | Exécution sans surveillance ; sans cette option, les appels via un tube s'arrêtent sur une erreur |

    === "Manuel"

        1. **Sauvegardez la base de données** :

            - Avant de procéder à la mise à niveau de la base de données, assurez-vous d'effectuer une sauvegarde complète de l'état actuel de la base de données.
            - Utilisez les outils appropriés pour sauvegarder l'intégralité de la base de données, y compris les données, les schémas et les configurations.

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        2. **Mettre à niveau BunkerWeb** :
            - Mettez à niveau BunkerWeb vers la dernière version.
                1. **Mettre à jour le fichier Docker Compose** : changer les tags ne suffit pas depuis 1.6.
                   Ajoutez `bw-api`, `bw-worker`, `bw-jobs-broker`, les variables `API_URL`,
                   `API_TOKEN`, `CELERY_BROKER_URL` sur les composants, et le volume
                   `bw-instance-data` sur `/data` de l'instance. Reconstruisez `docker-compose.yml`
                   depuis la référence [Docker](integrations.md#docker) ou
                   [autoconf](integrations.md#docker-autoconf) 1.7, en reportant vos paramètres,
                   volumes et ports publiés ; voir les [changements majeurs](#breaking-changes).

                2. **Redémarrer les conteneurs **: redémarrez les conteneurs pour appliquer les modifications.
                    ```bash
                    docker compose down
                    docker compose up -d
                    ```

        3. **Vérifier les journaux **: vérifiez les journaux du service de planification pour vous assurer que la migration a réussi.

            ```bash
            docker compose logs <scheduler_container>
            ```

        4. **Vérifier la base de données **: vérifiez que la mise à niveau de la base de données a réussi en vérifiant les données et les configurations dans le nouveau conteneur de base de données.

=== "All-In-One (AIO)"

    L'[image All-In-One](integrations.md#all-in-one-aio-image) regroupe BunkerWeb, le Scheduler, l'interface Web et, facultativement, l'API, Redis et CrowdSec dans un **seul conteneur** nommé `bunkerweb-aio` par défaut. Tout l'état persistant — base SQLite, cache, configurations personnalisées, plugins, sauvegardes et données Redis/CrowdSec — réside dans le volume `/data`; la mise à niveau consiste donc à remplacer le conteneur en conservant ce volume.

    1. **Prérequis** :

        - Notez le tag d'image actuellement utilisé et le nom du volume `/data` (ou du bind mount) afin de réutiliser exactement le même après la mise à niveau.

        !!! warning "Préservez le volume `/data`"
            **Ne supprimez jamais le volume `/data` pendant une mise à niveau.** Il contient la base de données, l'état Redis et CrowdSec intégré, vos configurations personnalisées et vos sauvegardes. Remplacer le conteneur est sûr ; supprimer le volume ne l'est pas.

        !!! tip "Bases de données externes"
            Si vous exécutez l'AIO avec une base de données externe (`DATABASE_URI` pointant vers MySQL/MariaDB/PostgreSQL), le fichier SQLite sous `/data` n'est pas utilisé — assurez-vous de sauvegarder également cette base externe avec vos outils habituels.

    2. **Sauvegardez la base de données** :

        - Avant de procéder à la mise à niveau de la base de données, assurez-vous d'effectuer une sauvegarde complète de son état actuel. Le Scheduler s'exécute dans le conteneur `bunkerweb-aio`, la commande de sauvegarde y est donc exécutée directement.

        ```bash
        docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory bunkerweb-aio bwcli plugin backup save
        ```

        ```bash
        docker cp bunkerweb-aio:/path/to/backup/directory /path/to/backup/directory
        ```

    3. **Mettre à niveau BunkerWeb** :

        === "docker run"

            3. **Arrêtez et supprimez le conteneur actuel** (le volume `/data` est conservé) :
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Téléchargez la nouvelle image** :
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

            5. **Recréez le conteneur** avec les mêmes options, en réutilisant le même volume `/data`, les mêmes ports et les mêmes variables d'environnement qu'avant :
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

        === "Docker Compose"

            6. **Mettez à jour le fichier Docker Compose** : mettez à jour le fichier Docker Compose pour utiliser la nouvelle version de l'image All-In-One.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                        ...
                ```

            7. **Redémarrez le conteneur** : redémarrez le conteneur pour appliquer les changements. Le volume `/data` est rattaché automatiquement.
                ```bash
                docker compose down
                docker compose up -d
                ```

    4. **Vérifiez les journaux** : vérifiez les journaux du conteneur pour vous assurer que la migration effectuée par le Scheduler intégré a réussi.

        ```bash
        docker logs bunkerweb-aio
        ```

    5. **Vérifiez la mise à niveau** :
        - Confirmez que le conteneur est lancé et sain :
            ```bash
            docker ps --filter name=bunkerweb-aio
            ```
            La colonne `STATUS` doit indiquer `(healthy)` une fois les vérifications de démarrage terminées.
        - Confirmez la version en cours d'exécution :
            ```bash
            docker exec bunkerweb-aio cat /usr/share/bunkerweb/VERSION
            ```
            La version peut également être consultée depuis l'interface Web dans *Assistance*.
        - Vérifiez dans l'interface Web que vos services, paramètres et configurations personnalisées sont intacts, et que vos sites sont toujours servis en HTTP/HTTPS.

=== "Linux"

    === "Mise à niveau facile à l'aide du script d'installation"

        * **Démarrage rapide** :

            Pour commencer, téléchargez le script d'installation et sa somme de contrôle, puis vérifiez l'intégrité du script avant de l'exécuter.

            ```bash
            LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

            # Verify the checksum
            sha256sum -c install-bunkerweb.sh.sha256

            # If the check is successful, run the script
            chmod +x install-bunkerweb.sh
            sudo ./install-bunkerweb.sh
            ```

            !!! danger "Avis de sécurité"
                **Vérifiez toujours l'intégrité du script d'installation avant de l'exécuter.**

                Téléchargez le fichier de somme de contrôle et utilisez un outil comme `sha256sum` pour confirmer que le script n'a pas été modifié ou altéré.

                Si la vérification de la somme échoue, **n'exécutez pas le script** — il pourrait être dangereux.

        !!! tip "Interface de mise à niveau interactive"
            Le flux de mise à niveau utilise la même TUI que les nouvelles installations : invites en ligne avec [gum](https://github.com/charmbracelet/gum), avec un repli sur les boîtes de dialogue `whiptail` puis sur les invites en texte brut si gum ne peut pas être obtenu. Le binaire `gum` est téléchargé depuis la [release GitHub](https://github.com/charmbracelet/gum/releases) officielle (SHA256 épinglé, signature cosign vérifiée si cosign est installé) et exécuté depuis un répertoire temporaire supprimé à la fin du script — aucun paquet système n'est installé et aucune source apt/dnf n'est ajoutée. Passez `--no-tui` (ou définissez `BW_INSTALL_TUI=no`) pour ignorer toutes les couches de TUI, ou `--tui` pour exiger une TUI fonctionnelle. Pour des mises à niveau entièrement automatisées, passez `-y` / `--yes` avec les drapeaux pertinents — les invocations en pipe (`curl … | bash`) s'arrêtent avec une erreur claire au lieu d'accepter silencieusement chaque valeur par défaut. **Mises à niveau hors réseau (air-gapped)** : combinez `--no-tui --yes` pour qu'aucun appel réseau ne soit fait pour la couche TUI.

          * **Comment ça marche** :

            Le même script d'installation polyvalent utilisé pour les nouvelles installations peut également effectuer une mise à niveau sur place. Lorsqu'il détecte une installation existante et une version cible différente, il passe en mode mise à niveau et applique le flux de travail suivant :

            1. Détection et validation
                * Détecte le système d'exploitation / la version et confirme la matrice de support.
                * Lit la version BunkerWeb actuellement installée à partir de `/usr/share/bunkerweb/VERSION`.
            2. Décision du scénario de mise à niveau
                * Si la version demandée est égale à celle installée, elle abandonne (sauf si vous la réexécutez explicitement pour l'état).
                * Si les versions diffèrent, il signale une mise à niveau.
            3. (Facultatif) Sauvegarde automatique de pré-mise à niveau
                * Si `bwcli` le planificateur est disponible et que la sauvegarde automatique est activée, il crée une sauvegarde via le plugin de sauvegarde intégré.
                * Destination : soit le répertoire que vous avez fourni, `--backup-dir` soit un chemin généré tel que `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Vous pouvez désactiver cela avec `--no-auto-backup` (la sauvegarde manuelle devient alors de votre responsabilité).
            4. Repos du service
                * Arrête `bunkerweb`, `bunkerweb-ui`et `bunkerweb-scheduler` pour assurer une mise à niveau cohérente (correspond aux recommandations de la procédure manuelle).
            5. Suppression des verrous de colis
                * Supprime temporairement `apt-mark hold` / `dnf versionlock` active `bunkerweb` et `nginx` permet ainsi d'installer la version ciblée.
            6. Exécution de la mise à niveau
                * Installe la nouvelle version du package BunkerWeb. NGINX n'est réinstallé que si la version de BunkerWeb visée épingle une version différente : 1.6.13 et 1.6.14 épinglent NGINX 1.30.4, 1.6.15 et 1.6.16 épinglent 1.30.5, 1.6.17 épingle 1.30.6, 1.6.18 épingle 1.30.7 et 1.6.19 épingle 1.30.8, alors que 1.7.0 exige 1.30.9. Depuis chacune de ces versions, la mise à niveau fait donc évoluer NGINX et le redémarre.
                * Réapplique les blocages/verrous de version pour geler les versions mises à niveau.
            7. Finalisation et état d'avancement
                * Affiche l'état de systemd pour les services principaux et les étapes suivantes.
                * Laisse votre configuration et votre base de données intactes : seuls le code de l'application et les fichiers gérés sont mis à jour.

            Comportements clés / notes :

            * La mise à niveau peut ajouter `API_TOKEN`, `API_URL` et l'adresse du broker de tâches (`CELERY_BROKER_URL`) à `/etc/bunkerweb/variables.env`. Sur un hôte qui exécute le Scheduler et son API, un jeton défini uniquement dans `api.env` y est copié, avec `API_URL` si `api.env` définit sa propre adresse ou son propre port d'écoute sans TLS. Le script ne modifie pas le contenu de votre base de données.
            * Si la sauvegarde automatique a échoué (ou a été désactivée), vous pouvez toujours effectuer une restauration manuelle à l'aide de la section Restauration ci-dessous.
            * Le mode de mise à niveau ne rétrograde jamais NGINX et n'installe jamais une version autre que celle épinglée par la version de BunkerWeb visée — les modules ne se chargent pas avec un NGINX qui ne correspond pas.
            * Les journaux de dépannage restent dans `/var/log/bunkerweb/`.

        * **Comportement selon le mode** :

            - Le programme d'installation réutilise la même logique de sélection de mode pendant une mise à jour : le mode manager garde l'assistant désactivé, attache l'API à `0.0.0.0` et exige une IP à placer sur liste blanche (à fournir avec `--manager-ip` pour les exécutions non interactives), tandis que le mode worker impose toujours la liste d'IP du manager.
            - Les mises à jour Manager peuvent décider de démarrer ou non le service Web UI. Le service API tourne toujours là où tourne le Scheduler, qui passe par lui, sauf avec `--no-api` pour utiliser une API sur un autre hôte.
            - Les options CrowdSec restent réservées aux mises à jour full stack et le script continue de valider le système d'exploitation et l'architecture CPU avant de toucher aux paquets, les combinaisons non prises en charge nécessitant toujours `--force`.

            Résumé du retour en arrière :

            * Utilisez le répertoire de sauvegarde généré (ou votre sauvegarde manuelle) + les étapes de la section Rollback pour restaurer la base de données, puis réinstallez la version précédente de l'image/du paquet et verrouillez à nouveau les paquets.

        *  **Options de ligne de commande** :

            Vous pouvez effectuer des mises à niveau sans assistance avec les mêmes indicateurs que ceux utilisés pour l'installation. Les plus pertinents pour les mises à niveau :

            | Option                  | But                                                                                                                           |
            | ----------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
            | `-v, --version <X.Y.Z>` | Ciblez la version de BunkerWeb à mettre à niveau.                                                                             |
            | `-y, --yes`             | Non interactif (suppose la confirmation de la mise à niveau et active la sauvegarde automatique, sauf si `--no-auto-backup`). |
            | `--tui`                 | Force une TUI (gum ou whiptail). Abandonne si aucune des deux ne peut être installée.                                         |
            | `--no-tui`              | Ignore toutes les couches de TUI et utilise les invites en texte brut. Équivaut à `BW_INSTALL_TUI=no`.                        |
            | `--backup-dir <PATH>`   | Destination de la sauvegarde automatique de pré-mise à niveau. Créé s'il est manquant.                                        |
            | `--no-auto-backup`      | Ignorez la sauvegarde automatique (NON recommandé). Vous devez disposer d'une sauvegarde manuelle.                            |
            | `-q, --quiet`           | Suppression de la sortie (combinée avec l'enregistrement/la surveillance).                                                    |
            | `-f, --force`           | Procédez sur une version du système d'exploitation non prise en charge.                                                       |
            | `--dry-run`             | Affichez l'environnement détecté, les actions prévues, puis quittez sans rien modifier.                                       |

            Exemples:

            ```bash
            # Upgrade to 1.7.0~alpha interactively (will prompt for backup)
            sudo ./install-bunkerweb.sh --version 1.7.0~alpha

            # Non-interactive upgrade with automatic backup to custom directory
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --backup-dir /var/backups/bw-2025-01 -y

            # Silent unattended upgrade (logs suppressed) – relies on default auto-backup
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha -y -q

            # Perform a dry run (plan) without applying changes
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --dry-run

            # Upgrade skipping automatic backup (NOT recommended)
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --no-auto-backup -y
            ```

            !!! warning "Sauter les sauvegardes"
                L'utilisation `--no-auto-backup` sans sauvegarde manuelle vérifiée peut entraîner une perte de données irréversible si la mise à niveau rencontre des problèmes. Conservez toujours au moins une sauvegarde récente et testée.

    === "Manuel"

        1. **Sauvegardez la base de données** :

            - Avant de procéder à la mise à niveau de la base de données, assurez-vous d'effectuer une sauvegarde complète de l'état actuel de la base de données.
            - Utilisez les outils appropriés pour sauvegarder l'intégralité de la base de données, y compris les données, les schémas et les configurations.

            ??? warning "Informations pour les utilisateurs de Red Hat Enterprise Linux (RHEL) 8.10"
                Si vous utilisez **RHEL 8.10** et prévoyez d'utiliser une **base de données externe**, vous devrez installer le paquet `mysql-community-client` pour vous assurer que la commande `mysqldump` est disponible. Vous pouvez installer le paquet en exécutant les commandes suivantes :

                === "MySQL/MariaDB"

                    1. **Installez le paquet de configuration du dépôt MySQL**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Activez le dépôt MySQL**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Installez le client MySQL**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    1. **Installer le paquet de configuration du dépôt PostgreSQL**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    2. **Installer le client PostgreSQL**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

        2. **Mettre à niveau BunkerWeb** :
            - Mettez à niveau BunkerWeb vers la dernière version.

                1. **Arrêtez les services** :
                    ```bash
                    sudo systemctl stop bunkerweb
                    sudo systemctl stop bunkerweb-ui
                    sudo systemctl stop bunkerweb-scheduler
                    sudo systemctl stop bunkerweb-api
                    sudo systemctl stop bunkerweb-worker
                    ```

                2. **Mettre à jour BunkerWeb** :

                    === "Debian/Ubuntu"

                        Tout d'abord, si vous avez précédemment marqué le paquet BunkerWeb comme mis en attente, annulez cette mise en attente :

                        Vous pouvez afficher la liste des paquets en attente avec `apt-mark showhold`

                        ```shell
                        sudo apt-mark unhold bunkerweb nginx
                        ```

                        Ensuite, vous pouvez mettre à jour le paquet BunkerWeb :

                        ```shell
                        sudo apt update && \
                        sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
                        ```

                        Pour empêcher le paquet BunkerWeb d'être mis à niveau lors de l'exécution de `apt upgrade`, vous pouvez utiliser la commande suivante :

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        Plus de détails dans la page [intégration Linux](integrations.md#__tabbed_1_1).

                    === "Fedora/RedHat"

                        Tout d'abord, si vous avez précédemment marqué le paquet BunkerWeb comme mis en attente, annulez cette mise en attente :

                        Vous pouvez afficher la liste des paquets en attente avec `dnf versionlock list`

                        ```shell
                        sudo dnf versionlock delete package bunkerweb && \
                        sudo dnf versionlock delete package nginx
                        ```

                        Ensuite, vous pouvez mettre à jour le paquet BunkerWeb :

                        ```shell
                        sudo dnf makecache && \
                        sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
                        ```

                        Pour empêcher le paquet BunkerWeb d'être mis à niveau lors de l'exécution de `dnf upgrade`, vous pouvez utiliser la commande suivante :

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        Plus de détails dans la page [intégration Linux](integrations.md#__tabbed_1_3).

                3. **Démarrez les services** :
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-api
                        sudo systemctl start bunkerweb-worker
                        sudo systemctl start bunkerweb-scheduler
                        sudo systemctl start bunkerweb-ui
                        ```
                        Ou redémarrez le système :
                        ```bash
                        sudo reboot
                        ```


        3. **Vérifier les journaux **: vérifiez les journaux du service de planification pour vous assurer que la migration a réussi.

            ```bash
            journalctl -u bunkerweb --no-pager
            ```

        4. **Vérifier la base de données **: vérifiez que la mise à niveau de la base de données a réussi en vérifiant les données et les configurations dans le nouveau conteneur de base de données.
### Rollback

!!! failure "En cas de problèmes"

    Si vous rencontrez des problèmes lors de la mise à niveau, vous pouvez revenir à la version précédente de la base de données en restaurant la sauvegarde effectuée à l’étape [1](#__tabbed_1_1).

    Obtenez de l’aide et plus d’informations :

    - [Commander une assistance professionnelle](https://panel.bunkerweb.io/?language=french&utm_source=doc&utm_campaign=self)
    - [Créer un problème sur GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Rejoignez le serveur Discord de BunkerWeb](https://discord.bunkerity.com)

=== "Docker"

    1. **Extrayez la sauvegarde si elle est compressée**.

        Extrayez d'abord le fichier de sauvegarde compressé :

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaurez la sauvegarde**.

        === "SQLite"

            1. **Supprimez le fichier de base de données existant.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restaurez la sauvegarde.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Corrigez les permissions.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Restaurez la sauvegarde.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            2. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Supprimez la base de données existante.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Recréez la base de données.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Restaurez la sauvegarde.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            4. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

    3. **Rétrograder BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Démarrez les conteneurs**.

        ```bash
        docker compose up -d
        ```

=== "All-In-One (AIO)"

    Le Scheduler s'exécute dans le conteneur `bunkerweb-aio`, les commandes de restauration y sont donc exécutées directement. Le volume `/data` (base de données, configurations, plugins, sauvegardes) est conservé pendant toute l'opération — seule l'image du conteneur est restaurée à la version précédente.

    !!! tip "Bases de données externes"
        Si vous exécutez l'AIO avec une base de données externe (`DATABASE_URI` pointant vers MySQL/MariaDB/PostgreSQL), le fichier SQLite sous `/data` n'est pas utilisé. Restaurez cette base externe avec vos outils habituels — ou avec les commandes MySQL/MariaDB/PostgreSQL de l'onglet **Docker**, en ciblant votre hôte de base de données — puis ignorez les étapes SQLite ci-dessous.

    1. **Extrayez la sauvegarde si elle est compressée**.

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaurez la sauvegarde** (SQLite intégré) :

        1. **Supprimez le fichier de base de données existant.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio rm -f /var/lib/bunkerweb/db.sqlite3
            ```

        2. **Restaurez la sauvegarde.**

            ```bash
            docker exec -i bunkerweb-aio sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            ```

        3. **Corrigez les permissions.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio chown root:nginx /var/lib/bunkerweb/db.sqlite3
            docker exec -u 0 -i bunkerweb-aio chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

    3. **Restaurez l'image précédente**, en réutilisant le même volume `/data` :

        === "docker run"

            3. **Arrêtez et supprimez le conteneur actuel** (le volume `/data` est conservé) :
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Téléchargez l'image précédente** :
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:<old_version>
                ```

            5. **Recréez le conteneur** avec les mêmes options, les mêmes ports et le même volume `/data` qu'avant :
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:<old_version>
                ```

        === "Docker Compose"

            6. **Mettez à jour le fichier Docker Compose** pour utiliser l'image All-In-One précédente :
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:<old_version>
                        ...
                ```

            7. **Redémarrez le conteneur**. Le volume `/data` est rattaché automatiquement :
                ```bash
                docker compose down
                docker compose up -d
                ```

=== "Linux"

    4. **Extrayez la sauvegarde si elle est compressée**.

        Extrayez d'abord le fichier zip de sauvegarde :

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Arrêtez les services**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
        ```

    6. **Restaurez la sauvegarde**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Supprimez la base de données existante.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Recréez la base de données.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restaurez la sauvegarde.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Démarrez les services**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Rétrograder BunkerWeb**.
        - Rétrogradez BunkerWeb vers la version précédente en suivant les mêmes étapes que lors de la mise à niveau de BunkerWeb dans la [page d'intégration Linux](integrations.md#linux)

## Mise à niveau à partir de la version 1.5.X

### Qu'est-ce qui a changé ?

#### Programmateur

Contrairement aux versions 1.5.X, le service Scheduler n' **utilise plus le *proxy de la socket docker* pour récupérer les instances de BunkerWeb**. Au lieu de cela, il utilise la nouvelle `BUNKERWEB_INSTANCES` variable d'environnement.

!!! info "À propos de la `BUNKERWEB_INSTANCES` variable d'environnement"

    Cette nouvelle variable est une liste d'instances BunkerWeb séparées par des espaces, au format suivant : `http://bunkerweb:5000 bunkerweb1:5000 bunkerweb2:5000 ...`. Le planificateur utilisera ensuite cette liste pour récupérer et envoyer la configuration aux instances.

    * Le `http://` préfixe est facultatif.
    * Le port est facultatif et utilise par défaut la valeur de la variable d' `API_HTTP_PORT` environnement.
    * La valeur par défaut de la `BUNKERWEB_INSTANCES` variable d'environnement est `127.0.0.1`.

En d'autres termes, le nouveau système est totalement agnostique et générique : le planificateur est en charge de la gestion d'une liste d'instances BunkerWeb et n'a pas besoin de se soucier de l'environnement.

!!! tip "Intégrations Autoconf/Kubernetes/Swarm"

    Si vous utilisez les intégrations `Autoconf`, `Kubernetes` ou `Swarm`, vous pouvez définir la variable d'environnement `BUNKERWEB_INSTANCES` sur une chaîne vide (afin qu'elle n'essaie pas d'envoyer la configuration à la valeur par défaut `127.0.0.1`).

    **Les instances seront récupérées automatiquement par le contrôleur**. Vous pouvez également ajouter des instances personnalisées à la liste qui pourraient ne pas être détectées par le contrôleur.

Depuis le `1.6`, le planificateur dispose également d'un nouveau [système de vérification de l'état intégré](concepts.md), qui vérifiera l'état des instances. Si une instance devient défectueuse, le planificateur cessera de lui envoyer la configuration. Si l'instance redevient saine, le planificateur recommence à lui envoyer la configuration.

#### Conteneur BunkerWeb

Un autre changement important est que les **paramètres** qui étaient précédemment déclarés sur le conteneur BunkerWeb **sont désormais déclarés sur le planificateur**. Cela signifie que vous devrez déplacer vos paramètres du conteneur BunkerWeb vers le conteneur Scheduler.

Bien que les paramètres soient maintenant déclarés sur le conteneur du planificateur, **vous devrez toujours déclarer les paramètres obligatoires liés à l'API sur le conteneur BunkerWeb**, comme le paramètre `API_WHITELIST_IP` utilisé pour mettre en liste blanche l'adresse IP du planificateur, afin qu'il puisse envoyer la configuration à l'instance. Si vous utilisez `API_TOKEN`, vous devez également le définir sur le conteneur BunkerWeb (et le refléter sur le Scheduler) pour autoriser les appels API authentifiés.

!!! warning "Paramètres du conteneur de BunkerWeb"

    Tous les paramètres liés à l'API que vous déclarez sur le conteneur BunkerWeb doivent également être répliqués sur le conteneur du planificateur afin qu'ils continuent de fonctionner, car la configuration sera écrasée par celle générée par le planificateur.

#### Valeurs par défaut et nouveaux paramètres

Nous avons fait de notre mieux pour ne pas changer la valeur par défaut, mais nous avons ajouté de nombreux autres paramètres. Il est fortement recommandé de lire les sections sur le [réglage de la sécurité ](advanced.md#security-tuning) et  les [paramètres](features.md) de la documentation.

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` a été renommé en `MODSECURITY_CRS_PLUGINS`"

    Si vous aviez défini `MODSECURITY_CRS_PLUGIN_URLS` et migré vers la 1.6 sur PostgreSQL, MariaDB ou MySQL avant la 1.6.18, la valeur enregistrée a été perdue. Vérifiez `MODSECURITY_CRS_PLUGINS` et redéfinissez-le s'il est vide. Depuis la 1.6.18, les valeurs sont conservées lors de la mise à niveau.

#### Modèles

Nous avons ajouté une nouvelle fonctionnalité appelée **modèles**. Les modèles fournissent une approche structurée et standardisée de la définition des paramètres et des configurations personnalisées, consultez la [ section concepts/modèles](concepts.md#templates) pour plus d'informations.

#### Espaces de noms Autoconf

Nous avons ajouté une fonctionnalité d**'espace de noms** aux intégrations autoconf. Les espaces de noms vous permettent de regrouper vos instances et d'appliquer des paramètres uniquement à celles-ci. Pour plus d'informations, consultez les sections suivantes en fonction de votre intégration :

- [Autoconf/espaces de noms](integrations.md#namespaces)
- [Kubernetes/espaces de noms](integrations.md#namespaces_1)
- [Swarm/espaces de noms](integrations.md#namespaces_2)

### Procédure

1. **Sauvegardez la base de données** :
      - Avant de procéder à la mise à niveau de la base de données, assurez-vous d'effectuer une sauvegarde complète de l'état actuel de la base de données.
      - Utilisez les outils appropriés pour sauvegarder l'intégralité de la base de données, y compris les données, les schémas et les configurations.

    === "1\.5\.7 et après"

        === "Docker"

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/path/to/backup/directory /path/to/backup/directory
            ```

        === "Linux"

            ??? warning "Informations pour les utilisateurs de Red Hat Enterprise Linux (RHEL) 8.10"
                Si vous utilisez **RHEL 8.10** et prévoyez d'utiliser une **base de données externe**, vous devrez installer le paquet `mysql-community-client` afin que la commande `mysqldump` soit disponible. Vous pouvez installer le paquet en exécutant les commandes suivantes :

                === "MySQL/MariaDB"

                    1. **Installez le paquet de configuration du dépôt MySQL**

                        ```bash
                        sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
                        ```

                    2. **Activez le dépôt MySQL**

                        ```bash
                        sudo dnf config-manager --enable mysql80-community
                        ```

                    3. **Installez le client MySQL**

                        ```bash
                        sudo dnf install mysql-community-client
                        ```

                === "PostgreSQL"

                    1. **Installez le paquet de configuration du dépôt PostgreSQL**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    2. **Installez le client PostgreSQL**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/path/to/backup/directory bwcli plugin backup save
            ```

    === "1\.5\.6 et avant"

        === "SQLite"

            === "Docker"

                Nous devons d'abord installer le paquet `sqlite` dans le conteneur.

                ```bash
                docker exec -u 0 -it <scheduler_container> apk add sqlite
                ```

                Ensuite, sauvegardez la base de données.

                ```bash
                docker exec -it <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /path/to/backup/directory/backup.sql
                ```

        === "MariaDB"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mariadb-dump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "MySQL"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mysqldump -u <username> <database_name> > /path/to/backup/directory/backup.sql
                ```

        === "PostgreSQL"

            === "Docker"

                ```bash
                docker exec -it -e PGPASSWORD=<database_password> <database_container> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

            === "Linux"

                ```bash
                PGPASSWORD=<database_password> pg_dump -U <username> -d <database_name> > /path/to/backup/directory/backup.sql
                ```

2. **Mettre à niveau BunkerWeb** :
      - Mettez à niveau BunkerWeb vers la dernière version.

        === "Docker"

            1. **Mettre à jour le fichier Docker Compose** : Mettez à jour le fichier Docker Compose pour utiliser la nouvelle version de l'image BunkerWeb.
                ```yaml
                services:
                    bunkerweb:
                        image: bunkerity/bunkerweb:1.7.0-alpha
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.7.0-alpha
                        ...
                ```

            2. **Redémarrer les conteneurs** : Redémarrez les conteneurs pour appliquer les modifications.
                ```bash
                docker compose down
                docker compose up -d
                ```

        === "Linux"

            3. **Arrêtez les services**:
                ```bash
                sudo systemctl stop bunkerweb
                sudo systemctl stop bunkerweb-ui
                sudo systemctl stop bunkerweb-scheduler
                sudo systemctl stop bunkerweb-api
                sudo systemctl stop bunkerweb-worker
                ```

            4. **Mettre à jour BunkerWeb** :

                === "Debian/Ubuntu"

                    Tout d'abord, si vous avez précédemment marqué le paquet BunkerWeb comme mis en attente, annulez cette mise en attente :

                    Vous pouvez afficher la liste des paquets en attente avec `apt-mark showhold`

                    ```shell
                    sudo apt-mark unhold bunkerweb nginx
                    ```

                    Ensuite, vous pouvez mettre à jour le paquet BunkerWeb :

                    ```shell
                    sudo apt update && \
                    sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
                    ```

                    Pour empêcher le paquet BunkerWeb d'être mis à niveau lors de l'exécution de `apt upgrade`, vous pouvez utiliser la commande suivante :

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    Plus de détails dans la page [intégration Linux](integrations.md#__tabbed_1_1).

                === "Fedora/RedHat"

                    Tout d'abord, si vous avez précédemment verrouillé (mis en attente) le paquet BunkerWeb, annulez ce verrouillage :

                    Vous pouvez afficher la liste des paquets verrouillés avec `dnf versionlock list`

                    ```shell
                    sudo dnf versionlock delete package bunkerweb && \
                    sudo dnf versionlock delete package nginx
                    ```

                    Ensuite, vous pouvez mettre à jour le paquet BunkerWeb :

                    ```shell
                    sudo dnf makecache && \
                    sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
                    ```

                    Pour empêcher le paquet BunkerWeb d'être mis à niveau lors de l'exécution de `dnf upgrade`, vous pouvez utiliser la commande suivante :

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    Plus de détails dans la page [intégration Linux](integrations.md#__tabbed_1_3).

            5. **Démarrer les services** :
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-api
                    sudo systemctl start bunkerweb-worker
                    sudo systemctl start bunkerweb-scheduler
                    sudo systemctl start bunkerweb-ui
                    ```
                Ou redémarrez le système :
                ```bash
                sudo reboot
                ```


3. **Vérifier les journaux **: vérifiez les journaux du service de planification pour vous assurer que la migration a réussi.

    === "Docker"

        ```bash
        docker compose logs <scheduler_container>
        ```

    === "Linux"

        ```bash
        journalctl -u bunkerweb --no-pager
        ```

4. **Vérifier la base de données **: vérifiez que la mise à niveau de la base de données a réussi en vérifiant les données et les configurations dans le nouveau conteneur de base de données.

### Rollback

!!! failure "En cas de problèmes"

    Si vous rencontrez des problèmes lors de la mise à niveau, vous pouvez revenir à la version précédente de la base de données en restaurant la sauvegarde effectuée à l'étape [1](#__tabbed_1_1).

    Obtenez de l'aide et plus d'informations :

    - [Commander une assistance professionnelle](https://panel.bunkerweb.io/?language=french&utm_source=doc&utm_campaign=self)
    - [Créer un problème sur GitHub](https://github.com/bunkerity/bunkerweb/issues)
    - [Rejoignez le serveur Discord de BunkerWeb](https://discord.bunkerity.com)

=== "Docker"

    1. **Extrayez la sauvegarde si elle est compressée**.

        Extrayez d'abord le fichier zip de sauvegarde :

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Restaurez la sauvegarde**.

        === "SQLite"

            1. **Supprimez le fichier de base de données existant.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Restaurez la sauvegarde.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
                ```

            3. **Corrigez les permissions.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            5. **Restaurez la sauvegarde.**

                ```bash
                docker exec -e MYSQL_PWD=<your_password> -i <database_container> mysql -u <username> <database_name> < /path/to/backup/directory/backup.sql
                ```

            6. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            7. **Supprimez la base de données existante.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            8. **Recréez la base de données.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            9. **Restaurez la sauvegarde.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

            10. **Arrêtez la pile.**

                ```bash
                docker compose down
                ```

    3. **Rétrograder BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<old_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<old_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<old_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<old_version>
                ...
        ```

    4. **Démarrez les conteneurs**.

        ```bash
        docker compose up -d
        ```

=== "Linux"

    4. **Extrayez la sauvegarde si elle est compressée**.

        Extrayez d'abord le fichier zip de sauvegarde :

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    5. **Arrêtez les services**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
        ```

    6. **Restaurez la sauvegarde**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /path/to/backup/directory/backup.sql
            ```

        === "PostgreSQL"

            1. **Supprimez la base de données existante.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Recréez la base de données.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Restaurez la sauvegarde.**

                ```bash
                psql -U <username> -d <database_name> < /path/to/backup/directory/backup.sql
                ```

    7. **Démarrez les services**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Rétrograder BunkerWeb**.
        - Rétrogradez BunkerWeb vers la version précédente en suivant les mêmes étapes que lors de la mise à niveau de BunkerWeb dans la [page d'intégration Linux](integrations.md#linux)

## Vérifier une version

Les versions 1.7 numérotées fournissent des attestations de provenance de compilation GitHub sans clé pour les index d’images Docker Hub et GHCR, les paquets Linux sur packagecloud, ainsi que le PDF, l’installateur et sa somme de contrôle joints à la version GitHub. Les tags Docker flottants ne bénéficient pas de cette garantie. Authentifiez-vous auprès du registre avant la vérification.

Avec GitHub CLI, vérifiez le fichier téléchargé ou le digest de l’index d’image par rapport au tag et au commit source attendus. Le workflow signataire est push-docker.yml pour les images, push-packagecloud.yml pour les paquets et release.yml pour les fichiers de la version GitHub. Vérifiez le digest à déployer ; un nom de fichier et une somme de contrôle ne prouvent pas l’origine.

Les commandes suivantes sont des exemples : remplacez la version, le digest, le nom de fichier et le commit source avant utilisation.

```bash
gh attestation verify 'oci://docker.io/bunkerity/bunkerweb@sha256:<index-digest>' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-docker.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './bunkerweb_1.7.1_amd64.deb' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-packagecloud.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './install-bunkerweb.sh' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'
```

Pour GHCR, remplacez uniquement le registre OCI par `ghcr.io` ; conservez `push-docker.yml`. Utilisez le même signataire de paquets pour les fichiers RPM. Utilisez le signataire des fichiers de la version pour le PDF et la somme de contrôle de l’installateur.
