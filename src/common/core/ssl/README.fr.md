Le plugin SSL fournit un chiffrement SSL/TLS robuste pour vos sites protégés par BunkerWeb. Il permet des connexions HTTPS sécurisées en configurant protocoles, suites cryptographiques et paramètres associés.

Comment ça marche :

1. Lors d’une connexion HTTPS, BunkerWeb gère la négociation SSL/TLS selon vos réglages.
2. Le plugin impose des protocoles modernes et des suites fortes, et désactive les options vulnérables.
3. Des paramètres de session optimisés améliorent les performances sans sacrifier la sécurité.
4. La présentation des certificats suit les bonnes pratiques pour compatibilité et sécurité.

!!! success "Avantages de sécurité"
    - **Protection des données :** chiffre les données en transit et empêche l’écoute ou les attaques de l’homme du milieu.
    - **Authentification :** vérifie l’identité de votre serveur auprès des clients.
    - **Intégrité :** garantit que les données n’ont pas été altérées pendant la transmission.
    - **Standards modernes :** configuration alignée sur les bonnes pratiques et standards de sécurité du secteur.

### Comment l’utiliser

1. Protocoles : choisissez les versions via `SSL_PROTOCOLS`.
2. Suites : sélectionnez un niveau via `SSL_CIPHERS_LEVEL` ou des suites personnalisées via `SSL_CIPHERS_CUSTOM`.
3. Redirections : configurez la redirection HTTP→HTTPS avec `AUTO_REDIRECT_HTTP_TO_HTTPS` et/ou `REDIRECT_HTTP_TO_HTTPS`.

### Paramètres

| Paramètre                     | Défaut            | Contexte  | Multiple | Description                                                                                    |
| ----------------------------- | ----------------- | --------- | -------- | ---------------------------------------------------------------------------------------------- |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | multisite | non      | Rediriger tout HTTP vers HTTPS.                                                                |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | multisite | non      | Redirection auto si HTTPS détecté.                                                             |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | multisite | non      | Protocoles SSL/TLS supportés (séparés par des espaces).                                        |
| `SSL_CIPHERS_LEVEL`           | `modern`          | multisite | non      | Niveau de sécurité des suites (`modern`, `intermediate`, `old`).                               |
| `SSL_CIPHERS_CUSTOM`          |                   | multisite | non      | Suites personnalisées (liste séparée par `:`) qui remplacent le niveau.                        |
| `SSL_ECDH_CURVE`              | `auto`            | multisite | non      | **Courbes ECDH SSL :** Liste séparée par `:` des courbes ECDH (groupes TLS) ou `auto` pour une sélection intelligente (PQC avec OpenSSL 3.5+). |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | multisite | non      | Taille du cache de session SSL (ex. `10m`, `512k`). Définir à `off` ou `none` pour désactiver. |

!!! tip "Test SSL Labs"
    Testez votre configuration via [Qualys SSL Labs](https://www.ssllabs.com/ssltest/). Une configuration BunkerWeb bien réglée atteint généralement A+.

!!! warning "Protocoles anciens"
    SSLv3, TLSv1.0 et TLSv1.1 sont désactivés par défaut (vulnérabilités connues). Activez‑les uniquement si nécessaire pour clients hérités.

### Échange de clés post-quantique

Avec la valeur par défaut `SSL_ECDH_CURVE=auto`, BunkerWeb propose le groupe hybride `X25519MLKEM768` (X25519 plus ML-KEM-768) avant les groupes classiques, tant que l’OpenSSL qui génère la configuration l’accepte. Un échange hybride conserve la protection de X25519 et y ajoute une part post-quantique : le trafic enregistré reste protégé face à un futur ordinateur quantique. Il n’est négocié qu’en TLS 1.3 et seulement avec les clients qui le proposent ; les autres clients se replient sur un groupe classique.

Comment `auto` choisit :

- Lors de la génération de la configuration, BunkerWeb demande à l’OpenSSL local, avec le même appel que NGINX utilise pour appliquer `ssl_ecdh_curve`, lesquels de `X25519MLKEM768`, `X25519`, `prime256v1`, `secp384r1`, `secp521r1` et `X448` il accepte, et écrit les groupes acceptés dans cet ordre. Un OpenSSL en mode FIPS qui rejette X25519 et X448 aboutit aux seuls groupes NIST.
- Si aucun groupe n’est accepté, `prime256v1:secp384r1` est écrit et un avertissement est journalisé.
- Toute valeur autre que `auto` est écrite telle quelle.

Le test s’exécute sur l’hôte qui génère la configuration (le scheduler), pas sur l’hôte qui sert le trafic, et la valeur générée est envoyée à toutes les instances. Dans les images Docker, les deux utilisent OpenSSL 3.5. Avec les paquets Linux, un scheduler sur une distribution plus récente peut générer un groupe qu’une instance sur une distribution plus ancienne ne connaît pas, et NGINX refuse alors la configuration. Gardez le scheduler et ses instances sur la même génération d’OpenSSL, ou définissez vous-même `SSL_ECDH_CURVE`.

| Cible | OpenSSL | `X25519MLKEM768` proposé par `auto` |
| --- | --- | --- |
| Images BunkerWeb, scheduler et all-in-one (base Debian 13) | 3.5.x | Oui |
| Debian 13 | 3.5.x | Oui |
| Debian 12 | 3.0.x | Non |
| Ubuntu 26.04 | 3.5.x | Oui |
| Ubuntu 24.04 | 3.0.x | Non |
| Ubuntu 22.04 | 3.0.x | Non |
| Fedora 44 | 3.5.x | Oui |
| RHEL 10 | 3.5.x | Oui |
| RHEL 9 | 3.5.x | À vérifier |
| RHEL 8 | 1.1.1 | Non |

RHEL 9 fournit OpenSSL 3.5 depuis la 9.7, mais Red Hat garde les groupes hybrides en option dans la politique cryptographique du système (`update-crypto-policies --set DEFAULT:PQ`). Vérifiez le groupe négocié comme indiqué plus bas. Les paquets Linux utilisent l’OpenSSL de l’hôte.

!!! warning "Figer une valeur retire le groupe hybride"
    Une valeur comme `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1`, courante dans les guides de durcissement, est écrite telle quelle : `X25519MLKEM768` n’est donc plus proposé. Pour figer votre propre liste en gardant le groupe hybride, commencez-la par `X25519MLKEM768`, uniquement sur les hôtes dont l’OpenSSL l’accepte.

Pour vérifier ce qu’un serveur négocie, exécutez ceci depuis une machine avec OpenSSL 3.5 ou plus récent. La ligne `Negotiated TLS1.3 group: X25519MLKEM768` confirme l’échange hybride :

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### Exemples

=== "Sécurité moderne (défaut)"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Sécurité maximale"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "Compatibilité héritée"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Suites personnalisées"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```
