# Mise à niveau

## Mise à niveau à partir de la version 1.6.X

### Protection anti-rejeu de l'authentification à deux facteurs

Mettez à niveau toutes les répliques de l'interface web en même temps : la protection anti-rejeu des codes à deux facteurs est désormais stockée dans la base de données partagée et ne couvre que les répliques qui exécutent cette version. Pendant la migration, un code d'authentification déjà affiché peut être refusé pendant 33 secondes au plus ; utilisez un code plus récent après ce délai. Conservez les clés de chiffrement TOTP existantes à disposition de chaque réplique de l'interface, comme décrit dans [Dépannage de l'interface web](troubleshooting.md#web-ui). Le compteur anti-rejeu ne remplace pas ces clés. Tant que la base de données est en lecture seule, les codes sont acceptés sans protection anti-rejeu jusqu'à ce qu'elle redevienne accessible en écriture.

### Champ utilisateur du journal d'accès par défaut

Le `LOG_FORMAT` par défaut affiche désormais `$bw_log_user` là où il affichait `$remote_user`. La ligne garde les mêmes champs, mais la valeur change : le nom défini par un plugin de connexion (authentification basique, plugins de connexion PRO) apparaît maintenant, et un nom envoyé dans l'en-tête `Authorization: Basic` qui contient autre chose que des lettres, des chiffres et `. @ + _ % -`, ou qui dépasse 256 caractères, s'affiche `-` au lieu du texte brut. Un `LOG_FORMAT` personnalisé n'est pas modifié. Les noms des connexions PRO arrivent désormais dans vos journaux d'accès, syslog et pipelines SIEM. Voir [Journaux d'accès et d'erreur](advanced.md#access-and-error-logs).

### Changements pouvant bloquer une mise à niveau vers 1.6.21

- Chaque requête API contenant des identifiants HTTP Basic compte à la fois pour la limite de la route et pour `API_RATE_LIMIT_AUTH` (par défaut `10r/m`). Cette seconde limite s’applique à chaque client, toutes routes confondues. Si vos scripts utilisent l’authentification Basic à chaque appel, augmentez `API_RATE_LIMIT_AUTH` ou appelez une fois `POST /auth`, puis utilisez le [jeton Biscuit](api.md#authentification-et-autorisation) reçu comme jeton Bearer pour les appels suivants.
- Au démarrage, l’interface web remplace ses fichiers de clés par la paire `BISCUIT_PUBLIC_KEY` et `BISCUIT_PRIVATE_KEY` fournie via les variables d’environnement ou les secrets Docker, comme le fait l’API. L’interface ne démarre pas si une seule clé est définie, si une clé est mal formée ou si les deux clés ne correspondent pas. Laissez les deux variables non définies pour continuer à utiliser les fichiers de clés valides existants.
- **ModSecurity 3.0.19 et ModSecurity-nginx 1.0.6** (versions de sécurité en amont) : un XML avec un sous-ensemble interne `DOCTYPE`, une version autre que `1.0` ou un encodage incompatible avec l'ASCII, et les corps multipart ambigus (frontière sans guillemets avec `=`, `:` ou `/`, partie multipart imbriquée comme un fichier `.mht`, `;` après le nom de fichier) sont désormais rejetés avec un 400. Lors d'un refus, une `error_page` personnalisée vers une location nommée sans `modsecurity off;` est remplacée par la page de NGINX, sauf si cette location répond par `return` ou une redirection. N'ajoutez `modsecurity off;` dans cette location que si elle sert elle-même la page : avec `proxy_pass`, les requêtes refusées atteindraient ce backend. Les règles personnalisées voient `SERVER_NAME` en minuscules et `FILES_TMPNAMES` indexé par nom de champ. Testez les envois de fichiers et les clients XML après la mise à niveau.
    - `Range` est ignoré pour les réponses statiques et mises en cache (pour exclure un chemin, voir [ModSecurity](features.md#modsecurity)). Dans les règles personnalisées, une exclusion par expression régulière ne couvre plus que sa propre collection, et les règles de phase 2 s'exécutent même avec `SecRequestBodyAccess Off`.
    - Un programme externe `@inspectFile` qui ne rend pas de verdict (il ne démarre pas, sa sortie est illisible ou il n'écrit rien) compte désormais comme une correspondance : une règle `deny` bloque la requête.
    - Avec `SecParseXmlIntoArgs`, les attributs XML deviennent des arguments, et un corps qui utilise une entité nommée d'une DTD externe (comme `&nbsp;` en XHTML) est refusé avec un 400.
    - Parmi les directives `modsecurity_rules` et `modsecurity_rules_file` d'un même bloc, la dernière valeur de `SecRuleEngine`, de `SecDefaultAction` ou d'une limite l'emporte désormais. Jusqu'ici, le premier `SecRuleEngine` et la première limite étaient conservés. Vérifiez vos propres directives :
        - Dans une configuration personnalisée de type `server-http`, votre directive est lue avant les règles de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` n'y désactive plus l'inspection : les requêtes qui y passaient peuvent désormais être bloquées. Placez plutôt `SecRuleEngine Off` dans une configuration personnalisée de type `modsec`.
        - Dans une configuration personnalisée de type `http` avec le CRS global, votre directive est lue après les règles de BunkerWeb. Un `modsecurity_rules 'SecRuleEngine Off';` y était ignoré. Il désactive désormais l'inspection sur le serveur par défaut : les requêtes qui y étaient bloquées passent.
- **OWASP CRS 4.32.0** attend chaque entrée de `tx.allowed_methods` et `tx.allowed_http_versions` entre barres verticales (`|GET| |POST|`). BunkerWeb écrit la liste des méthodes à partir d'`ALLOWED_METHODS` : seules vos propres configurations personnalisées `modsec-crs` et `crs-plugins-before` sont concernées. Une liste séparée par des espaces reste lue : vous n'avez pas à réécrire la vôtre. Tant que les composants sont en versions différentes, les requêtes restent inspectées avec la configuration que BunkerWeb a générée avant la mise à niveau. Si vous avez des configurations ModSecurity personnalisées, mettez à niveau le scheduler et les instances en même temps. La version 3 du CRS garde l'ancien format.
    - `ALLOWED_METHODS` l'emporte désormais sur votre propre `tx.allowed_methods`, avec `USE_MODSECURITY_GLOBAL_CRS=yes` aussi, comme c'était déjà le cas par service. Supprimez votre réglage et utilisez `ALLOWED_METHODS`. La règle de BunkerWeb est désormais la `9800400` : un `SecRuleRemoveById 900200` existant n'a plus d'effet sur elle.
    - Si vous avez exclu la règle `942190` pour corriger un faux positif, excluez aussi `942570` : une partie de ses contrôles y a été déplacée.
    - Nouveaux blocages : les URL qui finissent par `.lock` (règle `920440`), un User-Agent valant exactement `useragent` (`913100`), une réponse contenant le message PHP `Session object destruction failed` (`953100`), un chemin contenant un terminateur de ligne Unicode (`921290`) et la page produite par `phpinfo()` (`953130`). Pour servir un fichier `.lock`, ajoutez cette configuration personnalisée `modsec-crs` (la règle `930130` refusait déjà `yarn.lock` et `composer.lock`, et cette configuration ne la retire pas) :

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

- **SAML PRO avec sessions Redis :** une connexion en cours pendant la mise à niveau échoue une fois et doit être relancée.

### Changements pouvant bloquer une mise à niveau vers 1.6.19

Vérifiez ces points avant de mettre à niveau depuis 1.6.18 ou une version antérieure :

- **Clés Biscuit de l'API :** `BISCUIT_PRIVATE_KEY` et `BISCUIT_PUBLIC_KEY` remplacent désormais les fichiers de clés stockés. Si les valeurs que vous définissez diffèrent des fichiers, les jetons émis avant la mise à niveau cessent de fonctionner. Voir [Authentification et autorisation](api.md#authentification-et-autorisation).
- **Fichier d'amorçage des ACL de l'API :** une entrée définie à `false` révoque désormais la permission et `"admin": false` retire le drapeau admin. Les valeurs qui ne sont pas des booléens JSON sont ignorées avec un avertissement, alors que 1.6.18 lisait `"admin": "false"` comme vrai : vérifiez votre fichier et les droits stockés. Voir [Permissions et ACL](api.md#permissions-et-acl).
- **mTLS et HTTP en clair :** les requêtes que mTLS doit protéger sont désormais redirigées vers HTTPS au lieu d'être servies. Définissez `MTLS_HTTP_POLICY=allow` pour retrouver l'ancien comportement. Voir [Mutual TLS](features.md#mutual-tls).
- **mTLS et liste blanche :** un client en liste blanche a désormais besoin d'un certificat client lorsque mTLS en exige un. Définissez `PLUGINS_ORDER_ACCESS=ssl whitelist mtls` pour retrouver l'ancien ordre. L'ordre n'affecte que le contrôle de chemin dans Lua ; il ne lève pas le certificat client que NGINX exige sur tout le serveur. Voir [Mutual TLS](features.md#mutual-tls).
- **Interface Web et TLS Redis :** l'interface Web respecte désormais `REDIS_SSL_VERIFY` (par défaut `no`) pour toutes ses connexions Redis TLS. Pour continuer à vérifier le certificat, définissez `REDIS_SSL_VERIFY=yes` avant la mise à niveau et assurez-vous que l'interface Web fait confiance à l'autorité de certification émettrice. Voir [Redis](features.md#redis).

### Procédure

=== "Docker"

    === "Mise à niveau simplifiée avec le script d'installation"

        Le script qui crée les installations Docker met également à niveau une pile
        qu'il a générée. Lancez-le depuis le répertoire contenant vos fichiers
        `docker-compose.yml` et `.env` (ou indiquez-le avec `--compose-dir`) :

        ```bash
        # Téléchargez le script et sa somme de contrôle
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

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
                * Récupère les secrets, les ports de l'hôte, la liste des workers et le nom de projet Compose depuis le `.env` : une mise à niveau ne peut donc ni changer le mot de passe de la base, ni invalider les secrets 2FA enregistrés, ni déplacer vos ports publiés. Lorsqu'une clé est répétée, la dernière affectation l'emporte ; un préfixe `export` facultatif est accepté et les valeurs explicites de la ligne de commande restent prioritaires. Les guillemets, l'interpolation, les échappements et toute autre syntaxe dotenv non prise en charge sont rejetés avant la réécriture du fichier ; utilisez la procédure manuelle pour ces fichiers.
                * Conserve le moteur de base de données avec lequel la stack a été installée (une stack créée avant l'existence du choix `--database` est considérée comme MariaDB). Demander un autre moteur avec `--database` arrête le script avant toute modification, car les données ne sont pas migrées.
                * Lit la version réellement en cours d'exécution depuis le conteneur plutôt que de se fier au tag de l'image : un tag flottant ([tous les tags](integrations.md#docker-image-tags) : `latest`, `testing`, `1.6`, la dernière version 1.6.x, qui reste sur 1.6 à la sortie de la 1.7, ou `1.6-edge`, la dernière version candidate ou finale 1.6.x) comme une mise à niveau précédente interrompue sont ainsi correctement détectés.
            2. Décision de mise à niveau
                * Même version déjà en cours : l'état de la pile est affiché et le script s'arrête.
                * Version cible plus ancienne : **refus**. BunkerWeb n'a pas de migration de retour arrière ; le planificateur ne démarrerait pas et redémarrerait en boucle. Voir [Retour arrière](#rollback) pour la marche à suivre.
                * Sinon : demande de confirmation (ou exécution directe avec `-y`).
            3. Sauvegarde préalable
                * Exécute `bwcli plugin backup save` dans le conteneur du planificateur et copie l'archive sur l'hôte.
                * Destination : `--backup-dir`, ou un chemin généré du type `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Interrompt la mise à niveau si la sauvegarde échoue, sauf si vous passez `--no-auto-backup`.
                * Ignorée pour les piles `worker`, `ui` et `api`, qui n'ont pas de base de données.
            4. Mise à jour des fichiers
                * Le `.env` est réécrit avec le nouveau tag d'image ; toute entrée que vous avez ajoutée à la main est conservée.
                * Le `docker-compose.yml` n'est régénéré que s'il correspond encore à ce que le script avait produit : vos modifications locales survivent donc. Utilisez `--overwrite-compose` pour régénérer malgré tout un fichier ordinaire. Les fichiers Compose en lien symbolique sont toujours préservés. Une copie `.bak.<horodatage>` est conservée dans les deux cas.
            5. Application et vérification
                * `docker compose pull`, puis `docker compose up -d` : seuls les conteneurs dont l'image a changé sont recréés, l'interruption est donc plus courte qu'avec un cycle `down`/`up` complet.
                * Si une étape échoue avant la recréation, le `.env` précédent et le `docker-compose.yml` sont tous deux restaurés. Une fois la recréation commencée, le script ne rétablit pas automatiquement les binaires, car le schéma de la base de données peut déjà avoir changé.
                * Ensuite, le script vérifie les identifiants d'image attendus, l'état de santé des conteneurs et l'évolution des compteurs de redémarrage. Il exige deux observations saines espacées d'au moins dix secondes avant d'annoncer un succès ; les redémarrages passés d'un conteneur réutilisé ne font pas échouer à eux seuls une mise à niveau.
                * Si les services ne sont pas confirmés sains dans le délai d'attente, la pile reste en marche, rien n'est annulé et le script se termine avec le statut 2 au lieu de signaler une mise à niveau échouée ; accordez plus de temps à un premier démarrage lent avec `--docker-wait-timeout N`.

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
            | `--docker-wait-timeout N` | Secondes d'attente avant que la pile soit saine (par défaut : 600)                              |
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
                1. **Mettre à jour le fichier Docker Compose **: Mettez à jour le fichier Docker Compose pour utiliser la nouvelle version de l'image BunkerWeb.
                    ```yaml
                    services:
                        bunkerweb:
                            image: bunkerity/bunkerweb:1.6.21-rc1
                            ...
                        bw-scheduler:
                            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                            ...
                        bw-autoconf:
                            image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                            ...
                        bw-ui:
                            image: bunkerity/bunkerweb-ui:1.6.21-rc1
                            ...
                    ```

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

=== "Tout-en-un"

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
                docker pull bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

            5. **Recréez le conteneur** avec les mêmes options, en réutilisant le même volume `/data`, les mêmes ports et les mêmes variables d'environnement qu'avant :
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

        === "Docker Compose"

            6. **Mettez à jour le fichier Docker Compose** : mettez à jour le fichier Docker Compose pour utiliser la nouvelle version de l'image All-In-One.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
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
            La version peut également être consultée depuis l'interface Web dans *Support*.
        - Vérifiez dans l'interface Web que vos services, paramètres et configurations personnalisées sont intacts, et que vos sites sont toujours servis en HTTP/HTTPS.

=== "Linux"

    === "Mise à niveau facile à l'aide du script d'installation"

        * **Démarrage rapide** :

            Pour commencer, téléchargez le script d'installation et sa somme de contrôle, puis vérifiez l'intégrité du script avant de l'exécuter.

            ```bash
            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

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
                * Si la version demandée est égale à celle installée, il se termine sans rien modifier (les exécutions interactives proposent d'afficher l'état).
                * Si la version demandée est plus ancienne que celle installée, il refuse, avant de toucher à un paquet, à un verrou ou à un service, car la base de données n'est pas restaurée. Pour revenir en arrière, restaurez une sauvegarde comme décrit dans la section Rollback ci-dessous.
                * Si la version demandée est plus récente, il signale une mise à niveau.
            3. Vérification des paquets
                * Lit les versions de BunkerWeb et de NGINX requises par le paquet cible.
                * Enregistre puis supprime le `apt-mark hold` / `dnf versionlock` sur `bunkerweb` et `nginx` afin que les versions ciblées puissent être installées.
                * Exécute une vérification en téléchargement seul des deux paquets, de sorte qu'un paquet manquant ou introuvable arrête la mise à niveau avant que quoi que ce soit ne soit arrêté.
            4. (Facultatif) Sauvegarde automatique de pré-mise à niveau
                * Si `bwcli` le planificateur est disponible et que la sauvegarde automatique est activée, il crée une sauvegarde via le plugin de sauvegarde intégré.
                * Destination : soit le répertoire que vous avez fourni, `--backup-dir` soit un chemin généré tel que `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Vous pouvez désactiver cela avec `--no-auto-backup` (la sauvegarde manuelle devient alors de votre responsabilité).
                * Si la commande de sauvegarde échoue, le script s'arrête avant de remplacer les paquets. En mode interactif, vous pouvez continuer sans sauvegarde. Si `bwcli` est introuvable ou si le répertoire de sauvegarde ne peut pas être créé, il affiche un avertissement, ignore la sauvegarde et poursuit la mise à niveau.
            5. Repos du service
                * Arrête `bunkerweb`, `bunkerweb-api`, `bunkerweb-ui` et `bunkerweb-scheduler` (ceux qui sont en cours d'exécution) pour assurer une mise à niveau cohérente (correspond aux recommandations de la procédure manuelle).
            6. Exécution de la mise à niveau
                * Installe le nouveau paquet BunkerWeb et la version de NGINX qu'il requiert, même si NGINX était mis en attente ou verrouillé par version.
                * Réapplique les blocages/verrous de version pour geler les versions mises à niveau.
                * Redémarre les services qui tournaient avant la mise à niveau.
            7. Finalisation et état d'avancement
                * Affiche l'état de systemd pour les services principaux et les étapes suivantes.
                * Remplace le code de l'application et les fichiers gérés. Vos fichiers de configuration sont conservés, et le scheduler migre le schéma de la base de données vers la nouvelle version à son démarrage.

            Comportements clés / notes :

            * Le script ne modifie pas votre `/etc/bunkerweb/variables.env`, mais le scheduler exécute la migration de la base de données (`alembic upgrade head`) à son démarrage sur la nouvelle version, et le schéma n'est jamais restauré.
            * Un retour en arrière exige une sauvegarde de pré-mise à niveau vérifiée. Si la sauvegarde automatique a été ignorée, a échoué ou était désactivée, faites et vérifiez une sauvegarde manuelle avant la mise à niveau, puis restaurez-la avec la section Restauration ci-dessous.
            * Si l'installation du paquet échoue, le script redémarre les services qu'il a arrêtés et rétablit vos blocages ou verrous de version d'origine lorsqu'il peut vérifier l'état des paquets. Sinon, il les laisse tels quels et affiche les commandes de récupération.
            * Les journaux de dépannage restent dans `/var/log/bunkerweb/`.

        * **Comportement selon le mode** :

            - La mise à niveau conserve votre type d'installation. Elle lit le marqueur `/usr/share/bunkerweb/INSTALL_TYPE` et, sur les hôtes plus anciens qui n'en ont pas, déduit le type à partir des unités systemd. Pour choisir explicitement le type, utilisez `--full`, `--manager`, `--worker`, `--scheduler-only`, `--ui-only` ou `--api-only`. Si vous choisissez un type différent de celui détecté, ajoutez `--force-type-change`.
            - Le script vérifie les arguments avant de détecter la mise à niveau. Par exemple, si vous indiquez `--worker` en mode non interactif, vous devez aussi fournir `--manager-ip`. Lors de la mise à niveau, le script saute les étapes de configuration d'une nouvelle installation et redémarre les services qui étaient actifs auparavant.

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
            # Upgrade to 1.6.21~rc1 interactively (will prompt for backup)
            sudo ./install-bunkerweb.sh --version 1.6.21~rc1

            # Non-interactive upgrade with automatic backup to custom directory
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --backup-dir /var/backups/bw-2025-01 -y

            # Silent unattended upgrade (logs suppressed) – relies on default auto-backup
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 -y -q

            # Perform a dry run (plan) without applying changes
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --dry-run

            # Upgrade skipping automatic backup (NOT recommended)
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --no-auto-backup -y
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
                        sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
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
                        sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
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
                        sudo systemctl start bunkerweb-ui
                        sudo systemctl start bunkerweb-scheduler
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

=== "Tout-en-un"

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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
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
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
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
                        image: bunkerity/bunkerweb:1.6.21-rc1
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.6.21-rc1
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
                    sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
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
                    sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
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
                sudo systemctl start bunkerweb-ui
                sudo systemctl start bunkerweb-scheduler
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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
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
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Rétrograder BunkerWeb**.
        - Rétrogradez BunkerWeb vers la version précédente en suivant les mêmes étapes que lors de la mise à niveau de BunkerWeb dans la [page d'intégration Linux](integrations.md#linux)

## Vérifier une version

Vérifiez ce que vous téléchargez avant d'installer ou de mettre à niveau. Une version est signée à trois niveaux :

- le tag Git est signé avec la clé GPG d'un responsable de publication, et le workflow de publication refuse de construire un tag que GitHub ne peut pas vérifier ;
- les images de conteneur et les paquets Linux portent une attestation de provenance de build signée, créée par le workflow de publication lui-même ;
- la release GitHub liste la somme de contrôle SHA-256 de chaque paquet.

Les attestations sont sans clé : elles reposent sur [Sigstore](https://www.sigstore.dev/) et sur l'identité du workflow GitHub Actions, si bien qu'aucune clé de signature privée n'existe nulle part. Le vérificateur contrôle que l'artefact a été construit par `.github/workflows/release.yml` de `bunkerity/bunkerweb`, pour le tag de la version, à partir du commit taggé.

!!! info "Les attestations commencent avec la version 1.6.18 rc2"
    Les versions antérieures n'ont qu'un tag signé. Les commandes ci-dessous nécessitent la [GitHub CLI](https://cli.github.com/) 2.68 ou ultérieure, connectée avec `gh auth login`.

Les commandes partagent deux variables. Définissez-les pour la version à vérifier :

```bash
VERSION=1.6.21~rc1
TAG="v${VERSION//\~/-}"
```

### Signature du tag

Les clés publiques des responsables de publication sont publiées sur leurs comptes GitHub. Un avertissement GPG indiquant que la clé n'est pas certifiée est normal : comparez plutôt l'empreinte affichée avec les deux ci-dessous.

```bash
curl -fsSL https://github.com/TheophileDiot.gpg | gpg --import
curl -fsSL https://github.com/fl0ppy-d1sk.gpg | gpg --import

git init -q bunkerweb-verify && cd bunkerweb-verify
git fetch --depth 1 https://github.com/bunkerity/bunkerweb.git tag "$TAG"
git verify-tag "$TAG"
```

La sortie doit contenir `Good signature` et l'empreinte de la clé primaire du responsable de publication qui a créé le tag : `4821 439D 531B 030E 5DCC  F1F7 7C44 E4D7 7426 28F8` pour Théophile Diot, `BBB2 5DF4 31F9 C568 D56C  748D D34B 4FF9 11F7 40D1` pour Florian Pitance.

### Images de conteneur

L'attestation est liée au digest de l'index de l'image : elle est donc identique sur Docker Hub, sur GitHub Container Registry et sur le miroir GitLab. Affichez le digest de l'image que vous avez téléchargée, puis vérifiez-le :

```bash
docker buildx imagetools inspect "bunkerity/bunkerweb:${TAG#v}" --format '{{json .Manifest.Digest}}'

gh attestation verify "oci://docker.io/bunkerity/bunkerweb:${TAG#v}" \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

`Verification succeeded!` signifie que le digest a été signé par le workflow de publication pour ce tag. La commande échoue si l'image n'a pas d'attestation ou si un autre workflow ou dépôt l'a signée. Remplacez le nom de l'image pour contrôler `bunkerweb-scheduler`, `bunkerweb-autoconf`, `bunkerweb-ui`, `bunkerweb-api` ou `bunkerweb-all-in-one`, et utilisez `ghcr.io/bunkerity/...` ou `registry.gitlab.com/bunkerity/bunkerweb/...` pour les autres registres. Utilisez `oci://docker.io/bunkerity/bunkerweb@sha256:<digest>` pour vérifier exactement l'image que vous exécutez.

### Paquets Linux

Les paquets sont publiés sur packagecloud. Téléchargez le fichier `.deb` ou `.rpm` que vous comptez installer et vérifiez-le :

```bash
gh attestation verify ./bunkerweb_${VERSION}-1_amd64.deb \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

La release liste aussi la somme de contrôle SHA-256 de chaque paquet dans `release-manifest.json`. Vérifiez le manifeste avec sa propre somme de contrôle, puis le paquet avec le manifeste, en choisissant l'entrée de votre distribution (`ubuntu`, `ubuntu-noble`, `ubuntu-jammy`, `debian-bookworm`, `debian-trixie`, `fedora-44`, `fedora-45`, `rhel-8`, `rhel-9` ou `rhel-10`) et de votre plateforme (`linux/amd64` ou `linux/arm64`) :

```bash
curl -fsSL -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json" \
  -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json.sha256"
sha256sum -c release-manifest.json.sha256

jq -r '.packages[] | select(.distro == "debian-bookworm" and .platform == "linux/amd64") | "\(.sha256)  \(.filename)"' release-manifest.json | sha256sum -c
```

Exécutez la dernière commande dans le répertoire qui contient le paquet. Le manifeste ne liste que des sommes de contrôle : c'est l'attestation qui prouve qui a construit le paquet.

La version GitHub contient aussi `bunkerweb-${TAG#v}.intoto.jsonl`, les lots d'attestations de chaque image et de chaque paquet. `gh attestation verify <fichier> --bundle bunkerweb-${TAG#v}.intoto.jsonl --repo bunkerity/bunkerweb` vérifie un paquet téléchargé à partir de ce fichier, sans récupérer son attestation auprès de GitHub.
