Les attaquants utilisent souvent des outils automatisés (bots) pour tenter d’exploiter votre site. Pour s’en protéger, BunkerWeb inclut une fonctionnalité « Antibot » qui demande aux utilisateurs de prouver qu’ils sont humains. Si un utilisateur réussit le défi, il obtient l’accès à votre site. Cette fonctionnalité est désactivée par défaut.

Comment ça marche :

1. Lorsqu’un utilisateur visite votre site, BunkerWeb vérifie s’il a déjà réussi un défi antibot.
2. Sinon, l’utilisateur est redirigé vers une page de défi.
3. L’utilisateur doit compléter le défi (ex. résoudre un CAPTCHA, exécuter du JavaScript).
4. Si le défi est réussi, l’utilisateur est redirigé vers la page initialement demandée et peut naviguer normalement.

### Comment l’utiliser

Suivez ces étapes pour activer et configurer Antibot :

1. Choisir un type de défi : décidez du mécanisme à utiliser (ex. [captcha](#__tabbed_3_3), [hcaptcha](#__tabbed_3_5), [capjs](#__tabbed_3_8), [javascript](#__tabbed_3_2)).
2. Activer la fonctionnalité : définissez le paramètre `USE_ANTIBOT` sur le type choisi dans votre configuration BunkerWeb.
3. Configurer les paramètres : ajustez les autres paramètres `ANTIBOT_*` si nécessaire. Pour reCAPTCHA, hCaptcha et Turnstile, créez un compte auprès du service choisi et obtenez des clés API. Pour mCaptcha et Cap.js, vous pouvez auto-héberger le fournisseur ou utiliser un service hébergé, puis configurer la clé de site et la clé secrète requises.
4. Important : assurez‑vous que `ANTIBOT_URI` est une URL unique de votre site et qu’elle n’est pas utilisée ailleurs.

!!! important "À propos du paramètre `ANTIBOT_URI`"
    Assurez‑vous que `ANTIBOT_URI` est une URL unique de votre site et qu’elle n’est pas utilisée ailleurs.

!!! warning "Sessions en environnement cluster"
    La fonction antibot utilise des cookies pour suivre si un utilisateur a complété le défi. Si vous exécutez BunkerWeb en cluster (plusieurs instances), vous devez configurer correctement la gestion des sessions : définissez `SESSIONS_SECRET` et `SESSIONS_NAME` avec les mêmes valeurs sur toutes les instances BunkerWeb. Sinon, les utilisateurs pourront être invités à répéter le défi. Plus d’informations sur la configuration des sessions [ici](#sessions).

### Paramètres communs

Les paramètres suivants sont partagés par tous les mécanismes de défi :

| Paramètre              | Valeur par défaut | Contexte  | Multiple | Description                                                                                                                                                 |
| ---------------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge`      | multisite | non      | URL du défi : l’URL vers laquelle les utilisateurs sont redirigés pour compléter le défi. Veillez à ce que cette URL ne soit pas utilisée pour autre chose. |
| `ANTIBOT_TIME_RESOLVE` | `1m`              | multisite | non      | Délai du défi : temps maximum (en secondes) pour compléter le défi. Au‑delà, un nouveau défi est généré. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `ANTIBOT_TIME_VALID`   | `1d`              | multisite | non      | Validité du défi : durée (en secondes) pendant laquelle un défi réussi reste valide. Passé ce délai, un nouveau défi sera requis. Accepte un suffixe de durée (ms, s, m, h, d, w, M, y) ; un nombre sans suffixe est en secondes. |
| `ANTIBOT_SUCCESS_URI`  |                   | multisite | non      | URL de redirection après succès : une URL fixe vers laquelle rediriger les utilisateurs après qu’ils ont résolu le défi, au lieu de la page initialement demandée. Laissez vide pour renvoyer les utilisateurs vers leur destination d’origine.                           |

### Exclure du trafic des défis

BunkerWeb permet d’indiquer certains utilisateurs, IP ou requêtes qui doivent contourner totalement le défi antibot. Utile pour des services de confiance, réseaux internes ou des pages à laisser toujours accessibles :

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                               |
| ----------------------------- | ------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |        | multisite | non      | URL exclues : liste d’expressions régulières d’URI séparées par des espaces qui doivent contourner le défi. Les motifs sont vérifiés sur le chemin normalisé, seul ou suivi de `?` et de la query string. |
| `ANTIBOT_INCLUDE_URI`          |        | multisite | non      | URL incluses : motifs PCRE séparés par des espaces pour les seules URI soumises au défi. Vide signifie toutes les URI. Le chemin normalisé est vérifié, seul ou avec `?` et la query string. `ANTIBOT_IGNORE_URI` est prioritaire. |
| `ANTIBOT_IGNORE_IP`           |        | multisite | non      | IP exclues : liste d’adresses IP ou de plages CIDR séparées par des espaces qui doivent contourner le défi.                                                                                               |
| `ANTIBOT_IGNORE_RDNS`         |        | multisite | non      | rDNS exclu : liste de suffixes de DNS inversés séparés par des espaces qui doivent contourner le défi.                                                                                                    |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`  | multisite | non      | IP publiques uniquement : si `yes`, ne faire des vérifications rDNS que sur des IP publiques.                                                                                                             |
| `ANTIBOT_IGNORE_ASN`          |        | multisite | non      | ASN exclus : liste de numéros d’ASN séparés par des espaces qui doivent contourner le défi.                                                                                                               |
| `ANTIBOT_IGNORE_USER_AGENT`   |        | multisite | non      | User‑Agents exclus : liste de motifs regex d’User‑Agent séparés par des espaces qui doivent contourner le défi.                                                                                           |
| `ANTIBOT_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner le défi antibot. Paires numérotées : `_NAME_1` va avec `_VALUE_1`.                                                      |
| `ANTIBOT_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.                                                        |
| `ANTIBOT_IGNORE_COUNTRY`      |        | multisite | non      | Pays exclus : liste de codes pays ISO 3166-1 alpha-2 séparés par des espaces qui doivent contourner le défi.                                                                                              |
| `ANTIBOT_ONLY_COUNTRY`        |        | multisite | non      | Pays ciblés : liste de codes pays ISO 3166-1 alpha-2 qui doivent résoudre le défi. Les autres pays sont ignorés.                                                                                          |

!!! warning "Une règle d’en-tête est un secret partagé"
    N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

!!! note "Comportement des paramètres basés sur le pays"
      - Lorsque `ANTIBOT_IGNORE_COUNTRY` et `ANTIBOT_ONLY_COUNTRY` sont définis, la liste d’exclusion est prioritaire : un pays présent dans les deux listes contourne le défi.
      - Les adresses IP privées ou inconnues contournent le défi lorsque `ANTIBOT_ONLY_COUNTRY` est défini, car aucun code pays ne peut être déterminé.

!!! tip "Partager l’état du défi entre sous-domaines"
    L’état antibot (y compris `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` et `cookie`) est conservé dans le [cookie de session](#sessions) de BunkerWeb. Par défaut, ce cookie est limité à l’hôte exact qui l’a émis. Ainsi, un utilisateur qui résout le défi sur `a.example.com` devra le résoudre à nouveau sur `b.example.com`. Pour résoudre le défi une seule fois pour tous les sous-domaines frères d’un même domaine enregistrable, définissez [`SESSIONS_DOMAIN`](#sessions) sur le domaine parent (par exemple `example.com`) **pour chaque serveur concerné**. `SESSIONS_DOMAIN` est un paramètre multisite : configurez-le par serveur afin que des tenants non liés hébergés sur la même instance BunkerWeb ne reçoivent jamais un attribut `Domain` partagé entre tenants.

!!! warning "Ancrer les motifs d’exclusion au début du chemin"
    `ANTIBOT_IGNORE_URI` est évalué deux fois : sur le chemin normalisé, puis sur ce chemin suivi de `?` et de la query string envoyée par le client. Un motif non ancré au début, comme `\.css$` ou `/static/`, peut donc correspondre dans une query forgée (`/login?a=x.css`, `/login?next=/static/`) et contourner le défi. Commencez le motif par `^` et empêchez-le de dépasser le chemin avec `[^?]*` : `^/static/` ou `^[^?]*\.css$`.

Exemples :

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  Déclenche le défi uniquement pour `/search`, `/login` et leurs sous-chemins ; une liste vide couvre toutes les URI. Les motifs ne sont pas ancrés : `^/search` seul correspond aussi à `/searchengine`.

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  Exclut toutes les URI commençant par `/api/`, `/webhook/` ou `/assets/`.

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  Exclut du défi antibot la requête exacte `/index.php?a=b&c=d`.

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  Exclut le réseau interne `192.168.1.0/24` et l’IP spécifique `10.0.0.1`.

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  Exclut les requêtes provenant d’hôtes dont le DNS inversé se termine par `googlebot.com` ou `bingbot.com`.

!!! info "DNS inversé à confirmation directe (FCrDNS)"
    Les suffixes `ANTIBOT_IGNORE_RDNS` font l’objet d’une confirmation directe : le nom d’hôte PTR correspondant est résolu de nouveau vers une IP et le défi n’est ignoré que lorsque celle-ci correspond à l’IP du client. Un PTR qui ne peut pas être confirmé de cette façon est considéré comme une usurpation possible et le défi reste appliqué. Cela empêche un attaquant qui contrôle son propre enregistrement PTR de le définir sur un suffixe ignoré (par exemple `.googlebot.com`) pour contourner le défi.

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  Exclut les requêtes des ASN 15169 (Google) et 8075 (Microsoft).

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  Exclut les requêtes dont le User-Agent correspond au motif regex spécifié.

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  Contourne le défi antibot pour les visiteurs situés aux États-Unis ou au Canada.

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  Ne défie que les visiteurs provenant de Chine ou de Russie. Les requêtes d’autres pays (ou d’adresses IP privées) contournent le défi.

### Mécanismes de défi

=== "Cookie"

    Le défi Cookie est un mécanisme léger qui repose sur l’installation d’un cookie dans le navigateur de l’utilisateur. Lorsqu’un utilisateur accède au site, le serveur envoie un cookie au client. Lors des requêtes suivantes, le serveur vérifie la présence de ce cookie pour confirmer que l’utilisateur est légitime. Cette méthode est simple et efficace pour une protection de base contre les bots sans nécessiter d’interaction supplémentaire de l’utilisateur.

    **Comment ça marche :**

    1. Le serveur génère un cookie unique et l’envoie au client.
    2. Le client doit renvoyer le cookie dans les requêtes suivantes.
    3. Si le cookie est manquant ou invalide, l’utilisateur est redirigé vers la page de défi.

    **Paramètres :**

    | Paramètre     | Défaut | Contexte  | Multiple | Description                                                       |
    | ------------- | ------ | --------- | -------- | ----------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`   | multisite | non      | Activer Antibot : définir sur `cookie` pour activer ce mécanisme. |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "JavaScript"

    Le défi JavaScript demande au client de résoudre une tâche de calcul en utilisant JavaScript. Ce mécanisme garantit que le client a activé JavaScript et peut exécuter le code requis, ce qui est généralement hors de portée de la plupart des bots.

    **Comment ça marche :**

    1. Le serveur envoie un script JavaScript au client.
    2. Le script effectue une tâche de calcul (par exemple, un hachage) et soumet le résultat au serveur.
    3. Le serveur vérifie le résultat pour confirmer la légitimité du client.

    **Fonctionnalités clés :**

    - Le défi génère dynamiquement une tâche unique pour chaque client.
    - La tâche de calcul implique un hachage avec des conditions spécifiques (par exemple, trouver un hachage avec un certain préfixe).

    Le coût du défi se règle avec `ANTIBOT_JAVASCRIPT_DIFFICULTY`, en bits de zéros de poids fort (16 à 28, défaut 16) ; chaque bit supplémentaire double le temps moyen de résolution. Si vous utilisez des pages de défi JavaScript personnalisées PRO, régénérez-les avant d'augmenter ce réglage au-dessus de la valeur par défaut, sinon elles continuent de prouver l'ancienne difficulté, plus basse, et sont rejetées.

    **Paramètres :**

    | Paramètre                       | Défaut | Contexte  | Multiple | Description                                                           |
    | ------------------------------ | ------ | --------- | -------- | --------------------------------------------------------------------- |
    | `USE_ANTIBOT`                   | `no`   | multisite | non      | Activer Antibot : définir sur `javascript` pour activer ce mécanisme. |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY` | `16`   | multisite | non      | Difficulté JavaScript : difficulté de preuve de travail en bits de zéros de poids fort (16 à 28). |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Captcha"

    Le défi Captcha est un mécanisme maison qui génère des défis basés sur des images, entièrement hébergés dans votre environnement BunkerWeb. Il teste la capacité des utilisateurs à reconnaître et interpréter des caractères aléatoires, garantissant que les bots automatisés sont bloqués efficacement sans dépendre de services externes.

    **Comment ça marche :**

    1. Le serveur génère une image CAPTCHA contenant des caractères aléatoires.
    2. L’utilisateur doit saisir les caractères affichés dans l’image dans un champ de texte.
    3. Le serveur valide la saisie de l’utilisateur par rapport au CAPTCHA généré.

    **Fonctionnalités clés :**

    - Entièrement auto-hébergé, éliminant le besoin d’API tierces.
    - Les défis générés dynamiquement assurent l’unicité pour chaque session utilisateur.
    - Utilise un jeu de caractères personnalisable pour la génération du CAPTCHA.

    **Caractères pris en charge :**

    Le système CAPTCHA prend en charge les types de caractères suivants :

    - **Lettres :** Toutes les lettres minuscules (a-z) et majuscules (A-Z)
    - **Chiffres :** 2, 3, 4, 5, 6, 7, 8, 9 (exclut 0 et 1 pour éviter toute confusion)
    - **Caractères spéciaux :** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    Pour obtenir la liste complète des caractères pris en charge, consultez la [table des caractères de la police](https://www.dafont.com/moms-typewriter.charmap?back=theme) utilisée pour le CAPTCHA.

    **Paramètres :**

    | Paramètre                  | Défaut                                                 | Contexte  | Multiple | Description                                                                                                                                                                                                                                               |
    | -------------------------- | ------------------------------------------------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | multisite | non      | **Activer Antibot :** définir sur `captcha` pour activer ce mécanisme.                                                                                                                                                                                    |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | multisite | non      | **Alphabet du Captcha :** une chaîne de caractères à utiliser pour générer le CAPTCHA. Caractères pris en charge : toutes les lettres (a-z, A-Z), les chiffres 2-9 (exclut 0 et 1), et les caractères spéciaux : ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "reCAPTCHA"

    reCAPTCHA de Google propose une validation des utilisateurs qui s’exécute en arrière‑plan (v3) pour attribuer un score basé sur le comportement. Un score inférieur au seuil configuré déclenchera une vérification supplémentaire ou bloquera la requête. Pour les défis visibles (v2), les utilisateurs doivent interagir avec le widget reCAPTCHA avant de continuer.

    Il existe désormais deux manières d’intégrer reCAPTCHA :
    - La version classique (clés site/secret, point de terminaison de vérification v2/v3)
    - La nouvelle version utilisant Google Cloud (ID de projet + clé API). La version classique reste disponible et peut être activée avec `ANTIBOT_RECAPTCHA_CLASSIC`.

    Pour la version classique, obtenez vos clés de site et secrète depuis la [console d’administration de Google reCAPTCHA](https://www.google.com/recaptcha/admin).
    Pour la nouvelle version, créez une clé reCAPTCHA dans votre projet Google Cloud et utilisez l’ID du projet ainsi qu’une clé API (voir la [console reCAPTCHA de Google Cloud](https://console.cloud.google.com/security/recaptcha)). Une clé de site est toujours requise.

    **Paramètres :**

    | Paramètre                      | Défaut | Contexte  | Multiple | Description                                                                                                         |
    | ------------------------------ | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                  | `no`   | multisite | non      | Activer Antibot : définir sur `recaptcha` pour activer ce mécanisme.                                                |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`  | multisite | non      | Utiliser reCAPTCHA classique. Mettre à `no` pour utiliser la nouvelle version basée sur Google Cloud.               |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |        | multisite | non      | Clé de site reCAPTCHA. Requise pour les deux versions.                                                              |
    | `ANTIBOT_RECAPTCHA_SECRET`     |        | multisite | non      | Clé secrète reCAPTCHA. Requise pour la version classique uniquement.                                                |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |        | multisite | non      | ID de projet Google Cloud. Requis pour la nouvelle version uniquement.                                              |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |        | multisite | non      | Clé API Google Cloud utilisée pour appeler l’API reCAPTCHA Enterprise. Requise pour la nouvelle version uniquement. |
    | `ANTIBOT_RECAPTCHA_JA3`        |        | multisite | non      | Empreinte TLS JA3 optionnelle à inclure dans les évaluations Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_JA4`        |        | multisite | non      | Empreinte TLS JA4 optionnelle à inclure dans les évaluations Enterprise.                                            |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`  | multisite | non      | Score minimum requis pour passer (s’applique à la v3 classique et à la nouvelle version).                           |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "hCaptcha"

    Lorsqu’il est activé, hCaptcha offre une alternative efficace à reCAPTCHA en vérifiant les interactions des utilisateurs sans reposer sur un mécanisme de score. Il met les utilisateurs au défi avec un test simple et interactif pour confirmer leur légitimité.

    Pour intégrer hCaptcha avec BunkerWeb, vous devez obtenir les informations d’identification nécessaires depuis le tableau de bord hCaptcha sur [hCaptcha](https://www.hcaptcha.com). Ces informations incluent une clé de site et une clé secrète.

    **Paramètres :**

    | Paramètre                  | Défaut | Contexte  | Multiple | Description                                                         |
    | -------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`   | multisite | non      | Activer Antibot : définir sur `hcaptcha` pour activer ce mécanisme. |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |        | multisite | non      | Clé site hCaptcha.                                                  |
    | `ANTIBOT_HCAPTCHA_SECRET`  |        | multisite | non      | Clé secrète hCaptcha.                                               |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Turnstile"

    Turnstile est un mécanisme de défi moderne et respectueux de la vie privée qui s’appuie sur la technologie de Cloudflare pour détecter et bloquer le trafic automatisé. Il valide les interactions des utilisateurs de manière transparente et en arrière-plan, réduisant les frictions pour les utilisateurs légitimes tout en décourageant efficacement les bots.

    Pour intégrer Turnstile avec BunkerWeb, assurez-vous d’obtenir les informations d’identification nécessaires depuis [Cloudflare Turnstile](https://www.cloudflare.com/turnstile).

    **Paramètres :**

    | Paramètre                   | Défaut | Contexte  | Multiple | Description                                                          |
    | --------------------------- | ------ | --------- | -------- | -------------------------------------------------------------------- |
    | `USE_ANTIBOT`               | `no`   | multisite | non      | Activer Antibot : définir sur `turnstile` pour activer ce mécanisme. |
    | `ANTIBOT_TURNSTILE_SITEKEY` |        | multisite | non      | Clé site Turnstile (Cloudflare).                                     |
    | `ANTIBOT_TURNSTILE_SECRET`  |        | multisite | non      | Clé secrète Turnstile (Cloudflare).                                  |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "mCaptcha"

    mCaptcha est un mécanisme de défi CAPTCHA alternatif qui vérifie la légitimité des utilisateurs en présentant un test interactif similaire à d’autres solutions antibot. Lorsqu’il est activé, il met les utilisateurs au défi avec un CAPTCHA fourni par mCaptcha, s’assurant que seuls les utilisateurs authentiques contournent les contrôles de sécurité automatisés.

    mCaptcha est conçu dans le respect de la vie privée. Il est entièrement conforme au RGPD, garantissant que toutes les données des utilisateurs impliquées dans le processus de défi respectent des normes strictes de protection des données. De plus, mCaptcha offre la flexibilité d’être auto-hébergé, permettant aux organisations de garder un contrôle total sur leurs données et leur infrastructure. Cette capacité d’auto-hébergement améliore non seulement la confidentialité, mais optimise également les performances et la personnalisation pour répondre aux besoins spécifiques de déploiement.

    Pour intégrer mCaptcha avec BunkerWeb, vous devez obtenir les informations d’identification nécessaires depuis la plateforme [mCaptcha](https://mcaptcha.org/) ou votre propre fournisseur. Ces informations incluent une clé de site et une clé secrète pour la vérification.

    **Paramètres :**

    | Paramètre                  | Défaut                      | Contexte  | Multiple | Description                                                         |
    | -------------------------- | --------------------------- | --------- | -------- | ------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                        | multisite | non      | Activer Antibot : définir sur `mcaptcha` pour activer ce mécanisme. |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | multisite | non      | Clé site mCaptcha.                                                  |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | multisite | non      | Clé secrète mCaptcha.                                               |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | multisite | non      | Domaine à utiliser pour mCaptcha.                                   |

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) est un CAPTCHA de preuve de travail auto-hébergé, open source et respectueux de la vie privée. Au lieu de déléguer la vérification à un service tiers, vous exécutez vous-même le serveur Cap.js et BunkerWeb vérifie les jetons auprès de ce serveur.

    Utilisez l’URL frontend pour le point d’accès visible depuis le navigateur qui sert le widget. Si BunkerWeb peut joindre le serveur Cap.js via une adresse interne, définissez l’URL backend sur ce point d’accès interne ; sinon, laissez-la vide et BunkerWeb utilisera l’URL frontend pour `/siteverify`.

    **Paramètres :**

    | Paramètre                    | Défaut | Contexte  | Multiple | Description                                                                                                                    |
    | ---------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`                | `no`   | multisite | non      | Activer Antibot : définir sur `capjs` pour activer ce mécanisme.                                                               |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |        | multisite | non      | URL accessible depuis le navigateur du serveur Cap.js qui sert le widget.                                                       |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |        | multisite | non      | URL interne optionnelle que BunkerWeb utilise pour `/siteverify` ; si elle est vide, l’URL frontend est utilisée.              |
    | `ANTIBOT_CAPJS_SITEKEY`      |        | multisite | non      | Clé site Cap.js.                                                                                                               |
    | `ANTIBOT_CAPJS_SECRET`       |        | multisite | non      | Clé secrète Cap.js utilisée par BunkerWeb pour vérifier les jetons.                                                            |

    !!! note "Exigences d’exploitation"
        - Utilisez HTTPS pour `ANTIBOT_CAPJS_FRONTEND_URL` en production. Le worker du navigateur exige `crypto.subtle` dans un contexte sécurisé, et HTTPS empêche les modifications MITM du widget.
        - Configurez CORS sur la clé de site Cap.js pour autoriser l’origine protégée.
        - Définissez `ANTIBOT_CAPJS_FRONTEND_URL` et `ANTIBOT_CAPJS_BACKEND_URL` uniquement sur des origines : schéma, hôte et port optionnel, sans chemin.
        - Utilisez le widget Cap.js **0.1.48 ou ultérieur**. BunkerWeb diffuse une CSP stricte basée sur un nonce ; les widgets antérieurs cassent les défis d’instrumentation parce que le `<script>` inline injecté dans l’iframe `srcdoc` isolée ne propage pas le nonce. Si vous auto-hébergez `tiago2/cap`, épinglez une version récente (par ex. `tiago2/cap:3.1.2` ou plus récente) ou définissez `WIDGET_VERSION` à `0.1.48` ou plus.
        - Les **défis d’instrumentation** de Cap.js (activés par défaut) exécutent du JavaScript fourni par le serveur via `eval`, qu’un nonce ne peut pas autoriser. BunkerWeb exécute le widget dans une iframe isolée de même origine qui porte le `'unsafe-eval'` nécessaire, afin que la page de défi principale conserve une CSP stricte et sans `eval` — aucune configuration requise.

    Reportez‑vous aux [Paramètres communs](#parametres-communs) pour les options supplémentaires.

=== "ALTCHA"

    ALTCHA ajoute un défi par preuve de travail. Hébergez le widget et le point d’accès aux défis sur une origine HTTPS sous votre contrôle, par exemple `https://altcha.example.com`, et exploitez votre propre vérificateur. Servez le fichier `dist/altcha.js` du [paquet npm officiel `altcha@2.2.4`](https://www.npmjs.com/package/altcha/v/2.2.4) tel quel, sous forme de module JavaScript, sur `/assets/altcha.min.js`. Le cadre vérifie son intégrité. Fournissez des défis SHA v1 standard via `GET /v1/challenge?apiKey=<sitekey>` et omettez les réglages `X-Altcha-Config`. Autorisez l’origine HTTPS du site protégé dans la politique CORS du module et du point d’accès aux défis. Excluez les défis et leurs pages des caches partagés du proxy inverse ou du CDN.

    Utilisez un nom d’hôte DNS pour l’origine HTTPS accessible au navigateur et pour tout vérificateur HTTPS. Laissez `ANTIBOT_ALTCHA_BACKEND_URL` vide pour utiliser le frontend pour la vérification. Un vérificateur HTTP privé peut utiliser une adresse IP.

    | Paramètre                     | Valeur par défaut | Contexte  | Multiple | Description                                                        |
    | ----------------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------ |
    | `USE_ANTIBOT`                 | `no`              | multisite | non      | Sélectionnez `altcha` pour activer ce défi.                        |
    | `ANTIBOT_ALTCHA_FRONTEND_URL` |                   | multisite | non      | Origine HTTPS du widget et du point d’accès aux défis.             |
    | `ANTIBOT_ALTCHA_BACKEND_URL`  |                   | multisite | non      | Origine interne du vérificateur. Vide, utilise l’origine publique. |
    | `ANTIBOT_ALTCHA_SITEKEY`      |                   | multisite | non      | Clé de site publique envoyée au point d’accès aux défis.           |
    | `ANTIBOT_ALTCHA_SECRET`       |                   | multisite | non      | Secret serveur obligatoire pour la requête de vérification.        |

    Les deux URL sont des origines composées d’un schéma, d’un hôte et éventuellement d’un port. Réservez l’accès au vérificateur à BunkerWeb, même si le vérificateur partage l’origine publique. Le widget s’exécute dans un cadre isolé sur le site protégé.

    Le formulaire envoie `altcha` et `next` à BunkerWeb. BunkerWeb envoie `POST /v1/verify/signature` avec les champs JSON `"payload"` (la valeur du champ `altcha`) et `"secret"`. Seule une réponse HTTP 200 contenant un objet JSON avec `"verified": true` et une chaîne `"apiKey"` identique à la clé du site configurée est acceptée. Le vérificateur doit valider la preuve et son association au site, contrôler son expiration et la consommer de manière atomique une seule fois, toutes répliques confondues.

    Le widget et le SDK ALTCHA libres et gratuits s’utilisent avec un vérificateur fourni par l’exploitant et conforme à ce contrat v1. Sentinel est un produit payant distinct, à héberger soi-même. Vérifiez la conformité de la version exacte de Sentinel avant le déploiement. [Licences et comparaison des produits ALTCHA](https://altcha.org/docs/open-source-vs-paid/)

    **Helm avec un Ingress Kubernetes**

    Pour un service `app.example.com` déjà découvert par BunkerWeb, configurez d’abord le secret. Dans l’espace de noms du scheduler, créez un Secret nommé `altcha-app` avec la clé `secret`. Référencez-le dans ces valeurs Helm. Le préfixe `app.example.com_` limite le paramètre à ce service.

    ```yaml
    scheduler:
      extraEnvs:
        - name: app.example.com_ANTIBOT_ALTCHA_SECRET
          valueFrom:
            secretKeyRef:
              name: altcha-app
              key: secret
    ```

    Ajoutez ces annotations à l’Ingress existant. Attribuez à chaque service sa propre clé de site et le secret correspondant. Définissez ici les origines et la clé du site, et conservez le secret dans la référence ci-dessus.

    ```yaml
    metadata:
      annotations:
        bunkerweb.io/USE_ANTIBOT: "altcha"
        bunkerweb.io/ANTIBOT_ALTCHA_FRONTEND_URL: "https://altcha.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_BACKEND_URL: "https://altcha-verifier.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_SITEKEY: "app-site-key"
    ```

    Pour revenir en arrière, rétablissez l’ancienne valeur de `USE_ANTIBOT` et ses paramètres dans l’Ingress. Attendez que BunkerWeb applique les changements, puis vérifiez un défi avec le fournisseur précédent. Supprimez ensuite les paramètres ALTCHA inutilisés et la référence au Secret.

### Exemples de configuration

=== "Défi Cookie"

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi JavaScript"

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Captcha"

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    Remarque : l’exemple ci‑dessus utilise les chiffres 2‑9 et toutes les lettres, fréquemment utilisés pour les CAPTCHA. Vous pouvez personnaliser l’alphabet pour inclure des caractères spéciaux si nécessaire.

=== "Défi reCAPTCHA Classique"

    Exemple de configuration pour le reCAPTCHA classique (clés site/secret) :

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "yes"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi reCAPTCHA (nouveau)"

    Exemple de configuration pour le nouveau reCAPTCHA basé sur Google Cloud (ID de projet + clé API) :

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # Empreintes optionnelles pour améliorer les évaluations Enterprise
    # ANTIBOT_RECAPTCHA_JA3: "<empreinte-ja3>"
    # ANTIBOT_RECAPTCHA_JA4: "<empreinte-ja4>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi hCaptcha"

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Turnstile"

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi mCaptcha"

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Défi Cap.js"

    ```yaml
    USE_ANTIBOT: "capjs"
    ANTIBOT_CAPJS_FRONTEND_URL: "https://cap.example.com"
    ANTIBOT_CAPJS_BACKEND_URL: "http://cap-server:3000"
    ANTIBOT_CAPJS_SITEKEY: "your-site-key"
    ANTIBOT_CAPJS_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```
