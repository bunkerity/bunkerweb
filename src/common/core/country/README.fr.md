Le plugin Country active le géo‑blocage et permet de restreindre l’accès selon la localisation géographique des visiteurs. Utile pour la conformité régionale, limiter la fraude associée à des zones à risque et appliquer des restrictions de contenu selon les frontières.

Comment ça marche :

1. À chaque visite, BunkerWeb détermine le pays d’origine via l’adresse IP.
2. Votre configuration définit une liste blanche (autorisés) ou noire (bloqués).
3. En liste blanche : seuls les pays listés sont autorisés.
4. En liste noire : les pays listés sont refusés.
5. Le résultat est mis en cache pour les visites répétées.

### Comment l’utiliser

1. Stratégie : choisir liste blanche (peu de pays autorisés) ou liste noire (bloquer certains pays).
2. Codes ou groupes : ajoutez des codes ISO 3166‑1 alpha‑2 (US, GB, FR) et/ou des tokens de groupe pris en charge (comme `@EU`, `@SCHENGEN`) à `WHITELIST_COUNTRY` ou `BLACKLIST_COUNTRY`.
3. Application : une fois configuré, la restriction s’applique à tous les visiteurs.
4. Suivi : consultez la [web UI](web-ui.md) pour les statistiques par pays.

### Paramètres

| Paramètre                     | Défaut | Contexte  | Multiple | Description                                                                                                                                                                                                              |
| ----------------------------- | ------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `WHITELIST_COUNTRY`           |        | multisite | non      | Liste blanche : codes pays et/ou tokens de groupe, séparés par des espaces. Seuls ces pays sont autorisés.                                                                                                               |
| `BLACKLIST_COUNTRY`           |        | multisite | non      | Liste noire : codes pays et/ou tokens de groupe, séparés par des espaces. Ces pays sont bloqués.                                                                                                                         |
| `COUNTRY_IGNORE_URI`          |        | multisite | non      | URI ignorée : liste de motifs regex PCRE, séparés par des espaces, pour les URI à exclure de la vérification du pays. Les motifs sont vérifiés sur le chemin normalisé, seul ou suivi de `?` et de la chaîne de requête. |
| `COUNTRY_IGNORE_HEADER_NAME`  |        | multisite | oui      | Nom d’en-tête : nom d’un en-tête de requête permettant à la requête de contourner la vérification du pays. Paires numérotées : `_NAME_1` va avec `_VALUE_1`.                                                             |
| `COUNTRY_IGNORE_HEADER_VALUE` |        | multisite | oui      | Valeur d’en-tête : expression régulière PCRE que la valeur de l’en-tête doit satisfaire. Laisser vide pour ne tester que la présence de l’en-tête.                                                                       |

!!! warning "Ancrez les motifs d’exclusion au début du chemin"
    `COUNTRY_IGNORE_URI` est comparé deux fois : au chemin normalisé, puis à ce chemin suivi de `?` et de la query string envoyée par le client. Un motif qui n’est pas ancré au début, comme `\.css$` ou `/static/`, peut donc correspondre à l’intérieur d’une requête forgée (`/login?a=x.css`, `/login?next=/static/`) et contourner le contrôle du pays. Commencez le motif par `^` et empêchez-le de dépasser le chemin avec `[^?]*` : `^/static/` ou `^[^?]*\.css$`.

!!! warning "Une règle d’en-tête est un secret partagé"
    N’importe quel client peut envoyer un en-tête : une règle d’en-tête est donc un jeton porteur, pas un contrôle réseau. À servir uniquement en HTTPS, avec une regex ancrée par `^` et `$` (la recherche n’est pas ancrée par défaut, `abc` correspond aussi à `xabcx`), et une valeur à faire tourner. Si BunkerWeb est derrière un proxy, ce proxy doit écraser toute copie de l’en-tête envoyée par le client. Ces règles ne valent qu’en HTTP : un service stream ne transporte aucun en-tête de requête, rien n’y correspond donc.

### Groupes de pays pris en charge

Vous pouvez utiliser des tokens de groupe préfixés par `@`. Ils sont étendus côté serveur en pays membres :

- `@EU` : États membres de l’Union européenne.
- `@SCHENGEN` : pays de l’espace Schengen.
- `@EEA` : Espace économique européen (`@EU` + Islande, Liechtenstein, Norvège).
- `@BENELUX` : Belgique, Pays-Bas, Luxembourg.
- `@DACH` : zone germanophone de référence (Allemagne, Autriche, Suisse).
- `@NORDICS` : pays nordiques (Danemark, Finlande, Islande, Norvège, Suède).
- `@USMCA` : zone de l’accord USMCA (États-Unis, Canada, Mexique).
- `@FIVE_EYES` : pays de l’alliance de renseignement Five Eyes.
- `@ASEAN` : États membres de l’ASEAN en Asie du Sud-Est.
- `@GCC` : États membres du Conseil de coopération du Golfe.
- `@G7` : pays du Groupe des Sept.
- `@LATAM` : ensemble Amérique latine utilisé par ce plugin.

!!! tip "Liste blanche vs noire"
    Choisissez l’approche adaptée à vos besoins :

    - Utilisez la liste blanche pour restreindre l’accès à un petit nombre de pays.
    - Utilisez la liste noire pour bloquer des régions problématiques tout en autorisant le reste.

!!! warning "Priorité"
    Si une liste blanche et une liste noire sont définies, la liste blanche a priorité : si le pays n’y figure pas, l’accès est refusé.

!!! warning "Une liste d’autorisation refuse l’accès quand la recherche échoue"
    Avec `WHITELIST_COUNTRY` défini, une requête dont le pays ne peut pas être déterminé (base GeoIP illisible, adresse absente de la base) est refusée, car une liste d’autorisation n’admet qu’un pays listé. Le refus n’est pas mis en cache : la requête suivante cherche de nouveau l’adresse. Un service qui n’utilise que `BLACKLIST_COUNTRY` laisse passer une telle requête.

!!! info "Détection du pays"
    Le pays d'origine provient de la base gérée par le plugin [GeoIP](#geoip). Par défaut il s'agit de la base gratuite [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite), rafraîchie quotidiennement ; vous pouvez la remplacer par MaxMind ou par votre propre base sans toucher à ce plugin.

### Exemples

=== "Liste blanche uniquement"

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "Liste noire uniquement"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "UE uniquement"

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "Groupe + pays explicites"

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "Blocage pays à risque"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```
