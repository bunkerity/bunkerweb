# API

## Rolle der API

Die BunkerWeb API ist die Steuerungsebene zum Verwalten von Instanzen, Diensten, Sperren, Plugins, Jobs und benutzerdefinierten Konfigurationen. Sie läuft als FastAPI-Anwendung hinter Gunicorn und sollte in einem vertrauenswürdigen Netz bleiben. Interaktive Doku unter `/docs` (oder `<API_ROOT_PATH>/docs`); das OpenAPI-Schema unter `/openapi.json`.

!!! warning "Privat halten"
    Exponieren Sie die API nicht direkt ins Internet. Halten Sie sie in einem internen Netz, beschränken Sie Quell-IPs und verlangen Sie Authentifizierung.

!!! info "Kurzinfos"
    - Health-Endpoints: `GET /ping` und `GET /health`
    - Root-Pfad: setzen Sie `API_ROOT_PATH`, wenn per Reverse Proxy auf einem Unterpfad veröffentlicht, damit Docs und OpenAPI-Links funktionieren
    - Auth ist Pflicht: Biscuit-Tokens, Admin-Basic oder ein override-Bearer-Token
    - IP-Allowlist standardmäßig auf RFC1918-Bereiche (`API_WHITELIST_IPS`); nur deaktivieren, wenn Upstream den Zugang kontrolliert
    - Optionale `Host`-Header-Allowlist (`API_ALLOWED_HOSTS`), standardmäßig aus
    - Ratenbegrenzung standardmäßig an; `/auth` hat immer eigenes Limit

## Sicherheits-Checkliste

- Netzwerk: Traffic intern halten; an Loopback oder internes Interface binden und Quell-IPs per `API_WHITELIST_IPS` (standardmäßig aktiv) begrenzen.
- Auth vorhanden: `API_TOKEN` setzen (Scheduler, Worker, Autoconf und UI authentifizieren sich damit), dazu `API_USERNAME`/`API_PASSWORD` (Admin) und bei Bedarf `API_ACL_BOOTSTRAP_FILE` für weitere Nutzer/ACLs.
- ACL-Scopes: Schreibrechte auf Config, Service, Plugin und Global Settings sind admin-äquivalent (ihr Inhalt landet unverändert als NGINX/Lua-Code in der Konfiguration): nur an vollständig vertrauenswürdige Nutzer vergeben. `instances_create` und `instances_update` ebenso, auf anderem Weg: Aufrufe an eine registrierte Instanz tragen den `API_TOKEN`-Admin-Override, und der Scheduler schiebt die generierte Konfiguration und den Cache (inklusive privater TLS-Schlüssel) an jede registrierte Instanz. Siehe [Berechtigungen und ACL](#berechtigungen-und-acl).
- Pfad verbergen: beim Reverse Proxy einen nicht offensichtlichen `API_ROOT_PATH` wählen und auf dem Proxy spiegeln.
- Ratenbegrenzung: aktiviert lassen, außer eine andere Schicht erzwingt gleichwertige Limits; `/auth` ist immer begrenzt.
- Host-Header: wenn die API nur unter bekannten Namen erreichbar ist, diese in `API_ALLOWED_HOSTS` auflisten, damit eine Anfrage mit einem anderen `Host` schon vor der Authentifizierung abgelehnt wird. Siehe [Host-Header-Allowlist](#host-header-allowlist).
- TLS: am Proxy terminieren oder `API_SSL_ENABLED=yes` mit Zertifikat/Key setzen.

## Ausführen

Wählen Sie die Variante, die zu Ihrer Umgebung passt.

=== "Docker"

    Minimaler Compose-ähnlicher Aufbau mit der API hinter BunkerWeb. Versionen und Passwörter vor Nutzung anpassen.

    ```yaml
    x-bw-env: &bw-env
      # Wir nutzen einen Anker, um dieselben Einstellungen nicht doppelt zu schreiben
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Korrekte IP-Range setzen, damit der Scheduler die Konfiguration an die Instanz senden kann (interne BunkerWeb API)
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Ihr eigenes Geheimnis, niemals ein gemeinsamer Wert: vor dem Start des Stacks export BW_API_TOKEN="$(openssl rand -hex 32)" ausführen
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Stärkeres Datenbank-Passwort setzen

    services:
      bunkerweb:
        # Name, unter dem die Instanz im Scheduler erscheint
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Für QUIC / HTTP3
        environment:
          <<: *bw-env # Anker wiederverwenden, um Dopplungen zu vermeiden
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Instanznamen korrekt setzen
          SERVER_NAME: "api.example.com"
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
          DISABLE_DEFAULT_SERVER: "yes"
          AUTO_LETS_ENCRYPT: "yes"
          api.example.com_USE_TEMPLATE: "api"
          api.example.com_USE_REVERSE_PROXY: "yes"
          api.example.com_REVERSE_PROXY_URL: "/"
          api.example.com_REVERSE_PROXY_HOST: "http://bw-api:8888"
        volumes:
          - bw-storage:/data # Cache und Backups persistent halten
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
          API_USERNAME: "admin"
          API_PASSWORD: "Str0ng&P@ss!"
          FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16" # Vorsicht: nur setzen, wenn sicher nur der Reverse Proxy Zugriff hat
          API_ROOT_PATH: "/"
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
        # noeviction und appendonly: Ein verdrängender oder neu gestarteter Broker darf keine wartenden Jobs verlieren.
        command: ["valkey-server", "--save", "", "--appendonly", "yes", "--maxmemory", "256mb", "--maxmemory-policy", "noeviction"]
        volumes:
          - bw-jobs-broker-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-db:
        image: mariadb:11
        # Größeres max allowed packet, um Probleme mit großen Queries zu vermeiden
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Stärkeres DB-Passwort setzen
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis-Service zur Persistenz von Reports/Bans/Stats
        image: redis:8-alpine
        command: >
          redis-server
          --maxmemory 256mb
          --maxmemory-policy volatile-lru
          --save 60 1000
          --appendonly yes
        volumes:
          - redis-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      redis-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Korrekte IP-Range setzen, damit der Scheduler die Konfiguration an die Instanz senden kann
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "All-in-One"

    ```bash
    docker run -d \
      --name bunkerweb-aio \
      -e SERVICE_API=yes \
      -e API_WHITELIST_IPS="127.0.0.0/8" \
      -p 80:8080/tcp -p 443:8443/tcp -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

=== "Linux"

    Die DEB/RPM-Pakete bringen `bunkerweb-api.service`, verwaltet über `/usr/share/bunkerweb/scripts/bunkerweb-api.sh`.

    - Aktivieren/Starten: `sudo systemctl enable --now bunkerweb-api.service`
    - Reload: `sudo systemctl reload bunkerweb-api.service`
    - Logs: Journal plus `/var/log/bunkerweb/api.log`
    - Standard-Liste: `127.0.0.1:8888` mit `API_WHITELIST_IPS=127.0.0.1`
    - Konfigurationsdateien: `/etc/bunkerweb/api.env` (bei erstem Start mit kommentierten Defaults erzeugt) und `/etc/bunkerweb/api.yml`
    - Umgebungsquellen: `api.env`, `variables.env`, `/run/secrets/<VAR>` und dann exportiert in den Gunicorn-Prozess

    Bearbeiten Sie `/etc/bunkerweb/api.env`, um `API_USERNAME`/`API_PASSWORD`, Allowlist, TLS, Ratenlimits oder `API_ROOT_PATH` zu setzen, dann `systemctl restart bunkerweb-api`.

## Authentifizierung und Autorisierung

- `/auth` gibt Biscuit-Tokens aus. Zugangsdaten können per Basic Auth, Formularfeldern, JSON-Body oder Bearer-Header gleich `API_TOKEN` (Admin-Override) kommen.
- Admins können geschützte Routen auch direkt mit HTTP Basic aufrufen (kein Biscuit nötig). Jede Anfrage mit Basic-Zugangsdaten wird auf `API_RATE_LIMIT_AUTH` angerechnet (siehe [Ratenbegrenzung](#ratenbegrenzung)). Ein Skript, das viele Routen aufruft, sollte daher einmal `POST /auth` aufrufen und das Token senden.
- `POST /auth` antwortet mit `Cache-Control: no-store` und `Pragma: no-cache`, sodass kein Browser, Proxy oder Cache das Token aufbewahrt.
- Stimmt der Bearer-Token mit `API_TOKEN` überein, besteht voller/Admin-Zugriff. Sonst erzwingt der Biscuit-Guard ACLs. Die API schreibt beim Start eine Warnung ins Log, wenn `API_TOKEN` kürzer als 16 Zeichen ist; nichts wird abgelehnt, verwenden Sie aber einen langen Zufallswert.
- Biscuit-Payload enthält Benutzer, Zeit, Client-IP, Host, Version, eine grobe `role("api_user", ["read", "write"])` und entweder `admin(true)` oder feingranulare `api_perm(resource_type, resource_id|*, permission)`.
- TTL: `API_BISCUIT_TTL_SECONDS` (0/off deaktiviert Ablauf). Schlüssel liegen unter `/var/lib/bunkerweb/.api_biscuit_private_key` und `.api_biscuit_public_key`, sofern nicht via `BISCUIT_PRIVATE_KEY`/`BISCUIT_PUBLIC_KEY` gesetzt.
- Schlüsselrotation: `BISCUIT_PRIVATE_KEY` und `BISCUIT_PUBLIC_KEY` beide setzen (die Strings `ed25519-private/…` und `ed25519/…` eines Schlüsselpaars) und die API neu starten: Sie ersetzen die Schlüsseldateien, und jedes mit dem bisherigen Schlüssel signierte Token wird danach mit `401` abgelehnt. Ist nur einer von beiden gesetzt oder passen die beiden Schlüssel nicht zusammen, bricht der Start mit einem Fehler im Log ab. Sind beide nicht gesetzt, werden die vorhandenen Schlüsseldateien weiter verwendet.
- Auth-Endpoints sind nur verfügbar, wenn mindestens ein API-User in der Datenbank existiert.

!!! tip "Auth-Quickstart"
    1. `API_USERNAME` und `API_PASSWORD` setzen (und `OVERRIDE_API_CREDS=yes`, wenn neu seeds nötig sind).
    2. `POST /auth` mit Basic Auth aufrufen; `.token` aus der Antwort lesen.
    3. `Authorization: Bearer <token>` bei folgenden Aufrufen nutzen.

## Berechtigungen und ACL

- Grobe Rolle: GET/HEAD/OPTIONS brauchen `read`; schreibende Verben brauchen `write`.
- Feingranulare ACL greift, wenn Routen Berechtigungen deklarieren; `admin(true)` umgeht Checks.
- Ressourcentypen: `instances`, `global_config`, `services`, `configs`, `plugins`, `cache`, `bans`, `jobs`.
- Berechtigungsnamen:
  - `instances_*`: `instances_read`, `instances_update`, `instances_delete`, `instances_create`, `instances_execute`
  - `global_config_*`: `global_config_read`, `global_config_update`
  - `services`: `service_read`, `service_create`, `service_update`, `service_delete`, `service_convert`, `service_export`
  - `configs`: `configs_read`, `config_read`, `config_create`, `config_update`, `config_delete`
  - `plugins`: `plugin_read`, `plugin_create`, `plugin_delete`
  - `cache`: `cache_read`, `cache_delete`
  - `bans`: `ban_read`, `ban_update`, `ban_delete`, `ban_created`, plus `crowdsec_read` und `crowdsec_delete` für die `/crowdsec`-Routen (eine Berechtigung kann über die id als `resource_id` auf eine einzelne CrowdSec-Verbindung beschränkt werden)
  - `jobs`: `job_read`, `job_run`
- `resource_id` ist meist die zweite Pfadkomponente (z. B. `/services/{id}`); "*" gewährt globalen Zugriff.
- Wer den Ort einer Ressource ändert, braucht auch eine Berechtigung für das Ziel. `PATCH /configs/{service}/{type}/{name}` (und `.../upload`) mit einem anderen `service` erfordert `config_update` auf dem Zieldienst und auf dem Quelldienst, und ein Body ohne `service` lässt die Konfiguration in ihrem aktuellen Dienst. Das Anhängen oder Lösen einer Weiterleitung, eines Upstream-Pools, eines Zertifikats oder eines Workflows sowie die Angabe von Zieldiensten beim Anlegen einer dieser Ressourcen (`service_ids`, `services`) erfordert `service_update` auf jedem Zieldienst, zusätzlich zur Berechtigung für die Ressource selbst. Ein Aufrufer ohne diese Berechtigung erhält `403`.
- Nicht-Admin-Nutzer und Grants per `API_ACL_BOOTSTRAP_FILE` oder gemounteter `/var/lib/bunkerweb/api_acl_bootstrap.json` bootstrappen. Jeder Nutzer akzeptiert ein Klartext-`password` oder ein vorab gehashtes `password_hash`/`password_bcrypt` (siehe Tipp unten).
- Die Datei listet hinzuzufügende Grants neben den über die API vergebenen; sie ist nicht der vollständige Sollzustand. Bei jedem Start wird eine auf `true` gesetzte Berechtigung vergeben und eine auf `false` gesetzte (`"config_update": false`, in der Listenform `"granted": false`) entzogen. Nur ein JSON-`true` vergibt und nur ein JSON-`false` entzieht: Jeder andere Wert (`0`, `null`, `"false"`, `"no"`, `1`, `"true"`) wird ignoriert und mit einer Warnung in den API-Logs gemeldet. Eine Berechtigung, die die Datei nicht erwähnt, bleibt unverändert.
- Ein `false` entfernt nur den benannten Grant: Ein globaler Grant (`"*"`) deckt weiterhin jede Ressourcen-ID ab, und ein auf eine ID begrenzter Grant funktioniert weiter, nachdem der globale entzogen wurde. Beide entziehen, um jeden Zugriff zu entfernen.
- `"admin": false` bei einem bestehenden Admin entfernt dessen Admin-Flag; fehlt der Schlüssel `admin`, ändert sich nichts, und `"admin": true` befördert nie einen bestehenden Nutzer. Das Herabstufen über die Datei ist unumkehrbar. Um die Admin-Rolle zu übergeben, den herabzustufenden Nutzer vor dem neuen Admin aufführen: Die Datei legt den neuen Nutzer nur so lange als Admin an, wie kein Admin existiert; sonst entsteht er als Nicht-Admin, und die Installation bleibt ohne Admin.

!!! warning "Entzogene Berechtigungen und Herabstufungen gelten nur für neue Tokens"
    Ein Token, das vor einem Entzug oder einer Herabstufung ausgestellt wurde, behält seine Berechtigungen (bzw. `admin(true)`), bis es abläuft (`API_BISCUIT_TTL_SECONDS`) oder die Biscuit-Schlüssel rotiert werden.

!!! danger "Diese Schreibberechtigungen entsprechen einem Administratorzugriff"
    Die Vergabe einer der folgenden Berechtigungen entspricht der Vergabe vollständiger Administrationsrechte. Die damit geschriebenen Inhalte — benutzerdefinierte Konfigurationen, Dienstvariablen (z. B. `REVERSE_PROXY_URL`), hochgeladene Plugins und globale Einstellungen — werden **unverändert** in eine rohe NGINX-/OpenResty-Lua-Konfiguration übernommen, die auf den BunkerWeb-Workern und dem Scheduler ausgeführt wird. Ein Token mit einer dieser Berechtigungen kann daher beliebigen Code als BunkerWeb-Prozessbenutzer ausführen. Die Schreibbereiche für Instanzen sind aus einem anderen Grund gleichbedeutend mit Administratorrechten: Jeder Aufruf einer registrierten Instanz enthält die Administratorüberschreibung `API_TOKEN`, und der Scheduler verteilt die erzeugte Konfiguration sowie den Cache (einschließlich privater TLS-Schlüssel) an jede Instanz in der Datenbank. Durch das Registrieren eines einzigen Endpunkts wird somit alles davon erfasst:

    - `instances`: `instances_create`, `instances_update`
    - `configs`: `config_create`, `config_update`, `config_delete` (and `POST /configs/upload`)
    - `services`: `service_create`, `service_update`, `service_convert`
    - `plugins`: `plugin_create`
    - `global_config`: `global_config_update`

    Behandeln Sie diese genau wie Administratorrechte: **Vergeben Sie sie niemals an eine Partei, der Sie nicht wie einem Administrator vertrauen würden.** Reservieren Sie Lesebereiche (`*_read`, `service_export`, `cache_read`, …) für eingeschränkte oder Automatisierungs-Token. Die Vergabe einer dieser Berechtigungen an einen Nicht-Admin-Nutzer erzeugt eine Warnung in den API-Protokollen.

!!! tip "Vorab gehashte Bootstrap-Passwörter"
    Ersetzen Sie das Klartext-`password` eines Nutzers durch einen **bcrypt-Hash** via `password_hash` (oder `password_bcrypt`), damit Anmeldedaten niemals als Klartext in der Datei stehen. Der Hash muss ein gültiger bcrypt-Hash (`$2a$`/`$2b$`/`$2y$`) sein, dessen Kostenfaktor mindestens `10` beträgt (`12`+ empfohlen). Ein fehlerhafter oder zu schwacher Hash wird **ignoriert**: Der Loader greift auf das Klartext-`password` des Nutzers zurück, falls vorhanden; andernfalls erhält ein neuer Nutzer ein sicheres Zufallspasswort, das Sie nicht kennen, und ein bestehender Nutzer behält sein aktuelles. Ein Klartext-`password` wird auf seine Stärke geprüft (8+ Zeichen mit Groß-/Kleinbuchstaben, Ziffer und Sonderzeichen). Die admin-Umgebungsvariable `API_PASSWORD` akzeptiert nur Klartext — das Vorab-Hashing gilt für diese ACL-Nutzer.

    Einen Hash erzeugen:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

    Dann in der Bootstrap-Datei anstelle von `password` verwenden:

    ```json
    "password_hash": "$2b$13$replace-with-the-hash-printed-above"
    ```

??? example "Minimales ACL-Bootstrap"
    ```json
    {
      "users": {
        "ci": {
          "admin": false,
          "password": "Str0ng&P@ss!",
          "permissions": {
            "services": { "*": { "service_read": true } },
            "configs": { "*": { "config_read": true, "config_update": true } }
          }
        }
      }
    }
    ```

!!! warning "Das obige Beispiel gewährt einen administrierergleichen Berechtigungsbereich"
    `config_update` ist eine codeausführungsfähige Berechtigung. Der Benutzer `ci` verfügt daher bei Konfigurationsschreibvorgängen über dieselben Befugnisse wie ein Administrator — geben Sie ein solches Token nur an vollständig vertrauenswürdige Automatisierungen aus. Für eine schreibgeschützte Integration entfernen Sie `config_update` und behalten Sie nur die `*_read`-Berechtigungen.

## Instanzbezogene Zugangsdaten und TLS-Pinning

Jeder Instanzeintrag kann den globalen `API_TOKEN` für Control-Plane-Aufrufe überschreiben. Setzen Sie `credential` bei `POST /instances` oder `PATCH /instances/{hostname}`. Die API speichert den Wert mit dem gemeinsamen AES-256-GCM-Schlüsselbund und gibt den Klartext nie zurück: `GET /instances` zeigt nur `credential_set` und `credential_updated_at`. Instanzbezogene Zugangsdaten haben Vorrang bei API-Fan-out, Worker-Aktionen, Konfigurations- und Cache-Pushes sowie beim `API_TOKEN` in der generierten Konfiguration dieser Instanz. Ein leeres `credential` in einem PATCH stellt den globalen Token wieder her.

Automatisierte Integrationen können dieselben Felder über gruppierte Umgebungsvariablen setzen. Eine Gruppe beginnt mit `BUNKERWEB_INSTANCE_HOST`; dazu gehören `BUNKERWEB_INSTANCE_API_TOKEN`, `BUNKERWEB_INSTANCE_LISTEN_HTTPS`, `BUNKERWEB_INSTANCE_HTTPS_PORT`, `BUNKERWEB_INSTANCE_SERVER_NAME`, `BUNKERWEB_INSTANCE_TLS_MODE` und `BUNKERWEB_INSTANCE_TLS_FINGERPRINT`. Für weitere Instanzen erhält jeder Schlüssel denselben numerischen Suffix, zum Beispiel `_1` und `_2`. Die ältere Liste `BUNKERWEB_INSTANCES` verwendet weiterhin die globalen API-Einstellungen für alle Hosts.

Auch das TLS-Vertrauen wird pro Instanz gespeichert:

- `tls_mode: "off"` behält das Kompatibilitätsverhalten bei. Eine Instanz mit `listen_https: true` nutzt HTTPS ohne Zertifikatsprüfung und versucht nach einem TLS-Verbindungsfehler unverschlüsseltes HTTP.
- `tls_mode: "pinned"` prüft das Leaf-Zertifikat gegen den SHA-256-Hash in `tls_fingerprint`. Doppelpunkte und Großbuchstaben im Hexwert werden akzeptiert und normalisiert. Ein fehlender oder abweichender Fingerabdruck lässt den Aufruf fehlschlagen; BunkerWeb stuft diese Instanz nie auf HTTP zurück.

!!! warning "Pinning ist der einzige verifizierte TLS-Modus"
    Es gibt keinen instanzbezogenen CA-Prüfmodus. `off` prüft das Zertifikat auch bei einem HTTPS-Endpunkt nicht. Ein `pinned`-Modus an einem HTTP-Endpunkt hat kein Zertifikat zu prüfen; kombinieren Sie ihn daher mit `listen_https: true`. Aktualisieren Sie den gespeicherten Fingerabdruck bei einer Zertifikatsrotation, sonst schlagen Control-Plane-Aufrufe an diese Instanz fehl. `POST` und `PATCH /instances` antworten mit `422` auf `tls_mode: "pinned"` ohne `listen_https: true`. Eine in der Umgebung mit diesem Paar deklarierte Instanz wird mit HTTPS gespeichert, und der Konflikt wird protokolliert.
### Registrierung als Alternative zum manuellen Setzen von `credential` {#enrollment-an-alternative-to-setting-credential-by-hand}

Eine über Web-UI, API oder Umgebung deklarierte Instanz (`method="manual"`) kann stattdessen **registriert** werden: Ein Operator erstellt mit `POST /instances/{hostname}/enroll` einen einmaligen, zeitlich begrenzten Code, der nur einmal angezeigt wird (`ttl_seconds` optional, Standard 900s, höchstens 3600s). Die Instanz löst ihn beim Start selbst über `POST /instances/enroll` mit `{hostname, code}` ein. Dieser eine Endpunkt des Routers besitzt keinen Auth-Guard, weil die Instanz noch keine Zugangsdaten hat. Geschützt wird er durch Einmalverwendung, TTL, einen gespeicherten SHA-512-Hash des Codes sowie gemeinsame Ratenbegrenzung und IP-Whitelist der API. Danach speichert und akzeptiert die Instanz ausschließlich ihre erzeugten Zugangsdaten; der Operator muss sie weder sehen noch setzen. `POST /instances/{hostname}/rotate`/`revoke` rotieren oder widerrufen sie. Eine widerrufene Instanz wird an der gemeinsamen Verbindungsstelle aller Control-Plane-Aufrufe abgelehnt. Verliert eine registrierte Instanz ihre persistente Zugangsdaten-*Datei*, verweigert sie den Start, statt zum aufgegebenen globalen `API_TOKEN` zurückzukehren. Ein komplett fehlendes Datenvolume liegt außerhalb dieses Schutzes: Dann geht auch die Markierungsdatei verloren. Registrierung und ausdrücklich gesetztes `credential` sind unabhängig; wählen Sie die passende Methode zur Bereitstellung.


## Ratenbegrenzung

Standardmäßig aktiv mit zwei Strings: `API_RATE_LIMIT` (global, Standard `100r/m`) und `API_RATE_LIMIT_AUTH` (Standard `10r/m` oder `off`). Raten akzeptieren NGINX-Notation (`3r/s`, `40r/m`, `200r/h`) oder ausgeschriebene Formen (`100/minute`, `200 per 30 minutes`). Eine Anfrage mit HTTP-Basic-Zugangsdaten wird auf jeder Route zusätzlich auf `API_RATE_LIMIT_AUTH` angerechnet, mit einem gemeinsamen Kontingent pro Client für alle Routen, zusätzlich zum Limit der Route; eine ausdrückliche Regel hebt es nicht auf. Skripte, die bei jedem Aufruf Basic-Zugangsdaten senden, laufen damit in `10r/m` statt `100r/m`: Erhöhen Sie `API_RATE_LIMIT_AUTH`, oder rufen Sie einmal `POST /auth` auf und senden Sie das zurückgegebene Token als `Bearer`. Konfigurieren über:

- `API_RATE_LIMIT`, `API_RATE_LIMIT_AUTH`
- `API_RATE_LIMIT_ENABLED`, `API_RATE_LIMIT_HEADERS_ENABLED`
- `API_RATE_LIMIT_RULES` (CSV/JSON/YAML-String oder Dateipfad)
- `API_RATE_LIMIT_STRATEGY`, `API_RATE_LIMIT_KEY`, `API_RATE_LIMIT_EXEMPT_IPS`
- Speicherung: In-Memory oder Redis/Valkey bei `USE_REDIS=yes` plus `REDIS_*` (Sentinel unterstützt).

Anfragen mit dem Admin-`API_TOKEN` sind unabhängig von den konfigurierten Limits ausgenommen. Dieser Token gewährt bereits vollständigen Admin-Zugriff. BunkerWebs eigene Komponenten (Web UI, Scheduler und Worker) verwenden ihn aus demselben Netz, sodass ein IP-basiertes Limit sonst die gesamte Control Plane als einen Client zählt. Ein anderer Bearer-Token bleibt wie jeder andere Aufrufer begrenzt.

Limiter-Strategien (bereitgestellt von `limits`):

- `fixed-window` (Standard): Bucket wird an jeder Intervallgrenze zurückgesetzt; am günstigsten und ausreichend für grobe Limits.
- `moving-window`: echtes gleitendes Fenster mit präzisen Zeitstempeln; glatter, aber speicherintensiver in den Operationen.
- `sliding-window-counter`: Hybrid, der mit gewichteten Zählungen des vorherigen Fensters glättet; leichter als moving, glatter als fixed.

Mehr Details und Abwägungen: [https://limits.readthedocs.io/en/stable/strategies.html](https://limits.readthedocs.io/en/stable/strategies.html)

??? example "Inline-CSV"
    ```
    API_RATE_LIMIT_RULES='POST /auth 10r/m, GET /instances* 200r/m, POST|PATCH /services* 40r/m'
    ```

??? example "YAML-Datei"
    ```yaml
    API_RATE_LIMIT: 200r/m
    API_RATE_LIMIT_AUTH: 15r/m
    API_RATE_LIMIT_RULES:
      - path: "/auth"
        methods: "POST"
        rate: "10r/m"
      - path: "/instances*"
        methods: "GET|POST"
        rate: "100r/m"
    ```

## Konfigurationsquellen und Priorität

1. Umgebungsvariablen (inkl. Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (Docker)
3. YAML unter `/etc/bunkerweb/api.yml`
4. Env-Datei unter `/etc/bunkerweb/api.env`
5. Eingebaute Defaults

### Laufzeit & Zeitzone

| Setting | Beschreibung                                                                                     | Akzeptierte Werte                               | Standard                             |
| ------- | ------------------------------------------------------------------------------------------------ | ----------------------------------------------- | ------------------------------------ |
| `TZ`    | Zeitzone für API-Logs und zeitbasierte Claims (z. B. Biscuit-TTL-Auswertung und Log-Zeitstempel) | TZ-Datenbank-Name (z. B. `UTC`, `Europe/Paris`) | unset (Container-Default, meist UTC) |

Docs oder Schema deaktivieren, indem die zugehörigen URLs auf `off|disabled|none|false|0` gesetzt werden. Setzen Sie `API_SSL_ENABLED=yes` mit `API_SSL_CERTFILE` und `API_SSL_KEYFILE`, um TLS direkt in der API zu terminieren. Beim Reverse-Proxy `API_FORWARDED_ALLOW_IPS` auf die Proxy-IPs setzen, damit Gunicorn `X-Forwarded-*` vertraut.

### Konfigurationsreferenz (Power User)

#### Oberfläche & Docs

| Setting                                            | Beschreibung                                                                                  | Akzeptierte Werte        | Standard                           |
| -------------------------------------------------- | --------------------------------------------------------------------------------------------- | ------------------------ | ---------------------------------- |
| `API_DOCS_URL`, `API_REDOC_URL`, `API_OPENAPI_URL` | Pfade für Swagger, ReDoc und OpenAPI; auf `off/disabled/none/false/0` setzen zum Deaktivieren | Pfad oder `off`          | `/docs`, `/redoc`, `/openapi.json` |
| `API_ROOT_PATH`                                    | Mount-Prefix bei Reverse Proxy                                                                | Pfad (z. B. `/api`)      | leer                               |
| `API_FORWARDED_ALLOW_IPS`                          | Vertrauenswürdige Proxy-IPs für `X-Forwarded-*`                                               | Kommagetrennte IPs/CIDRs | `127.0.0.1,::1` (Package-Default)  |
| `API_PROXY_ALLOW_IPS`                              | Vertrauenswürdige Proxy-IPs für PROXY-Protokoll                                               | Kommagetrennte IPs/CIDRs | `FORWARDED_ALLOW_IPS`              |

#### Auth, ACL, Biscuit

| Setting                                     | Beschreibung                                  | Akzeptierte Werte                                                      | Standard                  |
| ------------------------------------------- | --------------------------------------------- | ---------------------------------------------------------------------- | ------------------------- |
| `API_USERNAME`, `API_PASSWORD`              | Bootstrap-Admin-Nutzer                        | Strings; starkes Passwort außerhalb Debug erforderlich                 | unset                     |
| `OVERRIDE_API_CREDS`                        | Admin-Creds beim Start erneut anwenden        | `yes/no/on/off/true/false/0/1`                                         | `no`                      |
| `API_TOKEN`                                 | Admin-Override-Bearer-Token                   | Opaquer String                                                         | unset                     |
| `API_ACL_BOOTSTRAP_FILE`                    | Pfad zu JSON für Nutzer/Berechtigungen        | Dateipfad oder gemountetes `/var/lib/bunkerweb/api_acl_bootstrap.json` | unset                     |
| `BISCUIT_PRIVATE_KEY`, `BISCUIT_PUBLIC_KEY` | Biscuit-Schlüssel (Hex), falls keine Dateien  | Hex-Strings                                                            | auto-generiert/persistent |
| `API_BISCUIT_TTL_SECONDS`                   | Token-Lebensdauer; `0/off` deaktiviert Ablauf | Integer Sekunden oder `off/disabled`                                   | `3600`                    |
| `CHECK_PRIVATE_IP`                          | Biscuit an Client-IP binden (außer private)   | `yes/no/on/off/true/false/0/1`                                         | `yes`                     |

#### Allowlist

| Setting                 | Beschreibung                        | Akzeptierte Werte              | Standard                 |
| ----------------------- | ----------------------------------- | ------------------------------ | ------------------------ |
| `API_WHITELIST_ENABLED` | IP-Allowlist-Middleware umschalten  | `yes/no/on/off/true/false/0/1` | `yes`                    |
| `API_WHITELIST_IPS`     | Leer- oder kommagetrennte IPs/CIDRs | IPs/CIDRs                      | RFC1918-Bereiche im Code |

#### Host-Header-Allowlist {#host-header-allowlist}

| Setting             | Beschreibung                                                              | Akzeptierte Werte                                                         | Standard          |
| ------------------- | -------------------------------------------------------------------------- | ---------------------------------------------------------------------------- | ------------------ |
| `API_ALLOWED_HOSTS` | `Host`-Header-Werte, auf die die API antwortet; leer deaktiviert die Prüfung | Leer- oder kommagetrennte Hostnamen; ein Wildcard nur als `*` oder `*.example.com` | leer (deaktiviert) |

Ist dieser Wert gesetzt, erhält eine Anfrage, deren `Host`-Header nicht in der Liste steht, vor jeder Routen- oder Token-Prüfung `400 Invalid host header` (Klartext). Eine Ausnahme: Steht `www.example.com` in der Liste, aber nicht `example.com`, wird eine Anfrage für `example.com` stattdessen mit `307` dorthin weitergeleitet. Der interne Name, unter dem Scheduler und Instanzen die API erreichen (`API_SERVER_NAME`, standardmäßig `bwapi`), wird der Liste immer hinzugefügt, damit die Prüfung die Steuerungsebene nicht abschneiden kann. Die API protokolliert beim Start `API Host header allowlist enabled: [...]`. Ein Eintrag mit falsch platziertem Wildcard, etwa `api.*.com` oder `*example.com`, deaktiviert die gesamte Allowlist statt nur diesen Teil anzuwenden; die API protokolliert dann auf Stufe `ERROR` `Invalid API_ALLOWED_HOSTS entries [...] (wildcards must be like '*.example.com'); host allowlist NOT enabled` — nach einer Änderung des Settings auf diese Zeile prüfen.

#### Obergrenze für Zertifikats-Uploads

`POST /customcert/certificates/upload` akzeptiert einen Request-Body von höchstens 2 MiB plus 64 KiB Multipart-Overhead. Eine größere Anfrage wird mit `413` und `{"status": "error", "message": "Certificate upload exceeds the 2 MiB request limit"}` abgelehnt, noch bevor der Upload geparst wird: Zuerst wird die deklarierte `Content-Length` geprüft, und ein Body, der sich während des Streamings als größer herausstellt, wird auf dieselbe Weise abgeschnitten. Innerhalb dieser Grenze dürfen die Zertifikatsdatei und die Datei mit dem privaten Schlüssel jeweils höchstens 1 MiB groß sein, sonst antwortet der Endpunkt mit `422`. Die Obergrenze ist fest und hat kein eigenes Setting; andere Endpunkte sind davon nicht betroffen.

#### Ratenbegrenzung

| Setting                          | Beschreibung                                  | Akzeptierte Werte                                         | Standard       |
| -------------------------------- | --------------------------------------------- | --------------------------------------------------------- | -------------- |
| `API_RATE_LIMIT`                 | Globales Limit (NGINX-String)                 | `3r/s`, `100/minute`, `500 per 30 minutes`                | `100r/m`       |
| `API_RATE_LIMIT_AUTH`            | `/auth`-Limit und Basic-Zugangsdaten-Anfragen auf jeder Route (oder `off`) | wie oben oder `off/disabled/none/false/0`                 | `10r/m`        |
| `API_RATE_LIMIT_ENABLED`         | Limiter aktivieren                            | `yes/no/on/off/true/false/0/1`                            | `yes`          |
| `API_RATE_LIMIT_HEADERS_ENABLED` | Rate-Limit-Header injizieren                  | wie oben                                                  | `yes`          |
| `API_RATE_LIMIT_RULES`           | Pfadregeln (CSV/JSON/YAML oder Dateipfad)     | String oder Pfad                                          | unset          |
| `API_RATE_LIMIT_STRATEGY`        | Algorithmus                                   | `fixed-window`, `moving-window`, `sliding-window-counter` | `fixed-window` |
| `API_RATE_LIMIT_KEY`             | Schlüssel-Selektion                           | `ip`, `header:<Name>`                                     | `ip`           |
| `API_RATE_LIMIT_EXEMPT_IPS`      | Limits für diese IPs/CIDRs überspringen (zusätzlich zum immer ausgenommenen Admin-`API_TOKEN`) | Leer- oder kommagetrennt                                  | unset          |
| `API_RATE_LIMIT_STORAGE_OPTIONS` | JSON, das in die Storage-Konfig gemerged wird | JSON-String                                               | unset          |

#### Redis/Valkey (für Rate Limits)

| Setting                                              | Beschreibung             | Akzeptierte Werte                 | Standard           |
| ---------------------------------------------------- | ------------------------ | --------------------------------- | ------------------ |
| `USE_REDIS`                                          | Redis-Backend aktivieren | `yes/no/on/off/true/false/0/1`    | `no`               |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_DATABASE`         | Verbindungsdetails       | Host, int, int                    | unset, `6379`, `0` |
| `REDIS_USERNAME`, `REDIS_PASSWORD`                   | Auth                     | Strings                           | unset              |
| `REDIS_SSL`, `REDIS_SSL_VERIFY`                      | TLS und Verifizierung    | `yes/no/on/off/true/false/0/1`    | `no`, `yes`        |
| `REDIS_TIMEOUT`                                      | Timeout (ms)             | Integer                           | `1000`             |
| `REDIS_KEEPALIVE_POOL`                               | Pool-Keepalive           | Integer                           | `10`               |
| `REDIS_SENTINEL_HOSTS`                               | Sentinel-Hosts           | Leerzeichen-getrennte `host:port` | unset              |
| `REDIS_SENTINEL_MASTER`                              | Sentinel-Mastername      | String                            | unset              |
| `REDIS_SENTINEL_USERNAME`, `REDIS_SENTINEL_PASSWORD` | Sentinel-Auth            | Strings                           | unset              |

!!! info "DB-Redis"
    Wenn Redis/Valkey-Einstellungen in der BunkerWeb-Datenbank vorhanden sind, nutzt die API sie automatisch fürs Rate Limiting, auch ohne `USE_REDIS` in der Umgebung. Bei Bedarf per Umgebungsvariablen überschreiben.

!!! warning "Ohne Redis gilt das Limit pro Worker"
    Der Fallback-Speicher liegt im Prozessspeicher jedes Gunicorn-Workers. Jeder Worker setzt das konfigurierte Limit daher selbst durch: Mit `MAX_WORKERS=4` und `API_RATE_LIMIT_AUTH=10r/m` kann ein auf die Worker verteilter Client bis zu 40 Versuche pro Minute erhalten. Verwenden Sie Redis/Valkey oder nur einen Worker, wenn das Limit eine Sicherheitskontrolle ist.

#### Listener & TLS

| Setting                               | Beschreibung                   | Akzeptierte Werte              | Standard                             |
| ------------------------------------- | ------------------------------ | ------------------------------ | ------------------------------------ |
| `API_LISTEN_ADDR`, `API_LISTEN_PORT`  | Bind-Adresse/Port für Gunicorn | IP oder Hostname, int          | `127.0.0.1`, `8888` (Package-Skript) |
| `API_SSL_ENABLED`                     | TLS in der API aktivieren      | `yes/no/on/off/true/false/0/1` | `no`                                 |
| `API_SSL_CERTFILE`, `API_SSL_KEYFILE` | PEM-Zertifikat und -Schlüssel  | Dateipfade                     | unset                                |
| `API_SSL_CA_CERTS`                    | Optionale CA/Chain             | Dateipfad                      | unset                                |

#### Logging & Laufzeit (Package-Defaults)

| Setting                         | Beschreibung                                                                 | Akzeptierte Werte                               | Standard                                                            |
| ------------------------------- | ---------------------------------------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Basis-Log-Level / Override                                                   | `debug`, `info`, `warning`, `error`, `critical` | `info`                                                              |
| `LOG_TYPES`                     | Ziele                                                                        | Leerzeichen-getrennt `stderr`/`file`/`syslog`   | `stderr`                                                            |
| `LOG_FILE_PATH`                 | Log-Dateipfad (bei `LOG_TYPES` mit `file` oder `CAPTURE_OUTPUT=yes` genutzt) | Dateipfad                                       | `/var/log/bunkerweb/api.log`, falls file/capture aktiv, sonst unset |
| `LOG_SYSLOG_ADDRESS`            | Syslog-Ziel (`udp://host:514`, `tcp://host:514`, Socket)                     | Host:Port, Protokoll-präfixter Host oder Socket | unset                                                               |
| `LOG_SYSLOG_TAG`                | Syslog-Tag                                                                   | String                                          | `bw-api`                                                            |
| `MAX_WORKERS`, `MAX_THREADS`    | Gunicorn-Worker/Threads                                                      | Integer oder unset für Auto                     | unset                                                               |
| `MAX_REQUESTS`                  | Anfragen vor Gunicorn-Worker-Recycling (verhindert Speicherbloat)            | Integer                                         | `1000`                                                              |
| `CAPTURE_OUTPUT`                | Gunicorn stdout/stderr in die konfigurierten Handler umlenken                | `yes` oder `no`                                 | `no`                                                                |

## API-Fläche (Capabilities) {#api-surface-capability-map}

- **Core**
  - `GET /ping`, `GET /health`: Liveness-Checks für die API selbst.
- **Auth**
  - `POST /auth`: Biscuit-Tokens ausgeben; akzeptiert Basic, Formular, JSON oder Bearer-Override bei passendem `API_TOKEN`.
- **Instances**
  - `GET /instances`: Instanzen mit Erstellungs-/Last-seen-Metadaten auflisten.
  - `POST /instances`: Instanz registrieren (hostname/port/server_name/method). Name und Servername umfassen höchstens 256 Zeichen, Ports 1–65535; alles andere wird vor dem Schreiben abgelehnt.
  - `GET/PATCH/DELETE /instances/{hostname}`: inspizieren, veränderbare Felder updaten oder API-gemanagte Instanzen löschen.
  - `DELETE /instances`: API-gemanagte Instanzen en masse löschen; Einträge außerhalb der API werden übersprungen.
  - `PUT /instances/bulk`: Instanzen anhand von `method` gesammelt abgleichen (für Autoconf). `method="ui"` und `method="manual"` werden abgelehnt: Sie würden jeden registrierten Eintrag dieses Typs löschen und neu anlegen und dabei dessen erzeugte Zugangsdaten verlieren.
  - Registrierung: `POST /instances/{hostname}/enroll` (benötigt `instances_enroll`) erstellt einen einmaligen, zeitlich begrenzten Code, der einmal angezeigt wird; `ttl_seconds` ist optional. `POST /instances/enroll` mit `{hostname, code}` ist die einzige Route dieses Routers ohne `Depends(guard)`: Die startende Instanz löst den Code selbst gegen ihre Zugangsdaten ein. Schutz bieten Einmalverwendung, TTL und Hash sowie Ratenbegrenzer und IP-Whitelist. Danach verweigert sie das globale `API_TOKEN`. `POST /instances/{hostname}/rotate` und `POST /instances/{hostname}/revoke` (benötigen `instances_rotate`) rotieren oder widerrufen Zugangsdaten. Die Rotation erfolgt in zwei Phasen und antwortet bei unerreichbarer Instanz mit `502`. Eine widerrufene Instanz wird danach bei jedem Verbindungsversuch abgelehnt.
  - `PATCH /instances/{hostname}/status`: Status `up`/`down`/`failover` direkt setzen (für die Zustandsprüfung des Schedulers).

  - Health/Aktionen: `GET /instances/ping`, `GET /instances/{hostname}/ping`, `GET /instances/{hostname}/health`, `POST /instances/reload?test=yes|no`, `POST /instances/{hostname}/reload`, `POST /instances/stop`, `POST /instances/{hostname}/stop`. Ein Aufruf für eine einzelne Instanz (ping, health, reload, stop, Rotation der Zugangsdaten), deren gespeicherter API-Port unbrauchbar ist, antwortet mit `409` und nennt die Instanz.
  - `GET /instances/{hostname}/health` gibt den Zustand der Instanz weiter: `ok`, `loading` oder `reloading`. `ping` beantwortet nur die Erreichbarkeit. Nach einem Neustart bleibt eine Instanz in `loading`, bis sie eine Konfiguration erhält; zeitgesteuerte Plugins sind in diesem Zustand deaktiviert. Der Scheduler nutzt diese Information für einen erneuten Push. Beide Routen benötigen `instances_read`.
  - Ein Reload gegen eine ausgelastete Instanz wird wiederholt statt als fehlgeschlagen gemeldet, sodass die ungünstigste Latenz von `POST /instances/{hostname}/reload` (und dem flottenweiten `POST /instances/reload`) bei ~54s liegt, nicht bei den ~35s, die ein fest verrechneter Lock vermuten ließe — ein Aufrufer mit kürzerem Timeout kann einen Reload als fehlgeschlagen sehen, obwohl er nur langsam ist.
  - Die Reload-Routen bemessen die Wartezeit auf die Instanz nach der Anzahl der Services (30 Sekunden bis 10 Services, danach 3 Sekunden pro Service, höchstens 120 Sekunden) und teilen sie der Instanz mit (`read_timeout`), die innerhalb dieser Zeit minus 5 Sekunden antwortet; eine große Konfiguration wird so nicht wegen eines langsamen `nginx -t` abgelehnt. Jeder Versuch wartet höchstens so lange.
- **Global settings**
  - `GET /global_settings`: standardmäßig nur Nicht-Defaults; `full=true` für alle Settings, `methods=true` für Herkunft. Geheime Einstellungen (Passwörter, private Schlüssel, Tokens, Zugangsdaten in URLs) werden für Aufrufer ohne Schreibrecht als `********` maskiert.
  - `PATCH /global_settings`: API-eigene Globals upserten; read-only Keys werden abgelehnt. Eine Einstellung aus einer anderen Quelle (`scheduler`, also eine Umgebungsvariable, sowie `autoconf`, `manual` oder `wizard`) kann nicht übernommen werden: Die gesamte Nutzlast wird mit `409` abgelehnt und nennt jeden Schlüssel samt Eigentümer. Das erneute Senden des bereits vorhandenen Werts erzeugt keinen Konflikt. Es werden nur die gesendeten Keys geschrieben, in der Web-UI oder im Setup-Assistenten gespeicherte Werte bleiben erhalten. Wird während der Verarbeitung der Anfrage ein anderer Speichervorgang abgeschlossen und lässt sich die Schreibsperre nicht erhalten, antwortet der Aufruf mit `409` und speichert nichts. Ein Wert, der seine Regel verletzt, wird mit `400` unter Nennung des Keys abgelehnt, aber nur wenn er sich ändert: ein unverändert zurückgesendeter gespeicherter Wert wird nicht abgelehnt. `API_HTTP_PORT` und `API_HTTPS_PORT` müssen 1–65535 sein. Die Maske `********`, für eine geheime Einstellung zurückgesendet, wird mit `400` abgelehnt, das gespeicherte Geheimnis wird so nie überschrieben.
  - `GET /global_config`, `PATCH /global_config`: aus Kompatibilitätsgründen beibehaltene Aliase von `GET`/`PATCH /global_settings`.
  - `POST /global_settings/validate`: Einstellungsname und optional einen Kandidatenwert gegen `is_valid_setting` prüfen, ohne etwas zu speichern.
  - `GET /global_settings/config_token`: die Version der gespeicherten UI- und API-Konfiguration als `{"status": "success", "token": "..."}`. Erfordert Schreibzugriff auf die globale Konfiguration (sonst `403`), da der Digest Werte abdeckt, die ein Aufrufer mit reinem Lesezugriff nicht erfahren darf. Lesen Sie es, bevor Sie die Konfiguration lesen, aus der Sie ein `PUT` aufbauen, und senden Sie es als `config_token` zurück.
  - `PUT /global_settings/config`: die vollständige Konfigurationsumgebung in einem Aufruf ersetzen (Autoconf speichert so seine zusammengeführte Konfiguration, ebenso der UI-Konfigurationseditor). Anders als bei `PATCH` ist die Nutzlast der gesamte gewünschte Zustand: Ausgelassene Schlüssel im Zuständigkeitsbereich werden gelöscht. Konfigurationen, die die http-01-Challenge eines Dienstes unerreichbar machen, werden mit `400` abgelehnt. Ausnahme: Bei `method="autoconf"` wird der Konflikt protokolliert und trotzdem gespeichert, damit der Rest der Flotte konfiguriert wird. Das optionale `config_token` (siehe `GET /global_settings/config_token`) lässt den Speichervorgang mit `409` antworten, wenn sich die Konfiguration seit dem Lesen des Tokens geändert hat: Nichts wird gespeichert, und die Anfrage lässt sich mit einem frischen Token gefahrlos wiederholen. Ohne Token bleibt das Verhalten unverändert. Es lehnt außerdem (`400`) eine Dienst-ID ab, die ein Einstellungspräfix mit einer anderen teilt, sowie einen Dienst, bei dem ein Challenge-Anbieter gewählt ist und seine Schlüssel fehlen (siehe `POST /services`). Ausnahme ist `method="autoconf"` mit dem gemeinsamen `API_TOKEN`: Dort wird der Konflikt protokolliert und trotzdem gespeichert.

- **Services**
  - `GET /services`: Dienste auflisten (Drafts standardmäßig enthalten).
  - `GET /services/{service}`: Nicht-Defaults oder volle Config holen (`full=true`); `methods=true` fügt Herkunft hinzu. Geheime Einstellungen werden für Aufrufer ohne Schreibrecht als `********` maskiert, wie bei `GET /global_settings`.
  - `POST /services`: Dienst anlegen (Draft oder online), Variablen setzen und `SERVER_NAME`-Roster atomar aktualisieren. Antwortet mit `400`, wenn die neue ID ein Einstellungspräfix mit einer bestehenden teilt (`app` und `app_api`, in beliebiger Reihenfolge). Ein `PATCH`, der einen Dienst auf eine kollidierende ID umbenennt, und ein `PUT /global_settings/config`, das eine solche ID hinzufügt, antworten ebenfalls mit `400`.
  - `POST /services`, `PATCH /services/{service}`, `POST /configs` und `POST /resource_groups` akzeptieren ein optionales `method`, `ui` oder `api` (Standard `api`). `ui` wird nur für eine Anfrage mit `API_TOKEN` gespeichert, den die Web-UI verwendet; mit anderen Zugangsdaten wird `api` gespeichert. Ein anderer Wert wird mit `422` abgelehnt.
  - `POST`, `PATCH`, `DELETE` und `convert` auf `/services` antworten mit `409`, wenn sich die Konfiguration zwischen dem Lesen und dem Speichern geändert hat: Nichts wurde gespeichert, und die Anfrage lässt sich gefahrlos wiederholen. Die API unternimmt zuvor bis zu drei Speicherversuche, sodass die Antwort bei einer stark ausgelasteten MariaDB oder MySQL bis zu drei Sperrwartezeiten dauern kann.
  - `PATCH /services/{service}`: umbenennen, Variablen updaten, Draft toggeln. Ein Umbenennen antwortet mit `400`, wenn die neue ID ein Einstellungspräfix mit einem anderen Dienst teilt, wie bei `POST`.
  - `DELETE /services/{service}`: Dienst und abgeleitete Config-Keys entfernen.
  - `POST /services/{service}/convert?convert_to=online|draft&mode=standard|redirect_only`: Draft/Online umschalten und/oder den Dienstmodus deklarieren — beide Achsen sind unabhängig, mindestens eine ist erforderlich, und ein Aufruf ohne beide liefert `400` (vorher `422`, als `convert_to` ein Pflichtparameter war). `mode=redirect_only` liefert `409` mit einem `reasons`-Array, wenn der Dienst noch etwas trägt, das die redirect-only-Positivliste verbietet; `mode=standard` wird immer akzeptiert. Für den reservierten `default-server` wird `403` geliefert, wie bei jeder anderen Umwandlung an ihm.
  - `POST /services`, `PATCH /services/{service}`, `POST /services/{service}/convert?convert_to=online`, `PATCH /global_settings` und `PUT /global_settings/config` antworten mit `400` und nennen die Dienste und die fehlenden Einstellungen, wenn das Speichern einen Dienst (auch einen Draft, der online geht) mit gewähltem Challenge-Anbieter (reCAPTCHA, hCaptcha, Turnstile, mCaptcha oder Cap.js) und fehlenden Schlüsseln hinterlässt. Ein Dienst, dessen Antibot-Einstellungen das Speichern nicht ändert, lässt sich weiter speichern, und `PUT /global_settings/config` beurteilt keinen Wert, der auf einen Schlüssel von `draft_settings` zielt.
  - `GET /services/redirect-candidates` (benötigt `service_read`): jeder nicht als Draft geführte Dienst außer dem reservierten `default-server`, der noch nicht als `redirect_only` deklariert ist, jeweils mit `would_qualify` und `blocking_reasons` (leer, wenn er infrage kommt), als `{"status": "success", "candidates": [{"service": ..., "would_qualify": ..., "blocking_reasons": [...]}]}`. Nur lesend — ändert nichts und wird nicht abgerechnet.
  - Der reservierte Dienst `default-server` erscheint in `GET /services` mit `reserved: true` **nur bei `MULTISITE=yes`**. Bei `MULTISITE=no` existiert der Eintrag nicht; der Standardserver verhält sich wie in 1.6. Er beantwortet Anfragen ohne passenden Dienst, etwa an einen unbekannten Hostnamen oder eine direkte IP-Adresse. Zertifikat, TLS-Einstellungen, Antwort-Header und Fehlerseiten sind wie bei anderen Diensten les- und schreibbar. Der Eintrag ist permanent: `POST /services` mit diesem Namen, `DELETE /services/default-server`, Umbenennen von ihm oder eines anderen Dienstes auf seinen Namen, Entwurfsumwandlung per `PATCH` und `POST /services/default-server/convert?convert_to=draft` liefern `403` mit Erklärung. Konfigurieren Sie ihn über `PATCH /services/default-server` mit `variables`; er zählt nie zum PRO-Dienstkontingent. Zwei `variables`-Schlüssel werden mit `400` abgelehnt: `SERVER_TYPE` mit jedem Wert, auch dem gespeicherten, weil diese reservierte ID keinen wechselbaren `server{}`-Block erhält — Clients müssen ihn beim Lesen-Ändern-Zurückschreiben entfernen — sowie ein Eintrag in `DEFAULT_SERVER_STREAM_PORTS_SSL`, der nicht in `DEFAULT_SERVER_STREAM_PORTS` enthalten ist.

- **Custom configs**
  - `GET /configs`: Snippets auflisten (Default-Service `global`); `with_data=true` bettet druckbaren Inhalt ein.
  - `POST /configs`, `POST /configs/upload`: Snippets via JSON oder File-Upload erstellen.
  - `GET /configs/{service}/{type}/{name}`: Snippet holen; `with_data=true` für Inhalt.
  - `PATCH /configs/{service}/{type}/{name}`, `PATCH .../upload`: API-gemanagte Snippets aktualisieren oder verschieben.
  - `DELETE /configs` oder `DELETE /configs/{service}/{type}/{name}`: API-gemanagte Snippets löschen; template-gemanagte werden übersprungen.
  - `PUT /configs/bulk`: alle benutzerdefinierten Konfigurationen mit einem bestimmten `method`-Tag in einem Aufruf ersetzen (Autoconf-Synchronisierung). Reine Hinweise nach bereits gespeicherten Zeilen liefern weiterhin `200`; eine echte Ablehnung liefert `400`, nie `500`, da der HTTP-Client des Aufrufers bei `5xx` den Antwortinhalt verwirft.

  - Unterstützte Typen: `http`, `server_http`, `default_server_http`, `modsec`, `modsec_crs`, `stream`, `server_stream`, CRS/Plugin-Hooks.
- **Bans**
  - `GET /bans`: aktive Sperren aus der Datenbank auflisten (die dauerhafte Liste). **Geändert in 1.7**: Zuvor wurden die In-Memory-Sperren der Instanzen zusammengeführt, was nach einem Neustart zu wenige Einträge zeigte. Jede Zeile trägt ein `kind`: `crowdsec_lease` für eine Sperre, die BunkerWeb aus einer CrowdSec-Entscheidung erzeugt hat (Grund `crowdsec`, siehe [Eine CrowdSec-Sperre aufheben](#unbanning-a-crowdsec-ban)), `ban` für jede andere Sperre.
  - `GET /bans/instances`: das frühere Verhalten als eigener Endpunkt; er zeigt, was jede Instanz gerade durchsetzt.
  - `GET /bans/timeseries?start=...&end=...&bucket=hour`: Anzahl aktiver Sperren pro Intervall über `[start, end)`. `bw_bans` hält eine Zeile je `(ip, ban_scope, service_id)`; eine erneute Sperre überschreibt `created_at`. Dies zählt den Bestand zu einem Zeitpunkt, keine Ereignis- oder Erstellungshistorie.

  - `POST /bans` oder `/bans/ban`: eine oder mehrere Sperren anwenden; die Nutzlast kann ein Objekt, Array oder JSON-String sein. Die Sperre wird gespeichert und danach an die Instanzen gesendet.
  - `POST /bans/unban` oder `DELETE /bans`: Sperren global oder pro Service entfernen. Eine Aufhebung, die nicht gespeichert werden kann, wird abgelehnt, weil eine Instanz sie sonst später erneut in die Flotte eintragen könnte. Das Aufheben einer CrowdSec-Sperre läuft über eine Vorschau und eine Bestätigung, siehe [Eine CrowdSec-Sperre aufheben](#unbanning-a-crowdsec-ban).
- **CrowdSec** (Untersuchung und Entscheidungsverwaltung, über das `crowdsec`-Plugin der registrierten Instanzen weitergereicht)
  - `GET /crowdsec` (benötigt `crowdsec_read`): jede von den registrierten Instanzen gemeldete CrowdSec-Verbindung, jeweils mit opaker `id`, ihrer `instance` und den abgedeckten Diensten, sowie eine `errors`-Map mit jeder nicht lesbaren Instanz. Eine als `down` markierte Instanz wird dort gemeldet statt abgefragt.
  - `GET /crowdsec/{connection}/decisions?ip=&origin=&scenario=&offset=&limit=` (benötigt `crowdsec_read`): die aktiven Entscheidungen, direkt von dieser CrowdSec-Engine gelesen, standardmäßig 50 pro Seite und höchstens 200.
  - `GET /crowdsec/{connection}/ips/{ip}` (benötigt `crowdsec_read`): eine IP, untersucht über die Entscheidungen und Alerts der Engine, BunkerWebs eigene Reports und Sperren für die von der Verbindung abgedeckten Dienste sowie die Allowlists der Engine. Ein nicht lesbarer Teil wird unter `errors` aufgeführt, der Rest wird trotzdem zurückgegeben.
  - `GET /crowdsec/{connection}/alerts/{alert_id}`, `GET /crowdsec/{connection}/allowlists`, `GET /crowdsec/{connection}/allowlists/check?ip=` (benötigen `crowdsec_read`): Alert-Belege und Allowlists. Diese Routen fragen die Engine über ein Management-Maschinenkonto ab und antworten mit `403`, solange `CROWDSEC_MANAGEMENT_LOGIN` und `CROWDSEC_MANAGEMENT_PASSWORD` nicht gesetzt sind; für Entscheidungen genügt der Bouncer-Key.
  - `DELETE /crowdsec/{connection}/decisions/{decision_id}` (benötigt `crowdsec_delete`, was `ban_delete` nicht impliziert): entfernt eine Entscheidung auf der CrowdSec-Engine. Der Body `{"scope": "Ip"|"Range", "value": "...", "decision_type": "..."}` muss die zu entfernende Entscheidung erneut angeben; ein Scope, der nicht zum Wert passt (ein Bereich ohne `/`, eine IP mit `/`), wird abgelehnt. Die Entfernung gilt für jeden Bouncer dieser Engine; jede Entfernung, die die Engine erreicht, wird mit Aufrufer, Verbindung, Entscheidung und Ergebnis protokolliert.
- **Plugins (UI-Plugins)**
  - `GET /plugins`: Plugins auflisten; `with_data=true` enthält Paket-Bytes, sofern verfügbar.
  - `POST /plugins/upload`: UI-Plugins aus `.zip`, `.tar.gz`, `.tar.xz` installieren. Ein Tar-Archiv wird unabhängig vom Präfix seiner Einträge akzeptiert (`plugin.json`, `bundle/plugin.json`, `./plugin.json`, `./bundle/plugin.json`); nur ein Eintrag mit exakt dem Namen `plugin.json` wird als Manifest gelesen. `replace=true` überschreibt ein bestehendes Plugin derselben id und verwirft dabei Settings, die die neue `plugin.json` nicht mehr deklariert — nur ein über `ui` installiertes Plugin (Upload oder Katalog-Installation) lässt sich so ersetzen; jede andere bestehende id antwortet mit `409`. So aktualisiert der Katalog ein Plugin.
  - `PUT /plugins/external`: externe/PRO-Plugins in der Datenbank gesammelt ersetzen (`delete_missing` entfernt ausgelassene Einträge); Archivdaten werden base64-kodiert per JSON übertragen.

  - `DELETE /plugins/{id}`: Plugin per ID entfernen.
  - `GET /plugins/{id}/page`: UI-Seitendaten des Plugins als `tar.gz`-Blob, sonst `404`.
  - `GET /plugins/{id}/icon`: mitgelieferte Symboldatei eines Plugins. Nur ein Marker `@file/<name>` besitzt eine solche; ein statischer Asset-Name, eine Boxicon-Klasse oder kein Symbol liefern `404`. Die Antwort trägt `Content-Security-Policy: default-src 'none'; sandbox`, `X-Content-Type-Options: nosniff` und ein in Anführungszeichen gesetztes `Content-Disposition: inline`, damit ein direkt geöffnetes SVG keinen Code ausführt. Dateien über 512KB liefern `413`.

- **Cache (Job-Artefakte)**
  - `GET /cache`: Cache-Dateien mit Filtern (`service`, `plugin`, `job_name`) auflisten; `with_data=true` bettet druckbaren Inhalt ein.
  - `GET /cache/{service}/{plugin}/{job}/{file}`: spezifische Cache-Datei holen/herunterladen (`download=true`).
  - `DELETE /cache` oder `DELETE /cache/{service}/{plugin}/{job}/{file}`: Cache-Dateien löschen und Scheduler benachrichtigen.
  - Sensible Einträge (gespeicherter Name `secret` oder auf `.secret` endend, dazu Core-Einträge mit privaten Schlüsseln oder Zugangsdaten: private Zertifikatsschlüssel, DNS-Anbieter-Zugangsdaten und das Let's-Encrypt-Archiv, die mTLS-Client-Schlüssel für Upstreams, die CrowdSec-Konfiguration und das Failover-Backup-Archiv): `GET /cache/{service}/{plugin}/{job}/{file}` liefert `403`, und `GET /cache?with_data=true` lässt `data` und `printable` weg (die Metadaten bleiben), sofern der Aufrufer nicht HTTP Basic als API-Administrator oder den `API_TOKEN` verwendet hat. Ein Biscuit-Token wird auch dann abgelehnt, wenn er für einen Administrator ausgestellt wurde. Das `403` kommt auch bei einem sensiblen Namen, der nicht existiert. Die Web-UI wendet dieselbe Regel auf ihre Cache-Seite an: Anzeigen und Herunterladen liefern `403`, sofern der Benutzer kein Super-Administrator ist. `DELETE` bleibt unverändert und benötigt weiterhin `cache_delete`. Siehe [Sensible Job-Cache-Einträge](plugins.md#sensitive-job-cache-entries).
- **Jobs**
  - `GET /jobs`: Jobs, Zeitpläne und Cache-Zusammenfassungen auflisten.
  - `GET /jobs/{name}/last-run`: neuester gespeicherter Lauf eines Jobs.

  - `POST /jobs/run`: Plugins als geändert markieren, um zugehörige Jobs auszulösen.

  - `POST /jobs/dispatch`: Jobs direkt an die Celery-Worker senden, ohne den Trigger-Pfad des Schedulers; ohne Broker `503`. Die `run_id` je Job dient zur Log-Korrelation und steht vor jeder Worker-Logzeile des Laufs. Sie ist kein abfragbarer Handle: Ohne Celery-Result-Backend gibt es bewusst keinen Endpunkt zum Abrufen des Ergebnisses eines versendeten Jobs. Jedes Job-Objekt akzeptiert eine optionale Zuordnung `env` (höchstens 16 Einträge), die der Worker für diesen Lauf über seine eigene Umgebung legt. Nur `DISABLE_CONFIGURATION_TESTING` und `IGNORE_FAIL_SENDING_CONFIG` (`yes` oder `no`) sowie `RELOAD_MIN_TIMEOUT` (eine Dauer von 1 bis 120 Sekunden; eine längere wird auf 120 begrenzt) werden übernommen: Jeder andere Name und jeder ungültige Wert wird ignoriert und protokolliert. Der Scheduler füllt sie aus seinen eigenen Einstellungen, weil der Worker in einem eigenen Container läuft. Der Endpunkt erfordert dieselbe Authentifizierung wie die übrigen `/jobs`-Endpunkte. Ein Benutzer ohne Admin-Rolle benötigt die Berechtigung `job_run` auf `*`.
  - `GET /jobs/queue`: aktueller Zustand der Celery-Worker-Warteschlangen (`503` ohne Broker).
- **Web-Cache**
  - `GET /web-cache/status`, `GET /web-cache/metrics`: Status und Metriken des Reverse-Proxy-Caches pro Dienst.
  - `POST /web-cache/purge`: eine URL oder den gesamten Cache eines Dienstes leeren.
- **System**
  - `GET /system/readonly`: aktueller Nur-Lese-/Failover-Zustand der Datenbank. Ein Aufrufer, der keine Antwort erhält (API im Neustart, ein `5xx`), behandelt den Zustand als unbekannt, nicht als schreibgeschützt: Der Scheduler wartet beim Start auf eine Antwort, und die Web-UI und Autoconf lehnen Schreibvorgänge ab, bis eine kommt.
  - `POST /system/checked-changes`: verarbeitete Änderungsmarker bestätigen.
- **Benutzer** (Web-UI-Konten, keine API-Aufrufer)
  - `GET/POST /users`, `GET/PATCH /users/{username}`: Kontoverwaltung. `POST /users` legt einen `reader` an, sofern `roles` nicht angegeben wird. In einem Pfad wird ein `~` in `{username}` als `~0` und ein `/` als `~1` geschrieben, danach folgt die Prozentkodierung. Bei den Namen `.`, `..` und `webauthn-credentials` wird zusätzlich jeder `.` zu `~2` und jedes `-` zu `~3`.
  - `GET/DELETE /users/{username}/sessions`, `POST /users/{username}/login`: Sessions auflisten/widerrufen und anmelden.
  - `POST /users/{username}/recovery-codes/refresh|use`: TOTP-Wiederherstellungscodes.
  - `POST /users/{username}/totp/use`: einen TOTP-Zähler einmalig verbrauchen, damit derselbe Code nicht auf einem anderen UI-Worker wiederverwendet werden kann. Eine Ablehnung ist die Replay-Abwehr, kein Fehler. Die `200`-Antwort mit `consumed: false` unterscheidet sie von einem Ausfall.
  - `GET/POST /users/{username}/webauthn-credentials`, `GET /users/webauthn-credentials/{id}`, `PATCH/DELETE /users/{username}/webauthn-credentials/{id}`: Passkey-/WebAuthn-Zugangsdaten.
  - `GET/PATCH /users/{username}/preferences/{key}`, `POST /users/{username}/access`, `GET /users/{username}/permissions`: benutzerspezifische Schlüssel/Wert-Präferenzen und ACL-Abfragen.
- **Vorlagen**
  - `GET /templates`, `GET /templates/{id}`: wiederverwendbare Dienstvorlagen auflisten/abrufen.
  - `POST /templates`, `PATCH /templates/{id}`, `DELETE /templates/{id}`: Vorlagen anlegen, ändern oder löschen.
  - `GET /templates/{id}/export`: jede Vorlage, auch eine von einem Plugin besessene, als `bunkerweb-template/1`-Paket — der Body, den `POST /templates/import` erwartet. Die Besitzerschaft ist nicht Teil des Pakets: ein Import gehört immer der UI.
  - `POST /templates/import`: eine Vorlage aus einem `bunkerweb-template/1`-Paket anlegen; `replace=true` überschreibt eine bestehende UI-Vorlage derselben id (ohne das `409`). Eine von einem Plugin besessene oder anderweitig verwaltete Vorlage wird so nie ersetzt, auch nicht mit `replace=true`.
- **Ressourcengruppen**
  - `GET /resource_groups`, `GET /resource_groups/{id}`, `GET /resource_groups/{id}/references`: typisierte Listen-Aliase auflisten/abrufen und vor dem Löschen ihre Referenzen prüfen.
  - `POST /resource_groups`, `PATCH /resource_groups/{id}`, `DELETE /resource_groups/{id}`, `POST /resource_groups/{id}/clone`: Gruppen verwalten.
- **Metadaten**
  - `GET /metadata`, `PATCH /metadata`: PRO-Lizenzstatus und schedulerweite Marker. Der Schlüsselbund für Zertifikats-/Zugangsdatenverschlüsselung lässt sich darüber nicht überschreiben.
- **Zertifikate**
  - `GET /certificates`, `GET /certificates/sources`, `GET /certificates/{id}`, `GET /certificates/{id}/download`: zentrales Zertifikatsinventar und dessen von Plugins deklarierte Quellen.
  - `PATCH /certificates/{id}`, `POST /certificates/{id}/revoke`, `DELETE /certificates/{id}`: Lebenszyklus eines Zertifikats verwalten.
  - `POST /certificates/{id}/attachments`, `DELETE /certificates/{id}/attachments/{service}`: Zertifikat einem Dienst zuweisen oder Zuordnung lösen.
- **Weiterleitungen** / **Upstreams** — wiederverwendbare Ressourcen mit gleichem Aufbau
  - `GET/POST /redirects`, `GET/PATCH/DELETE /redirects/{id}`, `POST/DELETE /redirects/{id}/attachments[/{service}]`: HTTP-Weiterleitungsregeln, die mehreren Diensten zugewiesen werden können.
  - `GET/POST /upstreams`, `GET/PATCH/DELETE /upstreams/{id}`, `POST/DELETE /upstreams/{id}/attachments[/{service}]`: HTTP-, gRPC- oder Stream-Upstream-Pools für einen Reverse-Proxy-Pfad oder einen ganzen Stream-Dienst.
- **Metriken**
  - `GET /metrics/timings`: über Instanzen aggregierte Laufzeiten je Plugin und Phase (`METRICS_COLLECT_TIMINGS`).
  - `GET /metrics/requests`, `GET /metrics/requests/timeseries`, `GET /metrics/requests/top-offenders`, `GET /metrics/requests/top-rules`: gespeicherte Daten des Berichts-Dashboards, unter anderem nach `protocol` (`http`, `tcp`, `udp`) filterbar.
  - `GET /metrics/threatmap`: nahezu aktueller Feed blockierten Verkehrs für die persönliche Threatmap-Seite.
- **Zertifikatsquellen** (durch Plugins bereitgestellt)
  - `GET /bunkernet/effectiveness`, `GET /bunkernet/stats`: Wirksamkeits- und Nutzungsstatistiken der gemeinschaftlichen BunkerNet-Bedrohungsinformationen.
  - `POST /customcert/certificates/upload`: ein bereitgestelltes Zertifikat im Inventar registrieren.
  - `POST /letsencrypt/certificates`, `POST /letsencrypt/certificates/renew-due`, `GET /letsencrypt/certificates/orphans`: Zertifikate ausstellen, fällige gesammelt erneuern und verwaiste auflisten.
  - `POST /selfsigned/certificates`, `POST /selfsigned/certificates/renew-due`, `POST /selfsigned/certificates/{certificate_id}/renew`: selbstsignierte Zertifikate ausstellen, fällige gesammelt oder einzeln per ID erneuern.
- **Workflows** (durch ein Plugin unter `/workflows` bereitgestellt)
  - `GET /workflows`, `POST /workflows`, `GET/PATCH/DELETE /workflows/{id}`, `POST /workflows/{id}/clone`: bedingte Regelketten der Sicherheits-Workflow-Engine.
  - `GET/PUT /workflows/{id}/definition`: kompilierte Regeldefinition lesen oder ersetzen.
  - `POST /workflows/validate`, `POST /workflows/{id}/test`: Definition validieren oder vor dem Speichern mit einer Beispielanfrage testen.
  - `POST /workflows/{id}/attachments`, `DELETE /workflows/{id}/attachments/{service}`: Workflow einem Dienst zuweisen oder Zuordnung lösen.

## Eine CrowdSec-Sperre aufheben {#unbanning-a-crowdsec-ban}

Eine Sperre, die BunkerWeb aus einer CrowdSec-Entscheidung erzeugt hat (Grund `crowdsec`, in `GET /bans` als `kind: "crowdsec_lease"` angezeigt), kommt bei der nächsten Anfrage zurück, wenn nur die Sperre entfernt wird, weil die CrowdSec-Entscheidungen dahinter weiterhin gelten. Das Aufheben löscht deshalb nach einer Prüfung auch diese Entscheidungen. BunkerWeb sucht eine solche Sperre auf den laufenden Instanzen (und in Redis, wenn aktiviert): Die Anfrage gibt nicht an, ob die Sperre eine ist.

`POST /bans/unban` und `DELETE /bans` nehmen ein Objekt oder eine Liste von Objekten entgegen. `ip` (String, erforderlich) und `service` (String, optional) bleiben unverändert. Drei optionale Felder steuern den CrowdSec-Fall:

| Feld | Typ | Bedeutung |
| --- | --- | --- |
| `remove_crowdsec_decisions` | Boolean, Standard `false` | Löscht die CrowdSec-Sperrentscheidungen für diese IP auf jeder CrowdSec-Verbindung, die sie bedient. |
| `confirmed` | Boolean, Standard `false` | Der Aufrufer hat die Entscheidungen geprüft, die gelöscht werden. |
| `decision_keys` | Array von Strings | Der `key` jeder Entscheidung der Vorschau, wie ihn die Antwort `409` liefert. Das Aufheben läuft nur, wenn sie noch zu den aktuellen Entscheidungen passen. |

**409 Conflict.** Eine Anfrage für eine CrowdSec-Sperre, die nicht alle drei Felder enthält oder deren `decision_keys` nicht mehr zu den aktuellen Entscheidungen passen, ändert nichts und antwortet mit `409`:

```json
{"status": "error", "message": "…", "preview": {"lease": {"ip": "203.0.113.7", "ban_scope": "global", "service": null, "exp": 25},
  "leases": [{"lease_id": "…", "source": "bw-1", "exp": 25}],
  "decisions": [{"key": "<connection>:<id>", "connection_id": "…", "id": 7, "scope": "Ip", "value": "203.0.113.7", "type": "ban", "origin": "crowdsec", "scenario": "crowdsecurity/ssh-bf", "remediation": "ban"}],
  "warnings": {"list_origin": false, "range": false}, "unavailable": [], "connections": ["…"]},
 "previews": [{"ip": "…", "ban_scope": "…", "service": null, "preview": {}}]}
```

Senden Sie die Anfrage erneut mit `remove_crowdsec_decisions: true`, `confirmed: true` und `decision_keys` auf den Schlüsseln der Vorschau. `warnings.list_origin` wird gesetzt, wenn eine Entscheidung aus einer Community- oder Listenquelle stammt (sie kehrt bei der Aktualisierung der Liste zurück); `warnings.range`, wenn eine Entscheidung ein Netzwerk abdeckt. Bei mehreren Einträgen wird `409` zurückgegeben, sobald einer davon eine Bestätigung braucht, und nichts wird geändert.

**Berechtigungen.** Neben `ban_delete` braucht der Aufrufer `crowdsec_delete` auf **jeder** CrowdSec-Verbindung, die die Vorschau nennt (oder auf allen, mit `*`); ohne sie lautet die Antwort `403` und es wird keine Vorschau zurückgegeben. Eine CrowdSec-Sperre mit nur `ban_delete` aufzuheben ist daher nicht möglich.

**Ergebnis.** `200` mit `{"status": "success", "results": [{"kind": "crowdsec_lease", "ip": …, "status": "success", "deleted": […], "already_absent": […], "refreshed": […], "lease_removed": ["bw-1"], …}]}`, wenn alles gelungen ist. `502` mit denselben `results` und `status: "partial"` (ein Schritt ist fehlgeschlagen: Die Entscheidungen werden zuerst gelöscht, danach wird die Sperre von jeder Instanz entfernt, und ihr Datenbankeintrag wird zuletzt widerrufen) oder `"changed"` (die Sperre wurde während der Anfrage erneuert oder durch eine explizite Sperre ersetzt: Nichts wurde entfernt, versuchen Sie es erneut). Nur die CrowdSec-Sperre wird entfernt: Eine explizite Sperre auf derselben IP bleibt in jedem Geltungsbereich unberührt. Jeder Aufruf wird mit dem Aufrufer im API-Protokoll festgehalten.

**Zugehörige Änderungen.** `DELETE /crowdsec/{connection}/decisions/{id}` antwortet mit `200` und `"already_absent": true` sowie `"removed": false`, wenn die Entscheidung nicht mehr existiert (früher `409`). Die von `/crowdsec/{connection}/decisions` aufgelisteten Entscheidungen tragen `remediation` (`ban`, `captcha` oder nicht vorhanden, wenn der Bouncer die Entscheidung ignoriert).

## Rundsendungen an die Instanzen {#broadcasts-to-the-instances}

Diese Routen senden eine Anfrage an jede registrierte Instanz. Wird eine Instanz nicht erreicht, enthält die Antwort zusätzlich `unreachable` (die Hostnamen) und `message`. Eine Instanz gilt als nicht erreicht, wenn die Anfrage fehlschlägt oder ihr gespeicherter API-Port unbrauchbar ist.

| Routen | Antwort, wenn eine Instanz nicht erreicht wird |
| --- | --- |
| `GET /instances/ping`, `GET /bans/instances` | `502`. Die Antwort bleibt eine Zuordnung nach Hostname, und für einen nicht erreichten Host steht dort `{"status": "error", "msg": "Instance not reached"}`. |
| `POST /instances/reload`, `POST /instances/stop`, `POST /bans` (`/bans/ban`), `POST /bans/unban`, `DELETE /bans` | `502` mit `status: "error"`. |
| `GET /web-cache/status`, `GET /web-cache/metrics`, `GET /metrics/timings` | `207`, wenn einige Instanzen geantwortet haben, `503`, wenn keine geantwortet hat. |
| `POST /web-cache/purge` | `207`, wenn einige Instanzen erfolgreich waren, `503`, wenn keine. Ein nicht erreichter Host zählt als `skipped`. |

Bei leerer Instanzliste wird keine Instanz erreicht: Die ersten beiden Zeilen antworten mit `502`, die anderen mit `503`. Eine Sperre oder Entsperrung wird vor dem Senden in der Datenbank gespeichert, und die Sperrsynchronisation wendet sie später auf die Instanzen an, die sie verpasst haben.

`POST /instances/reload` und `POST /instances/{hostname}/reload` antworten mit `409` statt `502` und `Not reloaded on <hosts>: a configuration push is running, try again` (oder `a configuration swap is in progress`), wenn jede Instanz, die nicht neu geladen hat, nur beschäftigt war. Mit der Konfiguration ist alles in Ordnung: Senden Sie die Anfrage erneut.

## Betriebsverhalten

- Fehlermeldungen sind normalisiert zu `{"status": "error", "message": "..."}` mit passenden HTTP-Statuscodes.
- Schreiboperationen landen in der gemeinsamen Datenbank; Instanzen übernehmen Änderungen per Scheduler-Sync oder nach einem Reload.
- `API_ROOT_PATH` muss dem Reverse-Proxy-Pfad entsprechen, damit `/docs` und Links funktionieren.
- Start schlägt fehl, wenn kein Auth-Pfad existiert (keine Biscuit-Schlüssel, kein Admin-User und kein `API_TOKEN`); Fehler werden in `/var/tmp/bunkerweb/api.error` geloggt.

Ein NUL-Byte wird mit `400` beantwortet, und ein Wert, der länger oder größer ist, als die Datenbank speichern kann, mit `422`.
