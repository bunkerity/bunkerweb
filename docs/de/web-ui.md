# Web-UI

## Rolle der Web-UI

Die Web-UI ist die visuelle Steuerungsebene von BunkerWeb. Sie verwaltet Dienste, globale Einstellungen, Bans, Plugins, Jobs, Cache, Logs und Upgrades ohne CLI. Sie läuft als Flask-App hinter Gunicorn und steht in der Regel hinter einem BunkerWeb-Reverse-Proxy.

!!! warning "Hinter BunkerWeb betreiben"
    Die UI kann Konfigurationen ändern, Jobs ausführen und eigene Snippets ausrollen. Platzieren Sie sie im vertrauenswürdigen Netz, leiten Sie sie durch BunkerWeb und sichern Sie sie mit starken Anmeldedaten und 2FA.

!!! info "Kurzinfos"
    - Standard-Listener: `0.0.0.0:7000` in Containern, `127.0.0.1:7000` in Paketen (änderbar via `UI_LISTEN_ADDR`/`UI_LISTEN_PORT`)
    - Reverse-Proxy: beachtet `X-Forwarded-*` über `UI_FORWARDED_ALLOW_IPS`; setzen Sie `PROXY_NUMBERS`, wenn mehrere Proxies Header hinzufügen
    - Auth: lokales Admin-Konto (Passwortrichtlinie erzwungen), optionale Rollen, TOTP-2FA mit `TOTP_ENCRYPTION_KEYS`
    - Sessions: signiert mit `FLASK_SECRET`, Standard-Lebensdauer 12 h, an IP und User-Agent gebunden; `ALWAYS_REMEMBER` steuert persistente Cookies
    - Logs: `/var/log/bunkerweb/ui.log` (+ Access-Log bei Capture), UID/GID 101 im Container
    - Health: optional `GET /healthcheck` bei `ENABLE_HEALTHCHECK=yes`
    - Abhängigkeiten: liest und schreibt Konfigurationen über die API; Scheduler, Worker, Job-Broker und Datenbank müssen verfügbar sein

## Sicherheits-Checkliste

- UI hinter BunkerWeb im internen Netz betreiben; schwer zu ratenden `REVERSE_PROXY_URL` wählen und Quell-IP einschränken.
- Starke `ADMIN_USERNAME` / `ADMIN_PASSWORD` setzen; `OVERRIDE_ADMIN_CREDS=yes` nur bei bewusstem Reset verwenden.
- `TOTP_ENCRYPTION_KEYS` bereitstellen und TOTP für Admins aktivieren; Recovery-Codes sicher aufbewahren.
- Passkeys bevorzugen: `UI_WEBAUTHN_RP_ID` setzen (oder einen einzelnen `UI_ALLOWED_HOSTS`-Eintrag) und mindestens zwei je Konto registrieren, damit ein verlorenes Gerät nicht aussperrt. Ein Passkey signiert nicht für einen falschen Origin und schützt so vor Phishing.

- TLS nutzen (an BunkerWeb terminieren oder `UI_SSL_ENABLED=yes` mit Zert-/Key-Pfaden); `UI_FORWARDED_ALLOW_IPS` auf vertrauenswürdige Proxies setzen.
- Secrets persistieren: `/var/lib/bunkerweb` einbinden, damit `FLASK_SECRET`, Biscuit-Keys und TOTP-Daten Neustarts überleben.
- `CHECK_PRIVATE_IP=yes` (Standard) beibehalten, um Sessions an die Client-IP zu binden; `ALWAYS_REMEMBER=no` lassen, außer bei explizitem Bedarf an langen Cookies.
- Sicherstellen, dass `/var/log/bunkerweb` für UID/GID 101 (oder gemappte UID im Rootless-Setup) lesbar ist, damit die UI Logs lesen kann.

## In Betrieb nehmen

Die UI erwartet eine erreichbare API sowie Scheduler, Worker, Job-Broker und Datenbank.

=== "Schnellstart (Wizard)"

    Verwenden Sie die veröffentlichten Images und das Layout aus dem [Quickstart-Guide](quickstart-guide.md#__tabbed_1_3). Stack starten, dann den Wizard im Browser abschließen.

    Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).



=== "Fortgeschritten (vorgefüllte Umgebungsvariablen)"

    Überspringen Sie den Wizard, indem Sie Zugangsdaten und Netzwerk vorab setzen; Beispiel-Compose mit Syslog-Sidecar:

    ```yaml
    x-service-env: &service-env
      # We anchor the environment variables to avoid duplication
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Ein stärkeres Passwort für die Datenbank setzen
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Ihr eigenes Geheimnis, niemals ein gemeinsamer Wert: vor dem Start des Stacks export BW_API_TOKEN="$(openssl rand -hex 32)" ausführen
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      LOG_TYPES: "stderr syslog" # Service logs from supporting components
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *service-env
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *service-env
          API_USERNAME: "changeme"
          API_PASSWORD: "Ch@ngeme1234"
        networks:
          - bw-universe
          - bw-db

      bw-worker:
        image: bunkerity/bunkerweb-worker:1.7.0-alpha
        restart: "unless-stopped"
        depends_on:
          - bw-api
          - bw-jobs-broker
        volumes:
          # Eigenes Volume, nicht das des Schedulers: Dieses /data enthält die Wiederherstellungskopie
          # jeder Instanz (die Einstellungen aller Dienste, einschließlich privater Schlüssel).
          # Über Neuerstellungen hinweg behalten und samt Backups als Geheimnis behandeln. Nur der SQLite-Stack
          # (docker.yml) teilt das Volume des Schedulers, weil dort die Datenbank eine Datei unter /data ist.
          - bw-worker-storage:/data
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb"
        networks:
          - bw-universe
          - bw-db

      bw-jobs-broker:
        image: valkey/valkey:8-alpine
        # noeviction ist nötig: Ein Broker, der bei Speicherdruck Schlüssel verdrängt, verliert
        # wartende Jobs, ohne dass die sendenden Komponenten dies bemerken.
        # appendonly ist nötig: Ein Broker-Neustart darf keine wartenden Jobs verlieren.
        # AOF statt RDB ("--save" bleibt leer): Ein RDB-Verlustfenster von 60s würde
        # Jobs unbemerkt verwerfen; genau das sollen die At-least-once-Bestätigungen verhindern.
        command:
          [
            "valkey-server",
            "--save",
            "",
            "--appendonly",
            "yes",
            "--maxmemory",
            "256mb",
            "--maxmemory-policy",
            "noeviction",
          ]
        volumes:
          - bw-jobs-broker-data:/data
        healthcheck:
          test: ["CMD", "valkey-cli", "ping"]
          interval: 5s
          timeout: 3s
          retries: 10
          start_period: 5s
        restart: "unless-stopped"
        networks:
          - bw-universe

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Make sure to set the correct instance name
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme" # Change it to a hard-to-guess URI
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data # This is used to persist the cache and other data like the backups
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!" # Remember to set a stronger password for the admin user
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: generated in the bw-ui-data volume when unset; a key must be 43 characters
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - bw-ui-data:/data # This is used to persist the UI secrets (Flask secret, TOTP encryption keys, Biscuit keys)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # We set the max allowed packet size to avoid issues with large queries
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Ein stärkeres Passwort für die Datenbank setzen
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # Bind to low ports
          - NET_BROADCAST  # Send broadcasts
          - NET_RAW  # Use raw sockets
          - DAC_READ_SEARCH  # Read files bypassing permissions
          - DAC_OVERRIDE  # Override file permissions
          - CHOWN  # Change ownership
          - SYSLOG  # Write to system logs
        volumes:
          - bw-logs:/var/log/bunkerweb # This is the volume used to store the logs
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # This is the syslog-ng configuration file
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-instance-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-data:
      bw-storage:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "Docker Autoconf"

    `bunkerweb-autoconf` hinzufügen und Labels auf dem UI-Container statt `BUNKERWEB_INSTANCES` setzen. Der Scheduler reverse-proxiet die UI weiterhin über das Template `ui` und einen geheimen `REVERSE_PROXY_URL`.

=== "Linux"

    Das Paket liefert den systemd-Dienst `bunkerweb-ui`. Er wird über easy-install automatisch aktiviert (der Wizard startet standardmäßig). Zum Anpassen `/etc/bunkerweb/ui.env` bearbeiten, dann:

    ```bash
    sudo systemctl enable --now bunkerweb-ui
    sudo systemctl restart bunkerweb-ui  # nach Änderungen
    ```

    Reverse-Proxy über BunkerWeb (Template `ui`, `REVERSE_PROXY_URL=/changeme`, Upstream `http://127.0.0.1:7000`). `/var/lib/bunkerweb` und `/var/log/bunkerweb` einbinden, damit Secrets und Logs erhalten bleiben.

### Unterschiede Linux vs Docker

- Bind-Defaults: Docker-Images hören auf `0.0.0.0:7000`; Linux-Pakete auf `127.0.0.1:7000`. Anpassung via `UI_LISTEN_ADDR` / `UI_LISTEN_PORT`.
- Proxy-Header: `UI_FORWARDED_ALLOW_IPS` ist standardmäßig `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`; `UI_PROXY_ALLOW_IPS` übernimmt standardmäßig den Wert von `FORWARDED_ALLOW_IPS`. Bei Linux-Installationen auf die Proxy-IP(s) setzen für strengere Defaults.
- Secrets/State: `/var/lib/bunkerweb` enthält `FLASK_SECRET`, Biscuit-Keys und TOTP-Daten. In Docker mounten; unter Linux vom Paket verwaltet.
- Logs: `/var/log/bunkerweb` muss für UID/GID 101 (oder gemappte UID im Rootless-Betrieb) lesbar sein. Pakete legen den Pfad an; Container brauchen ein Volume mit passenden Rechten.
- Wizard: easy-install unter Linux startet UI und Wizard automatisch; in Docker erreicht man den Wizard über die reverse-proxied URL, sofern nicht per Env vorbelegt.

## Authentifizierung und Sessions

- Admin-Konto: per Wizard oder über `ADMIN_USERNAME` / `ADMIN_PASSWORD`. Passwort muss Klein-, Großbuchstaben, Zahl und Sonderzeichen enthalten. `OVERRIDE_ADMIN_CREDS=yes` erzwingt Neu-Initialisierung auch bei bestehendem Konto.
- Passwortlängenbegrenzung: bcrypt verwendet nur die ersten **72 Bytes** eines Secrets; Passwörter sind daher überall, wo sie gesetzt werden (Setup-Assistent, Profilseite, `ADMIN_PASSWORD` / `API_PASSWORD`), auf 72 Bytes begrenzt. Ein längerer Wert wird mit einer erklärenden Fehlermeldung oder einem Logeintrag abgelehnt, statt stillschweigend abgeschnitten zu werden. Beachten Sie, dass Nicht-ASCII-Zeichen (Akzente, Emoji) jeweils mehrere Bytes belegen; eine aus solchen Zeichen bestehende "72-Zeichen"-Passphrase kann daher die Grenze überschreiten. Vorgehashte bcrypt-Werte sind ausgenommen (der Hash kodiert die Grenze bereits).
- Rollen: `admin`, `writer` und `reader` werden automatisch angelegt; Konten liegen in der Datenbank.
- Secrets: `FLASK_SECRET` liegt in `/var/lib/bunkerweb/.flask_secret`; Biscuit-Keys daneben. Ein Paar `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY` in der Umgebung ersetzt die gespeicherten Schlüsseldateien, wie in der API: Setzen Sie beide oder keinen (ein einzelner oder zwei nicht zusammenpassende Schlüssel stoppen die Web-UI mit einem Fehler in ihrem Log), und verwenden Sie dasselbe Paar bei der API und der Web-UI.
- 2FA: TOTP mit `TOTP_ENCRYPTION_KEYS` (leerzeichengetrennt oder JSON-Map) aktivieren. Schlüssel generieren:

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    Recovery-Codes werden einmalig angezeigt; gehen die Verschlüsselungs-Keys verloren, werden gespeicherte TOTP-Secrets verworfen.
- Passkeys (WebAuthn / FIDO2): Sobald `UI_WEBAUTHN_RP_ID` aufgelöst werden kann (siehe unten), erscheint im Profil unter **Sicherheit** die Karte **Passkeys**. Ein registrierter Passkey meldet Sie ohne Benutzername und Passwort an; der Authenticator prüft Sie lokal, daher folgt auch keine TOTP-Abfrage. Sie können beliebig viele registrieren, etwa einen pro Gerät. Jeder hat einen Namen, ein Erstellungsdatum und die letzte Verwendung. Ein älterer, nicht auffindbarer FIDO2-Sicherheitsschlüssel kann allein keine Sitzung öffnen, funktioniert jedoch nach dem Passwort als TOTP-Alternative.

    Ein Passkey ist ein *alternativer* Zugang, keine zusätzliche Hürde: Seine Registrierung verlangt ihn **nicht** nach dem Passwort, da Passkeys keine Wiederherstellungscodes besitzen und ein verlorenes Gerät sonst dauerhaft aussperren könnte. Passwort und TOTP funktionieren unverändert; Konten ohne Passkey bleiben unverändert. Wenn Sie einen zweiten Faktor *verlangen* möchten, verwenden Sie TOTP mit Wiederherstellungscodes.

- Sessions: Standard-Leerlauf-Lebensdauer 12 h (`SESSION_LIFETIME_HOURS`), bei jeder Anfrage erneuert. Ein hartes Absolutlimit gilt über `SESSION_ABSOLUTE_HOURS` (Standard `168` = 7 Tage) — danach werden Nutzer unabhängig von Aktivität ausgeloggt. Optionale Session-ID-Rotation (`SESSION_ROLLING_HOURS`, Standard `0` = deaktiviert) erzeugt in diesem Intervall eine neue Session-ID. Sessions an IP und User-Agent gebunden; `CHECK_PRIVATE_IP=no` lockert die IP-Prüfung nur für private Netze. `ALWAYS_REMEMBER=yes` erzwingt persistente Cookies.
- Angemeldet bleiben: Eine Anmeldung mit nicht angehaktem „Angemeldet bleiben“ (und `ALWAYS_REMEMBER=no`) erhält ein Session-Cookie ohne Ablaufdatum, das der Browser beim Schließen verwirft; nach einem Neustart des Browsers meldet sich der Benutzer erneut an. Die oben genannte serverseitige Lebensdauer bleibt unverändert. Vor einem Upgrade gespeicherte Sessions und PRO-SSO-Anmeldungen behalten ihr Cookie. Die Session-ID wird erneuert, sobald der TOTP-Code oder der Sicherheitsschlüssel akzeptiert wurde.
- Ein abgelehnter Wert von `TOTP_ENCRYPTION_KEYS` (kein Schlüssel mit 43 Zeichen) wird im Log der Web-UI gemeldet. Ein Zwei-Faktor-Geheimnis, das die aktuellen Schlüssel nicht lesen können, blockiert die Wiederherstellungscodes nicht mehr: Melden Sie sich mit einem Wiederherstellungscode an und richten Sie 2FA dann neu ein.
- Session-Speicher: Sessions liegen in Redis, wenn `USE_REDIS` auf `yes` steht und Redis antwortet, sonst in einem lokalen Dateispeicher. Antwortet Redis nach dem Start der Web-Oberfläche nicht mehr oder verweigert es Schreibzugriffe, weichen die betroffenen Sessions auf den lokalen Speicher dieses Hosts aus und kehren nach der Erholung von Redis dorthin zurück, statt dass jede Anfrage bis zum Neustart der Worker fehlschlägt. Bei mehreren Replikaten der Web-Oberfläche sehen die übrigen eine in einen lokalen Speicher gewechselte Session nicht mehr und verlangen eine Anmeldung. Eine stille Verdrängung durch Redis ist nicht abgedeckt. Eine Session, die widerrufen wurde, während Redis nicht verfügbar war, bleibt widerrufen: Die Markierung wird zusätzlich im lokalen Speicher gehalten. Setzen Sie `UI_USE_REDIS=no` in der Umgebung der Web-Oberfläche (bei der Linux-Installation `/etc/bunkerweb/ui.env`), um die Sessions der Web-Oberfläche nur auf dieser Instanz von Redis fernzuhalten; `USE_REDIS` gilt weiterhin für alles andere. Standardwert `yes`.
- Login-Drosselung: Fehlgeschlagene Anmeldungen (falsches Passwort, TOTP-Code oder Wiederherstellungscode) werden pro Client-IP und pro Benutzername in der Datenbank gezählt, sodass jeder Worker und jedes UI-Replikat denselben Zähler nutzt. `LOGIN_MAX_ATTEMPTS` Fehlversuche (Standard `5`) innerhalb von `LOGIN_WINDOW_MINUTES` Minuten (Standard `15`) sperren diese IP oder diesen Benutzernamen bis `LOGIN_LOCKOUT_MINUTES` Minuten (Standard `15`) nach dem letzten Fehlversuch. Ein gesperrter Versuch erhält ein `429` mit der allgemeinen Meldung für ungültige Zugangsdaten samt Wartezeit, das Passwort wird nicht geprüft. Eine vollständige Anmeldung setzt den Zähler dieses Benutzernamens zurück. Unbekannte Benutzernamen werden mitgezählt, eine Sperre verrät also nie, ob ein Konto existiert; umgekehrt kann jeder einen bekannten Benutzernamen sperren, indem er sich damit falsch anmeldet. Die Client-IP ist die über `PROXY_NUMBERS` aus `X-Forwarded-*` ermittelte: Greifen Benutzer direkt ohne vorgeschalteten Proxy auf die UI zu, setzen Sie `PROXY_NUMBERS=0`, sonst kann ein Client seine IP fälschen und nur die Grenze pro Benutzername greift. `LOGIN_THROTTLE=no` schaltet die Drosselung ab. Bei einer schreibgeschützten Datenbank können Fehlversuche nicht gespeichert werden, daher entsteht keine neue Sperre. Die Eingaben des *aktuellen Passworts* auf der Profilseite (Passwortänderung, 2FA- und Passkey-Verwaltung, Beenden anderer Sitzungen) speisen dieselben Zähler und unterliegen derselben Sperre, sodass eine gestohlene Sitzung dort das Passwort nicht erraten kann. Ein Passkey oder Sicherheitsschlüssel ist Besitz und kein erratbares Geheimnis: Er wird weder gezählt noch blockiert, und eine Passkey-Anmeldung löscht den Zähler ihres Benutzernamens. Diese Einstellungen werden aus der Umgebung der Web-UI gelesen. Die Drosselung schlägt geschlossen fehl: Erreicht die Web-UI den Drosselungs-Endpunkt der API nicht, antwortet sie mit `503` und prüft das Passwort nicht, statt ungezählte Versuche durchzulassen. Wer ausgesperrt ist, wartet das Ende der Sperre ab oder setzt `LOGIN_THROTTLE=no` in der Umgebung der Web-UI (bei der Linux-Installation `/etc/bunkerweb/ui.env`) und startet sie neu. Fehlversuche werden bei jedem neuen Eintrag bereinigt; übrig gebliebene (etwa nach dem Abschalten der Drosselung) entfernt der tägliche Job `cleanup-expired-ui-sessions` nach `DATABASE_MAX_SESSION_AGE_DAYS`.
- `PROXY_NUMBERS` setzen, wenn mehrere Proxies `X-Forwarded-*` anhängen.

!!! tip "Vorgehashtes Admin-Passwort"
    `ADMIN_PASSWORD` akzeptiert einen **bcrypt-Hash** (`$2a$`/`$2b$`/`$2y$`) und speichert ihn unverändert, sodass der Klartext aus Env-Dateien und Secrets bleibt. Die Stärke-Richtlinie entfällt (Sie verantworten das Quell-Passwort); ein Kostenfaktor unter `10` wird **abgelehnt**; `10`–`11` erzeugt eine Warnung (`12`+ empfohlen). Nur env-Erstellung und `OVERRIDE_ADMIN_CREDS`; Wizard und Profilseite brauchen weiter Klartext.

    Hash generieren:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "Ein falscher Hash sperrt Sie aus"
    Verwenden Sie einen Hash nur, wenn Sie dessen Klartext kennen. Ein gültiger, aber falscher Hash bei der Erst-Erstellung ist nicht umkehrbar und ein Neustart behebt das nicht. Wiederherstellung über ein anderes `ADMIN_PASSWORD` mit `OVERRIDE_ADMIN_CREDS=yes`.

!!! warning "2FA ist nach dem Neuerstellen des Containers verloren"
    TOTP-Geheimnisse liegen verschlüsselt in der Datenbank, die Schlüssel zu ihrer Entschlüsselung jedoch **auf der Festplatte**. Bei jedem Start nimmt die UI die erste verfügbare Quelle: `/var/lib/bunkerweb/.totp_encryption_keys.json`, dann die alte `.totp_secrets.json`, dann `TOTP_ENCRYPTION_KEYS` (Alias `TOTP_SECRETS`). Ist keine brauchbar, erzeugt sie einen neuen Zufallssatz, die gespeicherten Geheimnisse lassen sich nicht mehr entschlüsseln, die Admin-Registrierung wird aus der Datenbank entfernt und alle Benutzer müssen sich neu registrieren.

    Ein Neustart des Containers ist harmlos. Verloren gehen die Schlüssel erst mit dem Container-Dateisystem: `docker compose down` und dann `up`, ein Neuerstellen nach einer Image- oder Umgebungsänderung, `docker rm` oder ein neuer Pod. Ein persistentes Volume auf `/data` im Container `bw-ui` genügt, und jedes Beispiel auf dieser Seite tut das — `/var/lib/bunkerweb` ist im Image ein Symlink auf `/data/lib` — womit `TOTP_ENCRYPTION_KEYS` optional bleibt.

    Setzen Sie die Variable nur selbst, wenn dieses Volume nicht persistiert werden kann oder Sie die Rotation steuern wollen. Dann gilt: ein Platzhalter wie `changeme` ist **kein** gültiger Schlüssel — Schlüssel haben 43 Zeichen, wie von `generate_secret()` aus `passlib` erzeugt. Ein ungültiger Wert wird verworfen und durch einen zufälligen ersetzt, und anders als eine nicht gesetzte Variable verhindert er zugleich das Zurücksetzen der Admin-Registrierung, sodass 2FA unbrauchbar bleibt, bis sie manuell entfernt wird. Rotation ist über eine JSON-Map möglich: Behalten Sie die alten Schlüssel neben dem neuen, dann bleiben bestehende Registrierungen gültig.

## Konfigurationsquellen und Priorität

1. Umgebungsvariablen (inkl. Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (Docker)
3. Env-Datei `/etc/bunkerweb/ui.env` (Linux-Pakete)
4. Eingebaute Defaults

## Entwürfe im RAW-Editor {#drafts-in-the-raw-editor}

Der RAW-Editor markiert jede abgelehnte Zeile (einen Schlüssel, der keine Einstellung ist, eine Zeile ohne `=` oder einen Schlüssel, der doppelt vorkommt) mit einer getönten Zeile und einer roten Markierung am Rand, listet sie unter dem Editor mit einem Sprunglink zu jeder Zeile auf und macht aus der Schaltfläche Speichern eine Ablehnung, die sie nennt. Das Suchfeld zählt Treffer (`2 / 7`). Der RAW-Editor eines Dienstes oder der globalen Einstellungen kann eine Einstellung als **Entwurf** (Draft) behalten: Der Wert wird gespeichert, aber nicht angewendet, und der wirksame Wert bleibt der geerbte (globale), der der Vorlage oder der Standardwert. Setzen Sie den Cursor an den Anfang einer Zeile `KEY=value` und drücken Sie `#`, um den Entwurfsstatus umzuschalten, oder `Backspace` in einer Entwurfszeile, um sie zu aktivieren, und speichern Sie dann. Entwurfszeilen sind hervorgehoben und behalten ihren Wert über Speichervorgänge hinweg, sodass sich eine Änderung vorbereiten und später in einem Speichervorgang aktivieren lässt; das Löschen einer Entwurfszeile löscht den Entwurf. Die anderen Editoren zeigen den wirksamen Wert einer als Entwurf geführten Einstellung und lassen den Entwurf unberührt. Eine Einstellung, die sich in der UI nicht bearbeiten lässt (von Autoconf verwaltet oder ein Plugin-Standard, der nicht überschrieben werden kann), kann ihren Entwurfsstatus nicht ändern, und die strukturellen Einstellungen (`SERVER_NAME`, `MULTISITE`, `USE_TEMPLATE`) können nie Entwürfe sein. Das ist etwas anderes, als den ganzen Dienst zum Entwurf zu machen.

Mit 1.6.15 erstellte Entwürfe bleiben nach dem Upgrade Entwürfe. Lassen sich die Entwürfe nicht über die API lesen, weigert sich die RAW-Seite, sich zu öffnen, statt die wirksamen Werte zu zeigen. Die API stellt denselben Zustand bereit: `PUT /global_settings/config` akzeptiert eine Map `draft_settings` (`true` macht einen Schlüssel zum Entwurf, `false` aktiviert ihn, `null` löscht den Entwurf), und `GET /global_settings` sowie `GET /services/{service}` liefern Entwürfe mit ihrem gespeicherten Wert nur, wenn sie mit `with_setting_drafts=true` abgefragt werden.

## Konfigurationsreferenz

### Laufzeit & Zeitzone

| Setting | Beschreibung                               | Erlaubte Werte                                  | Standard                             |
| ------- | ------------------------------------------ | ----------------------------------------------- | ------------------------------------ |
| `TZ`    | Zeitzone für UI-Logs und geplante Aktionen | TZ-Datenbankname (z. B. `UTC`, `Europe/Berlin`) | unset (Container-Default, meist UTC) |

### Listener & TLS

| Setting                             | Beschreibung                                  | Erlaubte Werte                         | Standard                                              |
| ----------------------------------- | --------------------------------------------- | -------------------------------------- | ----------------------------------------------------- |
| `UI_LISTEN_ADDR`                    | Bind-Adresse der UI                           | IP oder Hostname                       | `0.0.0.0` (Docker) / `127.0.0.1` (Paket)              |
| `UI_LISTEN_PORT`                    | Bind-Port der UI                              | Integer                                | `7000`                                                |
| `LISTEN_ADDR`, `LISTEN_PORT`        | Fallbacks, falls UI-Variablen fehlen          | IP/Hostname, Integer                   | `0.0.0.0`, `7000`                                     |
| `UI_SSL_ENABLED`                    | TLS in der UI aktivieren                      | `yes` oder `no`                        | `no`                                                  |
| `UI_SSL_CERTFILE`, `UI_SSL_KEYFILE` | PEM-Zertifikat/Key bei TLS                    | Dateipfade                             | unset                                                 |
| `UI_SSL_CA_CERTS`                   | Optionale CA/Chain                            | Dateipfad                              | unset                                                 |
| `UI_FORWARDED_ALLOW_IPS`            | Vertrauenswürdige Proxies für `X-Forwarded-*` | IPs/CIDRs (Leer- oder Komma-separiert) | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `UI_PROXY_ALLOW_IPS`                | Vertrauenswürdige Proxies für PROXY-Protokoll | IPs/CIDRs (Leer- oder Komma-separiert) | `FORWARDED_ALLOW_IPS`                                 |

### Auth, Sessions, Cookies

| Setting                                     | Beschreibung                                                                                                                   | Erlaubte Werte        | Standard                     |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------------------- | ---------------------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | Admin-Konto initial befüllen (Passwortrichtlinie; `ADMIN_PASSWORD` akzeptiert auch einen bcrypt-Hash, unverändert gespeichert) | Strings / bcrypt-Hash | unset                        |
| `OVERRIDE_ADMIN_CREDS`                      | Admin-Zugang aus Env erzwingen                                                                                                 | `yes` oder `no`       | `no`                         |
| `FLASK_SECRET`                              | Session-Signing-Secret (persistiert in `/var/lib/bunkerweb/.flask_secret`)                                                     | Hex/Base64/opaque     | auto-generiert               |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | Verschlüsselungs-Keys für TOTP (Leerzeichen oder JSON)                                                                         | Strings / JSON        | auto-generiert falls fehlend |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Biscuit-Keys (hex) für UI-Tokens                                                                                               | Hex-Strings           | auto-generiert & gespeichert |
| `SESSION_LIFETIME_HOURS`                    | Leerlauf-Lebensdauer der Session (gleitende TTL, pro Anfrage erneuert)                                                         | Zahl (Stunden)        | `12`                         |
| `SESSION_ABSOLUTE_HOURS`                    | Absolute Obergrenze der Session unabhängig von Aktivität                                                                       | Zahl (Stunden)        | `168`                        |
| `SESSION_ROLLING_HOURS`                     | Intervall für Session-ID-Rotation (`0` deaktiviert die Rotation)                                                               | Zahl (Stunden)        | `0`                          |
| `ALWAYS_REMEMBER`                           | „Angemeldet bleiben“-Cookies immer setzen                                                                                             | `yes` oder `no`       | `no`                         |
| `CHECK_PRIVATE_IP`                          | Sessions an IP binden (locker für private Netze bei `no`)                                                                      | `yes` oder `no`       | `yes`                        |
| `UI_USE_REDIS` | Sessions der Web-Oberfläche nur auf dieser Instanz von Redis fernhalten (`USE_REDIS` gilt weiterhin für alles andere) | `yes` oder `no` | `yes` |
| `PROXY_NUMBERS`                             | Anzahl vertrauenswürdiger Proxy-Hops für `X-Forwarded-*`                                                                       | Integer               | `1`                          |
| `LOGIN_THROTTLE` | Fehlgeschlagene Anmeldungen zählen und eine IP oder einen Benutzernamen mit zu vielen Fehlversuchen sperren | `yes` oder `no` | `yes` |
| `LOGIN_MAX_ATTEMPTS` | Fehlversuche im Zeitfenster, die eine IP oder einen Benutzernamen sperren | Integer | `5` |
| `LOGIN_WINDOW_MINUTES` | Zeitfenster, in dem Fehlversuche gezählt werden | Integer (Minuten) | `15` |
| `LOGIN_LOCKOUT_MINUTES` | Sperrdauer, ab dem letzten Fehlversuch gerechnet | Integer (Minuten) | `15` |
| `UI_WEBAUTHN_RP_ID` | WebAuthn-Relying-Party-ID: reine Domain ohne Schema oder Port. Standard ist der einzige nicht mit Wildcard versehene Eintrag in `UI_ALLOWED_HOSTS`. | Domainname | abgeleitet, sonst deaktiviert |
| `UI_WEBAUTHN_ORIGINS` | Exakte bei einer WebAuthn-Zeremonie akzeptierte Origins | Durch Leerzeichen oder Kommas getrennte URLs | `https://<RP ID>` |

!!! warning "Die RP-ID gehört zur Sicherheitsgrenze"
    WebAuthn-Zugangsdaten sind kryptografisch an die Relying-Party-ID gebunden. Sie wird daher
    nie aus dem vom Angreifer kontrollierbaren `Host`-Header abgeleitet; eine falsche RP-ID macht
    alle Passkeys unbemerkt ungültig. Reihenfolge:

    1. `UI_WEBAUTHN_RP_ID`, falls gesetzt;
    2. der einzige Eintrag von `UI_ALLOWED_HOSTS`, wenn genau einer vorhanden und keine Wildcard
       enthalten ist (ein `:port` wird entfernt);
    3. kein Wert: Passkeys bleiben deaktiviert und die UI protokolliert beim Start den Grund.

    **Ein Domainwechsel der UI macht alle registrierten Passkeys ungültig.** Benutzer müssen
    auf der neuen Domain neue registrieren. Die alten lassen sich nicht migrieren, weil der
    Authenticator die RP-ID fest eingebunden hat. Halten Sie vor dem Wechsel TOTP oder Passwort
    als Ausweichmöglichkeit bereit.

    WebAuthn benötigt einen sicheren Kontext: HTTPS außer auf `localhost`, das die Spezifikation
    ausnimmt. Deshalb funktioniert der Entwicklungsstack auf `http://localhost:7000`.

### Zertifikatsverwaltung {#certificate-manager}

| Einstellung | Beschreibung | Zulässige Werte | Standard |
| ----------- | ------------ | --------------- | -------- |
| `CERTIFICATE_ENCRYPTION_KEYS` | Schlüsselbund zur AES-256-GCM-Verschlüsselung gespeicherter privater Zertifikatsschlüssel | JSON-Objekt aus Schlüssel-IDs und base64-kodierten 32-Byte-Schlüsseln | nicht gesetzt |
| `CERTIFICATE_ENCRYPTION_ACTIVE_KEY` | Schlüssel-ID für neu importierte oder generierte private Schlüssel | Eine ID aus dem Schlüsselbund | nicht gesetzt |

Beide Variablen sind für Erstellung, Import und Erneuerung selbstsignierter Zertifikate erforderlich.
Behalten Sie alte Schlüssel-IDs, solange gespeicherte Zertifikate sie verwenden, und geben Sie allen
API- und Worker-Prozessen für Zertifikate denselben Schlüsselbund. Private Schlüssel sind über
Zertifikats-Download-Endpunkte nie abrufbar.

Die API hält gemeinsame Inventaroperationen unter `/certificates`: Liste, Metadaten, Zuordnungen,
Löschen unverwalteter Einträge und öffentliche Downloads. Den Lebenszyklus übernehmen die Provider-Plugins:
`/selfsigned/certificates` erstellt und erneuert selbstsignierte Zertifikate,
`/customcert/certificates/upload` importiert PEM-Material, `/letsencrypt/certificates` plant ACME-Jobs
und bietet lesenden Zugriff auf verwaiste Zustände. So bleibt das Provider-Verhalten erweiterbar,
ohne dass die UI die API umgeht.

Dienstzuordnungen in der Zertifikatsverwaltung organisieren das zentrale Inventar; sie ersetzen
nicht die bestehenden Let's-Encrypt- oder Custom-Certificate-Einstellungen für die aktive TLS-Bereitstellung.

Let's-Encrypt-Inventareinträge werden aus dem Certbot-Cache synchronisiert. Das Löschen durch den
Provider bleibt gesperrt, bis der Zertifikats-Worker gezielte Cache-Operationen dauerhaft bestätigen
und wiederholen kann. Das Entfernen von ACME-Zustand löscht daher seinen verwalteten Inventareintrag
noch nicht automatisch.


### Logging

| Setting                         | Beschreibung                                             | Erlaubte Werte                                  | Standard                                     |
| ------------------------------- | -------------------------------------------------------- | ----------------------------------------------- | -------------------------------------------- |
| `LOG_LEVEL`, `CUSTOM_LOG_LEVEL` | Basis-Log-Level / Override                               | `debug`, `info`, `warning`, `error`, `critical` | `info`                                       |
| `LOG_TYPES`                     | Ziele                                                    | Leerzeichengetrennt `stderr`/`file`/`syslog`    | `stderr`                                     |
| `LOG_FILE_PATH`                 | Pfad für File-Logging (`file` oder `CAPTURE_OUTPUT=yes`) | Dateipfad                                       | `/var/log/bunkerweb/ui.log` bei File/Capture |
| `CAPTURE_OUTPUT`                | Gunicorn stdout/stderr an Log-Handler senden             | `yes` oder `no`                                 | `no`                                         |
| `LOG_SYSLOG_ADDRESS`            | Syslog-Ziel (`udp://host:514`, `tcp://host:514`, Socket) | Host:Port / URL / Socketpfad                    | unset                                        |
| `LOG_SYSLOG_TAG`                | Syslog-Tag/Ident                                         | String                                          | `bw-ui`                                      |

### Sonstiges Runtime

| Setting                         | Beschreibung                                                      | Erlaubte Werte                              | Standard                                              |
| ------------------------------- | ----------------------------------------------------------------- | ------------------------------------------- | ----------------------------------------------------- |
| `MAX_WORKERS`, `MAX_THREADS`    | Gunicorn-Worker/Threads                                           | Integer                                     | `cpu_count()-1` (min 1), `workers*2`                  |
| `MAX_REQUESTS`                  | Anfragen vor Gunicorn-Worker-Recycling (verhindert Speicherbloat); wartet, solange eine Änderung angewendet wird | Integer                                     | `1000`                                                |
| `ENABLE_HEALTHCHECK`            | `GET /healthcheck` bereitstellen                                  | `yes` oder `no`                             | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | Alias für Proxy-Allowlist                                         | IPs/CIDRs                                   | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | Alias für PROXY-Allowlist                                         | IPs/CIDRs                                   | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | Test-Reloads beim Push skippen                                    | `yes` oder `no`                             | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | Regex-Validierung der Settings überspringen                       | `yes` oder `no`                             | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | Maximale Upload-Größe (Flask `MAX_CONTENT_LENGTH`)                | Größe mit Einheit (`50M`, `1G`, `52428800`) | `50MB`                                                |

Die Web-Oberfläche komprimiert ihre statischen Assets (CSS, JavaScript, JSON, SVG, Schriften) und JSON-Antworten über 1 KiB mit Brotli oder gzip, je nachdem, was der Browser akzeptiert. HTML-Seiten komprimiert sie nie: Sie enthalten das CSRF-Token und geben Werte der Anfrage wieder, was sie BREACH-artigen Angriffen aussetzen würde. Die API komprimiert JSON-Antworten über 1 KiB auf dieselbe Weise mit gzip. Steht BunkerWeb vor der Oberfläche, bestimmen weiterhin seine eigenen Einstellungen `USE_GZIP` und `USE_BROTLI`, was es für diesen Dienst komprimiert.

## Log-Zugriff

Die UI liest NGINX/Service-Logs aus `/var/log/bunkerweb`. Speisen Sie das Verzeichnis per Syslog-Daemon oder Volume:

- Container-UID/GID ist 101. Auf dem Host Leserechte setzen: `chown root:101 bw-logs && chmod 770 bw-logs` (für Rootless anpassen).
- BunkerWeb Access/Error-Logs via `ACCESS_LOG` / `ERROR_LOG` an den Syslog-Sidecar senden; Komponenten-Logs mit `LOG_TYPES=syslog`.

Beispiel `syslog-ng.conf` für programmbezogene Logs:

```conf
@version: 4.10

# Quelle zum Empfang von Protokollen der Docker-Container
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Vorlage für Protokollmeldungen
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Ziel für Protokolle in dynamisch benannten Dateien
destination d_dyna_file {
  file(
    "/var/log/bunkerweb/${PROGRAM}.log"
    template(t_imp)
    owner("101")
    group("101")
    dir_owner("root")
    dir_group("101")
    perm(0440)
    dir_perm(0770)
    create_dirs(yes)
    logrotate(
      enable(yes),
      size(100MB),
      rotations(7)
    )
  );
};

# Protokollpfad zu dynamisch benannten Dateien
log {
  source(s_net);
  destination(d_dyna_file);
};
```

## Fähigkeiten

- Dashboard für Requests, Bans, Cache und Jobs; Instanzen neu starten/reloaden.
- Dienste und globale Einstellungen anlegen/ändern/löschen mit Validierung gegen Plugin-Schemata.
- Eigene Konfigurationen (NGINX/ModSecurity) und Plugins (extern oder PRO) hochladen und verwalten.
- Logs einsehen, Reports durchsuchen, Cache-Artefakte inspizieren.
- UI-User, Rollen, Sessions und TOTP samt Recovery-Codes verwalten.
- Upgrade auf BunkerWeb PRO und Lizenzstatus in der dedizierten Seite einsehen.

### Der Standardserver-Eintrag {#the-default-server-entry}

Mit `MULTISITE=yes` zeigt die Dienstliste oben einen angehefteten Eintrag **Standardserver** mit einer kurzen Erklärung. Bei `MULTISITE=no` existiert dieser Eintrag nicht.
Dies ist der reservierte Dienst `default-server`: Er beantwortet Anfragen ohne passenden Dienst,
etwa an einen unbekannten Hostnamen, eine direkte IP-Adresse oder einen nicht bedienten `Host`.

Hier konfigurieren Sie sein Zertifikat, TLS-Einstellungen, Antwort-Header, Fehlerseiten und Whitelist.
Nur diese gelten: Reverse Proxy, gRPC, Weiterleitungen, Sessions, Antibot, mTLS, CORS und HTTP Basic
Auth werden nicht angeboten, weil der Block weder einen routbaren Hostnamen noch eine Dienstidentität
besitzt. Löschen, Klonen und Umwandeln sind ebenfalls nicht möglich: Der Eintrag ist permanent und
zählt nie zum PRO-Dienstkontingent.

### Einen Dienst erstellen

**Dienste → Neuer Dienst** öffnet statt eines Dialogs eine Seite mit vier Schritten: **Dienst** (Servernamen, ein vorhandener Upstream-Pool und die anzuhängenden Weiterleitungen), **Vorlagen** (die Vorlagen-Schichten, aus einer durchsuchbaren Liste hinzugefügt, umsortiert und entfernt; keine wird angewendet, sofern sie nicht in der Liste steht, und **Mittlere Sicherheit verwenden** fügt die Vorlage `medium` mit einem Klick hinzu), **Zertifikat** (keines, ein vorhandenes, eine automatische Anforderung bei Let's Encrypt oder ZeroSSL oder ein hochgeladenes PEM-Paar) und **Prüfen**. Der Dienst wird immer als **Entwurf** erstellt: Er nimmt keinen Datenverkehr entgegen, bis Sie ihn auf seiner Seite online schalten. Ein Name, der bereits von einem Dienst (Entwürfe eingeschlossen) oder einem Alias verwendet wird, wird abgelehnt, bevor etwas erstellt wird. Der Link **Vorlage verwenden** der Vorlagenseite öffnet die Seite mit dieser Vorlage als erster Schicht. **Dienste importieren** öffnet weiterhin den Import-Dialog der Dienstliste, und `/services/new?clone=<service>` öffnet weiterhin das Einstellungsformular eines Klons.

Die Seite erstellt den Dienst und hängt dann nacheinander den Upstream, die Weiterleitungen und das Zertifikat an und schreibt `USE_TEMPLATE` zuletzt. Hat sich die Konfiguration unter Ihnen geändert oder wird der Name abgelehnt, wird nichts erstellt, und die Seite behält Ihre Eingaben. Schlägt ein Schritt nach der Erstellung fehl, bleibt der Entwurf erhalten, und die Seite listet auf, welche Schritte erledigt wurden, welche mit der Meldung der API fehlgeschlagen sind und welche übersprungen wurden, mit einem Link zum Tab, der die Arbeit abschließt. Ein Dienst, dessen Vorlagen Schritte definieren, öffnet sich im Modus **Einfach**, jeder andere im Modus **Verfassen**.

### Dienstseite {#service-page}

Die Dienstseite hat drei Modi nebeneinander: **Einfach**, **Verfassen** (der Standard) und **Roh**.

- **Einfach** zeigt die Schritte der Vorlagen des Dienstes nacheinander (eine native Auswahl wählt die Vorlage, wenn es mehrere gibt). Jedes Feld zeigt, woher sein Wert stammt (`Gesetzt durch <template>`, `Überschreibt`, `Überschrieben durch`, `Plugin-Standard`). Gewinnt die letzte Vorlagen-Schicht gegenüber einer früheren, wird der Wert der letzten Schicht angezeigt. Ein von Ihnen geänderter Wert wird als gewöhnliche Dienst-Einstellung gespeichert, als **Überschrieben** mit dem Wert der Vorlage darunter angezeigt, und **Auf Vorlage zurücksetzen** entfernt die Überschreibung beim nächsten Speichern. Einfach wird weder für einen Dienst ohne Vorlage oder mit Vorlagen ohne Schritte angeboten noch bei einem neuen Dienst oder beim Standardserver. Benutzerdefinierte Konfigurationen und Datei-Einstellungen eines Schritts sind im Modus Einfach nicht bearbeitbar: Verwenden Sie die Seite Konfigurationen oder den Modus Verfassen.
- Die Kopfzeile schaltet den Dienst nach einer Bestätigung zwischen **Blockieren** und **Erkennen** um (`SECURITY_MODE`). Die Schaltfläche speichert das gesamte Verfassen-Formular, sodass jede andere ungespeicherte Änderung auf der Seite mitgespeichert wird. Sie ist mit Angabe des Grundes deaktiviert, wenn `SECURITY_MODE` von einer anderen Methode verwaltet wird, und für ein schreibgeschütztes Konto sowie für den Standardserver ausgeblendet. Eine durchsuchbare Auswahl in der Kopfzeile springt zu einem anderen Dienst; Entwürfe sind markiert.
- Der Tab **Vorlage** listet die Schichten von `USE_TEMPLATE` der Reihe nach auf. Ziehen Sie eine Schicht an ihrem Griff (oder verwenden Sie die Schaltflächen „nach oben“ und „nach unten“), um sie umzusortieren, und öffnen Sie ihre Details, um die Zahl ihrer Einstellungen zu sehen, welche späteren Schichten sie überschreiben und gegenüber welchen früheren sie sich durchsetzt. Der Tab **Ausführungsreihenfolge** sortiert geordnete Plugins auf dieselbe Weise um.
- Der Tab **Zugeordnete Ressourcen** öffnet sich auf **Alle**, einer Tabelle aller angehängten Upstreams, Weiterleitungen und Zertifikate mit einer Schaltfläche **Trennen** pro Zeile. Eine Ansicht **Plugins** listet die aktivierten Plugins auf; das Trennen eines Plugins verlangt eine Bestätigung, schaltet es aus und speichert das Verfassen-Formular. Die Upstream-Zeilen öffnen einen Dialog mit Adresse, Gewicht und Rolle jedes Servers. Bei mehr als acht Weiterleitungen ergänzt der Tab ein Suchfeld, einen Statusfilter, eine Seitennavigation (10 pro Seite) und eine Mehrfachauswahl mit **Ausgewählte trennen**; das Sammel-Trennen führt pro Weiterleitung einen API-Aufruf aus und stoppt bei der ersten Ablehnung, wobei die früheren Trennungen erhalten bleiben.

Die Plugin-Leiste im Modus Verfassen listet pro Plugin auf, wie viele Einstellungen der Dienst oder die globale Konfiguration setzt: Die Dienstseite ergänzt die gewinnende Vorlage (die letzte Schicht von `USE_TEMPLATE`, die das Plugin setzt, mit `+N`, wenn mehrere es tun), die globale Seite die Zahl der Dienste, die das Plugin überschreiben (Aktiv, Überschrieben oder Geerbt, und *Nur global* für ein Plugin ohne Multisite-Einstellung).

Ein Speichern wird mit einer Meldung abgelehnt und speichert nichts (die API antwortet mit `409`), wenn ein anderer Speichervorgang zwischen dem Lesen des Konfigurations-Tokens durch die Anfrage und ihrem Speichern eintrifft: Wiederholen Sie es. Eine Seite, die vor dem anderen Speichervorgang geöffnet wurde, wird deshalb nicht abgelehnt. Das gilt für das Dienstformular, die Sammelkonvertierung und das Sammellöschen.

### Dienstmodus {#service-mode}

Ein Dienst ist entweder `standard` oder `redirect_only`. Ein redirect-only-Dienst tut nichts außer
weiterleiten — er trägt keinen Reverse Proxy, keine Dateiauslieferung, keinen benutzerdefinierten
NGINX-Schnipsel, keine Vorlage und keinen angehängten Upstream oder Workflow — und er zählt nicht
mehr zum PRO-Dienstkontingent, sobald die redirect-only-Abrechnung live geht. Überall sonst bleibt
er ein gewöhnlicher Dienst: eigene Seite, eigene Metriken, eigener Platz in der Dienstliste.

Die Deklaration ist explizit. Sie wird nie aus den Weiterleitungseinstellungen abgeleitet und
erfolgt über die Karte **Dienstmodus** auf der Einstellungsseite des Dienstes, nicht über das
Einstellungsformular. Trägt der Dienst noch etwas, das ein redirect-only-Dienst nicht haben darf —
oder fehlt ihm etwas Erforderliches, etwa ein `REDIRECT_TO`-Ziel oder ein explizites
`SERVE_FILES=no`, da es sonst standardmäßig auf `yes` steht —, listet die Karte jeden Grund auf,
und die Aktion bleibt deaktiviert, bis sie beseitigt sind. Bei einem Dienst im Draft-Status wird
die Karte nicht angezeigt — ein Draft zählt ohnehin nie mit —, die Umwandlung über die API
funktioniert für ihn trotzdem.

Die Dienstliste kennzeichnet jeden Dienst, der dafür infrage käme, damit sich die Einsparung ohne
Öffnen jeder einzelnen Seite finden lässt.

### Instanzregistrierung {#instance-enrollment}

Eine auf der Seite **Instanzen** angezeigte Instanz kann anstelle des gemeinsam genutzten globalen `API_TOKEN` ihre eigene Anmeldeinformation der Steuerungsebene erhalten. Über die Schlüssel-Schaltfläche der Zeile wird ein einmal verwendbarer Registrierungscode ausgestellt, der nur einmal angezeigt wird; die Instanz löst ihn beim Start mit `INSTANCE_ENROLLMENT_CODE` ein. Danach reagiert sie nur noch auf die von der Steuerungsebene für sie ausgestellte Anmeldeinformation. Die vollständige Funktionsweise, einschließlich der API-Endpunkte und der Unterscheidung zwischen `manual` und `autoconf`, steht in der [API-Referenz](api.md#enrollment-an-alternative-to-setting-credential-by-hand).

Die Registrierung funktioniert für eine über die UI oder die API erstellte Zeile sowie für eine über die Umgebung deklarierte Zeile (`BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`) – die Standardform eines Docker- oder Linux-Deployments. Sie funktioniert **nicht** für eine von Autoconf entdeckte Zeile: Diese wird bei jedem Reconcile erneut von einem laufenden Orchestrator bezogen, was das Token der Umgebung wieder über eine ausgestellte Anmeldeinformation legen würde – deshalb sind die Schaltflächen zum Registrieren, Rotieren und Widerrufen dort deaktiviert.

Eine Instanz, die ihr eigenes `BUNKERWEB_INSTANCE_API_TOKEN_<n>` deklariert, zeigt denselben Chip **Registriert** wie eine über einen Code registrierte, da die Seite „hat eine instanzspezifische Anmeldeinformation" liest und ein deklariertes Token als eine solche gespeichert wird. Die Schaltflächen sind dort nicht gefährlich, aber nahezu wirkungslos: Das nächste Speichern der Scheduler-Konfiguration bezieht das deklarierte Token erneut, überschreibt dabei eine ausgestellte Anmeldeinformation und hebt in jedem Fall einen Widerruf auf. Entscheiden Sie sich für eine Instanz für das eine oder das andere – registrieren oder ein Token deklarieren, nicht beides.

!!! warning "Der Instanz ein persistentes Volume geben"
    Die Anmeldeinformation liegt unter `/var/lib/bunkerweb`, was das Docker-Image nach `/data` verlinkt. Ein Container, der ohne Volume für `/data` neu erstellt wird, verliert die Anmeldeinformation und die Markierung, die den Verlust sonst erkennen würde: Er kommt als frische, nicht registrierte Instanz zurück, während die Steuerungsebene sie weiterhin für registriert hält, und jeder Konfigurations-Push an ihn wird abgelehnt, ohne dass der Grund erkennbar ist. Mit eingebundenem Volume erkennt die Instanz den Verlust selbst und **verweigert den Start**, wobei sie Ursache und Abhilfe benennt. Linux-Pakete persistieren `/var/lib/bunkerweb` bereits, daher betrifft dies nur Container – siehe die Compose-Dateien im [Schnellstart-Leitfaden](quickstart-guide.md) und unter `misc/integrations/`, die alle eines einbinden.

!!! note "Eine `manual`-Zeile lässt sich hier weiterhin nicht löschen"
    Registrieren, Rotieren oder Widerrufen einer in der Umgebung deklarierten Zeile funktioniert auf dieser Seite, das Löschen jedoch nicht – das nächste Konfigurations-Speichern erstellt sie erneut aus `BUNKERWEB_INSTANCES` / `BUNKERWEB_INSTANCE_*`. Entfernen Sie stattdessen den Hostnamen aus der Umgebung, wodurch auch die Registrierung entfällt.

### Ressourcengruppen {#resource-groups}

Öffnen Sie **Konfigurieren → Ressourcengruppen**, um wiederverwendbare Listen aus IP-Adressen oder
CIDRs, Ländern, ASNs, Reverse-DNS-Suffixen, User-Agent- und URI-Mustern zu pflegen. Jeder Eintrag hat
einen Typ und kann einen Kommentar tragen. Der Editor arbeitet Art für Art: Jede Art ist eine Karte mit eigenem Wertefeld (trennen Sie Werte durch Komma, Semikolon, Tabulator oder Zeilenumbruch, oder importieren Sie eine `.txt`- oder `.csv`-Datei), jeder Wert ist ein Chip mit einer Entfernen-Schaltfläche, und **Art hinzufügen** fügt eine Karte hinzu. Ein Wert, den der Server ablehnen würde, wird in der Karte genannt und nie hinzugefügt, und eine Gruppe braucht mindestens einen Wert, um gespeichert zu werden. Ein bereits an einem Wert gespeicherter Kommentar bleibt erhalten (am Chip sichtbar), lässt sich aber in der Karte nicht bearbeiten. Sie können Gruppen klonen, als JSON exportieren und vor einer
Änderung alle Referenzen prüfen.

Referenzieren Sie eine Gruppe in unterstützten Listeneinstellungen über `@alias`, etwa
`@office 203.0.113.5`. Whitelist, Blacklist, Greylist, Real IP, DNSBL und Antibot unterstützen diese
Referenzen. BunkerWeb behält das Token in der Datenbank und erweitert beim Generieren die Einträge
des passenden Typs. Gruppenänderungen erreichen beim nächsten Konfigurations-Push alle Verbraucher.
Workflows wählen Gruppen im Editor und speichern eine stabile Gruppen-ID.

Der Alias besteht aus 1 bis 64 Buchstaben, Ziffern, Unterstrichen oder Bindestrichen. Eingebaute
Länder-Aliase wie `@EU`, `@G7` und `@SCHENGEN` sind reserviert. Verweise auf nicht vorhandene Gruppen
oder Gruppen ohne Einträge des benötigten Typs werden abgelehnt. Verwendet eine Einstellung oder ein
Workflow eine Gruppe, lässt sie sich nicht löschen.

#### Eingebaute Ressourcengruppen

| ID | Typ | Zweck |
| --- | --- | --- |
| `ai-search-crawlers` | `user_agent` | Gemeldete User-Agent-Tokens für Crawler, die Inhalte für KI-gestützte Suche indexieren; Tokens können gefälscht werden. |
| `ai-training-crawlers` | `user_agent` | Gemeldete User-Agent-Tokens für Crawler, die Inhalte für KI-Training oder wiederverwendbare Datensätze sammeln; Tokens können gefälscht werden. |
| `ai-user-fetchers` | `user_agent` | Gemeldete User-Agent-Tokens für KI-Dienste, die Inhalte auf Anfrage eines Benutzers abrufen; Tokens können gefälscht werden. |
| `good-bots` | `rdns` / `asn` | Legitime Crawler, erkannt anhand von Reverse-DNS-Suffixen und der Crawler-ASN. |
| `private-ranges` | `ip` | Private, Loopback- und Link-Local-IP-Bereiche für nicht öffentliche Netzwerke. |

### Upstreams

Unter **Konfigurieren → Upstreams** pflegen Sie wiederverwendbare HTTP-, gRPC- oder Stream-Backend-Pools,
die mehreren Diensten gleichzeitig zugewiesen werden können. Ein Pool besitzt einen Namen, ein
Protokoll (`http`, `grpc` oder `stream`), ein Lastverteilungsverfahren (`round_robin`, `least_conn`
oder `ip_hash`), bis zu 64 Server (mit Gewicht, max-fails, fail-timeout und Rolle primary/backup/down),
optional eine Anzahl von Keepalive-Verbindungen sowie einen Schalter `backend_ssl`. Die Zuordnung
zu einem Dienst legt den Reverse-Proxy-Pfad fest (Standard `/`); ein Pool kann bis zu 100 Diensten
zugewiesen werden.

Ein Server wird als **Adresse** und **Port** in zwei Feldern eingegeben (eine IPv6-Adresse in eckigen Klammern, etwa `[2001:db8::1]`, behält ihre Klammern, und ein Port ist 1 bis 65535 oder leer). Das Protokoll wird aus einer Auswahl mit fünf Möglichkeiten gewählt: HTTP, HTTPS, gRPC, gRPCs und Datenstrom (TCP/UDP). HTTPS und gRPCs sind die Protokolle HTTP und gRPC mit TLS zum Backend, sodass TLS dem Protokoll folgt und es keinen separaten Schalter gibt.

Die Seite verwendet die API-Familie `/upstreams`: `GET /upstreams` zum Auflisten, `POST /upstreams`
zum Anlegen, `PATCH /upstreams/{id}` zum Bearbeiten, `DELETE /upstreams/{id}` zum Löschen und
`POST/DELETE /upstreams/{id}/attachments[/{service}]` zum Zuordnen oder Entfernen eines Dienstes.

### Vorlagen {#templates}

Unter **Konfigurieren → Vorlagen** durchsuchen, erstellen und verwalten Sie wiederverwendbare
Dienstvorlagen: Einstellungen, geordnete Konfigurationsschritte und benutzerdefinierte Konfigurationen,
die ein Dienst durch `USE_TEMPLATE` übernimmt. Die Galerie zeigt die Anzahl referenzierender Dienste
einschließlich Entwürfen sowie abgeleitete Funktionskennzeichen. Der Editor verwendet denselben
Multisite-Einstellungskatalog wie die Dienste; Sie können leer beginnen oder eine Vorlage klonen.
Der Tab **Verfügbar** bietet kuratierte Vorlagen der Community. Die Installation benötigt
`admin` statt lediglich `write`, weil Vorlagen benutzerdefinierten Konfigurationstext enthalten
können, der ohne Inhaltsvalidierung gespeichert und auf Instanzen als NGINX-Konfiguration verwendet
wird. Jede Einstellung einer installierten oder gespeicherten Vorlage wird dennoch gegen die aktive
Einstellungstabelle geprüft; unbekannte Einstellungen werden abgelehnt.

Der Editor hat über seinen Tabs (**Einstellungen**, **Benutzerdefinierte Konfigurationen**, **Schritte**, **Überprüfung**) die Felder **Vorlagen-ID** und **Name**. Der Tab Einstellungen hat eine Plugin-Seitenleiste mit der Zahl der Einstellungen pro Plugin, ein Schnellhinzufügen-Feld für eine Einstellung, **Standardwerte entfernen** und **Alle zurücksetzen**. Der Tab Schritte hat eine Rückgängig-Funktion, ein Suchfeld, einen Block **In keinem Schritt** mit Sammelzuweisung und eine Schrittauswahl in jeder Einstellungszeile. Probleme werden vor dem Speichern in einem Banner aufgelistet, jedes mit einem Link zu seinem Feld. Der Tab Überprüfung kann eine schreibgeschützte Vorschau der Vorlage im **Einfach-Modus** zeigen. Während Sie bearbeiten, behält der Editor alle 10 Sekunden einen Entwurf im Browser und bietet beim erneuten Öffnen der Seite an, ihn wiederherzustellen oder zu verwerfen; der Entwurf behält nur die Struktur (ID, Name, Einstellungsschlüssel und -werte, Schritte, Typ und Name jeder Konfiguration), nie einen Konfigurationstext und nie den Wert einer Passwort-, Token-, Secret- oder Schlüssel-Einstellung. Eine Wiederherstellung übernimmt diese aus der gespeicherten Seite, wenn die Vorlage noch übereinstimmt, und warnt andernfalls, dass sie leer sind. Es gibt kein Beschreibungsfeld: Vorlagen haben keine Beschreibungsspalte.

Seit 1.7 akzeptiert `USE_TEMPLATE` mehrere Vorlagen pro Dienst in der angegebenen Reihenfolge.
Bei widersprüchlichen Einstellungen gewinnt die letzte Vorlage. Diese Bausteine erstellen Sie auf
der Vorlagenseite.

Jedes Template — ein in der UI erstelltes oder eine Kopie eines Plugin- oder Katalog-Templates — kann als `bunkerweb-template/1`-JSON-Datei exportiert und wieder importiert werden, über die Export-/Import-Aktionen der Galerie oder über `GET /templates/{id}/export` und `POST /templates/import` in der API. Ein Import landet unabhängig vom ursprünglichen Besitzer des exportierten Templates immer als einfaches UI-Template; das Importieren über eine bestehende ID hinweg erfordert eine explizite „Ersetzen"-Bestätigung und ersetzt ausschließlich ein UI-eigenes Template. Sobald ein Katalog-Template installiert ist, zeigt die Galerie eine **Aktualisieren**-Aktion, sobald sich die Kopie im Katalog von der installierten unterscheidet — sie zeigt vor der Anwendung eine Vorschau der Änderungen (Einstellungen, Schritte und Konfigurationen), im selben Katalog-Refresh-Rhythmus wie die Plugins-Seite.

### Plugins {#plugins}

Die Seite **Plugins** listet die installierten und die verfügbaren Plugins auf. Ihr Menü **Hochladen** bietet **Aus einer Datei**, das den Upload-Dialog öffnet (`.zip`, `.tar.gz` oder `.tar.xz`), und **Von einer URL**, das ausgegraut angezeigt wird, weil die Installation von einer URL nicht verfügbar ist. **Marketplace durchsuchen**, angezeigt, wenn der Katalog erreichbar ist, scrollt zum Katalograster. Hochgeladene Archive warten in einem Ordner, der Ihrem Login gehört, bis Sie mit **Plugins hinzufügen** bestätigen: Ein anderer Administrator, der die Seite öffnet, oder Sie selbst beim Öffnen einer Plugin-Seite leeren sie nicht mehr, und ein von einer früheren Version im alten gemeinsamen Ordner hinterlassenes Archiv muss erneut hochgeladen werden. Ein Plugin wird unter der in seiner `plugin.json` deklarierten ID paketiert, unabhängig davon, wie das Archiv heißt.

**Konfigurieren → Plugin-Nutzung** (`/plugin-usage`) beantwortet „Wer verwendet dieses Plugin?“: Wählen Sie ein Plugin in der Liste und lesen Sie dann den Tab **Dienste** (eine Zeile pro Dienst, mit Filtern für *Überschrieben*, *Eigener Ein/Aus-Schalter* und *Deaktiviert*, Sortierung und Seitenaufteilung mit 10, 25, 50 oder 100 Zeilen) oder den Tab **Global**. Ein Dienst gilt als überschreibend, wenn er für eine Einstellung des Plugins einen eigenen Wert gespeichert hat; ein Wert, der aus einer Vorlage stammt, ist keine Überschreibung. Das Zahnrad der Zeile öffnet die Plugin-Einstellungen dieses Dienstes. Die Seite liest nur: Sie ändert nichts. Ein Plugin ohne Ein/Aus-Einstellung ist *Immer aktiv*, und ein Plugin, das nur globale Einstellungen hat, zeigt *Global*.

### Web-Cache-Verwaltung {#web-cache-management}

Die Seite **Web-Cache** verwaltet den NGINX-Antwortcache des Reverse Proxys. Sie zeigt den Meldestatus
jeder Instanz, Anzahl und Größe der Einträge auf dem Datenträger, Dienste mit effektiv aktiviertem
`USE_PROXY_CACHE` sowie Cache-Zähler wie `HIT`, `MISS`, `BYPASS` und `STALE`, sofern das Metrics-Plugin
sie meldet.

Sie können eine absolute HTTP(S)-URL oder den gesamten Cache leeren. URL-Löschungen rekonstruieren
den genauen `PROXY_CACHE_KEY`; geben Sie bei Abweichungen vom Standard die eigene Schlüsselvorlage
des Dienstes an. Die API akzeptiert höchstens 100 URLs pro Anfrage.

!!! warning "Vollständiges Leeren betrifft jeden gecachten Dienst"
    `scope: "all"` leert die gemeinsame Zone `proxycache` auf jeder erreichbaren Instanz, nicht nur
    für einen Dienst, und löst keinen NGINX-Reload aus. Unerreichbare Instanzen werden übersprungen;
    es wird nichts für sie vorgemerkt. Prüfen Sie die Ergebnisse je Instanz, bevor Sie von einer
    vollständig geleerten Flotte ausgehen.

### Startseiten-Dashboard {#home-dashboard}

Die Seite **Startseite** ist die Landingpage nach der Anmeldung. Ihr Header enthält eine Schaltfläche **Aktualisieren**, einen Datumsbereichs-Picker (standardmäßig die letzten 7 Tage), der den Trend-Chip und die Zeitachse der blockierten Anfragen steuert, sowie einen Link **Support erhalten**.

- **Statusleiste**: der Plan (Free oder PRO, mit Verlängerungsdatum und lizenzierter Dienstanzahl bei PRO), die Karte **System-RAM** und der Anteil der in den letzten 7 Tagen blockierten Anfragen, mit einem Trend gegenüber dem vorherigen Zeitraum des gewählten Bereichs.
- Kacheln **Instanzen**, **Dienste**, **Upstreams** und **Zertifikate**: Instanzen up, down und ladend (eine Instanz im Zustand `failover` zählt als down), Dienste online und im Entwurf, Anzahl der Upstream-Pools sowie Zertifikate, die abgelaufen sind oder innerhalb von 30 Tagen ablaufen.
- Mini-Kacheln **Aktive Sperren**, **Blockierte eindeutige IPs**, **Geplante Aufgaben** und **Gesamte Anfragen**. Die Sperrenzahl stammt aus der Datenbank und fällt daher nach einem Instanz-Neustart nicht auf null zurück. Ein rotes Banner erscheint oberhalb der Seite, wenn ein Job bei seinem letzten Lauf fehlgeschlagen ist.
- Diagramme: blockierte Anfragen über den gewählten Bereich, die Verteilung der HTTP-Statuscodes, die Top 10 der blockierten IPs, die häufigsten Meldungsgründe, eine Weltkarte der blockierten Anfragen nach Land (mit einem Link zur Live-[Bedrohungskarte](#threatmap)), blockierte Anfragen über die Zeit und der BunkerWeb-Newsfeed. Die aufwendigen Aggregate laden, nachdem die Seite angezeigt wurde, sodass ein langsames Metrics-Backend die Diagramme verzögert, nicht die Seite.

Die Karte **System-RAM** liest das Speicherlimit des Containers, in dem die Web-UI läuft, sofern eines gesetzt ist, andernfalls den Arbeitsspeicher des Hosts. Wiederverwendbarer Seiten-Cache zählt nicht als belegt, genauso wie `docker stats` es handhabt. Ihre Farbe hängt ausschließlich vom genutzten Prozentsatz ab:

| Genutzt  | Farbe   |
| -------- | ------- |
| < 70 %   | grün    |
| 70-85 %  | neutral |
| 85-95 %  | Warnung |
| >= 95 %  | Gefahr  |

Die Diagrammkarten (außer den Top blockierten IPs) und die News-Karte können über ihr eigenes Menü ausgeblendet werden. Die Wahl wird pro Konto gespeichert, folgt Ihnen also über Browser hinweg, und eine Schaltfläche **Ausgeblendete Karten wiederherstellen** erscheint im Header nur, solange mindestens eine Karte ausgeblendet ist.

### Sperren

Die **Sperren**-Seite listet jede aktive Sperre auf. Die Liste wird aus der Datenbank gelesen, der in [Persistenz von Sperren und Berichten](advanced.md#persistence-of-bans-and-reports) beschriebenen Quelle der Wahrheit: Eine hier, über die API, `bwcli` oder eine automatische Entscheidung hinzugefügte Sperre wird zuerst gespeichert und dann an die Instanzen gesendet, und der Job `sync-bans` gleicht die Instanzen jede Minute mit der Datenbank ab.

- Die Seite hat zwei Tabs. **Aktive Sperren** zeigt die Zähler (**Aktive Sperren**, **Ablauf in ≤ 1 h**, **Globaler Geltungsbereich**, **Manuell**) und die Tabelle. **Trends** zeigt **Länder**, **Häufigster Grund**, **Einzelne IP-Adressen**, **Dauerhafte Sperren**, das Diagramm **Aktive Sperren pro Intervall** über den gewählten Bereich, **Sperren nach Grund**, **Sperren nach Land** und **Verbleibende Zeit**. Eine erneute Sperrung überschreibt das Startdatum einer Sperre, sodass dieses Diagramm eine Belegung zeigt, keine Historie von Sperrereignissen.
- Die Tabelle kann nach Sperrdatum, Geltungsbereich (global oder ein Dienst), Enddatum und Dienst durchsucht und gefiltert sowie als CSV oder Excel exportiert werden. Die Geltungsbereich-Schaltfläche der Werkzeugleiste (anfangs **Alle Geltungsbereiche**) schränkt die Liste auf **Global** oder **Dienste** ein; die gefilterten Aktionen und die Exporte folgen ihr. **Alle entsperren** (in der Kopfzeile der Seite) verlangt die Eingabe der angezeigten Phrase in der Sprache der Oberfläche (`alle entsperren` auf Deutsch) und entfernt jede Sperre, unabhängig vom gewählten Geltungsbereich.
- **Sperren hinzufügen** nimmt eine oder mehrere IP-Adressen, ein Enddatum oder **Dauerhaft**, einen Grund (standardmäßig `ui`) und einen Geltungsbereich entgegen: jeder Dienst, oder ein aus der Liste ausgewählter Dienst.
- Das Menü **Aktionen** wirkt auf die ausgewählten Zeilen. **Entsperren** entfernt die Sperren, jede in ihrem eigenen Geltungsbereich. **1 Stunde einstellen**, **24 Stunden einstellen**, **1 Woche einstellen** und **Permanent einstellen** ändern ihre Dauer, und **Sperrdauer aktualisieren** nimmt auch ein individuelles Enddatum an. Eine Änderung der Dauer behält den ursprünglichen Grund bei.
- Das Menü **Gefilterte Aktionen** tut dasselbe für jede Sperre, die den aktuellen Filtern entspricht, mit **Alle passenden Sperren aufheben** und **Dauer aller passenden Sperren ändern**.
- Jede Zeile einer CrowdSec-Sperre (Grund `crowdsec`) trägt eine Schaltfläche **Untersuchen**, die die Seite [CrowdSec](#crowdsec-untersuchung) für diese IP öffnet.
- Eine aus einer CrowdSec-Entscheidung erzeugte Sperre (`CROWDSEC_BAN_REFRESH` größer als 0) wird mit dem Badge **CrowdSec-Lease** angezeigt, und die CSV- und Excel-Exporte erhalten eine Spalte `Kind`. Ein Lease, der jünger als eine Minute ist, wird von den Instanzen angezeigt, noch bevor die Datenbank ihn kennt.
- Beim Aufheben einer CrowdSec-Sperre listet BunkerWeb zuerst die CrowdSec-Entscheidungen dahinter auf, mit einer Warnung für Entscheidungen aus einer Community- oder Listenquelle (sie kehren bei der Aktualisierung der Liste zurück) und für Entscheidungen, die einen Netzwerkbereich abdecken. Bestätigen Sie, um diese Entscheidungen zu löschen und die Sperre zu entfernen; ohne das Löschen käme die Sperre bei der nächsten Anfrage zurück. Dafür ist die Berechtigung `crowdsec_delete` auf jeder beteiligten CrowdSec-Verbindung erforderlich.

Das Hinzufügen, Entfernen und Ändern von Sperren erfordert die Schreibberechtigung und eine beschreibbare Datenbank; im Nur-Lese-Modus sind die Schaltflächen deaktiviert. Die **Berichte**-Seite kann ebenfalls die dort aufgeführten Verursacher sperren.

### CrowdSec-Untersuchung

Die **CrowdSec**-Seite (`/crowdsec`, auch über die Schaltfläche **Untersuchen** einer Sperren- oder Berichtszeile erreichbar) zeigt, was die mit Ihren Instanzen verbundenen CrowdSec-Engines wissen, und ermöglicht es einem Administrator, eine Entscheidung an der Quelle zu entfernen. Sie erfordert das aktivierte `crowdsec`-Plugin; jede Instanz, die es ausführt, meldet ihre Verbindungen.

- **CrowdSec-Verbindung**: eine Karte pro CrowdSec-Verbindung, mit ihrer Instanz, den von ihr abgedeckten Diensten, ihrem Modus, ob ihre Entscheidungssynchronisierung aktuell oder veraltet ist, der letzten erfolgreichen Synchronisierung und, sofern AppSec verwendet wird, der letzten AppSec-Beobachtung. Instanzen, die nicht gelesen werden konnten, werden mit ihrem Fehler aufgeführt. Die ausgewählte Verbindung gilt für alles Folgende.
- **Aktive Entscheidungen**: die derzeit von der ausgewählten Engine gehaltenen Entscheidungen, filterbar nach IP, Ursprung und Szenario, 50 pro Seite. Dies ist live von CrowdSec gelesener Zustand, keine Kopie.
- **Eine IP untersuchen**: eine Ansicht einer Adresse über die aktuellen Entscheidungen und Alarmbeweise der ausgewählten Engine, die eigenen aktuellen Sperren von BunkerWeb und seine aktuellen Meldungen für die von der Verbindung abgedeckten Dienste sowie die Allowlists der Engine hinweg. Jeder Teil ist begrenzt (200 Entscheidungen, 50 Alarme, 50 Meldungen) und gibt an, wann er gekürzt wurde; ein Teil, der nicht gelesen werden konnte, wird als nicht verfügbar statt leer angezeigt. Meldungen tragen die zum Zeitpunkt der Anfrage erfassten CrowdSec-Beweise (Quelle, Abhilfemaßnahme, Szenario, Dienst-Geltungsbereich), die beschreiben, was damals geschah, nicht den aktuellen Entscheidungszustand.
- **Allowlists**: die Allowlists der Engine und eine Prüfung für eine IP. Die Seite liest sie nur; fügen Sie Einträge mit `cscli` auf der CrowdSec-Engine hinzu oder entfernen Sie sie (CrowdSec 1.7 oder neuer), oder in der CrowdSec-Konsole für von der Konsole verwaltete Listen.

Alarme, Allowlists und das Entfernen von Entscheidungen erfordern ein dediziertes CrowdSec-Maschinenkonto: Setzen Sie `CROWDSEC_MANAGEMENT_LOGIN` und `CROWDSEC_MANAGEMENT_PASSWORD` auf dem `crowdsec`-Plugin. Ohne sie listet die Seite weiterhin Verbindungen und Entscheidungen über den Bouncer-Schlüssel auf, und die übrigen Operationen melden, dass keine Management-Zugangsdaten konfiguriert sind.

!!! warning "Das Entfernen einer Entscheidung betrifft jeden Bouncer"
    **Entfernen** löscht die ausgewählte Entscheidung direkt auf der CrowdSec-Engine, sodass sie für jeden mit dieser Engine verbundenen Bouncer nicht mehr gilt, nicht nur für BunkerWeb. Dies ist Administratoren vorbehalten, erfordert eine beschreibbare Datenbank und die Schreibberechtigung, und verlangt eine explizite Bestätigung, die Geltungsbereich, Ziel, Typ, Szenario und Ursprung nennt. Ein Entfernen hebt weder eine lokale BunkerWeb-Sperre noch eine andere Entscheidung über einen weiteren Bereich noch eine AppSec-Übereinstimmung auf, und Instanzen können bis zu ihrer nächsten Synchronisierung eine zwischengespeicherte Entscheidung behalten. Jedes an CrowdSec gesendete Entfernen wird mit Benutzer, Verbindung, Entscheidung und Ergebnis protokolliert. Über die API erfordert das Entfernen die Berechtigung `crowdsec_delete` (siehe die [API-Referenz](api.md#api-surface-capability-map)).

### Berichts-Dashboard {#reports-dashboard}

Die Seite **Berichte** umfasst blockierte HTTP-Anfragen und STREAM-Sessions. **Übersicht** zeigt
Aktivität im gewählten Zeitraum, **Angriffsmuster** gruppiert ModSecurity-Regeln und Angriffsfamilien,
**Häufigste Angreifer** erstellt eine Rangliste der Client-IPs, Länder und ASNs, und **Ereignisprotokoll** bietet
serverseitige Suche, Filter, sortierbare Spalten, Vorfalldetails sowie CSV- oder Excel-Export.
Administratoren können einen Verursacher, ausgewählte Zeilen oder alle IPs im gefilterten Ergebnis sperren.

Berichte erfassen jede durch ein Plugin blockierte Anfrage (4xx), jede unter `SECURITY_MODE=detect`
nur erkannte Anfrage und jede blockierte STREAM-Session. Drei Sicherheitsaktionen werden trotz
anderem Status anhand ihres Grundes gespeichert: CrowdSec-1.8-Bot-Challenges, die BunkerWeb selbst
mit 200 beantwortet, statt die Anfrage weiterzuleiten; Weiterleitungen von `workflows` mit 3xx;
und ebenso ausgelieferte Antibot-Challenges. Antibot zeigt jedem unbekannten Besucher eines geschützten
Dienstes eine Challenge, nicht nur Angreifern; bei viel Verkehr entsteht daher ein Bericht je
Challenge. Zuerst füllt sich `METRICS_MAX_BLOCKED_REQUESTS` (In-Memory-Puffer je Worker, Standard `1k`,
beziehungsweise `METRICS_MAX_BLOCKED_REQUESTS_REDIS` bei Redis). Der volle Puffer verdrängt die
ältesten Einträge, also auch echte blockierte Anfragen zugunsten von Challenges. Erhöhen Sie zunächst
dieses Limit und dimensionieren Sie dann `METRICS_RETENTION_DAYS` und `METRICS_RETENTION_MAX_ROWS`
für den gespeicherten Verlauf. Die analytischen Ansichten bleiben unverändert: **Übersicht**,
**Häufigste Angreifer** und Bedrohungskarte zählen nur blockierte und erkannte Anfragen, keine Challenges.

Wenn ein Plugin seine Entscheidung protokolliert, zeigt die Spalte **Grund** einen Satz statt nur
des Plugin-Namens: etwa *CrowdSec AppSec: Bot-Erkennungs-Challenge*, *CrowdSec LAPI: Anfrage blockiert
(Szenario: …)*, *Antibot-Challenge (captcha) ausgeliefert* oder *Sicherheits-Workflow „api-shield“:
Anfrage weitergeleitet* statt nur `crowdsec`, `antibot` oder `workflows`. Die Rohfelder bleiben in den
Vorfalldetails verfügbar. Sortierung und Grundfilter verwenden weiterhin den zugrunde liegenden Wert;
gespeicherte Filter behalten ihre Bedeutung.

`METRICS_PERSIST_TO_DB=yes` ist Standard und gibt dem Ereignisprotokoll eine dauerhafte, zentral
abfragbare Quelle. `METRICS_RETENTION_DAYS` und `METRICS_RETENTION_MAX_ROWS` begrenzen den Verlauf.
Ohne Persistenz bleiben Berichte im Instanzspeicher oder Redis und können früher verfallen. Ist die
Metrics-API nicht erreichbar, nutzt das Ereignisprotokoll die bisherige Instanz-/Redis-Abfrage;
analytische Dashboard-Tabs zeigen bis zur Rückkehr der Metriken einen Leerzustand.

### Bedrohungskarte {#threatmap}

Die persönliche Seite **Bedrohungskarte** bereitet dieselben gespeicherten Berichte für eine dauerhafte
Bildschirmanzeige auf: eine Weltkarte mit Bögen vom Herkunftsland blockierter Anfragen zu einem
symbolischen Zentrum, eine Länderkarte nach blockiertem Verkehrsvolumen, Verursacher-Übersichten und
einen Ereignisticker. Die Bögen illustrieren die Herkunft, keinen geolokalisierten Angriff: Es werden
keine Koordinaten erfasst, und ein Dienstname besitzt keine Position. Die Seite benötigt
`METRICS_PERSIST_TO_DB=yes` und erklärt bei deaktivierter Persistenz den Grund statt einer leeren
Karte. Der Vollbildmodus blendet die App-Bedienelemente aus. `GET /threatmap/data` aktualisiert die
Zahlen mit ungefähr ein bis zwei Minuten Verzögerung zum realen Verkehr, entsprechend dem Intervall
des Scrape-Jobs, der die Berichte füllt.

### Ausführungszeiten {#timings}

Die Seite **Ausführungszeiten** zeigt `METRICS_COLLECT_TIMINGS`: den Zeitverbrauch der Plugin-Phasen je
Anfrage, über die Flotte nach Plugin und Phase aggregiert und nach Gesamtkosten sortiert. Prozentwerte
beziehen sich auf die Gesamtdauer der Anfrage, die die Phase `request` des Metrics-Plugins immer
erfasst. Phasen ohne genau einen Durchlauf je Anfrage (`init`, `init_worker(s)`, `timer`, interne API)
erhalten keinen Prozentwert, weil sich ihre Kosten keiner Anfrage zuverlässig zurechnen lassen.
Wenn keine Instanz meldet, unterscheidet die Seite zwischen deaktivierter Funktion (Prüfung von
`METRICS_COLLECT_TIMINGS`) und unerreichbarer API, statt eine leere Tabelle als untätige Flotte darzustellen.

### Verzögerte Job-Läufe

Die Seite **Aufgaben** kann neben den gewöhnlichen grünen Erfolgs- und roten Fehler-Pills ein drittes Laufergebnis anzeigen: **Aufgeschoben**, in der Warnfarbe, mit einem Uhr-Symbol. Es erscheint, wenn ein Job bewusst stoppt, bevor seine Übermittlung abgeschlossen ist, statt fehlzuschlagen: Die Änderung ist noch nicht angewendet, mit dem Job selbst ist nichts falsch, und die Übermittlung wird automatisch erneut versucht. Die Ursache variiert. Häufigster Fall ist `push-configs`, wenn keine registrierte Instanz erreichbar ist; ein abgelehnter oder fehlgeschlagener Cache-Push wird auf dieselbe Weise erfasst. Bewegen Sie den Mauszeiger über die Pill für den genauen Grund (`Übermittlung aufgeschoben: <Grund>`); das kurze Label ist auch das, worauf der Statusfilter der Seite abgleicht.

Die erste Verzögerung nach einem erfolgreichen Lauf löst zudem ein schließbares Warnbanner am oberen Rand jeder Seite aus, getrennt vom bestehenden (und schwerwiegenderen) „Push fehlgeschlagen“-Banner. Es lautet „Konfiguration noch nicht angewendet — die Übermittlung ist aufgeschoben und wird automatisch erneut versucht.“ und verweist für den Grund auf die Seite Aufgaben, damit eine Änderung, die lediglich auf ihre Übermittlung wartet, nicht als defekt erscheint.

### Instanzen: letzter Fehler beim Neuladen {#instances-last-reload-error}

Die Seite **Instanzen** hat eine Spalte **Letzter Fehler beim Neuladen**, die standardmäßig sichtbar und leer ist, wenn der letzte Reload der Instanz akzeptiert wurde. Sie zeigt, was die Instanz geantwortet hat, als sie einen Reload abgelehnt hat. Jede Meldung wird bei 8192 Zeichen abgeschnitten und der gespeicherte Zustand aller Instanzen bei 65000 Byte, sodass eine Instanz mit einer riesigen Ablehnung die anderen nicht verdecken kann.

### NGINX-Failover-Banner

Die Web-Oberfläche zeigt ein Banner, wenn eine Instanz ihre Konfiguration abgelehnt hat und NGINX auf die vorherige zurückgefallen ist (Failover). Das Banner wird **pro Instanz** verfolgt: Ein abgelehnter Reload löst es aus, egal ob er vom Cache-Push des Workers, von der API oder von der Web-Oberfläche kam, und ein akzeptierter Reload derselben Instanz löscht es. Eine ausgelastete oder nicht erreichbare Instanz lässt es unverändert, sodass sie nie als Failover gemeldet wird. Das Banner listet einen Block pro Instanz auf und behält die Zeilenumbrüche von NGINX. Ein Banner einer älteren Version behält seinen Text, bis ein Reload flottenweit erfolgreich war.

### Profileinstellungen {#profile-preferences}

Die **Profil**-Seite hat eine Karte **Einstellungen** mit Design (Theme), **Code-Editoren und Logs** (Automatisch folgt dem Design der Seite, oder Hell bzw. Dunkel erzwingen), Sprache und **Länder** (ein Land als Flagge oder als ISO-Code anzeigen, in jeder Tabelle sowie in der Bedrohungskarte und den Häufigste-Angreifer-Ansichten; Standard ist die Flagge). Sie werden pro Benutzer gespeichert. Eine schreibgeschützte Datenbank verweigert die Änderung und sagt das auch.

Der Tab **Sitzungen** listet jede Sitzung mit ihrem Betriebssystem und Browser auf. **Widerrufen** beendet nach erneuter Eingabe Ihres Passworts eine andere Sitzung (die aktuelle Sitzung lässt sich so nicht widerrufen; **Andere Sitzungen beenden** beendet weiterhin alle). Die Wiederherstellungscodes des Tabs Sicherheit werden maskiert angezeigt, mit **Anzeigen**, **Ausblenden**, **Kopieren** und **Herunterladen**, und der TOTP-Einrichtungsschlüssel wird in Vierergruppen dargestellt (eine Authenticator-App akzeptiert ihn mit den Leerzeichen). **Konto löschen** wird ausgegraut angezeigt: Die API hat keine Route, um einen Benutzer zu löschen.

### Zertifikate, Logs und weitere Listen {#certificates-logs-and-other-lists}

- **Zertifikate** trennt **Plugin** (die Quelle, die das Zertifikat verwaltet, mit einer Erklärung beim Darüberfahren) von **Aussteller** (der Zertifizierungsstelle). Die Zeilenaktionen sind gruppiert: höchstens zwei Schaltflächen und ein Menü **⋯**, mit **Löschen** zuletzt und deaktiviert, mit Angabe des Grundes, solange das Zertifikat an einen Dienst angehängt ist. In der Community-Edition ist **ACME-Ausstellung planen** im Menü **Neues Zertifikat** mit einem PRO-Tag ausgegraut, und sein Dialog lässt sich nicht absenden.
- Die Liste **Dienste** zeigt den **Upstream** und das **Zertifikat** jedes Dienstes (mehrere erscheinen als `first +1`); die Zellen öffnen die Seiten Upstreams und Zertifikate.
- **Logs** behält die älteste Zeile zuerst und folgt dem Ende; die Schaltfläche **Älteste zuerst / Neueste zuerst** kehrt die Reihenfolge um und folgt dem Anfang, und die Wahl gilt für den Browser-Tab.
- **Web-Cache** filtert die Instanztabelle nach Typ und nach Cache-Status. **Ausführungszeiten** zeigt die pro Anfrage aufgewendete Zeit und filtert Läufe (einmal pro Anfrage oder beim Start, per Timer oder über die API).
- **Arbeitsabläufe**: In der Listenansicht des Regel-Editors öffnet auf einer breiten Seite die Auswahl einer Regel ihren Wenn/Dann-Editor in einem Seitenbereich neben den Karten (wählen Sie sie erneut oder drücken Sie `Escape`, um ihn zu schließen). Eine schmalere Seite klappt die Karte wie bisher inline auf.
- **Startseite**: Die Tabelle **Details** der Karte listet jedes Land mit seiner Flagge (oder dem Code), Anzahl und Anteil auf.

## Geführte Einführung

Eine neue Installation öffnet über das Raketensymbol in der oberen Leiste eine **Erste Schritte**-Schublade. Sie listet auf, was noch zu tun ist, hakt jeden Punkt eigenständig ab und verschwindet, sobald alles erledigt ist – oder sobald Sie sie schließen.

Es wird nichts darüber gespeichert, was Sie *gesehen* haben: Jeder Punkt wird bei jedem Öffnen der Schublade neu aus der laufenden Konfiguration abgeleitet. Registrieren Sie einen Dienst über die API oder ein Docker-Label, ist der passende Punkt beim nächsten Blick bereits abgehakt. Umgekehrt kehrt der Punkt zurück, wenn Sie Ihren letzten Dienst löschen.

Was Ihnen gezeigt wird, hängt von Ihrer Rolle ab:

| Rolle | Was die Einführung bietet |
| --- | --- |
| Admin | Installation, erster Dienst, HTTPS, erste blockierte Anfrage, MFA, plus optionale Workflow- und PRO-Punkte |
| Writer | Dasselbe, ohne den Admin-exklusiven PRO-Punkt |
| Reader | Orientierung statt Aufgaben: wo Dashboard, Reports, Bans und Logs zu finden sind und wie man sie liest |

Reader erhalten beim ersten Besuch auf jeder dieser vier Seiten einen kurzen Hinweis; das Bestätigen mit **Verstanden** hakt den passenden Punkt ab. Jeder Punkt, der auf eine Stelle in der Oberfläche verweist, trägt zudem eine Schaltfläche **Zeigen**, die sie in der Navigation hervorhebt.

Optionale Punkte – ein Security-Workflow, PRO – halten den Zähler nie zurück: Eine Community-Installation erreicht „alles erledigt" auch ohne sie.

!!! info "Versehentlich geschlossen?"
    **Profil → Erste Schritte → Einführung neu starten** holt die Schublade zurück. Bei einer schreibgeschützten Datenbank ist die Schaltfläche deaktiviert, da nichts gespeichert werden könnte.

## Neuerungen nach einem Upgrade

Nach einem Upgrade zeigt die erste geöffnete Seite eine Zusammenfassung dessen, was sich zwischen der zuletzt genutzten und der jetzt laufenden Version geändert hat. Sie wird aus der im Image mitgelieferten `CHANGELOG.md` erzeugt – nichts wird aus dem Internet geladen, sodass eine Installation ohne Internetzugang dieselbe Zusammenfassung zeigt wie eine verbundene.

Die Zusammenfassung ist pro Benutzer und pro Version: Sie zu schließen markiert diese Version nur für Ihr Konto als gesehen. Sie bleibt vollständig unter **/whats-new** verfügbar, erreichbar über einen Klick auf die Versionsnummer am unteren Rand der Seitenleiste – das Schließen der Zusammenfassung verliert nichts.

Zwei Verhaltensweisen sind wissenswert:

- **Ein Konto, das noch nie eine Zusammenfassung gesehen hat, wird stillschweigend als aktuell markiert.** Das Aktivieren dieser Funktion begrüßt bestehende Benutzer nicht mit der gesamten Historie; Sie sehen Zusammenfassungen erst ab Ihrem nächsten Upgrade.
- **Downgrades zeigen nichts.** Läuft ein älterer Build als der zuletzt erfasste, wird keine Zusammenfassung angezeigt, statt Releases anzukündigen, die die laufende Binärdatei nicht enthält.

Bei einer schreibgeschützten Datenbank kann nichts gespeichert werden, sodass die Zusammenfassung bei der nächsten Anmeldung erneut erscheint.

## Upgrade auf PRO {#upgrade-to-pro}

!!! tip "BunkerWeb PRO Gratistest"
    Starten Sie eine 30-tägige kostenlose Testversion von BunkerWeb PRO im [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=german&utm_campaign=self&utm_source=doc): Bestellen Sie einen Tarif und lassen Sie beim Bestellabschluss **Free 30 Days Trial** als Zahlungsmethode ausgewählt ([Schritt-für-Schritt-Anleitung](index.md#pro-version)).

Fügen Sie den PRO-Lizenzschlüssel in der Seite **PRO** der UI ein (oder setzen Sie `PRO_LICENSE_KEY` vorab für den Wizard). Upgrades werden im Hintergrund vom Scheduler geladen; prüfen Sie Ablaufdatum und Service-Limits in der UI nach Anwendung.

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>PRO-Lizenzinformationen</figcaption>
</figure>

## Übersetzungen (i18n) {#translations-i18n}

Die Web-Oberfläche ist dank Beiträgen aus der Community in mehreren Sprachen verfügbar. Die Übersetzungen werden als sprachspezifische JSON-Dateien gespeichert (z. B. `en.json`, `fr.json`, …). Für jede Sprache ist klar dokumentiert, ob sie manuell oder mithilfe von KI erstellt wurde und wie ihr Prüfstatus aussieht.

### Verfügbare Sprachen und Mitwirkende

| Sprache                   | Locale | Erstellt von                   | Geprüft von              |
| ------------------------- | ------ | ------------------------------ | ------------------------ |
| Arabisch                  | `ar`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Bengalisch                | `bn`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Bretonisch                | `br`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Deutsch                   | `de`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Englisch                  | `en`   | Manuell (@TheophileDiot)       | Manuell (@TheophileDiot) |
| Spanisch                  | `es`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Französisch               | `fr`   | Manuell (@TheophileDiot)       | Manuell (@TheophileDiot) |
| Hindi                     | `hi`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Italienisch               | `it`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Koreanisch                | `ko`   | Manuell (@rayshoo)             | Manuell (@rayshoo)       |
| Polnisch                  | `pl`   | Manuell (@tomkolp) via Weblate | Manuell (@tomkolp)       |
| Portugiesisch             | `pt`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Russisch                  | `ru`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Türkisch                  | `tr`   | Manuell (@wiseweb-works)       | Manuell (@wiseweb-works) |
| Chinesisch (Traditionell) | `tw`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Urdu                      | `ur`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |
| Chinesisch (Vereinfacht)  | `zh`   | KI (Google:Gemini-2.5-pro)     | KI (Google:Gemini-3-pro) |

> 💡 Einige Übersetzungen können unvollständig sein. Eine manuelle Überprüfung wird insbesondere für kritische UI-Elemente dringend empfohlen.

### Wie man beitragen kann

Beiträge zu Übersetzungen folgen dem allgemeinen Beitrags-Workflow von BunkerWeb:

1. **Neue Übersetzungsdatei erstellen oder bestehende aktualisieren**
   - Kopiere `src/ui/app/static/locales/en.json` und benenne die Datei nach dem gewünschten Locale-Code (z. B. `de.json`).
   - Übersetze **nur die Werte**; die Schlüssel dürfen nicht geändert werden.

2. **Sprache registrieren**
   - Ergänze oder aktualisiere den Spracheintrag in `src/ui/app/lang_config.py` (Locale-Code, Anzeigename, Flagge, englischer Name).
     Diese Datei ist die maßgebliche Quelle für unterstützte Sprachen.

3. **Dokumentation und Herkunft aktualisieren**
   - `src/ui/app/static/locales/README.md` → neue Sprache in der Herkunftstabelle eintragen (erstellt von / geprüft von).
   - `README.md` → Projektweite Dokumentation um die neue unterstützte Sprache ergänzen.
   - `docs/web-ui.md` → Dokumentation der Web-Oberfläche (diesen Abschnitt zu Übersetzungen).
   - `docs/*/web-ui.md` → Entsprechende übersetzte Web-UI-Dokumentationen mit demselben Übersetzungsabschnitt aktualisieren.

4. **Pull Request öffnen**
   - Gib klar an, ob die Übersetzung manuell oder mit einem KI-Tool erstellt wurde.
   - Bei größeren Änderungen (neue Sprache oder umfangreiche Updates) empfiehlt es sich, vorab ein Issue zur Diskussion zu eröffnen.

Durch deine Beiträge zu Übersetzungen hilfst du dabei, BunkerWeb für ein internationales Publikum zugänglich zu machen.
