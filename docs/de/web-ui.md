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
    - Abhängigkeiten: nutzt die BunkerWeb-Datenbank und spricht mit der API zum Reloaden, Bannen oder Abfragen von Instanzen

## Sicherheits-Checkliste

- UI hinter BunkerWeb im internen Netz betreiben; schwer zu ratenden `REVERSE_PROXY_URL` wählen und Quell-IP einschränken.
- Starke `ADMIN_USERNAME` / `ADMIN_PASSWORD` setzen; `OVERRIDE_ADMIN_CREDS=yes` nur bei bewusstem Reset verwenden.
- TOTP für Admins aktivieren und Recovery-Codes sicher aufbewahren. Die Verschlüsselungsschlüssel werden beim ersten Start erzeugt, `TOTP_ENCRYPTION_KEYS` ist also nur nötig, wenn sich das UI-Volume nicht persistieren lässt.
- TLS nutzen (an BunkerWeb terminieren oder `UI_SSL_ENABLED=yes` mit Zert-/Key-Pfaden); `UI_FORWARDED_ALLOW_IPS` auf vertrauenswürdige Proxies setzen.
- Secrets persistieren: in Containern ein Volume auf `/data` einbinden (`/var/lib/bunkerweb` ist in den Images ein Symlink auf `/data/lib`), damit `FLASK_SECRET`, Biscuit-Keys und TOTP-Verschlüsselungsschlüssel erhalten bleiben. Ohne dieses Volume löscht ein Neuerstellen des UI-Containers alle 2FA-Registrierungen.
- `CHECK_PRIVATE_IP=yes` (Standard) beibehalten, um Sessions an die Client-IP zu binden; `ALWAYS_REMEMBER=no` lassen, außer bei explizitem Bedarf an langen Cookies.
- Sicherstellen, dass `/var/log/bunkerweb` für UID/GID 101 (oder gemappte UID im Rootless-Setup) lesbar ist, damit die UI Logs lesen kann.

## In Betrieb nehmen

Die UI erwartet, dass Scheduler/(BunkerWeb-)API/Redis/DB erreichbar sind.

=== "Schnellstart (Wizard)"

    Verwenden Sie die veröffentlichten Images und das Layout aus dem [Quickstart-Guide](quickstart-guide.md#__tabbed_1_3). Stack starten, dann den Wizard im Browser abschließen.

    Öffnen Sie den Scheduler-Host (z. B. `https://www.example.com/changeme`) und führen Sie den `/setup`-Wizard aus, um UI, Scheduler und Instanz zu konfigurieren.

    Solange kein Administrator existiert, kann jeder, der `/setup` erreicht, dieses Konto anlegen: siehe [Einrichtungsassistenten absichern](quickstart-guide.md#protect-the-setup-wizard).

=== "Fortgeschritten (vorgefüllte Umgebungsvariablen)"

    Überspringen Sie den Wizard, indem Sie Zugangsdaten und Netzwerk vorab setzen; Beispiel-Compose mit Syslog-Sidecar:

    ```yaml
    x-service-env: &service-env
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db"
      LOG_TYPES: "stderr syslog"
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp"
        environment:
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          API_TOKEN: "" # Optional, muss bei BunkerWeb und Scheduler übereinstimmen
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *service-env
          BUNKERWEB_INSTANCES: "bunkerweb"
          SERVER_NAME: "www.example.com"
          MULTISITE: "yes"
          API_WHITELIST_IP: "127.0.0.0/24 10.20.30.0/24"
          API_TOKEN: "" # Optional, muss bei BunkerWeb und Scheduler übereinstimmen
          ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
          ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"
          DISABLE_DEFAULT_SERVER: "yes"
          www.example.com_USE_TEMPLATE: "ui"
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/changeme"
          www.example.com_REVERSE_PROXY_HOST: "http://bw-ui:7000"
        volumes:
          - bw-storage:/data
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *service-env
          ADMIN_USERNAME: "admin"
          ADMIN_PASSWORD: "Str0ng&P@ss!"
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: wird ohne Angabe im Volume bw-ui-data erzeugt; ein Schlüssel hat 43 Zeichen
          UI_FORWARDED_ALLOW_IPS: "10.20.30.0/24"
        volumes:
          - bw-logs:/var/log/bunkerweb
          - bw-ui-data:/data # Dient dazu, die Geheimnisse der Weboberfläche zu erhalten (Flask-Secret, TOTP-Verschlüsselungsschlüssel, Biscuit-Schlüssel)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme"
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE
          - NET_BROADCAST
          - NET_RAW
          - DAC_READ_SEARCH
          - DAC_OVERRIDE
          - CHOWN
          - SYSLOG
        volumes:
          - bw-logs:/var/log/bunkerweb
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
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

=== "Docker autoconf"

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
- Secrets/State: `/var/lib/bunkerweb` enthält `FLASK_SECRET`, Biscuit-Keys und TOTP-Verschlüsselungsschlüssel. In Containern ist dieser Pfad ein Symlink auf `/data/lib`, mounten Sie also ein Volume auf `/data`; unter Linux wird das Verzeichnis vom Paket verwaltet.
- Logs: `/var/log/bunkerweb` muss für UID/GID 101 (oder gemappte UID im Rootless-Betrieb) lesbar sein. Pakete legen den Pfad an; Container brauchen ein Volume mit passenden Rechten.
- Wizard: easy-install unter Linux startet UI und Wizard automatisch; in Docker erreicht man den Wizard über die reverse-proxied URL, sofern nicht per Env vorbelegt.

## Authentifizierung und Sessions

- Admin-Konto: per Wizard oder über `ADMIN_USERNAME` / `ADMIN_PASSWORD`. Passwort muss Klein-, Großbuchstaben, Zahl und Sonderzeichen enthalten. `OVERRIDE_ADMIN_CREDS=yes` erzwingt Neu-Initialisierung auch bei bestehendem Konto.
- Passwortlängenbegrenzung: bcrypt verwendet nur die ersten **72 Bytes** eines Secrets; Passwörter sind daher überall, wo sie gesetzt werden (Setup-Assistent, Profilseite, `ADMIN_PASSWORD` / `API_PASSWORD`), auf 72 Bytes begrenzt. Ein längerer Wert wird mit einer erklärenden Fehlermeldung oder einem Logeintrag abgelehnt, statt stillschweigend abgeschnitten zu werden. Beachten Sie, dass Nicht-ASCII-Zeichen (Akzente, Emoji) jeweils mehrere Bytes belegen; eine aus solchen Zeichen bestehende "72-Zeichen"-Passphrase kann daher die Grenze überschreiten. Vorgehashte bcrypt-Werte sind ausgenommen (der Hash kodiert die Grenze bereits).
- Rollen: `admin`, `writer` und `reader` werden automatisch angelegt; Konten liegen in der Datenbank. Die Open-Source-Oberfläche autorisiert nur über Lesen und Schreiben, daher haben `admin` und `writer` dieselben Rechte und `reader` ist die einzige eingeschränkte Rolle. Ein `reader` sieht auf den Einstellungsseiten und im Service-Export `[REDACTED]` statt geheimer Einstellungswerte. Eine feinere Trennung, etwa wer Benutzer und Sicherheitseinstellungen verwalten darf, kommt mit dem PRO-Plugin `user_manager`, dokumentiert unter [erweiterte Nutzung](advanced.md#user-manager-pro).
- Secrets: `FLASK_SECRET` liegt in `/var/lib/bunkerweb/.flask_secret`; Biscuit-Keys daneben. Wie bei der API ersetzt ein `BISCUIT_PUBLIC_KEY` / `BISCUIT_PRIVATE_KEY`-Paar aus der Umgebung die Schlüsseldateien; wer beide setzt, rotiert damit die Schlüssel. Setzt man nur einen oder zwei nicht zusammenpassende Schlüssel, bricht der Start mit einem Fehler ab. Ohne beide werden die vorhandenen Schlüsseldateien weiter verwendet.
- 2FA: TOTP-Secrets liegen in der Datenbank, verschlüsselt mit Schlüsseln aus `/var/lib/bunkerweb/.totp_encryption_keys.json`. Die UI erzeugt sie beim ersten Start, solange diese Datei persistiert wird ist also nichts zu tun. Mit `TOTP_ENCRYPTION_KEYS` (leerzeichengetrennt oder JSON-Map) geben Sie eigene Schlüssel vor; jeder muss dann genau **43 Zeichen** haben, alles andere wird mit der Warnung `Invalid TOTP secret for key` verworfen und durch einen Zufallsschlüssel ersetzt. Schlüssel generieren:

    ```bash
    python3 -c "from passlib import totp; print(totp.generate_secret())"
    ```

    Recovery-Codes werden einmalig angezeigt; gehen die Verschlüsselungs-Keys verloren, sind gespeicherte TOTP-Secrets nicht mehr lesbar (den Weg zurück zeigt die Warnung unten).
- Sessions: Standard-Leerlauf-Lebensdauer 12 h (`SESSION_LIFETIME_HOURS`), bei jeder Anfrage erneuert. Ein hartes Absolutlimit gilt über `SESSION_ABSOLUTE_HOURS` (Standard `168` = 7 Tage) — danach werden Nutzer unabhängig von Aktivität ausgeloggt. Optionale Session-ID-Rotation (`SESSION_ROLLING_HOURS`, Standard `0` = deaktiviert) erzeugt in diesem Intervall eine neue Session-ID. Sessions an IP und User-Agent gebunden; `CHECK_PRIVATE_IP=no` lockert die IP-Prüfung nur für private Netze. `ALWAYS_REMEMBER=yes` erzwingt persistente Cookies.
- Sitzungsspeicher: Sitzungen liegen in Redis, wenn `USE_REDIS=yes` gesetzt ist, sonst in einem lokalen Cache unter `/var/lib/bunkerweb`. Ein Redis, das nicht mehr antwortet oder Schreibvorgänge ablehnt, weil es `maxmemory` erreicht hat, legt die Oberfläche nicht mehr lahm: die betroffenen Sitzungen weichen auf diesen lokalen Cache aus, der vor Redis gelesen wird, damit eine Änderung oder Löschung, die Redis nie erreicht hat, nicht von der älteren Kopie verdeckt wird, die Redis noch hält, und sie werden zurück nach Redis geschrieben, sobald es wieder antwortet. Auch eine Abmeldung oder eine Rotation der Sitzungs-ID während eines Ausfalls wird durch die Wiederherstellung nicht rückgängig gemacht, selbst wenn die Sitzung während des Redis-Ausfalls nicht gelesen werden konnte. Jeder Widerruf wird in beiden Speichern vermerkt, damit er in jedem Fall greift. Eine Verdrängung ist nicht abgedeckt, da Redis Erfolg meldet und den Schlüssel einfach nicht mehr hält; dimensionieren Sie `maxmemory` daher für die Schlüssel, die Sie behalten. Lehnt Redis eine Aktualisierung ab, wandert diese Sitzung in den lokalen Speicher und die noch in Redis liegende Kopie wird sofort entfernt, damit die Änderung nicht von der älteren Fassung verdeckt wird und ein mehrstufiger Ablauf wie 2FA nicht auf seinem vorherigen Stand hängen bleibt. Dieser lokale Cache gilt pro Host, was bei mehreren Instanzen der Oberfläche zählt: die übrigen Instanzen sehen eine in den lokalen Cache einer Instanz gewanderte Sitzung erst wieder, wenn diese Instanz sie nach Redis zurückgeschrieben hat, ein während eines Redis-Ausfalls ausgesprochener Widerruf wird nur von der Instanz durchgesetzt, die ihn ausgesprochen hat, und eine Instanz, die eine Sitzung bereits aus ihrem lokalen Cache bedient, kann das bis zu `SESSION_LIFETIME_HOURS` lang weiter tun, nachdem eine andere Instanz diese Sitzung über Redis gelöscht hat. `UI_USE_REDIS=no` nimmt allein die Oberfläche von Redis, anders als das globale `USE_REDIS`, das auch das Teilen von Sperren und Berichten zwischen Instanzen beendet.
- Redis-TLS: Die UI liest die globalen Einstellungen `REDIS_SSL` und `REDIS_SSL_VERIFY` wie die WAF für alle ihre Redis-TLS-Verbindungen. `REDIS_SSL_VERIFY` steht standardmäßig auf `no`. Um ein Redis oder Sentinel hinter einer privaten CA zu verifizieren, setzen Sie `REDIS_SSL_VERIFY=yes` und sorgen Sie dafür, dass die UI der ausstellenden CA vertraut.
- Login-Drosselung: Fehlgeschlagene Anmeldungen (falsches Passwort, TOTP-Code oder Wiederherstellungscode) werden pro Client-IP und pro Benutzername in der Datenbank gezählt, sodass jeder Worker und jedes UI-Replikat denselben Zähler nutzt. `LOGIN_MAX_ATTEMPTS` Fehlversuche (Standard `5`) innerhalb von `LOGIN_WINDOW_MINUTES` Minuten (Standard `15`) sperren diese IP oder diesen Benutzernamen bis `LOGIN_LOCKOUT_MINUTES` Minuten (Standard `15`) nach dem letzten Fehlversuch. Ein gesperrter Versuch erhält ein `429` mit der allgemeinen Meldung für ungültige Zugangsdaten samt Wartezeit, das Passwort wird nicht geprüft. Eine vollständige Anmeldung setzt den Zähler dieses Benutzernamens zurück. Unbekannte Benutzernamen werden mitgezählt, eine Sperre verrät also nie, ob ein Konto existiert; umgekehrt kann jeder einen bekannten Benutzernamen sperren, indem er sich damit falsch anmeldet. Die Client-IP ist die über `PROXY_NUMBERS` aus `X-Forwarded-*` ermittelte: Greifen Benutzer direkt ohne vorgeschalteten Proxy auf die UI zu, setzen Sie `PROXY_NUMBERS=0`, sonst kann ein Client seine IP fälschen und nur die Grenze pro Benutzername greift. `LOGIN_THROTTLE=no` schaltet die Drosselung ab. Bei einer schreibgeschützten Datenbank können Fehlversuche nicht gespeichert werden, daher entsteht keine neue Sperre.
- `PROXY_NUMBERS` setzen, wenn mehrere Proxies `X-Forwarded-*` anhängen.

!!! warning "2FA ist nach dem Neuerstellen des Containers weg"
    TOTP-Secrets liegen verschlüsselt in der Datenbank, die Schlüssel zum Entschlüsseln liegen dagegen **auf der Platte**, nicht in der Datenbank. Bei jedem Start nimmt die UI die erste verfügbare Quelle: `/var/lib/bunkerweb/.totp_encryption_keys.json`, danach `TOTP_ENCRYPTION_KEYS` (Alias `TOTP_SECRETS`). Ist keine davon gesetzt, erzeugt sie einen neuen Zufallssatz: die gespeicherten Secrets sind nicht mehr entschlüsselbar, die Admin-Registrierung wird aus der Datenbank entfernt, und jeder Benutzer muss sich erneut registrieren.

    Ein Container-Neustart ist unkritisch. Verloren gehen die Schlüssel erst mit dem Dateisystem des Containers: `docker compose down` und dann `up`, ein Neuerstellen nach Image- oder Env-Änderung, `docker rm` oder ein neuer Pod. Ein persistentes Volume auf `/data` im Container `bw-ui` genügt, und alle Beispiele auf dieser Seite tun das: die Schlüssel werden beim ersten Start erzeugt und in `/data/lib` aufbewahrt, womit `TOTP_ENCRYPTION_KEYS` optional bleibt.

    Setzen Sie die Variable nur selbst, wenn sich dieses Volume nicht persistieren lässt oder Sie die Rotation steuern wollen. Dann auf die Länge achten: ein Platzhalter wie `changeme` ist **kein** gültiger Schlüssel — Schlüssel haben 43 Zeichen, wie sie `generate_secret()` aus `passlib` erzeugt. Ein ungültiger Wert wird verworfen und durch einen Zufallsschlüssel ersetzt; anders als eine nicht gesetzte Variable entfernt er die Admin-Registrierung nicht, aber die gespeicherten Secrets bleiben unlesbar und TOTP-Codes werden abgelehnt, bis die ursprünglichen Schlüssel wieder da sind. Stellen Sie sie wieder her, wenn Sie sie noch haben. Andernfalls melden Sie sich mit einem Recovery-Code an. Erneuern Sie im Profil die Recovery-Codes mit Ihrem aktuellen Passwort (es wird kein Code verlangt), schalten Sie die Zwei-Faktor-Authentifizierung mit dem Passwort und einem neuen Code aus und registrieren Sie sich erneut. Ein [manuelles Zurücksetzen](troubleshooting.md#web-ui) ist nur nötig, wenn Sie weder die Schlüssel wiederherstellen noch sich anmelden können. Rotation ist über eine JSON-Map möglich: alte Schlüssel neben dem neuen behalten, dann bleiben bestehende Registrierungen gültig.

!!! tip "Vorgehashtes Admin-Passwort"
    `ADMIN_PASSWORD` akzeptiert einen **bcrypt-Hash** (`$2a$`/`$2b$`/`$2y$`) und speichert ihn unverändert, sodass der Klartext aus Env-Dateien und Secrets bleibt. Die Stärke-Richtlinie entfällt (Sie verantworten das Quell-Passwort); ein Kostenfaktor unter `10` wird **abgelehnt**; `10`–`11` erzeugt eine Warnung (`12`+ empfohlen). Nur env-Erstellung und `OVERRIDE_ADMIN_CREDS`; Wizard und Profilseite brauchen weiter Klartext.

    Hash generieren:

    ```bash
    python3 -c "import bcrypt; print(bcrypt.hashpw(b'Str0ng&P@ss!', bcrypt.gensalt(rounds=13)).decode())"
    ```

!!! warning "Ein falscher Hash sperrt Sie aus"
    Verwenden Sie einen Hash nur, wenn Sie dessen Klartext kennen. Ein gültiger, aber falscher Hash bei der Erst-Erstellung ist nicht umkehrbar und ein Neustart behebt das nicht. Wiederherstellung über ein anderes `ADMIN_PASSWORD` mit `OVERRIDE_ADMIN_CREDS=yes`.

## Konfigurationsquellen und Priorität

1. Umgebungsvariablen (inkl. Docker/Compose `environment:`)
2. Secrets in `/run/secrets/<VAR>` (Docker)
3. Env-Datei `/etc/bunkerweb/ui.env` (Linux-Pakete)
4. Eingebaute Defaults

## Entwürfe im RAW-Editor

Der RAW-Editor eines Dienstes oder der globalen Einstellungen kann eine Einstellung als **Entwurf** behalten: Der Wert wird gespeichert, aber nicht angewendet, und der wirksame Wert bleibt der geerbte (globale) oder der Standardwert. Setzen Sie den Cursor an den Anfang einer `KEY=value`-Zeile und drücken Sie `#`, um den Entwurfsstatus umzuschalten, oder `Rücktaste` auf einer Entwurfszeile, um sie zu aktivieren, und speichern Sie dann. Entwurfszeilen werden hervorgehoben und behalten ihren Wert über Speichervorgänge hinweg, sodass eine Änderung vorbereitet und später mit einem Speichern aktiviert werden kann. Eine Einstellung, die nicht über die UI bearbeitet werden kann (von autoconf verwaltet oder ein nicht überschreibbarer Plugin-Standard), kann ihren Entwurfsstatus nicht ändern.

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

| Setting                                     | Beschreibung                                                                                                                   | Erlaubte Werte                                                       | Standard                     |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------- | ---------------------------- |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`          | Admin-Konto initial befüllen (Passwortrichtlinie; `ADMIN_PASSWORD` akzeptiert auch einen bcrypt-Hash, unverändert gespeichert) | Strings / bcrypt-Hash                                                | unset                        |
| `OVERRIDE_ADMIN_CREDS`                      | Admin-Zugang aus Env erzwingen                                                                                                 | `yes` oder `no`                                                      | `no`                         |
| `FLASK_SECRET`                              | Session-Signing-Secret (persistiert in `/var/lib/bunkerweb/.flask_secret`)                                                     | Hex/Base64/opaque                                                    | auto-generiert               |
| `TOTP_ENCRYPTION_KEYS` (`TOTP_SECRETS`)     | Verschlüsselungs-Keys für TOTP (Leerzeichen oder JSON)                                                                         | Strings / JSON                                                       | auto-generiert falls fehlend |
| `BISCUIT_PUBLIC_KEY`, `BISCUIT_PRIVATE_KEY` | Optionales Biscuit-Schlüsselpaar für UI-Tokens; ersetzt bei Angabe beider die Schlüsseldateien                   | Die Strings `ed25519-private/…` und `ed25519/…` eines Schlüsselpaars | auto-generiert & gespeichert |
| `SESSION_LIFETIME_HOURS`                    | Leerlauf-Lebensdauer der Session (gleitende TTL, pro Anfrage erneuert)                                                         | Zahl (Stunden)                                                       | `12`                         |
| `SESSION_ABSOLUTE_HOURS`                    | Absolute Obergrenze der Session unabhängig von Aktivität                                                                       | Zahl (Stunden)                                                       | `168`                        |
| `SESSION_ROLLING_HOURS`                     | Intervall für Session-ID-Rotation (`0` deaktiviert die Rotation)                                                               | Zahl (Stunden)                                                       | `0`                          |
| `ALWAYS_REMEMBER`                           | „Remember me“-Cookies immer setzen                                                                                             | `yes` oder `no`                                                      | `no`                         |
| `CHECK_PRIVATE_IP`                          | Sessions an IP binden (locker für private Netze bei `no`)                                                                      | `yes` oder `no`                                                      | `yes`                        |
| `PROXY_NUMBERS`                             | Anzahl vertrauenswürdiger Proxy-Hops für `X-Forwarded-*`                                                                       | Integer                                                              | `1`                          |
| `LOGIN_THROTTLE`                            | Fehlgeschlagene Anmeldungen zählen und eine IP oder einen Benutzernamen mit zu vielen Fehlversuchen sperren                    | `yes` oder `no`                                                      | `yes`                        |
| `LOGIN_MAX_ATTEMPTS`                        | Fehlversuche im Zeitfenster, die eine IP oder einen Benutzernamen sperren                                                      | Integer                                                              | `5`                          |
| `LOGIN_WINDOW_MINUTES`                      | Zeitfenster, in dem Fehlversuche gezählt werden                                                                                | Integer (Minuten)                                                    | `15`                         |
| `LOGIN_LOCKOUT_MINUTES`                     | Sperrdauer, ab dem letzten Fehlversuch gerechnet                                                                               | Integer (Minuten)                                                    | `15`                         |
| `UI_USE_REDIS`                              | Nimmt die Weboberfläche von Redis, ohne das globale `USE_REDIS` anzufassen                                                     | `yes` oder `no`                                                      | `yes`                        |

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
| `MAX_REQUESTS`                  | Anfragen vor Gunicorn-Worker-Recycling (verhindert Speicherbloat) | Integer                                     | `200`                                                 |
| `UI_MAX_REQUESTS`               | Dasselbe, nur für die Weboberfläche (hat Vorrang vor `MAX_REQUESTS`) | Integer                                     | `200`                                                 |
| `UI_LIMIT_REQUEST_FIELD_SIZE` | Maximale Größe eines einzelnen HTTP-Anfrageheaderfelds in Bytes (Gunicorn-Parser) | Ganzzahl | `32768` |
| `ENABLE_HEALTHCHECK`            | `GET /healthcheck` bereitstellen                                  | `yes` oder `no`                             | `no`                                                  |
| `FORWARDED_ALLOW_IPS`           | Alias für Proxy-Allowlist                                         | IPs/CIDRs                                   | `127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16` |
| `PROXY_ALLOW_IPS`               | Alias für PROXY-Allowlist                                         | IPs/CIDRs                                   | `FORWARDED_ALLOW_IPS`                                 |
| `DISABLE_CONFIGURATION_TESTING` | Test-Reloads beim Push skippen                                    | `yes` oder `no`                             | `no`                                                  |
| `IGNORE_REGEX_CHECK`            | Regex-Validierung der Settings überspringen                       | `yes` oder `no`                             | `no`                                                  |
| `MAX_CONTENT_LENGTH`            | Maximale Upload-Größe (Flask `MAX_CONTENT_LENGTH`)                | Größe mit Einheit (`50M`, `1G`, `52428800`) | `50MB`                                                |

## Log-Zugriff

Die UI liest NGINX/Service-Logs aus `/var/log/bunkerweb`. Speisen Sie das Verzeichnis per Syslog-Daemon oder Volume:

- Container-UID/GID ist 101. Auf dem Host Leserechte setzen: `chown root:101 bw-logs && chmod 770 bw-logs` (für Rootless anpassen).
- BunkerWeb Access/Error-Logs via `ACCESS_LOG` / `ERROR_LOG` an den Syslog-Sidecar senden; Komponenten-Logs mit `LOG_TYPES=syslog`.

Beispiel `syslog-ng.conf` für programmbezogene Logs:

```conf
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

log {
  source(s_net);
  destination(d_dyna_file);
};
```

## Fähigkeiten

- Dashboard für Requests, Bans, Cache und Jobs; Instanzen neu starten/reloaden.
- Dienste und globale Einstellungen anlegen/ändern/löschen mit Validierung gegen Plugin-Schemata.
- Eigene Konfigurationen (NGINX/ModSecurity) und Plugins (extern oder PRO) hochladen und verwalten.
- Reports durchsuchen und Cache-Artefakte inspizieren. Ab 1.6.19 können nur Superadministratoren Logs einsehen, live verfolgen oder herunterladen.
- UI-User, Rollen, Sessions und TOTP samt Recovery-Codes verwalten.
- Upgrade auf BunkerWeb PRO und Lizenzstatus in der dedizierten Seite einsehen.

## Upgrade auf PRO {#upgrade-to-pro}

!!! tip "BunkerWeb PRO Gratistest"
    Starten Sie eine 30-tägige kostenlose Testversion von BunkerWeb PRO im [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=german&utm_campaign=self&utm_source=doc): Bestellen Sie einen Tarif und lassen Sie beim Bestellabschluss **Free 30 Days Trial** als Zahlungsmethode ausgewählt ([Schritt-für-Schritt-Anleitung](index.md#pro-version)).

Fügen Sie den PRO-Lizenzschlüssel in der Seite **PRO** der UI ein (oder setzen Sie `PRO_LICENSE_KEY` vorab für den Wizard). Upgrades werden im Hintergrund vom Scheduler geladen; prüfen Sie Ablaufdatum und Service-Limits in der UI nach Anwendung.

<figure markdown>
  ![PRO upgrade](assets/img/ui-pro.png){ align=center, width="700" }
  <figcaption>PRO-Lizenzinformationen</figcaption>
</figure>

## Übersetzungen (i18n)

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
