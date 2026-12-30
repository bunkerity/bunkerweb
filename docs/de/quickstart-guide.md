# Schnellstart-Anleitung

!!! info "Voraussetzungen"

    Wir gehen davon aus, dass Sie bereits mit den [Grundkonzepten](concepts.md) vertraut sind und die [Integrationsanweisungen](integrations.md) für Ihre Umgebung befolgt haben.

    Diese Schnellstart-Anleitung setzt voraus, dass BunkerWeb aus dem Internet erreichbar ist und dass Sie mindestens zwei Domains konfiguriert haben: eine für die Web-UI und eine für Ihren Webdienst.

    **Systemanforderungen**

    Die empfohlenen Mindestspezifikationen für BunkerWeb sind eine Maschine mit 2 (v)CPUs und 8 GB RAM. Bitte beachten Sie, dass dies für Testumgebungen oder Setups mit sehr wenigen Diensten ausreichend sein sollte.

    Für Produktionsumgebungen mit vielen zu schützenden Diensten empfehlen wir mindestens 4 (v)CPUs und 16 GB RAM. Die Ressourcen sollten an Ihren Anwendungsfall, den Netzwerkverkehr und potenzielle DDoS-Angriffe, denen Sie ausgesetzt sein könnten, angepasst werden.

    Es wird dringend empfohlen, das globale Laden von CRS-Regeln zu aktivieren (indem der Parameter `USE_MODSECURITY_GLOBAL_CRS` auf `yes` gesetzt wird), wenn Sie in Umgebungen mit begrenztem RAM oder in der Produktion mit vielen Diensten arbeiten. Weitere Details finden Sie im Abschnitt [Erweiterte Nutzungen](advanced.md#running-many-services-in-production) der Dokumentation.

Diese Schnellstart-Anleitung hilft Ihnen, BunkerWeb schnell zu installieren und einen Webdienst über die Web-Benutzeroberfläche zu sichern.

Der Schutz bestehender Webanwendungen, die bereits über das HTTP(S)-Protokoll erreichbar sind, ist das Hauptziel von BunkerWeb: Es fungiert als klassischer [Reverse-Proxy](https://de.wikipedia.org/wiki/Reverse_Proxy) mit zusätzlichen Sicherheitsfunktionen.

Im [Beispielordner](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples) des Repositorys finden Sie Beispiele aus der Praxis.

## Einen KI-Agenten verwenden

### BunkerWeb-Skills auf skills.sh

Wenn Sie einen KI-Programmieragenten verwenden, installieren Sie den offiziellen [BunkerWeb-Skill auf skills.sh](https://skills.sh/bunkerity/bunkerweb-skills/bunkerweb) für Unterstützung bei Bereitstellung und Konfiguration. Folgen Sie den [Installationsanweisungen](https://github.com/bunkerity/bunkerweb-skills#installation) für Ihren Agenten.

### BunkerWeb-Dokumentation mit Context7

Sie können Ihren Agenten auch mit [Context7](https://context7.com/docs) verbinden, um während der Einrichtung die [BunkerWeb-Dokumentation](https://context7.com/bunkerity/bunkerweb) abzurufen. Geben Sie Ihre BunkerWeb-Version und Integration in Ihrer Anfrage an, damit der Agent die passenden Einstellungen und Beispiele verwendet.

Beispielanfrage:

```text
Helfen Sie mir, BunkerWeb <Version> mit <Integration> zum Schutz meiner Anwendung zu konfigurieren. use context7
```

## Grundlegende Einrichtung

!!! warning "Die Einrichtungsseite ist offen, bis ein Administrator existiert"

    Solange kein Administratorkonto existiert, wird die erste Person, die das Formular unter `/setup` absendet, ohne Anmeldung zum Administrator. Beschränken Sie den Zugriff auf den Server (Firewall, privates Netzwerk), bevor Sie BunkerWeb starten und bis Sie den Assistenten abgeschlossen haben. Alternativ setzen Sie vor dem ersten Start der Web-UI sowohl `ADMIN_USERNAME` als auch `ADMIN_PASSWORD`: im Container `bw-ui`, im All-In-One-Container oder unter Linux in `/etc/bunkerweb/ui.env` (das Paket startet die Web-UI bereits bei der Installation, legen Sie die Datei also vorher an). Der Assistent verlangt dann die Anmeldung mit diesen Zugangsdaten, bevor er den Dienst erstellt.
    {: #protect-the-setup-wizard }

=== "All-in-one"

    Um den All-in-One-Container bereitzustellen, führen Sie den folgenden Befehl aus:

    ```shell
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Standardmäßig stellt der Container Folgendes bereit:

    * 8080/tcp für HTTP
    * 8443/tcp für HTTPS
    * 8443/udp für QUIC
    * 7000/tcp für den Zugriff auf die Web-UI ohne BunkerWeb davor (nicht für die Produktion empfohlen)

    Das All-In-One-Image enthält mehrere integrierte Dienste, die über Umgebungsvariablen gesteuert werden können. Weitere Details finden Sie im Abschnitt [All-In-One (AIO) Image](integrations.md#all-in-one-aio-image) der Integrationsseite.

=== "Linux"

    Verwenden Sie das Easy Install-Skript, um BunkerWeb auf unterstützten Linux-Distributionen einzurichten. Es installiert und konfiguriert NGINX automatisch, fügt das BunkerWeb-Repository hinzu und richtet die erforderlichen Dienste ein.

    ```bash
    # Laden Sie das Skript und seine Prüfsumme herunter
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh
    curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.7.0-alpha/install-bunkerweb.sh.sha256

    # Überprüfen Sie die Prüfsumme
    sha256sum -c install-bunkerweb.sh.sha256

    # Wenn die Überprüfung erfolgreich ist, führen Sie das Skript aus
    chmod +x install-bunkerweb.sh
    sudo ./install-bunkerweb.sh
    ```

    !!! danger "Sicherheitshinweis"
        Überprüfen Sie immer die Integrität des Skripts mit der bereitgestellten Prüfsumme, bevor Sie es ausführen.

    #### Highlights des Easy-Install-Skripts

    - Erkennt Ihre Linux-Distribution und CPU-Architektur im Voraus und warnt, wenn Sie sich außerhalb der unterstützten Matrix befinden, bevor Änderungen vorgenommen werden.
    - Interaktive Eingabeaufforderungen verwenden eine Inline-TUI via [gum](https://github.com/charmbracelet/gum) — Pfeiltastenmenüs mit `❯`-Cursor und maskierte Passwortfelder. Beim ersten interaktiven Lauf lädt das Skript das offizielle `gum`-Binary aus der [GitHub-Release](https://github.com/charmbracelet/gum/releases) herunter (SHA256-gepinnt, optionale cosign-Signaturprüfung, sofern cosign installiert ist), führt es aus einem Temp-Verzeichnis aus und entfernt das Temp-Verzeichnis beim Beenden — **es wird kein Systempaket installiert, keine apt/dnf-Quelle hinzugefügt und kein Binary auf dem System hinterlassen**. Kann gum nicht bezogen werden, verwendet der Installer ein bereits vorhandenes `whiptail`; ist auch das nicht verfügbar, fällt er auf einfache Texteingaben zurück.
    - Zwei Flags steuern die TUI: `--no-tui` (oder `BW_INSTALL_TUI=no`) überspringt alle TUI-Ebenen und verwendet einfache Texteingaben; `--tui` erfordert eine funktionierende TUI und bricht ab, wenn gum nicht abgerufen werden kann und kein vorhandenes whiptail verfügbar ist.
    - Wenn der Installer per Pipe gestartet wird (`curl … | bash`) oder stdin kein TTY ist, beendet er sich mit einer klaren Fehlermeldung, anstatt jede Vorgabe stillschweigend zu übernehmen. Verwenden Sie `--yes` zusammen mit den passenden `--*`-Flags / `*_INPUT`-Umgebungsvariablen für nicht-interaktive Installationen.
    - Der interaktive Ablauf lässt Sie das Installationsprofil auswählen (Full Stack, Manager, Worker usw.); im Manager-Modus wird der interne API-Listener auf `0.0.0.0` gebunden, der Setup-Assistent deaktiviert und nach der freizuschaltenden IP gefragt (in nicht-interaktiven Läufen per `--manager-ip` übergeben), während der Worker-Modus die Manager-IP(s) für seine Whitelist erzwingt.
    - Manager-Installationen können weiterhin entscheiden, ob der Web-UI-Dienst gestartet werden soll, obwohl der Assistent deaktiviert bleibt.
    - Die Zusammenfassung zeigt an, ob der FastAPI-Dienst gestartet wird. Wo der Scheduler läuft, der über ihn arbeitet, ist das immer der Fall, außer Sie geben `--no-api` an, um eine API auf einem anderen Host zu verwenden.
    - CrowdSec wird interaktiv nur bei Full-Stack-Installationen abgefragt. Auf der CLI sind `--crowdsec` und `--crowdsec-appsec` für Full Stack und Manager gültig; Worker-, Scheduler-only-, UI-only- und API-only-Modi lehnen sie ab.

    Weitere Installationsmethoden (Paketmanager, Installationstypen, nicht-interaktive Flags, CrowdSec-Integration usw.) finden Sie unter [Linux-Integration](integrations.md#linux).

=== "Docker"

    Hier ist die vollständige Docker-Compose-Datei, die Sie verwenden können; bitte beachten Sie, dass wir später den Webdienst mit dem `bw-services`-Netzwerk verbinden werden:

    ```yaml
    x-bw-env: &bw-env
      # Ein Anker vermeidet die Wiederholung derselben Einstellungen für jeden Dienst
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Ihr eigenes Geheimnis, niemals ein gemeinsamer Wert: vor dem Start des Stacks export BW_API_TOKEN="$(openssl rand -hex 32)" ausführen
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Ein stärkeres Passwort für die Datenbank setzen

    services:
      bunkerweb:
        # This is the name that will be used to identify the instance in the Scheduler
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Für QUIC / HTTP3-Unterstützung
        environment:
          <<: *bw-env # Wir verwenden den Anker, um die Wiederholung derselben Einstellungen für alle Dienste zu vermeiden
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Stellen Sie sicher, dass Sie den richtigen IP-Bereich festlegen, damit der Scheduler die Konfiguration an die Instanz senden kann
        volumes:
          - bw-instance-data:/data # Erkennt verlorene Zugangsdaten nach der Instanzregistrierung; siehe Instanzen in der Web-UI-Dokumentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Stellen Sie sicher, dass Sie den richtigen Instanznamen festlegen
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Stellen Sie sicher, dass Sie den richtigen IP-Bereich festlegen, damit der Scheduler die Konfiguration an die Instanz senden kann
          SERVER_NAME: ""
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Ändern Sie dies bei Bedarf
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Dies wird verwendet, um den Cache und andere Daten wie die Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-env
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
          # Über Neuerstellungen hinweg behalten und samt Backups als Geheimnis behandeln.
          - bw-worker-storage:/data
        environment:
          <<: *bw-env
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

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-env
        volumes:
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

      redis: # Redis-Dienst für die Persistenz von Berichten/Sperren/Statistiken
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
      bw-storage:
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
      bw-instance-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Stellen Sie sicher, dass Sie den richtigen IP-Bereich festlegen, damit der Scheduler die Konfiguration an die Instanz senden kann
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

    !!! info "Das Volume `bw-ui-data` ist nicht optional"
        Es enthält die Schlüssel, die gespeicherte TOTP-Geheimnisse entschlüsseln. Ohne es ist die 2FA beim nächsten Neuerstellen des Containers verloren — siehe [2FA ist nach dem Neuerstellen des Containers verloren](web-ui.md).

    !!! warning "Eigenes API-Token festlegen"
        `API_TOKEN` ist das Geheimnis, mit dem sich jede Komponente an der API authentifiziert. Das Beispiel liefert keines mit: `BW_API_TOKEN` ist Pflicht, daher startet Compose den Stack erst, wenn Sie Ihren eigenen Zufallswert exportiert haben, zum Beispiel `export BW_API_TOKEN="$(openssl rand -hex 32)"`. Halten Sie ihn aus der Versionsverwaltung heraus (Compose liest ihn auch aus einer `.env`-Datei neben der Compose-Datei).

    !!! warning "Das Volume `bw-worker-storage` behalten und als Geheimnis behandeln"
        Für jede Instanz hält der Worker eine Wiederherstellungskopie der zuletzt von dieser Instanz akzeptierten Konfiguration und spielt sie zurück, wenn die Instanz einen Reload ablehnt oder ein Push auf halbem Weg scheitert. Die Kopien enthalten die Einstellungen jedes Dienstes, einschließlich privater Schlüssel. Behalten Sie das Volume über Neuerstellungen hinweg, und behandeln Sie es samt seinen Backups als Geheimnis.

        **Wann ein Neustart nicht sicher ist.** NGINX liefert seine zuletzt akzeptierte Konfiguration weiter aus dem Speicher aus, aber auf der Platte der Instanz können Dateien liegen, die sie nie akzeptiert hat, und ein Neustart mit dem Standardwert von `KEEP_CONFIG_ON_RESTART` lädt, was auf der Platte liegt. Das ist der Fall nach:

        - einem abgelehnten Reload einer Instanz, für die der Worker keine Wiederherstellungskopie hält (Erstinstallation, verlorenes oder leer neu angelegtes Worker-Volume oder erster Lauf nach einem Upgrade von einem Build, der keine anlegte): Es wird nichts zurückgespielt. Der Worker protokolliert vor dem Push `This worker holds no recovery copy of <instance>`;
        - einem Push, der unterwegs fehlschlug, während das Zurückspielen die Instanz nicht erreichen konnte: `Left with an incomplete tree after the failed push: <instance>`;
        - einem Zurückspielen nach einem abgelehnten Reload, das selbst fehlschlug: `Failover restore failed for <instance>; marking them as failover`;
        - einem Worker, der mitten in einem Push beendet wurde (Speichermangel, ein Container-Stopp über die Schonfrist hinaus): Er kann nichts zurückspielen und den Fehler nicht protokollieren, sodass die bereits erreichten Instanzen die halb gepushten Dateien behalten, bis der nächste Push-Lauf die Änderung ausliefert oder sie wiederherstellt;
        - einem von einem Job gestarteten Cache-Push (zum Beispiel einer Zertifikatserneuerung), dessen Reload auf einer Instanz abgelehnt oder nie bestätigt wurde. Die Platte der Instanz ist nur dann wieder beim zuletzt akzeptierten Cache, wenn der Worker `Put the last accepted cache back on <instance>: its reload was not confirmed` protokolliert hat. Hat er stattdessen eine Fehlerzeile protokolliert, etwa `Could not put the last accepted cache back on <instance>` oder `<instance> reads this worker's own cache directory` (das Zurückspielen erfolgt nie auf eine Instanz auf dem eigenen Host des Workers, wie bei All-in-One oder Linux, und nie auf eine Instanz, deren Namen der Worker nicht auflösen kann), liegt der abgelehnte Cache weiter auf der Platte dieser Instanz, und ein Neustart lädt ihn. Dasselbe gilt, wenn der Worker keine Wiederherstellungskopie der Instanz hält, wenn die Kopie keinen Cache enthält oder wenn das Zurückspielen einen Fehler ausgelöst hat: Jeder Fall protokolliert seine eigene Zeile, und der abgelehnte Cache bleibt bis zum nächsten Push. Dasselbe gilt für jede Instanz, die hinter `their disk holds a cache no reload confirmed` genannt wird; der Worker protokolliert das, wenn er nach dem Senden des Caches seine Reload-Sperre verliert: Es wurde kein Reload angefordert.

        In jedem dieser Fälle schlägt der Lauf fehl (oder endet nie), die Änderung wird nicht quittiert und bleibt ausstehend, und die Instanz kann auf der Instanzseite als Failover erscheinen. Diese Markierung verschwindet, sobald die Instanz einen Health-Check beantwortet; verlassen Sie sich auf die Logzeilen, nicht auf die Markierung.

        **Was zu tun ist.** Starten Sie diese Instanz noch nicht neu. Speichern Sie erneut und warten Sie im Worker-Log auf `Push and reload completed successfully` (oder `Push completed successfully, applied without a reload`): Die Platte der Instanz enthält dann genau das, was sie akzeptiert hat, und erst danach ist ein Neustart sicher. Der Worker baut seine Wiederherstellungskopie in einem eigenen Schritt, der nach dieser Zeile läuft und fehlschlagen kann. Zeigt das Worker-Log direkt danach `Could not keep the confirmed state`, war das Speichern erfolgreich und ein Neustart bleibt sicher, der Worker hält aber keine Wiederherstellungskopie für diese Instanz: Der nächste abgelehnte Reload hat nichts zurückzuspielen (der erste Fall oben), bis ein späteres Speichern ohne diese Warnung endet.

        **BunkerWeb stellt fehlende Kopien selbst wieder her.** Eine fehlgeschlagene oder nicht bestätigte Auslieferung kann Instanzen ohne nutzbare Wiederherstellungskopie zurücklassen. Der Worker fordert dann einen vollständigen Push an: 1 Minute später, danach nach weiteren 5 und weiteren 15 Minuten, bis die Kopien wieder nutzbar sind. Stellen drei Versuche sie nicht wieder her, protokolliert er `stays without a recovery copy`, und ein abgelehnter Reload hat auf diesen Instanzen nichts zurückzuspielen, bis ein Push gelingt. Während ein Push läuft, lehnt eine Instanz einen über ihre API gesendeten Reload ab (siehe unten); laden Sie sie währenddessen auch nicht auf anderem Weg neu (`systemctl reload bunkerweb`, ein `HUP` an den Container).

        **Auf der Instanz aufbewahrte Sicherung.** Meldet der Fehler eines Push `swap failed and the restore failed too`, behält die Instanz höchstens zwei Kopien je Ziel: `/var/tmp/bunkerweb/backup_<name>.first` (die älteste) und `/var/tmp/bunkerweb/backup_<name>.last` (die neueste). Kopieren Sie, was Sie brauchen, und löschen Sie sie danach: Sie können private Schlüssel enthalten. Meldet der Fehler `until a push succeeds` oder das Log der Instanz `an earlier push to <path> never finished` (ein NGINX-Worker wurde mitten in einem Push beendet), liegt der Inhalt von vor diesem Push in `/var/tmp/bunkerweb/backup_<name>.unfinished`. Der nächste erfolgreiche Push in diesen Ordner entfernt ihn; kopieren Sie ihn vorher, wenn Sie ihn brauchen. Auch er kann private Schlüssel enthalten.

        **Reload während eines Push abgelehnt.** Von der ersten Datei eines Push bis zu dem Reload, mit dem dieser Push sie lädt, lehnt eine Instanz andere Reloads ab, und die API antwortet mit `409` und `a configuration push is running, try again`. Mit der Konfiguration ist alles in Ordnung: Senden Sie die Anfrage nach dem Push erneut. Wurde der Worker während des Push beendet oder vom Netz getrennt, nimmt die Instanz 5 Minuten nach der letzten empfangenen Datei wieder Reloads an.

=== "Docker Autoconf"

    Hier ist die vollständige Docker-Compose-Datei, die Sie verwenden können; bitte beachten Sie, dass wir später den Webdienst mit dem `bw-services`-Netzwerk verbinden werden:

    ```yaml
    x-ui-env: &bw-ui-env
      # We anchor the environment variables to avoid duplication
      AUTOCONF_MODE: "yes"
      API_URL: "http://bw-api:8888"
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Ihr eigenes Geheimnis, niemals ein gemeinsamer Wert: vor dem Start des Stacks export BW_API_TOKEN="$(openssl rand -hex 32)" ausführen
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Ein stärkeres Passwort für die Datenbank setzen

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Für QUIC / HTTP3-Unterstützung
        labels:
          - "bunkerweb.INSTANCE=yes" # Wir setzen das Instanz-Label, damit die Autoconf die Instanz erkennen kann
        environment:
          <<: *bw-ui-env
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
        volumes:
          - bw-instance-data:/data # Erkennt verlorene Zugangsdaten nach der Instanzregistrierung; siehe Instanzen in der Web-UI-Dokumentation
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: ""
          SERVER_NAME: ""
          API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Ändern Sie dies bei Bedarf
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Dies wird verwendet, um den Cache und andere Daten wie die Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
        depends_on:
          - bw-docker
        environment:
          <<: *bw-ui-env
          DOCKER_HOST: "tcp://bw-docker:2375"
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-docker
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        restart: "unless-stopped"
        environment:
          <<: *bw-ui-env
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
          # Über Neuerstellungen hinweg behalten und samt Backups als Geheimnis behandeln.
          - bw-worker-storage:/data
        environment:
          <<: *bw-ui-env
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

      bw-docker:
        image: tecnativa/docker-socket-proxy:nightly
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro
        environment:
          CONTAINERS: "1"
          LOG_LEVEL: "warning"
        networks:
          - bw-docker

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.7.0-alpha
        environment:
          <<: *bw-ui-env
          TOTP_ENCRYPTION_KEYS: "mysecret" # Denken Sie daran, einen stärkeren geheimen Schlüssel festzulegen (siehe Abschnitt Voraussetzungen)
        volumes:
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

      redis: # Redis-Dienst für die Persistenz von Berichten/Sperren/Statistiken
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
      bw-storage:
      bw-worker-storage:
      bw-jobs-broker-data:
      redis-data:
      bw-ui-data:
      bw-instance-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
      bw-docker:
        name: bw-docker
      bw-db:
        name: bw-db
    ```

    !!! warning "Eigenes API-Token festlegen und das Worker-Volume behalten"
        Wie im Docker-Tab exportieren Sie vor dem Start des Stacks Ihr eigenes `BW_API_TOKEN` (`export BW_API_TOKEN="$(openssl rand -hex 32)"`) und behalten das Volume `bw-worker-storage` über Neuerstellungen hinweg: Es enthält die Wiederherstellungskopie jeder Instanz, einschließlich privater Schlüssel, behandeln Sie es also samt seinen Backups als Geheimnis. Die Einschränkung, die gilt, wenn ein Worker keine Wiederherstellungskopie hat, steht unter dem Docker-Tab.

=== "Kubernetes"

    Die empfohlene Methode zur Installation von Kubernetes ist die Verwendung des Helm-Charts, das unter `https://repo.bunkerweb.io/charts` verfügbar ist:

    ```shell
    helm repo add bunkerweb https://repo.bunkerweb.io/charts
    ```

    Sie können dann das `bunkerweb`-Helm-Chart aus diesem Repository verwenden:

    ```shell
    helm install mybw bunkerweb/bunkerweb --namespace bunkerweb --create-namespace
    ```

    Nach der Installation können Sie die IP-Adresse des `LoadBalancer` abrufen, um Ihre Domains einzurichten:

    ```shell
    kubectl -n bunkerweb get svc mybw-bunkerweb-external -o=jsonpath='{.status.loadBalancer.ingress[0].ip}'
    ```

=== "Swarm"

    Docker Swarm wird in 1.7 wieder unterstützt. Der Referenzstack – mit den API-, Worker- und Job-Broker-Diensten, die ein Swarm-Deployment benötigt, sowie den Node-Labeling-, `mode: global`- und `mode: host`-Anforderungen, die nur Swarm hat – befindet sich im [Swarm-Integrationsabschnitt](integrations.md#swarm), nicht hier: Er passt nicht in den kurzen Rahmen dieser Schnellstartseite, und ihn an zwei Stellen zu duplizieren würde beide auseinanderdriften lassen. Deployen Sie ihn mit `docker stack deploy`, nicht mit `docker compose up`.

## Den Einrichtungsassistenten abschließen {#complete-the-setup-wizard}

!!! tip "Zugriff auf den Einrichtungsassistenten"

    Sie können auf den Einrichtungsassistenten zugreifen, indem Sie die URI `https://ihre-fqdn-oder-ip-adresse/setup` Ihres Servers aufrufen.

### Ein Administratorkonto erstellen

Sie sollten eine Einrichtungsseite wie diese sehen:
<figure markdown>
  ![Einrichtungsassistent Startseite](assets/img/ui-wizard-step1.png){ align=center }
  <figcaption>Einrichtungsassistent Startseite</figcaption>
</figure>

Sobald Sie auf der Einrichtungsseite sind, können Sie den **Administrator-Benutzernamen, die E-Mail-Adresse und das Passwort** eingeben und auf die Schaltfläche "Weiter" klicken.

### Den Reverse-Proxy, HTTPS und andere erweiterte Einstellungen konfigurieren

=== "Grundlegende Einrichtung"

    Im nächsten Schritt werden Sie aufgefordert, den **Servernamen** (Domain/FQDN) einzugeben, den die Web-UI verwenden wird.

    Sie können auch [Let's Encrypt](features.md#lets-encrypt) aktivieren.

    <figure markdown>
      ![Einrichtungsassistent Schritt 2](assets/img/ui-wizard-step2.png){ align=center }
      <figcaption>Einrichtungsassistent Schritt 2</figcaption>
    </figure>

=== "Erweiterte Einrichtung"

    Im nächsten Schritt werden Sie aufgefordert, den **Servernamen** (Domain/FQDN) einzugeben, den die Web-UI verwenden wird.

    Sie können auch [Let's Encrypt](features.md#lets-encrypt) aktivieren.

    Wenn Sie den Abschnitt **Erweitert** erweitern, können Sie auch die folgenden Optionen konfigurieren:

    * **Reverse-Proxy**: Passen Sie die Reverse-Proxy-Einstellungen für Ihre Administratoroberfläche an (z. B. wenn Sie einen Pfad verwenden möchten).
    * [**Echte IP**](features.md#real-ip): Konfigurieren Sie die Einstellungen für die echte IP, um die IP-Adresse des Clients korrekt zu identifizieren (z. B. wenn Sie sich hinter einem Load Balancer oder einem CDN befinden).
    * [**Benutzerdefiniertes Zertifikat**](features.md#custom-ssl-certificate): Laden Sie ein benutzerdefiniertes TLS-Zertifikat hoch, wenn Sie Let's Encrypt nicht verwenden möchten.

    <figure markdown>
      ![Einrichtungsassistent Schritt 2](assets/img/ui-wizard-step2-advanced.png){ align=center }
      <figcaption>Einrichtungsassistent Schritt 2 (erweitert)</figcaption>
    </figure>

### PRO-Aktivierung

Wenn Sie eine PRO-Lizenz haben, können Sie sie aktivieren, indem Sie Ihren Lizenzschlüssel im Schritt **Auf PRO upgraden** eingeben. Dadurch werden die PRO-Funktionen von BunkerWeb aktiviert.

<figure markdown>
  ![Einrichtungsassistent PRO-Schritt](assets/img/ui-wizard-step3.png){ align=center }
  <figcaption>Einrichtungsassistent PRO-Schritt</figcaption>
</figure>

### Übersicht über Ihre Einstellungen

Der letzte Schritt gibt Ihnen einen Überblick über die von Ihnen eingegebenen Einstellungen. Sie können auf die Schaltfläche **Einrichtung abschließen** klicken, um die Einrichtung abzuschließen.

<figure markdown>
  ![Einrichtungsassistent letzter Schritt](assets/img/ui-wizard-step4.png){ align=center }
  <figcaption>Einrichtungsassistent letzter Schritt</figcaption>
</figure>

## Zugriff auf die Weboberfläche

Sie können nun auf die Weboberfläche zugreifen, indem Sie die im vorherigen Schritt konfigurierte Domain und die URI aufrufen, falls Sie sie geändert haben (Standard ist `https://ihre-domain/`).

<figure markdown>
  ![Weboberfläche Anmeldeseite](assets/img/ui-login.png){ align=center }
  <figcaption>Weboberfläche Anmeldeseite</figcaption>
</figure>

Sie können sich nun mit dem während des Einrichtungsassistenten erstellten Administratorkonto anmelden.

<figure markdown>
  ![Weboberfläche Startseite](assets/img/ui-home.png){ align=center }
  <figcaption>Weboberfläche Startseite</figcaption>
</figure>

## Erstellen eines neuen Dienstes

=== "Web-UI"

    Sie können einen neuen Dienst erstellen, indem Sie zum Abschnitt **Dienste** der Weboberfläche navigieren und auf die Schaltfläche **Neuer Dienst** klicken.

    Die Schaltfläche öffnet eine Seite mit vier Schritten:

    1. **Dienst**: Füllen Sie das Feld **Servername** aus (eine oder mehrere Domains, durch Leerzeichen getrennt; die erste gibt dem Dienst seinen Namen). Sie können auch einen vorhandenen **Upstream** wählen, an den Anfragen unter `/` weitergeleitet werden (legen Sie ihn zuerst unter **Konfigurieren → Upstreams** an), sowie **Weiterleitungen**.
    2. **Vorlagen**: Klicken Sie für jede anzuwendende Vorlage auf **Ebene hinzufügen**, oder lassen Sie die Liste leer.
    3. **Zertifikat**: Wählen Sie **Vorhandenes**, **Automatisch** (Let's Encrypt oder ZeroSSL), **Hochladen** oder **Keines**.
    4. **Prüfen**: Prüfen Sie den Dienst und klicken Sie dann auf **Entwurf erstellen**.

    Der neue Entwurf öffnet sich auf seiner Dienstseite. Wenn Sie keinen Upstream gewählt haben, legen Sie in einem der folgenden Modi fest, wohin die Anfragen gehen. Klicken Sie anschließend auf **Online schalten** und bestätigen Sie.

    !!! tip "Entwurfsdienst"

        Ein neuer Dienst wird immer als Entwurf erstellt: Er erhält keinen Datenverkehr, bis Sie ihn online schalten, Sie können also später darauf zurückkommen. **In den Entwurfsstatus versetzen** auf der Dienstseite nimmt ihn wieder offline.

    !!! info "Der fest verankerte Eintrag `Standardserver`"

        Mit `MULTISITE=yes` ist die erste Zeile der Liste keiner Ihrer Dienste: Es ist der reservierte **Standardserver**, der Anfragen beantwortet, die zu keinem konfigurierten Dienst passen. Öffnen Sie ihn, um Zertifikat, TLS, Header und Fehlerseiten festzulegen, die er verwendet. Er bietet weder Löschen noch Klonen noch Entwurf — siehe [Den Standardserver konfigurieren](features.md#miscellaneous). Mit `MULTISITE=no` existiert diese Zeile nicht, und die Liste beginnt mit Ihren eigenen Diensten.

    === "Einfacher Modus"

        Dieser Modus zeigt die Schritte der Vorlagen des Dienstes nacheinander. Er ist verfügbar, wenn eine Vorlage des Dienstes Schritte hat.

        <figure markdown>
          ![Weboberfläche Dienst erstellen einfach](assets/img/ui-create-service-easy.png){ align=center }
          <figcaption>Weboberfläche Dienst erstellen einfach</figcaption>
        </figure>

        * Füllen Sie die Felder aus und wechseln Sie mit den Schaltflächen **Weiter** und **Zurück** zwischen den Schritten.
        * Wenn Sie fertig sind, klicken Sie auf die Schaltfläche **Speichern und übernehmen**, um die Konfiguration zu speichern.

    === "Modus Verfassen"

        Dieser Modus, der Standardmodus, listet die Plugins auf, damit Sie sie ein- oder ausschalten können.

        <figure markdown>
          ![Weboberfläche Dienst erstellen verfassen](assets/img/ui-create-service-advanced.png){ align=center }
          <figcaption>Weboberfläche Dienst erstellen verfassen</figcaption>
        </figure>

        * Um die Einstellungen eines Plugins zu öffnen, klicken Sie auf den Pfeil am Ende seiner Zeile. Das Plugin **Reverse-Proxy** legt zum Beispiel das Backend Ihrer Anwendung fest.
        * Jede Einstellung enthält eine kleine Information, die Ihnen hilft zu verstehen, was sie bewirkt.
        * Wenn Sie fertig sind, klicken Sie auf die Schaltfläche **Speichern und übernehmen**, um die Konfiguration zu speichern.

    === "Rohmodus"

        In diesem Modus können Sie die Konfiguration direkt eingeben, als ob Sie die Datei `variables.env` bearbeiten würden.

        <figure markdown>
          ![Weboberfläche Dienst erstellen ROH](assets/img/ui-create-service-raw.png){ align=center }
          <figcaption>Weboberfläche Dienst erstellen ROH</figcaption>
        </figure>

        * Wenn Sie mit der Konfiguration des Dienstes fertig sind, klicken Sie auf die Schaltfläche **Speichern**, um die Konfiguration zu speichern.

    🚀 Sobald der Dienst online und die Konfiguration angewendet ist, stellt BunkerWeb ihn bereit.

    <figure markdown>
      ![Weboberfläche Diensteseite](assets/img/ui-services.png){ align=center }
      <figcaption>Weboberfläche Diensteseite</figcaption>
    </figure>

    Wenn Sie den Dienst bearbeiten möchten, können Sie auf den Dienstnamen oder auf die Schaltfläche **Dienst konfigurieren** seiner Zeile klicken.

=== "All-in-one"

    Bei Verwendung des All-in-One-Images werden neue Dienste durch Hinzufügen von Umgebungsvariablen zum `docker run`-Befehl für den `bunkerweb-aio`-Container konfiguriert. Wenn der Container bereits läuft, müssen Sie ihn stoppen und entfernen und dann mit den aktualisierten Umgebungsvariablen erneut ausführen.

    Angenommen, Sie möchten eine Anwendung `myapp` schützen (die in einem anderen Container läuft und von BunkerWeb als `http://myapp:8080` erreichbar ist) und sie unter `www.example.com` verfügbar machen. Sie würden die folgenden Umgebungsvariablen in Ihrem `docker run`-Befehl hinzufügen oder ändern:

    ```shell
    # Zuerst den vorhandenen Container stoppen und entfernen, falls er läuft:
    # docker stop bunkerweb-aio
    # docker rm bunkerweb-aio

    # Dann den bunkerweb-aio-Container mit zusätzlichen/aktualisierten Umgebungsvariablen erneut ausführen:
    docker run -d \
      --name bunkerweb-aio \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
      # --- Fügen Sie diese Umgebungsvariablen für Ihren neuen Dienst hinzu/ändern Sie sie ---
      -e MULTISITE=yes \
      -e SERVER_NAME="www.example.com" \
      -e "www.example.com_USE_REVERSE_PROXY=yes" \
      -e "www.example.com_REVERSE_PROXY_HOST=http://myapp:8080" \
      -e "www.example.com_REVERSE_PROXY_URL=/" \
      # --- Fügen Sie alle anderen vorhandenen Umgebungsvariablen für UI, Redis, CrowdSec usw. hinzu ---
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Ihr Anwendungscontainer (`myapp`) und der `bunkerweb-aio`-Container müssen sich im selben Docker-Netzwerk befinden, damit BunkerWeb ihn über den Hostnamen `myapp` erreichen kann.

    **Beispiel für die Netzwerkeinrichtung:**
    ```shell
    # 1. Erstellen Sie ein benutzerdefiniertes Docker-Netzwerk (falls noch nicht geschehen):
    docker network create my-app-network

    # 2. Führen Sie Ihren Anwendungscontainer in diesem Netzwerk aus:
    docker run -d --name myapp --network my-app-network your-app-image

    # 3. Fügen Sie --network my-app-network zum docker run-Befehl von bunkerweb-aio hinzu:
    docker run -d \
      --name bunkerweb-aio \
      --network my-app-network \
      -v bw-storage:/data \
      -p 80:8080/tcp \
      -p 443:8443/tcp \
      -p 443:8443/udp \
    #   ... (alle anderen relevanten Umgebungsvariablen wie im Hauptbeispiel oben gezeigt) ...
      bunkerity/bunkerweb-all-in-one:1.7.0-alpha
    ```

    Stellen Sie sicher, dass Sie `myapp` durch den tatsächlichen Namen oder die IP Ihres Anwendungscontainers und `http://myapp:8080` durch dessen korrekte Adresse und Port ersetzen.

=== "Linux variables.env-Datei"

    Wir gehen davon aus, dass Sie die [Grundlegende Einrichtung](#__tabbed_1_2) befolgt haben und dass die Linux-Integration auf Ihrer Maschine läuft.

    Sie können einen neuen Dienst erstellen, indem Sie die Datei `variables.env` im Verzeichnis `/etc/bunkerweb/` bearbeiten.

    ```shell
    nano /etc/bunkerweb/variables.env
    ```

    Sie können dann die folgende Konfiguration hinzufügen:

    ```shell
    SERVER_NAME=www.example.com
    MULTISITE=yes
    www.example.com_USE_REVERSE_PROXY=yes
    www.example.com_REVERSE_PROXY_URL=/
    www.example.com_REVERSE_PROXY_HOST=http://myapp:8080
    ```

    Sie können dann den `bunkerweb-scheduler`-Dienst neu laden, um die Änderungen zu übernehmen.

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

=== "Docker"

    Wir gehen davon aus, dass Sie die [Grundlegende Einrichtung](#__tabbed_1_3) befolgt haben und dass die Docker-Integration auf Ihrer Maschine läuft.

    Sie müssen ein Netzwerk namens `bw-services` haben, damit Sie Ihre bestehende Anwendung verbinden und BunkerWeb konfigurieren können:

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Danach können Sie den Dienst manuell in der im vorherigen Schritt erstellten Docker-Compose-Datei hinzufügen:

    ```yaml
    ...

    services:
      ...
      bw-scheduler:
        ...
        environment:
          ...
          SERVER_NAME: "www.example.com" # Bei Verwendung der Docker-Integration können Sie die Konfiguration direkt im Scheduler festlegen. Stellen Sie sicher, dass Sie den richtigen Domainnamen festlegen
          MULTISITE: "yes" # Aktivieren Sie den Multisite-Modus, damit Sie mehrere Dienste hinzufügen können
          www.example.com_USE_REVERSE_PROXY: "yes"
          www.example.com_REVERSE_PROXY_URL: "/"
          www.example.com_REVERSE_PROXY_HOST: "http://myapp:8080"
          ...
    ```

    Sie können dann den `bw-scheduler`-Dienst neu starten, um die Änderungen zu übernehmen.

    ```shell
    docker compose down bw-scheduler && docker compose up -d bw-scheduler
    ```

=== "Docker Autoconf-Labels"

    Wir gehen davon aus, dass Sie die [Grundlegende Einrichtung](#__tabbed_1_4) befolgt haben und dass die Docker-Autoconf-Integration auf Ihrer Maschine läuft.

    Sie müssen ein Netzwerk namens `bw-services` haben, damit Sie Ihre bestehende Anwendung verbinden und BunkerWeb mit Labels konfigurieren können:

    ```yaml
    services:
      myapp:
          image: bunkerity/bunkerweb-hello:v1.0
          networks:
            - bw-services
          labels:
            - "bunkerweb.SERVER_NAME=www.example.com"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_URL=/"
            - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

    Dadurch wird automatisch ein neuer Dienst mit den bereitgestellten Labels als Konfiguration erstellt.

=== "Kubernetes-Annotationen"

    Wir gehen davon aus, dass Sie die [Grundlegende Einrichtung](#__tabbed_1_5) befolgt haben und dass der Kubernetes-Stack auf Ihrem Cluster läuft.

    Nehmen wir an, Sie haben ein typisches Deployment mit einem Service, um auf die Webanwendung aus dem Cluster zuzugreifen:

    ```yaml
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app
      labels:
        app: app
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app
      template:
        metadata:
          labels:
            app: app
        spec:
          containers:
          - name: app
            image: bunkerity/bunkerweb-hello:v1.0
            ports:
            - containerPort: 8080
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app
    spec:
      selector:
        app: app
      ports:
        - protocol: TCP
          port: 80
          targetPort: 8080
    ```

    Hier ist die entsprechende Ingress-Definition, um die Webanwendung bereitzustellen und zu schützen:

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: ingress
      annotations:
        bunkerweb.io/DUMMY_SETTING: "value"
    spec:
      rules:
        - host: www.example.com
          http:
            paths:
              - path: /
                pathType: Prefix
                backend:
                  service:
                  name: svc-app
                  port:
                    number: 80
    ```

=== "Swarm-Labels"

    Wir gehen davon aus, dass Sie die [Grundlegende Einrichtung](#__tabbed_1_5) befolgt haben und dass der Swarm-Stack auf Ihrem Cluster läuft und mit einem Netzwerk namens `bw-services` verbunden ist, sodass Sie Ihre bestehende Anwendung verbinden und BunkerWeb mit Labels konfigurieren können:

    ```yaml
    services:
      myapp:
        image: bunkerity/bunkerweb-hello:v1.0
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
          - "bunkerweb.SERVER_NAME=www.example.com"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_URL=/"
          - "bunkerweb.REVERSE_PROXY_HOST=http://myapp:8080"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## Weiterführende Informationen

Herzlichen Glückwunsch! Sie haben gerade BunkerWeb installiert und Ihren ersten Webdienst gesichert. Bitte beachten Sie, dass BunkerWeb viel mehr bietet, sowohl in Bezug auf die Sicherheit als auch in Bezug auf die Integration mit anderen Systemen und Lösungen. Hier ist eine Liste von Ressourcen und Aktionen, die Ihnen helfen können, Ihr Wissen über die Lösung weiter zu vertiefen:

- Treten Sie der Bunker-Community bei: [Discord](https://discord.com/invite/fTf46FmtyD), [LinkedIn](https://www.linkedin.com/company/bunkerity/), [GitHub](https://github.com/bunkerity), [X (ehemals Twitter)](https://x.com/bunkerity)
- Schauen Sie sich den [offiziellen Blog](https://www.bunkerweb.io/blog?utm_campaign=self&utm_source=doc) an
- Erkunden Sie [fortgeschrittene Anwendungsfälle](advanced.md) in der Dokumentation
- [Nehmen Sie Kontakt mit uns auf](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc), um die Bedürfnisse Ihrer Organisation zu besprechen
