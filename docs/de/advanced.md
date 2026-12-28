# Fortgeschrittene Nutzungen

Viele Beispiele für reale Anwendungsfälle sind im Ordner [examples](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples) des GitHub-Repositorys verfügbar.

Wir stellen auch zahlreiche Boilerplates zur Verfügung, wie z. B. YAML-Dateien für verschiedene Integrationen und Datenbanktypen. Diese sind im Ordner [misc/integrations](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/misc/integrations) verfügbar.

Dieser Abschnitt konzentriert sich nur auf fortgeschrittene Nutzungen und Sicherheits-Tuning. Informationen zu allen verfügbaren Einstellungen finden Sie im [Features-Abschnitt](features.md) der Dokumentation.

!!! tip "Testen"
    Um schnelle Tests durchzuführen, wenn der Multisite-Modus aktiviert ist (und wenn Sie nicht die richtigen DNS-Einträge für die Domains eingerichtet haben), können Sie `curl` mit dem HTTP-Host-Header Ihrer Wahl verwenden:
    ```shell
    curl -H "Host: app1.example.com" http://ip-oder-fqdn-des-servers
    ```

    Wenn Sie HTTPS verwenden, müssen Sie mit SNI spielen:
    ```shell
    curl -H "Host: app1.example.com" --resolve example.com:443:ip-des-servers https://example.com
    ```

## Hinter einem Load Balancer oder Reverse Proxy {#behind-load-balancer-or-reverse-proxy}

!!! info "Echte IP"

    Wenn BunkerWeb selbst hinter einem Load Balancer oder einem Reverse Proxy steht, müssen Sie es so konfigurieren, dass es die echte IP-Adresse der Clients erhält. **Wenn Sie dies nicht tun, werden die Sicherheitsfunktionen die IP-Adresse des Load Balancers oder Reverse Proxys anstelle der des Clients blockieren**.

BunkerWeb unterstützt tatsächlich zwei Methoden, um die echte IP-Adresse des Clients abzurufen:

- Verwendung des `PROXY-Protokolls`
- Verwendung eines HTTP-Headers wie `X-Forwarded-For`

Die folgenden Einstellungen können verwendet werden:

- `USE_REAL_IP`: Aktivieren/Deaktivieren des Abrufs der echten IP
- `USE_PROXY_PROTOCOL`: Aktivieren/Deaktivieren der Unterstützung des PROXY-Protokolls.
- `REAL_IP_FROM`: Liste der vertrauenswürdigen IP-/Netzwerkadressen, die uns die "echte IP" senden dürfen
- `REAL_IP_HEADER`: Der HTTP-Header, der die echte IP enthält, oder der spezielle Wert `proxy_protocol` bei Verwendung des PROXY-Protokolls

Weitere Einstellungen zur echten IP finden Sie im [Features-Abschnitt](features.md#real-ip) der Dokumentation.

=== "HTTP-Header"

    Wir gehen von Folgendem bezüglich der Load Balancer oder Reverse Proxys aus (Sie müssen die Einstellungen entsprechend Ihrer Konfiguration anpassen):

    - Sie verwenden den `X-Forwarded-For`-Header, um die echte IP festzulegen
    - Sie haben IPs in den Netzwerken `1.2.3.0/24` und `100.64.0.0/10`

    === "Web-UI"

        Navigieren Sie zur Seite **Globale Einstellungen**, wählen Sie das Plugin **Real IP** und füllen Sie die folgenden Einstellungen aus:

        <figure markdown>![Real IP Einstellungen (Header) mit Web-UI](assets/img/advanced-proxy1.png){ align=center }<figcaption>Real IP Einstellungen (Header) mit Web-UI</figcaption></figure>

        Bitte beachten Sie, dass es empfohlen wird, BunkerWeb neu zu starten, wenn Sie Einstellungen im Zusammenhang mit der echten IP ändern.

    === "Linux"

        Sie müssen die Einstellungen zur Datei `/etc/bunkerweb/variables.env` hinzufügen:

        ```conf
        ...
        USE_REAL_IP=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=X-Forwarded-For
        ...
        ```

        Bitte beachten Sie, dass es empfohlen wird, einen Neustart anstelle eines Neuladens durchzuführen, wenn Sie Einstellungen im Zusammenhang mit der echten IP konfigurieren:

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "All-in-one"

        Sie müssen die Einstellungen zu den Umgebungsvariablen hinzufügen, wenn Sie den All-in-one-Container ausführen:

        ```bash
        docker run -d \
            --name bunkerweb-aio \
            -v bw-storage:/data \
            -e USE_REAL_IP="yes" \
            -e REAL_IP_FROM="1.2.3.0/24 100.64.0.0/10" \
            -e REAL_IP_HEADER="X-Forwarded-For" \
            -p 80:8080/tcp \
            -p 443:8443/tcp \
            -p 443:8443/udp \
            bunkerity/bunkerweb-all-in-one:1.6.21-rc1
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Docker"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl des BunkerWeb- als auch des Scheduler-Containers hinzufügen:

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Docker autoconf"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl des BunkerWeb- als auch des Scheduler-Containers hinzufügen:

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Kubernetes"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl der BunkerWeb- als auch der Scheduler-Pods hinzufügen.

        Hier ist der entsprechende Teil Ihrer `values.yaml`-Datei, den Sie verwenden können:

        ```yaml
        bunkerweb:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "X-Forwarded-For"
        scheduler:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "X-Forwarded-For"
        ```

    === "Swarm"

        !!! warning "Veraltet"
            Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

            **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl der BunkerWeb- als auch der Scheduler-Dienste hinzufügen:

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "X-Forwarded-For"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Dienst bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

=== "Proxy-Protokoll"

    !!! warning "Sorgfältig lesen"

        Verwenden Sie das PROXY-Protokoll nur, wenn Sie sicher sind, dass Ihr Load Balancer oder Reverse Proxy es sendet. **Wenn Sie es aktivieren und es nicht verwendet wird, erhalten Sie Fehler**.

    Wir gehen von Folgendem bezüglich der Load Balancer oder Reverse Proxys aus (Sie müssen die Einstellungen entsprechend Ihrer Konfiguration anpassen):

    - Sie verwenden das `PROXY-Protokoll` v1 oder v2, um die echte IP festzulegen
    - Sie haben IPs in den Netzwerken `1.2.3.0/24` und `100.64.0.0/10`

    === "Web-UI"

        Navigieren Sie zur Seite **Globale Einstellungen**, wählen Sie das Plugin **Real IP** und füllen Sie die folgenden Einstellungen aus:

        <figure markdown>![Real IP Einstellungen (PROXY-Protokoll) mit Web-UI](assets/img/advanced-proxy2.png){ align=center }<figcaption>Real IP Einstellungen (PROXY-Protokoll) mit Web-UI</figcaption></figure>

        Bitte beachten Sie, dass es empfohlen wird, BunkerWeb neu zu starten, wenn Sie Einstellungen im Zusammenhang mit der echten IP ändern.

    === "Linux"

        Sie müssen die Einstellungen zur Datei `/etc/bunkerweb/variables.env` hinzufügen:

        ```conf
        ...
        USE_REAL_IP=yes
        USE_PROXY_PROTOCOL=yes
        REAL_IP_FROM=1.2.3.0/24 100.64.0.0/16
        REAL_IP_HEADER=proxy_protocol
        ...
        ```

        Bitte beachten Sie, dass es empfohlen wird, einen Neustart anstelle eines Neuladens durchzuführen, wenn Sie Einstellungen im Zusammenhang mit Proxy-Protokollen konfigurieren:

        ```shell
        sudo systemctl restart bunkerweb && \
        sudo systemctl restart bunkerweb-scheduler
        ```

    === "All-in-one"

        Sie müssen die Einstellungen zu den Umgebungsvariablen hinzufügen, wenn Sie den All-in-one-Container ausführen:

        ```bash
        docker run -d \
            --name bunkerweb-aio \
            -v bw-storage:/data \
            -e USE_REAL_IP="yes" \
            -e USE_PROXY_PROTOCOL="yes" \
            -e REAL_IP_FROM="1.2.3.0/24 100.64.0.0/10" \
            -e REAL_IP_HEADER="proxy_protocol" \
            -p 80:8080/tcp \
            -p 443:8443/tcp \
            -p 443:8443/udp \
            bunkerity/bunkerweb-all-in-one:1.6.21-rc1
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Docker"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl des BunkerWeb- als auch des Scheduler-Containers hinzufügen:

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Docker autoconf"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl des BunkerWeb- als auch des Scheduler-Containers hinzufügen:

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

    === "Kubernetes"

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl der BunkerWeb- als auch der Scheduler-Pods hinzufügen.

        Hier ist der entsprechende Teil Ihrer `values.yaml`-Datei, den Sie verwenden können:

        ```yaml
        bunkerweb:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: USE_PROXY_PROTOCOL
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "proxy_protocol"
        scheduler:
          extraEnvs:
            - name: USE_REAL_IP
              value: "yes"
            - name: USE_PROXY_PROTOCOL
              value: "yes"
            - name: REAL_IP_FROM
              value: "1.2.3.0/24 100.64.0.0/10"
            - name: REAL_IP_HEADER
              value: "proxy_protocol"
        ```

    === "Swarm"

        !!! warning "Veraltet"
            Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

            **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

        Sie müssen die Einstellungen zu den Umgebungsvariablen sowohl der BunkerWeb- als auch der Scheduler-Dienste hinzufügen.

        ```yaml
        bunkerweb:
          image: bunkerity/bunkerweb:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ...
        bw-scheduler:
          image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
          ...
          environment:
            USE_REAL_IP: "yes"
            USE_PROXY_PROTOCOL: "yes"
            REAL_IP_FROM: "1.2.3.0/24 100.64.0.0/10"
            REAL_IP_HEADER: "proxy_protocol"
          ...
        ```

        Bitte beachten Sie, dass Sie, wenn Ihr Dienst bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen aktualisiert werden.

## Hochverfügbarkeit und Load Balancing

Damit Ihre Anwendungen auch bei einem Serverausfall erreichbar bleiben, können Sie BunkerWeb als **HA-Cluster** bereitstellen. Die Architektur besteht aus einem **Manager** (Scheduler), der die Konfiguration orchestriert, und mehreren **Workern** (BunkerWeb-Instanzen), die den Verkehr verarbeiten.

```mermaid
flowchart LR

  %% ================ Styles =================
  classDef manager     fill:#eef2ff,stroke:#4c1d95,stroke-width:1px,rx:6px,ry:6px;
  classDef component     fill:#f9fafb,stroke:#6b7280,stroke-width:1px,rx:4px,ry:4px;
  classDef lb            fill:#e0f2fe,stroke:#0369a1,stroke-width:1px,rx:6px,ry:6px;
  classDef database fill:#d1fae5,stroke:#059669,stroke-width:1px,rx:4px,ry:4px;
  classDef datastore     fill:#fee2e2,stroke:#b91c1c,stroke-width:1px,rx:4px,ry:4px;
  classDef backend       fill:#ede9fe,stroke:#7c3aed,stroke-width:1px,rx:4px,ry:4px;
  classDef client        fill:#e5e7eb,stroke:#4b5563,stroke-width:1px,rx:4px,ry:4px;

  %% Container styles
  style CLUSTER fill:#f3f4f6,stroke:#d1d5db,stroke-width:1px,stroke-dasharray:6 3;
  style WORKERS fill:none,stroke:#9ca3af,stroke-width:1px,stroke-dasharray:4 2;

  %% ============== Outside left =============
  Client["Client"]:::client
  LB["Load Balancer"]:::lb

  %% ============== Cluster ==================
  subgraph CLUSTER[" "]
    direction TB

    %% ---- Top row: Manager + Redis ----
    subgraph TOP["Manager & Data Stores"]
      direction LR
      Manager["Manager<br/>(Scheduler)"]:::manager
      BDD["BDD"]:::database
      Redis["Redis/Valkey"]:::datastore
      UI["Weboberfläche"]:::manager
    end

    %% ---- Middle: Workers ----
    subgraph WORKERS["Workers (BunkerWeb)"]
      direction TB
      Worker1["Worker 1"]:::component
      WorkerN["Worker N"]:::component
    end

    %% ---- Bottom: App ----
    App["App"]:::backend
  end

  %% ============ Outside right ============
  Admin["Admin"]:::client

  %% ============ Traffic & control ===========
  %% Manager / control plane
  Manager -->|API 5000| Worker1
  Manager -->|API 5000| WorkerN
  Manager -->|bwcli| Redis
  Manager -->|Config| BDD

  %% User interface (UI)
  UI -->|Config| BDD
  UI -->|Reports / Bans| Redis
  BDD --- UI
  Redis --- UI
  linkStyle 6 stroke-width:0px;
  linkStyle 7 stroke-width:0px;

  %% Workers <-> Redis
  Worker1 -->|Gemeinsamer Cache| Redis
  WorkerN -->|Gemeinsamer Cache| Redis

  %% Workers -> App
  Worker1 -->|Legitimer Verkehr| App
  WorkerN -->|Legitimer Verkehr| App

  %% Client (right side) -> Load balancer -> Workers -> App
  Client -->|Request| LB
  LB -->|HTTP/TCP| Worker1
  LB -->|HTTP/TCP| WorkerN

  %% Admin -> UI
  UI --- Admin
  Admin -->|HTTP| UI
  linkStyle 15 stroke-width:0px;
```

!!! info "BunkerWeb APIs verstehen"
    BunkerWeb unterscheidet zwei API-Konzepte:

    - Eine **interne API**, die Manager und Worker automatisch für die Orchestrierung verbindet. Sie ist immer aktiv und benötigt keine manuelle Konfiguration.
    - Einen optionalen **API-Dienst** (`bunkerweb-api`), der eine öffentliche REST-Schnittstelle für Automatisierungstools (bwcli, CI/CD usw.) bereitstellt. Er ist auf Linux-Installationen standardmäßig deaktiviert und unabhängig von der internen Kommunikation zwischen Manager und Workern.

### Voraussetzungen

Stellen Sie vor dem Aufbau eines Clusters sicher, dass Sie Folgendes haben:

- **Mindestens 2 Linux-Hosts** mit Root-/Sudo-Zugriff.
- **Netzwerkkonnektivität** zwischen den Hosts (insbesondere TCP-Port 5000 für die interne API).
- **IP oder Hostname** der zu schützenden Anwendung.
- *(Optional)* **Load Balancer** (z. B. HAProxy), um den Verkehr auf die Worker zu verteilen.

### 1. Manager installieren

Der Manager ist das Gehirn des Clusters. Er führt den Scheduler, die Datenbank und optional die Weboberfläche aus.

!!! warning "Sicherheit der Weboberfläche"
    Die Weboberfläche lauscht auf einem eigenen Port (Standard 7000) und sollte nur Administratoren zugänglich sein. Wenn Sie die UI ins Internet exponieren, **empfehlen wir dringend**, sie vor einen BunkerWeb zu stellen.

=== "Linux"

    1. **Installationsskript herunterladen und ausführen** auf dem Manager-Host:

        ```bash
        # Skript und Checksumme laden
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # Prüfsumme verifizieren
        sha256sum -c install-bunkerweb.sh.sha256

        # Installer ausführen
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh
        ```

        !!! danger "Sicherheitshinweis"
            Überprüfen Sie immer die Integrität des Skripts mit der bereitgestellten Prüfsumme, bevor Sie es ausführen.

    2. **Manager** im Installationstyp-Menü auswählen (mit ↑/↓ navigieren, dann Enter), und den Anweisungen folgen:

        | Eingabe                      | Aktion                                                                                                                                                                                                  |
        | :--------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
        | **BunkerWeb-Instanzen**      | Geben Sie die IPs Ihrer Worker-Knoten mit Leerzeichen getrennt an (z. B. `192.168.10.11 192.168.10.12`). Alternativ lassen Sie die Liste leer und fügen die Worker später hinzu.                        |
        | **Whitelist IP**             | Übernehmen Sie die erkannte IP-Adresse oder geben Sie für den internen API-Zugriff eine einzelne lokale IPv4-Adresse ein (z. B. `192.168.10.5`).                                                        |
        | **DNS-Resolver**             | Anbieter: **DNS4EU**, **Cloudflare** vorgewählt; **Quad9**, **Google**, **Custom** optional. Wert: `DNS_RESOLVERS`.                                                                                     |
        | **HTTPS für interne API**    | **Empfohlen:** wählen Sie **Ja**, um Zertifikate zu erzeugen und die Manager-Worker-Kommunikation zu sichern.                                                                                           |
        | **Web-UI-Dienst**            | Wählen Sie **Ja**, um die Weboberfläche zu aktivieren (stark empfohlen).                                                                                                                                |
        | **Administrator der Web-UI** | Legen Sie bei deaktiviertem Assistenten den ersten Administrator an. Dies wird im Manager-Modus empfohlen, da der Assistent dort deaktiviert ist, sofern Sie Zugangsdaten nicht anderweitig einrichten. |
        | **HTTPS für die Web-UI**     | Erzeugen Sie optional ein selbstsigniertes Zertifikat für den UI-Listener des Managers.                                                                                                                 |
        | **API-Dienst**               | Wählen Sie **Nein**, sofern Sie die öffentliche REST-API nicht benötigen.                                                                                                                               |

        !!! note "Eingabeaufforderungs-Oberfläche"
            Der Installer verwendet die [gum](https://github.com/charmbracelet/gum)-TUI. Beim ersten interaktiven Lauf lädt er das offizielle `gum`-Binary aus der GitHub-Release herunter (SHA256-gepinnt), führt es aus einem Temp-Verzeichnis aus und entfernt das Temp-Verzeichnis beim Beenden — es wird kein Systempaket installiert. Verwenden Sie Pfeiltasten + Enter zur Beantwortung. Übergeben Sie `--no-tui`, wenn Sie Klartext-Eingaben bevorzugen.

    #### UI absichern und bereitstellen

    Wenn Sie die Weboberfläche aktiviert haben, sollten Sie sie absichern. Sie kann auf dem Manager oder auf einem separaten Host laufen.

    === "Auf dem Manager gehostet"

        1. Bearbeiten Sie `/etc/bunkerweb/ui.env`, um starke Zugangsdaten zu setzen:

        ```ini
        # OVERRIDE_ADMIN_CREDS=no
        ADMIN_USERNAME=admin
        ADMIN_PASSWORD=changeme
        # FLASK_SECRET=changeme
        # TOTP_ENCRYPTION_KEYS=changeme
        LISTEN_ADDR=0.0.0.0
        # LISTEN_PORT=7000
        FORWARDED_ALLOW_IPS=127.0.0.1,::1
        # ENABLE_HEALTHCHECK=no
        ```

        !!! warning "Standardzugangsdaten ändern"
            Ersetzen Sie `admin` und `changeme` durch starke Zugangsdaten, bevor Sie den UI-Dienst produktiv starten.

        2. UI neu starten:

        ```bash
        sudo systemctl restart bunkerweb-ui
        ```

    === "Externer Host"

        Für bessere Isolation können Sie die UI auf einem separaten Knoten installieren.

        1. Führen Sie den Installer aus und wählen Sie den Installationstyp **Web UI Only**.
        2. Bearbeiten Sie `/etc/bunkerweb/ui.env`, um die Verbindung zur Manager-Datenbank herzustellen:

            ```ini
            # Datenbank-Konfiguration (muss zur Manager-Datenbank passen)
            DATABASE_URI=mariadb+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb
            # Für PostgreSQL: postgresql://bunkerweb:changeme@db-host:5432/bunkerweb
            # Für MySQL: mysql+pymysql://bunkerweb:changeme@db-host:3306/bunkerweb

            # Redis-Konfiguration (falls Redis/Valkey für Persistenz genutzt wird)
            # Wenn nicht angegeben, wird sie automatisch aus der Datenbank übernommen
            # REDIS_HOST=redis-host

            # Sicherheits-Zugangsdaten
            ADMIN_USERNAME=admin
            ADMIN_PASSWORD=changeme

            # Netzwerk-Einstellungen
            LISTEN_ADDR=0.0.0.0
            # LISTEN_PORT=7000
            ```

        3. Dienst neu starten:

            ```bash
            sudo systemctl restart bunkerweb-ui
            ```

        !!! tip "Firewall-Konfiguration"
            Stellen Sie sicher, dass der UI-Host die Datenbank- und Redis-Ports erreichen kann. Gegebenenfalls müssen Sie Firewall-Regeln auf UI- und DB/Redis-Hosts anpassen.

=== "Docker"

    Erstellen Sie eine `docker-compose.yml` auf dem Manager-Host:

    ```yaml title="docker-compose.yml"
    x-ui-env: &bw-ui-env
      # Wir verwenden einen Anchor, um die Umgebungsvariablen nicht zu duplizieren
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Verwenden Sie ein stärkeres Passwort

    services:
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-ui-env
          BUNKERWEB_INSTANCES: "192.168.1.11 192.168.1.12" # Ersetzen durch die IPs Ihrer Worker
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16" # Lokale Netze erlauben
          # API_LISTEN_HTTPS: "yes" # Empfohlen zur Absicherung der internen API
          # API_TOKEN: "my_secure_token" # Optional: zusätzliches Token
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Persistenz für Cache und Backups
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        ports:
          - "7000:7000" # UI-Port veröffentlichen
        environment:
          <<: *bw-ui-env
          ADMIN_USERNAME: "changeme"
          ADMIN_PASSWORD: "changeme" # Bitte stärkeres Passwort setzen
          # TOTP_ENCRYPTION_KEYS: "changeme" # Optional: wird ohne Angabe im Volume bw-ui-data erzeugt; ein Schlüssel hat 43 Zeichen
        volumes:
          - bw-ui-data:/data # Dient dazu, die Geheimnisse der Weboberfläche zu erhalten (Flask-Secret, TOTP-Verschlüsselungsschlüssel, Biscuit-Schlüssel)
        restart: "unless-stopped"
        networks:
          - bw-db
          - bw-redis

      bw-db:
        image: mariadb:11
        # Maximale Paketgröße setzen, um Probleme mit großen Queries zu vermeiden
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Bitte stärkeres Passwort setzen
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis zur Persistenz von Reports/Bans/Stats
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
          - bw-redis

    volumes:
      bw-data:
      bw-storage:
      redis-data:
      bw-ui-data:

    networks:
      bw-db:
        name: bw-db
      bw-redis:
        name: bw-redis
    ```

    Manager-Stack starten:

    ```bash
    docker compose up -d
    ```

### 2. Worker installieren

Worker sind die Knoten, die den eingehenden Verkehr verarbeiten.

=== "Linux"

    1. **Führen Sie den Installer** auf jedem Worker aus (gleiche Befehle wie beim Manager).
    2. **Option 3) Worker** auswählen und konfigurieren:

        | Eingabe                   | Aktion                                                   |
        | :------------------------ | :------------------------------------------------------- |
        | **Manager-IP**            | IP des Managers eingeben (z. B. `192.168.10.10`).        |
        | **HTTPS für interne API** | Muss zur Einstellung des Managers passen (`Y` oder `N`). |

    Der Worker registriert sich automatisch beim Manager.

=== "Docker"

    Erstellen Sie eine `docker-compose.yml` auf jedem Worker:

    ```yaml title="docker-compose.yml"
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC / HTTP3 Unterstützung
          - "5000:5000/tcp" # Port der internen API
        environment:
          API_WHITELIST_IP: "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16"
          # API_LISTEN_HTTPS: "yes" # Empfohlen, muss zur Manager-Einstellung passen
          # API_TOKEN: "my_secure_token" # Optional: Token, muss zum Manager passen
        restart: "unless-stopped"
    ```

    Worker starten:

    ```bash
    docker compose up -d
    ```

### 3. Worker verwalten

Sie können später weitere Worker über die Weboberfläche oder CLI hinzufügen.

=== "Über die Weboberfläche"

    1. **Zum Reiter Instances gehen**.
    2. **Auf Add instance klicken**.
    3. **IP/Hostname des Workers eintragen** und speichern.

    <div class="grid grid-2" markdown style="display:grid; align-items:center;">
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Instanz anlegen](assets/img/ui-ha-create-instance.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Instanz anlegen</figcaption>
    </figure>
    <figure markdown style="display:flex; flex-direction:column; justify-content:center; align-items:center; height:100%;">
      ![BunkerWeb UI - Instanzformular](assets/img/ui-ha-create-instance-form.webp){ width="100%" }
      <figcaption>BunkerWeb UI - Instanzformular</figcaption>
    </figure>
    </div>

=== "Per Konfiguration"

    === "Linux"

        1. **Bearbeiten** Sie `/etc/bunkerweb/variables.env` auf dem Manager:

            ```bash
            BUNKERWEB_INSTANCES=192.168.10.11 192.168.10.12 192.168.10.13
            ```

        2. **Scheduler neu starten**:

            ```bash
            sudo systemctl restart bunkerweb-scheduler
            ```

    === "Docker"

        1. **Bearbeiten** Sie die `docker-compose.yml` auf dem Manager und aktualisieren Sie `BUNKERWEB_INSTANCES`.

        2. **Scheduler-Container neu erstellen**:

            ```bash
            docker compose up -d bw-scheduler
            ```

### 4. Einrichtung prüfen

=== "Linux"

    1. **Status prüfen**: Melden Sie sich an der UI an (`http://<manager-ip>:7000`) und öffnen Sie den Tab **Instances**. Alle Worker sollten **Up** sein.
    2. **Failover testen**: Stoppen Sie BunkerWeb auf einem Worker (`sudo systemctl stop bunkerweb`) und prüfen Sie, ob der Verkehr weiterläuft.

=== "Docker"

    1. **Status prüfen**: Melden Sie sich an der UI an (`http://<manager-ip>:7000`) und öffnen Sie den Tab **Instances**. Alle Worker sollten **Up** sein.
    2. **Failover testen**: Stoppen Sie BunkerWeb auf einem Worker (`docker compose stop bunkerweb`) und prüfen Sie, ob der Verkehr weiterläuft.

### 5. Load Balancing

Um den Verkehr über Ihre Worker zu verteilen, verwenden Sie einen Load Balancer. Empfohlen ist ein Layer-4-(TCP)-Load-Balancer mit **PROXY protocol**, um die Client-IP beizubehalten.

=== "HAProxy - Layer 4 (TCP)"

    Beispielkonfiguration für **HAProxy** im TCP-Modus mit **PROXY protocol** zur Weitergabe der Client-IP.

    ```cfg title="haproxy.cfg"
    defaults
        timeout connect 5s
        timeout client 5s
        timeout server 5s

    frontend http_front
        mode tcp
        bind *:80
        default_backend http_back

    frontend https_front
        mode tcp
        bind *:443
        default_backend https_back

    backend http_back
        mode tcp
        balance roundrobin
        server worker01 192.168.10.11:80 check send-proxy-v2
        server worker02 192.168.10.12:80 check send-proxy-v2

    backend https_back
        mode tcp
        balance roundrobin
        server worker01 192.168.10.11:443 check send-proxy-v2
        server worker02 192.168.10.12:443 check send-proxy-v2
    ```

=== "HAProxy - Layer 7 (HTTP)"

    Beispielkonfiguration für **HAProxy** im Layer-7-(HTTP)-Modus. Sie fügt den Header `X-Forwarded-For` hinzu, damit BunkerWeb die Client-IP erhält.

    ```cfg title="haproxy.cfg"
    defaults
        timeout connect 5s
        timeout client 5s
        timeout server 5s

    frontend http_front
        mode http
        bind *:80
        default_backend http_back

    frontend https_front
        mode http
        bind *:443
        default_backend https_back

    backend http_back
        mode http
        balance roundrobin
        option forwardfor
        server worker01 192.168.10.11:80 check
        server worker02 192.168.10.12:80 check

    backend https_back
        mode http
        balance roundrobin
        option forwardfor
        server worker01 192.168.10.11:443 check
        server worker02 192.168.10.12:443 check
    ```

HAProxy neu laden, nachdem die Konfiguration gespeichert wurde:

```bash
sudo systemctl restart haproxy
```

Weitere Informationen finden Sie in der [offiziellen HAProxy-Dokumentation](http://docs.haproxy.org/).

!!! tip "Echte IP konfigurieren"
    Vergessen Sie nicht, BunkerWeb so zu konfigurieren, dass die echte Client-IP ankommt (PROXY protocol oder X-Forwarded-For).

    Siehe Abschnitt [Hinter einem Load Balancer oder Reverse Proxy](#behind-load-balancer-or-reverse-proxy), um sicherzustellen, dass Sie die richtige Client-IP erhalten.

    Prüfen Sie `/var/log/bunkerweb/access.log` auf jedem Worker, ob Anfragen aus dem PROXY-protocol-Netz kommen und beide Worker Last erhalten. Ihr BunkerWeb-Cluster ist nun bereit für produktive Hochverfügbarkeit.

### 6. Floating IP mit keepalived (ohne Load Balancer)

Wenn Sie keinen Load Balancer haben, können Sie die Worker mit [keepalived](https://www.keepalived.org/) im Aktiv/Passiv-Modus betreiben. Eine virtuelle IP-Adresse (VIP) wechselt mithilfe von VRRP zwischen den Workern. DNS verweist auf die VIP, und nur der Worker, der die VIP hält, verarbeitet den Datenverkehr. Dies ist eine Alternative zu [Abschnitt 5](#5-load-balancing): Der Datenverkehr wird nicht zwischen den Workern verteilt, aber ein ausgefallener Worker wird innerhalb weniger Sekunden ersetzt.

Die folgenden Beispiele verwenden die VIP `192.168.10.100`, `worker01` (`192.168.10.11`, master) und `worker02` (`192.168.10.12`, backup).

**keepalived auf jedem Worker installieren:**

```bash
# Debian / Ubuntu
sudo apt install keepalived
# RHEL / Fedora
sudo dnf install keepalived
```

Das BunkerWeb-Healthcheck-Skript liefert bei Aufruf mit dem Argument `ok` den Exitcode `0`, wenn die Instanz unter `http://127.0.0.1:6000/healthz` mit `ok` antwortet. `ok` bedeutet, dass NGINX läuft und die Instanz ihre Konfiguration erhalten hat, auch während eine neue Konfiguration angewendet wird und weiterhin die vorherige aktiv ist (ab Version 1.6.16). Das Skript liefert `1`, solange die Instanz noch den Status `loading` hat oder NGINX gestoppt ist. Ohne Argument akzeptiert das Skript ebenfalls `loading`. Verwenden Sie es hier daher nicht: Ein gerade gestarteter Worker würde sonst die VIP übernehmen und die Seite „Generating...“ ausliefern.

=== "Linux"

    ```bash
    /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

=== "Docker"

    ```bash
    /usr/bin/docker compose -f /path/to/docker-compose.yml exec -T bunkerweb /usr/share/bunkerweb/helpers/healthcheck.sh ok
    ```

**keepalived konfigurieren.** Erstellen Sie auf jedem Worker die Datei `/etc/keepalived/keepalived.conf`. Passen Sie `interface` an Ihr Netzwerkinterface an (siehe `ip addr`) und verwenden Sie auf beiden Workern dieselbe `virtual_router_id` und dasselbe `auth_pass`. Ersetzen Sie im Docker-Tab die Zeile `script` durch den obigen `docker compose`-Befehl (keepalived warnt, wenn die Binärdatei nicht mit ihrem vollständigen Pfad angegeben ist).

=== "worker01 (master)"

    ```cfg title="/etc/keepalived/keepalived.conf"
    global_defs {
        enable_script_security
        script_user root
    }

    vrrp_script chk_bunkerweb {
        script "/usr/share/bunkerweb/helpers/healthcheck.sh ok"
        interval 2
        fall 2
        rise 2
    }

    vrrp_instance VI_BUNKERWEB {
        state MASTER
        interface eth0
        virtual_router_id 51
        priority 110
        advert_int 1
        authentication {
            auth_type PASS
            auth_pass changeme
        }
        virtual_ipaddress {
            192.168.10.100/24
        }
        track_script {
            chk_bunkerweb
        }
    }
    ```

=== "worker02 (backup)"

    ```cfg title="/etc/keepalived/keepalived.conf"
    global_defs {
        enable_script_security
        script_user root
    }

    vrrp_script chk_bunkerweb {
        script "/usr/share/bunkerweb/helpers/healthcheck.sh ok"
        interval 2
        fall 2
        rise 2
    }

    vrrp_instance VI_BUNKERWEB {
        state BACKUP
        interface eth0
        virtual_router_id 51
        priority 100
        advert_int 1
        authentication {
            auth_type PASS
            auth_pass changeme
        }
        virtual_ipaddress {
            192.168.10.100/24
        }
        track_script {
            chk_bunkerweb
        }
    }
    ```

Der Check hat kein `weight`. Zwei aufeinanderfolgende Fehler (etwa 4 Sekunden) versetzen den Knoten daher in den Zustand `FAULT`, und er gibt die VIP frei. `script_user root` ist für `docker compose exec` erforderlich. `enable_script_security` akzeptiert das Skript, weil die BunkerWeb-Dateien für andere Benutzer nicht beschreibbar sind. Das VRRP-`auth_pass` wird im Klartext übertragen und schützt nur vor Fehlkonfigurationen. Betreiben Sie die Worker daher in einem vertrauenswürdigen Netzwerk.

!!! note "BunkerWeb 1.6.15"
    Unter 1.6.15 antwortet `/healthz` bei jedem Reload auf allen Workern gleichzeitig etwa 5 Sekunden lang mit `loading`. Verwenden Sie `fall 4` und `interval 2` statt `fall 2`, damit ein Reload nicht beide Worker in den Zustand `FAULT` versetzt.

keepalived auf beiden Workern starten:

```bash
sudo systemctl enable --now keepalived
```

!!! info "Firewall"
    VRRP verwendet das IP-Protokoll `112` (keinen TCP- oder UDP-Port). Erlauben Sie dieses Protokoll zwischen den Workern sowie die Ports `80` und `443` in Richtung der Clients.

!!! tip "Echte IP-Adresse"
    Clients verbinden sich direkt mit der VIP. Daher sind weder PROXY protocol noch eine Einrichtung für `X-Forwarded-For` erforderlich. BunkerWeb sieht standardmäßig die echte Client-IP.

**Failover überprüfen:**

1. Führen Sie auf `worker01` `ip addr show eth0` aus. Die VIP `192.168.10.100` muss angezeigt werden.
2. Stoppen Sie BunkerWeb auf `worker01`: `sudo systemctl stop bunkerweb` (Linux) oder `docker compose stop bunkerweb` (Docker).
3. Nach wenigen Sekunden verschwindet die VIP von `worker01` und erscheint auf `worker02`. In unseren Tests konnten Clients nach etwa 4 Sekunden wieder zugreifen, wenn der Container gestoppt wurde, und nach etwa 7 Sekunden, wenn nur der Healthcheck fehlschlug.
4. Starten Sie BunkerWeb erneut. `worker01` übernimmt die VIP erst wieder, wenn der Check erfolgreich ist. Solange der Worker noch lädt, verarbeitet er daher keinen Datenverkehr.
5. Verfolgen Sie die Statusänderungen mit `sudo journalctl -u keepalived -f`.

### Einschränkungen

- **Docker-Sidecar.** Wenn keepalived in einem Container mit `network_mode: "service:bunkerweb"` läuft, verliert es beim Neustart des BunkerWeb-Containers seine Netzwerkschnittstelle und erhält die VIP nicht zurück. `depends_on: { bunkerweb: { condition: service_started, restart: true } }` für den keepalived-Dienst deckt nur Neustarts über Compose ab (`docker compose restart` oder `up`). Ein automatischer Neustart durch die Docker-Restart-Policy (Absturz, Speichermangel) oder ein einfaches `docker restart` wird davon nicht erfasst. Starten Sie in diesen Fällen den keepalived-Container zusammen mit BunkerWeb neu oder führen Sie keepalived wie im Docker-Tab oben auf dem Host aus.
- **Manager nicht erreichbar.** Worker, die ihre Konfiguration bereits erhalten haben, antworten weiterhin mit `ok` und behalten die VIP. Ein Worker, der bei nicht erreichbarem Manager neu startet, bleibt im Zustand `loading` und erhält daher keine VIP. Starten beide neu, ist kein Worker geeignet und der Dienst bleibt bis zur Wiederherstellung des Managers nicht verfügbar.
- **Konfiguration.** Der Manager überträgt die Konfiguration unabhängig vom VIP-Status an beide Worker. Der Backup-Worker hat die neuesten Einstellungen daher bereits, wenn er übernimmt.
- **Gemeinsamer Zustand.** Sperren, Zähler und Sitzungen werden auf jedem Worker separat gespeichert. Ein auf `worker01` gesperrter Client ist nach einem Failover auf `worker02` nicht gesperrt. Aktivieren Sie Redis (`USE_REDIS=yes`, siehe Redis/Valkey-Einstellungen) und verwenden Sie für beide Worker dieselbe Redis-Instanz, um Sperren und Zähler gemeinsam zu nutzen. Redis allein hält Sitzungen nicht workerübergreifend gültig: `SESSIONS_SECRET` und `SESSIONS_NAME` haben standardmäßig den Wert `random` und werden pro Instanz erzeugt. Legen Sie für beide auf dem Manager dieselben festen Werte fest (globale Einstellungen, die an beide Worker übertragen werden).
- **Let's Encrypt.** Das HTTP-Challenge-Token wird an jede im Manager registrierte Instanz gesendet, sodass beide Worker darauf antworten können.

## Verwendung benutzerdefinierter DNS-Auflösungsmechanismen

BunkerWebs NGINX-Konfiguration kann angepasst werden, um je nach Ihren Bedürfnissen unterschiedliche DNS-Resolver zu verwenden. Dies kann in verschiedenen Szenarien besonders nützlich sein:

1.  Um Einträge in Ihrer lokalen `/etc/hosts`-Datei zu berücksichtigen
2.  Wenn Sie für bestimmte Domains benutzerdefinierte DNS-Server verwenden müssen
3.  Zur Integration mit lokalen DNS-Caching-Lösungen

### Verwendung von systemd-resolved

Viele moderne Linux-Systeme verwenden `systemd-resolved` für die DNS-Auflösung. Wenn Sie möchten, dass BunkerWeb den Inhalt Ihrer `/etc/hosts`-Datei respektiert und den DNS-Auflösungsmechanismus des Systems verwendet, können Sie es so konfigurieren, dass es den lokalen systemd-resolved DNS-Dienst verwendet.

Um zu überprüfen, ob systemd-resolved auf Ihrem System läuft, können Sie Folgendes verwenden:

```bash
systemctl status systemd-resolved
```

Um systemd-resolved als Ihren DNS-Resolver in BunkerWeb zu aktivieren, setzen Sie die Einstellung `DNS_RESOLVERS` auf `127.0.0.53`, was die Standard-Listenadresse für systemd-resolved ist:

=== "Web-UI"

    Navigieren Sie zur Seite **Globale Einstellungen** und setzen Sie die DNS-Resolver auf `127.0.0.53`

    <figure markdown>![DNS-Resolver-Einstellung mit Web-UI](assets/img/advanced-dns-resolvers.png){ align=center }<figcaption>DNS-Resolver-Einstellung mit Web-UI</figcaption></figure>

=== "Linux"

    Sie müssen die Datei `/etc/bunkerweb/variables.env` ändern:

    ```conf
    ...
    DNS_RESOLVERS=127.0.0.53
    ...
    ```

    Nach dieser Änderung laden Sie den Scheduler neu, um die Konfiguration anzuwenden:

    ```shell
    sudo systemctl reload bunkerweb-scheduler
    ```

### Verwendung von dnsmasq

[dnsmasq](http://www.thekelleys.org.uk/dnsmasq/doc.html) ist ein leichtgewichtiger DNS-, DHCP- und TFTP-Server, der häufig für lokales DNS-Caching und Anpassungen verwendet wird. Er ist besonders nützlich, wenn Sie mehr Kontrolle über Ihre DNS-Auflösung benötigen, als systemd-resolved bietet.

=== "Linux"

    Installieren und konfigurieren Sie zuerst dnsmasq auf Ihrem Linux-System:

    === "Debian/Ubuntu"

        ```bash
        # dnsmasq installieren
        sudo apt-get update && sudo apt-get install dnsmasq

        # dnsmasq so konfigurieren, dass es nur auf localhost lauscht
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Bei Bedarf benutzerdefinierte DNS-Einträge hinzufügen
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # dnsmasq neu starten
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    === "RHEL/Fedora"

        ```bash
        # dnsmasq installieren
        sudo dnf install dnsmasq

        # dnsmasq so konfigurieren, dass es nur auf localhost lauscht
        echo "listen-address=127.0.0.1" | sudo tee -a /etc/dnsmasq.conf
        echo "bind-interfaces" | sudo tee -a /etc/dnsmasq.conf

        # Bei Bedarf benutzerdefinierte DNS-Einträge hinzufügen
        echo "address=/custom.example.com/192.168.1.10" | sudo tee -a /etc/dnsmasq.conf

        # dnsmasq neu starten
        sudo systemctl restart dnsmasq
        sudo systemctl enable dnsmasq
        ```

    Konfigurieren Sie dann BunkerWeb, um dnsmasq zu verwenden, indem Sie `DNS_RESOLVERS` auf `127.0.0.1` setzen:

    === "Web-UI"

        Navigieren Sie zur Seite **Globale Einstellungen**, wählen Sie das **NGINX**-Plugin und setzen Sie die DNS-Resolver auf `127.0.0.1`.

        <figure markdown>![DNS-Resolver-Einstellung mit Web-UI](assets/img/advanced-dns-resolvers2.png){ align=center }<figcaption>DNS-Resolver-Einstellung mit Web-UI</figcaption></figure>

    === "Linux"

        Sie müssen die Datei `/etc/bunkerweb/variables.env` ändern:

        ```conf
        ...
        DNS_RESOLVERS=127.0.0.1
        ...
        ```

        Nach dieser Änderung laden Sie den Scheduler neu:

        ```shell
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "All-in-one"

    Wenn Sie den All-in-one-Container verwenden, führen Sie dnsmasq in einem separaten Container aus und konfigurieren Sie BunkerWeb, um ihn zu verwenden:

    ```bash
    # Ein benutzerdefiniertes Netzwerk für die DNS-Kommunikation erstellen
    docker network create bw-dns

    # dnsmasq mit dem eingebetteten Docker-Resolver (127.0.0.11) als Upstream ausführen, damit Containernamen weiterhin auflösbar sind
    # DNS2 wird geleert, weil das Image standardmäßig einen öffentlichen Resolver setzt
    docker run -d \
        --name dnsmasq \
        --network bw-dns \
        -e DNS1="127.0.0.11" \
        -e DNS2="" \
        -e CACHE_SIZE="10000" \
        --cap-add=NET_ADMIN \
        --restart=always \
        dockurr/dnsmasq

    # BunkerWeb All-in-one mit dnsmasq DNS-Resolver ausführen
    # Ihre Anwendungscontainer müssen ebenfalls dem Netzwerk bw-dns beitreten
    docker run -d \
        --name bunkerweb-aio \
        --network bw-dns \
        -v bw-storage:/data \
        -e DNS_RESOLVERS="dnsmasq" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

=== "Docker"

    Fügen Sie einen dnsmasq-Dienst zu Ihrer docker-compose-Datei hinzu und konfigurieren Sie BunkerWeb, um ihn zu verwenden:

    ```yaml
    services:
      dnsmasq:
        image: dockurr/dnsmasq
        container_name: dnsmasq
        environment:
          # Eingebetteter Docker-Resolver als Upstream, damit Containernamen weiterhin auflösbar sind
          DNS1: "127.0.0.11"
          # Geleert, weil das Image standardmäßig einen öffentlichen Resolver setzt
          DNS2: ""
          CACHE_SIZE: "10000"
        cap_add:
          - NET_ADMIN
        restart: always
        networks:
          - bw-dns
          - bw-services # Nötig, um die Namen Ihrer Anwendungen aufzulösen

      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ...
        environment:
          DNS_RESOLVERS: "dnsmasq"
        ...
        networks:
          - bw-universe
          - bw-services
          - bw-dns

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        ...
        environment:
          DNS_RESOLVERS: "dnsmasq"
        ...
        networks:
          - bw-universe
          - bw-dns

    networks:
      # ...vorhandene Netzwerke...
      bw-dns:
        name: bw-dns
    ```

!!! warning "Veröffentlichen Sie Port 53 nicht"
    BunkerWeb erreicht dnsmasq über das Docker-Netzwerk. Wird Port 53 auf einem öffentlichen Host veröffentlicht, entsteht ein offener Resolver.

## Reverse DNS und DNS-Performance {#reverse-dns-performance}

Einige Zugriffsregeln identifizieren einen Client anhand des Hostnamens hinter seiner Adresse. Diesen Namen zu ermitteln ist eine DNS-Abfrage (eine Reverse- oder PTR-Abfrage), die läuft, während die Anfrage des Clients wartet. Ein langsamer oder nicht erreichbarer Resolver zeigt sich daher als langsame erste Anfragen.

### Wann BunkerWeb eine Reverse-Abfrage durchführt

| Funktion  | Einstellung           | Standardwert                              | Nur öffentliche Adressen        |
| --------- | --------------------- | ----------------------------------------- | ------------------------------- |
| Whitelist | `WHITELIST_RDNS`      | Eine Liste von Suchmaschinen und Diensten | `WHITELIST_RDNS_GLOBAL` (`yes`) |
| Blacklist | `BLACKLIST_RDNS`      | `.shodan.io .censys.io`                   | `BLACKLIST_RDNS_GLOBAL` (`yes`) |
| Greylist  | `GREYLIST_RDNS`       | Leer                                      | `GREYLIST_RDNS_GLOBAL` (`yes`)  |
| Antibot   | `ANTIBOT_IGNORE_RDNS` | Leer                                      | `ANTIBOT_RDNS_GLOBAL` (`yes`)   |

Mit den Standardeinstellungen ermittelt BunkerWeb den Namen jeder neuen öffentlichen Client-Adresse, weil die Listen der Whitelist und der Blacklist nicht leer sind.

- Ein Plugin sendet keine Abfrage für eine Adresse, die zu seiner eigenen IP-Liste passt (`WHITELIST_IP`, `BLACKLIST_IP`, `GREYLIST_IP`, `ANTIBOT_IGNORE_IP` oder bei den ersten drei die entsprechenden `*_IP_URLS`). `BLACKLIST_IGNORE_IP` verhindert die Abfrage nicht.
- Eine Antwort dient allen Plugins und Diensten der Instanz eine Stunde lang, unabhängig von der TTL des Eintrags. Jeder Dienst merkt sich außerdem sein Ergebnis für eine Adresse bis zu 24 Stunden.
- Ein Reload leert diese Caches. Mit `USE_REDIS=yes` bleiben die DNS-Antworten in Redis und überstehen den Reload.
- Endet der Name auf eines Ihrer Suffixe, löst BunkerWeb diesen Namen zusätzlich auf, um zu bestätigen, dass er auf den Client zurückzeigt. Das schützt vor gefälschten PTR-Einträgen. Die Sperrliste der Blacklist prüft allein den Namen.

### Was es kostet

BunkerWeb sendet jede Abfrage einmal und wartet eine Sekunde. Eine fehlgeschlagene Abfrage (Zeitüberschreitung, `SERVFAIL`, `REFUSED`) wird `DNS_FAILURE_CACHE_TIME` Sekunden lang gemerkt (Standard `60`, von `1` bis `3600`): Eine längere Zeit schützt Anfragen während eines Ausfalls und verzögert die Erholung. Mehrere gleichzeitige erste Anfragen von einer Adresse können jeweils die Abfrage senden. Eine Adresse ohne PTR-Eintrag ist eine normale Antwort, die wie ein Name eine Stunde lang gespeichert wird.

Das standardmäßig aktivierte DNSBL-Plugin sendet zusätzlich zur Reverse-Abfrage für jede neue öffentliche Adresse eine Abfrage pro Liste in `DNSBL_LIST`.

### Abfragen in den Logs finden

Fehler erscheinen beim Standardwert `LOG_LEVEL=notice` und nennen den Resolver:

```text
error while doing reverse DNS query for 203.0.113.10 : failed to receive reply from UDP server 192.0.2.53:53: timeout
```

Das gilt auch für Entscheidungen, die anhand eines Namens getroffen werden:

```text
denied access from blacklist : IP is blacklisted (info : rDNS .shodan.io)
whitelist returned status 0 : IP is whitelisted (info : rDNS .googlebot.com)
```

Mit `LOG_LEVEL=info` sehen Sie außerdem die Cache-Lesezugriffe für `rdns_<address>`. Um jede Abfrage mit ihrer Antwortzeit zu sehen, aktivieren Sie das Query-Logging in Ihrem Resolver.

### Resolver auswählen

`DNS_RESOLVERS` (Standard `127.0.0.11`) wird von NGINX und von den Sicherheits-Plugins verwendet.

- **Eine zweite Adresse ist kein Fallback.** Jede Abfrage eines Sicherheits-Plugins wählt einen Resolver aus der Liste und versucht keinen anderen, wenn er nicht antwortet. Ist einer von zwei Resolvern ausgefallen, ist mit einer Zeitüberschreitung bei etwa der Hälfte der Abfragen zu rechnen.
- **Alle Einträge müssen dieselben Antworten liefern.** Mischen Sie keinen Resolver, der Ihre internen Namen kennt, mit einem öffentlichen.
- **Erlauben Sie auch TCP auf Port 53.** Große Antworten werden über TCP wiederholt.
- **Beachten Sie den Datenschutz.** Reverse- und DNSBL-Abfragen senden die Adressen Ihrer Besucher an den Resolver. Die Resolver, die die Linux-Installation konfiguriert, sind öffentlich.
- **Beachten Sie die DNSBL-Anbieter.** Spamhaus weist Abfragen mehrerer öffentlicher Resolver ab, und die Standardliste `DNSBL_LIST` enthält zwei Spamhaus-Zonen. BunkerWeb wertet eine Abweisung nicht als Listung und protokolliert nichts, sodass diese Listen dann nichts blockieren. Testen Sie mit `dig +short 2.0.0.127.zen.spamhaus.org @<resolver>`: Ein funktionierender Resolver liefert Adressen, die mit `127.0.0.` beginnen. Siehe [Spamhaus-Rückgabecodes](https://www.spamhaus.org/resource-hub/dnsbl/using-our-public-mirrors-check-your-return-codes-now/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

### Einen Caching-Resolver neben BunkerWeb betreiben

Ein Caching-Resolver beschleunigt die erste Abfrage einer Adresse nicht. Er hilft, wenn dieselbe Frage wiederkommt: nach einem Reload, nach der Stunde des eigenen Caches von BunkerWeb oder von einer zweiten Instanz.

- **Docker und All-in-one:** Folgen Sie [Verwendung von dnsmasq](#verwendung-von-dnsmasq). Die Beispiele dort behalten den eingebetteten Docker-Resolver als Upstream.
- **Linux:** Folgen Sie [Verwendung von dnsmasq](#verwendung-von-dnsmasq), ergänzen Sie dann `cache-size=10000` in `/etc/dnsmasq.conf` (Standard sind 150 Einträge) und starten Sie dnsmasq neu.
- **Kubernetes:** Lassen Sie `DNS_RESOLVERS` auf dem DNS-Service des Clusters. [NodeLocal DNSCache](https://kubernetes.io/docs/tasks/administer-cluster/nodelocaldns/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) fügt auf jedem Knoten einen Cache hinzu, und die zugehörige Seite erklärt, wann Clients stattdessen die knotenlokale Adresse verwenden müssen. Das Standardmanifest hält Reverse-Antworten höchstens 30 Sekunden.

### IP-Listen statt Namen verwenden

Mehrere Crawler-Betreiber veröffentlichen ihre Adressbereiche als JSON. Der Scheduler lädt diese Dateien über die `*_IP_URLS`-Einstellungen herunter, und der Abgleich einer Adresse braucht keine DNS-Abfrage.

| Betreiber      | Veröffentlichte Bereiche                                                                                                                                                                                                                                                                                                                                                             | Ersetzt das Suffix                       |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------- |
| Google-Crawler | [common-crawlers.json](https://developers.google.com/static/crawling/ipranges/common-crawlers.json), [special-crawlers.json](https://developers.google.com/static/crawling/ipranges/special-crawlers.json) ([Überprüfung](https://developers.google.com/crawling/docs/crawlers-fetchers/verify-google-requests?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs)) | `.googlebot.com`, Teil von `.google.com` |
| Bing           | [bingbot.json](https://www.bing.com/toolbox/bingbot.json) (IPv4)                                                                                                                                                                                                                                                                                                                     | `.search.msn.com`                        |
| Yahoo          | [common-crawlers.json](https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json) (IPv4)                                                                                                                                                                                                                                                                                          | `.crawl.yahoo.net`                       |
| OpenAI         | [gptbot.json](https://openai.com/gptbot.json), [searchbot.json](https://openai.com/searchbot.json), [chatgpt-user.json](https://openai.com/chatgpt-user.json) (IPv4)                                                                                                                                                                                                                 | Keines                                   |
| Anthropic      | [bots.json](https://claude.com/crawling/bots.json) (IPv4)                                                                                                                                                                                                                                                                                                                            | Keines                                   |
| Perplexity     | [perplexitybot.json](https://www.perplexity.ai/perplexitybot.json), [perplexity-user.json](https://www.perplexity.ai/perplexity-user.json) (IPv4)                                                                                                                                                                                                                                    | Keines                                   |

Das Fragment `#ipv4Prefix&ipv6Prefix` behält nur die Werte unter diesen beiden Schlüsseln:

```conf
WHITELIST_IP_URLS=https://developers.google.com/static/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix https://developers.google.com/static/crawling/ipranges/special-crawlers.json#ipv4Prefix&ipv6Prefix https://www.bing.com/toolbox/bingbot.json#ipv4Prefix&ipv6Prefix https://s.yimg.com/bo/crawling/ipranges/common-crawlers.json#ipv4Prefix&ipv6Prefix
WHITELIST_URLS_REFRESH_INTERVAL=24h
```

!!! warning "Eine Adresse auf der Whitelist überspringt die Sicherheitsprüfungen"
    Fügen Sie nur die Bereiche von Clients hinzu, die Sie ohne jede Prüfung durchlassen wollen. Fügen Sie weder die Datei `goog.json` von Google noch die Dateien der nutzerausgelösten Fetcher hinzu: Sie decken weit mehr als die Crawler ab.

Bei Censys ersetzen die [veröffentlichten autonomen Systeme](https://docs.censys.com/docs/opt-out-of-data-collection?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) den Namen ohne DNS-Abfrage: `BLACKLIST_ASN=398324 398705 398722`. Für Shodan gibt es hier keine Bereiche, die Sperre beruht daher auf `.shodan.io`.

IP-Listen allein stoppen die Abfragen nicht: Eine Adresse, die in keiner Liste steht, wird weiterhin abgefragt, solange die Reverse-DNS-Liste des Plugins nicht leer ist.

### Reverse DNS abschalten

Wenn die Abfragen mehr kosten, als die Regeln Ihnen bringen, leeren Sie die Listen bei jedem Dienst: Eine einzige nicht leere Liste genügt, damit die Abfrage gesendet wird.

```conf
WHITELIST_RDNS=
BLACKLIST_RDNS=
```

Lassen Sie auch `GREYLIST_RDNS`, `ANTIBOT_IGNORE_RDNS` und die `*_RDNS_URLS`-Einstellungen leer. Sie verlieren:

- das automatische Whitelisting der standardmäßigen Suchmaschinen und Dienste. Sie werden nicht blockiert, durchlaufen aber nun Ihre Sicherheitsprüfungen wie jeder Client. Google, Bing und Yahoo lassen sich mit den obigen IP-Listen wiederherstellen, und `WHITELIST_ASN` behält seinen Standardeintrag;
- die Sperre von Shodan anhand des Namens und die von Censys, sofern Sie `BLACKLIST_ASN` nicht setzen.

## Benutzerdefinierte Konfigurationen {#custom-configurations}

Um benutzerdefinierte Konfigurationen zu BunkerWeb hinzuzufügen und anzupassen, können Sie die NGINX-Grundlage nutzen. Benutzerdefinierte NGINX-Konfigurationen können in verschiedenen NGINX-Kontexten hinzugefügt werden, einschließlich Konfigurationen für die ModSecurity Web Application Firewall (WAF), die eine Kernkomponente von BunkerWeb ist. Weitere Details zu ModSecurity-Konfigurationen finden Sie [hier](features.md#custom-configurations).

Hier sind die verfügbaren Typen von benutzerdefinierten Konfigurationen:

-   **http**: Konfigurationen auf der HTTP-Ebene von NGINX.
-   **server-http**: Konfigurationen auf der HTTP/Server-Ebene von NGINX.
-   **default-server-http**: Konfigurationen auf der Server-Ebene von NGINX, speziell für den "default server", wenn der angegebene Client-Name mit keinem Servernamen in `SERVER_NAME` übereinstimmt.
-   **modsec-crs**: Konfigurationen, die angewendet werden, bevor das OWASP Core Rule Set geladen wird.
-   **modsec**: Konfigurationen, die angewendet werden, nachdem das OWASP Core Rule Set geladen wurde, oder die verwendet werden, wenn das Core Rule Set nicht geladen ist.
-   **crs-plugins-before**: Konfigurationen für die CRS-Plugins, die angewendet werden, bevor die CRS-Plugins geladen werden.
-   **crs-plugins-after**: Konfigurationen für die CRS-Plugins, die angewendet werden, nachdem die CRS-Plugins geladen wurden.
-   **stream**: Konfigurationen auf der Stream-Ebene von NGINX.
-   **server-stream**: Konfigurationen auf der Stream/Server-Ebene von NGINX.

Benutzerdefinierte Konfigurationen können global oder spezifisch für einen bestimmten Server angewendet werden, abhängig vom anwendbaren Kontext und ob der [Multisite-Modus](features.md#multisite-mode) aktiviert ist.

Die Methode zum Anwenden benutzerdefinierter Konfigurationen hängt von der verwendeten Integration ab. Der zugrunde liegende Prozess besteht jedoch darin, Dateien mit der `.conf`-Endung zu bestimmten Ordnern hinzuzufügen. Um eine benutzerdefinierte Konfiguration für einen bestimmten Server anzuwenden, sollte die Datei in einem Unterordner platziert werden, der nach dem primären Servernamen benannt ist.

Einige Integrationen bieten bequemere Möglichkeiten zum Anwenden von Konfigurationen, wie z. B. die Verwendung von [Configs](https://docs.docker.com/engine/swarm/configs/) in Docker Swarm oder [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/) in Kubernetes. Diese Optionen bieten einfachere Ansätze zur Verwaltung und Anwendung von Konfigurationen.

!!! info "Manuelle Dateien und die Markierung `.bw-managed`"
    Der Scheduler speichert die `.conf`-Dateien aus dem manuellen Quellordner (`/etc/bunkerweb/configs`) in der Datenbank und legt in diesem Ordner die versteckte Markierungsdatei `.bw-managed` an. Bewahren Sie die Markierung zusammen mit dem Ordner oder Volume auf:

    - Mit der Markierung löscht ein vollständiger Scan, der keine `.conf`-Datei findet, die letzte manuelle benutzerdefinierte Konfiguration aus der Datenbank: Das manuelle Löschen der letzten Datei funktioniert.
    - Ohne die Markierung gilt ein leerer oder fehlender Ordner nicht als Löschung: Der Scheduler stellt die Dateien aus der Datenbank wieder her.
    - Ein Scan, der fehlschlägt oder einen Teil des Ordners nicht lesen kann, ändert nichts: Dateien und Datenbankzeilen bleiben unverändert.

    Bei `USE_MODSECURITY_GLOBAL_CRS=yes` werden `modsec-crs`-, `crs-plugins-before`- und `crs-plugins-after`-Dateien in einem Service-Unterordner nicht geladen. Der Scheduler behält sie auf dem Datenträger und in der Datenbank, inaktiv, und lädt sie wieder, sobald Sie das globale CRS deaktivieren.

!!! info "Ihre Anomalie-Schwellenwerte haben Vorrang vor den Sicherheitsstufen-Vorlagen"
    Die Vorlagen `low`, `medium` und `high` ersetzen nur den Standardwert des Core Rule Set. Ein Anomalie-Score-Schwellenwert, oder bei `high` eine Detection Paranoia Level, die Sie in einer benutzerdefinierten Konfiguration vom Typ `modsec-crs`, `modsec` oder `crs-plugins-*` oder über ein CRS-Plugin setzen, hat Vorrang. Der eingehende und der ausgehende Schwellenwert sind unabhängig: Derjenige, den Sie nicht setzen, behält den Wert der Vorlage.

    Ein Fall lässt sich nicht von „nicht gesetzt“ unterscheiden: eine `modsec`-Konfiguration, die vor der Vorlagendatei geladen wird (eine globale oder eine Service-Konfiguration, deren Name vor `anomaly_score` einsortiert wird), oder ohne globales CRS eine `crs-plugins-after`-Konfiguration, die genau den CRS-Standardwert setzt, also einen eingehenden Schwellenwert von 5, einen ausgehenden von 4 oder eine Detection Paranoia Level von 1. Die Vorlage ersetzt ihn trotzdem. Setzen Sie einen solchen Wert in einer `modsec-crs`-Konfiguration oder in einer Service-Konfiguration vom Typ `modsec` mit dem Namen `anomaly_score`, die die Datei der Vorlage ersetzt.

    Die Regel-IDs der Vorlagen `low`, `medium` und `high` haben sich geändert: Aus 900110 und 900001 wurden 9803000 bis 9803003 (`low`: 9803000 und 9803001, `high`: 9803002 und 9803003, `medium` hat keine Regel mehr). Ein vorhandenes `SecRuleRemoveById` muss die neuen IDs nennen.

=== "Web-UI"

    Navigieren Sie zur Seite **Konfigurationen**, klicken Sie auf **Neue benutzerdefinierte Konfiguration erstellen**, Sie können dann wählen, ob es sich um eine globale oder eine für einen Dienst spezifische Konfiguration handelt, den Konfigurationstyp und den Konfigurationsnamen:

    <figure markdown>![Benutzerdefinierte Konfigurationen mit Web-UI](assets/img/advanced-config.png){ align=center }<figcaption>Benutzerdefinierte Konfigurationen mit Web-UI</figcaption></figure>

    Vergessen Sie nicht, auf die Schaltfläche `💾 Speichern` zu klicken.

=== "Linux"

    Bei Verwendung der [Linux-Integration](integrations.md#linux) müssen benutzerdefinierte Konfigurationen in den Ordner `/etc/bunkerweb/configs` geschrieben werden.

    Hier ist ein Beispiel für `server-http/hello-world.conf`:

    ```nginx
    location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }
    ```

    Da BunkerWeb als unprivilegierter Benutzer (nginx:nginx) läuft, müssen Sie die Berechtigungen bearbeiten:

    ```shell
    chown -R root:nginx /etc/bunkerweb/configs && \
    chmod -R 770 /etc/bunkerweb/configs
    ```

    Überprüfen wir nun den Status des Schedulers:

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    Wenn er bereits läuft, können wir ihn neu laden:

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Andernfalls müssen wir ihn starten:

    ```shell
    systemctl start bunkerweb-scheduler
    ```

    !!! info "Das Neuladen liest den Ordner erneut ein"
        Ein Neuladen liest `/etc/bunkerweb/configs` erneut ein: dort erstellte, geänderte oder gelöschte Dateien werden angewendet und in der Datenbank gespeichert. Eine Konfiguration, die der Weboberfläche oder der API gehört, behält ihren Besitzer, nur ihr Inhalt wird aus der Datei aktualisiert.

    **Woher NGINX die einzelnen Typen einbindet**

    NGINX bindet die Dateien direkt aus den Unterordnern von `/etc/bunkerweb/configs` ein; BunkerWeb kopiert sie nicht nach `/etc/nginx`. Konfigurationen, die in der Weboberfläche oder über die API erstellt werden, schreibt der Scheduler in dieselben Ordner. Im Multisite-Modus kommt eine Datei, die nur für einen Dienst gilt, in einen weiteren Unterordner, der nach dem ersten Namen in `SERVER_NAME` dieses Dienstes benannt ist, zum Beispiel `server-http/www.example.com/hello-world.conf`.

    | Typ                   | Ordner in `/etc/bunkerweb/configs` | Eingebunden in                                                                             | Unterordner pro Dienst |
    | --------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------ | ---------------------- |
    | `http`                | `http/`                            | `http`-Block von `nginx.conf`, nach den Konfigurationen von Kern und Plugins               | Nein                   |
    | `stream`              | `stream/`                          | `stream`-Block von `nginx.conf`, nach den Konfigurationen von Kern und Plugins             | Nein                   |
    | `default-server-http` | `default-server-http/`             | Default-Server (`default-server-http.conf`), nach den Konfigurationen von Kern und Plugins | Nein                   |
    | `server-http`         | `server-http/`                     | jeder HTTP-`server`-Block (`server.conf`)                                                  | Ja                     |
    | `server-stream`       | `server-stream/`                   | jeder Stream-`server`-Block (`server-stream.conf`)                                         | Ja                     |
    | `modsec`              | `modsec/`                          | ModSecurity-Regeln, nach dem Core Rule Set                                                 | Ja                     |
    | `modsec-crs`          | `modsec-crs/`                      | ModSecurity-Regeln, vor den Regeln des Core Rule Set                                       | Ja, siehe Hinweis      |
    | `crs-plugins-before`  | `crs-plugins-before/`              | ModSecurity-Regeln, vor den CRS-Plugins                                                    | Ja, siehe Hinweis      |
    | `crs-plugins-after`   | `crs-plugins-after/`               | ModSecurity-Regeln, nach den CRS-Plugins                                                   | Ja, siehe Hinweis      |

    `modsec-crs` wird nur bei `USE_MODSECURITY_CRS=yes` gelesen. `crs-plugins-before` und `crs-plugins-after` benötigen zusätzlich `USE_MODSECURITY_CRS_PLUGINS=yes` und eine andere Version des Core Rule Set als 3. Bei `USE_MODSECURITY_GLOBAL_CRS=yes` werden diese drei Typen einmal für alle Dienste geladen: Nur der Ordner der obersten Ebene wird gelesen, ein Dienst-Unterordner wird ignoriert. `modsec` behält seinen Dienst-Unterordner.

    **Prüfen, ob eine Datei aktiv ist**

    Prüfen Sie mit `nginx -T`, ob NGINX Ihre Datei von der Festplatte einbindet und die Include-Pfade stimmen. Der Befehl prüft die aktuellen Konfigurationsdateien auf der Festplatte und gibt sie aus, nicht die von den laufenden Worker-Prozessen geladene Konfiguration. NGINX markiert jede eingebundene Datei mit einer Zeile `# configuration file <Pfad>:`:

    ```shell
    sudo nginx -T 2>&1 | grep -A 3 "configuration file /etc/bunkerweb/configs/server-http/hello-world.conf"
    ```

    Wird nichts ausgegeben, prüfen Sie Ordner, `.conf`-Endung und Berechtigungen und laden Sie den Scheduler erneut.

    Um sicherzustellen, dass die Datei angewendet wurde, prüfen Sie, ob das Scheduler-Log (`journalctl -u bunkerweb-scheduler`) ein erfolgreiches Neuladen meldet und die Weboberfläche keine teilweise Anwendung anzeigt. Senden Sie anschließend eine Anfrage, die die Konfiguration nutzt, und prüfen Sie das erwartete Ergebnis. Ersetzen Sie für das obige Beispiel `/hello` den Namen `www.example.com` durch Ihren Dienstnamen und prüfen Sie, ob der Antworttext `world` lautet:

    ```shell
    curl -i http://www.example.com/hello
    ```

    !!! warning "Eine abgelehnte Konfiguration behält die vorherige"
        Jeder `upstream`-Name muss über alle benutzerdefinierten Konfigurationen hinweg eindeutig sein. Zwei `upstream`-Blöcke mit demselben Namen lassen NGINX die neue Konfiguration ablehnen, und das Neuladen schlägt fehl. Die Instanzen, die sie ablehnen, laufen mit der letzten funktionierenden Konfiguration weiter, und die Weboberfläche weist darauf hin, dass die Änderungen nur auf einigen Instanzen (oder auf keiner) angewendet wurden. Den Grund finden Sie in den Scheduler-Logs (`journalctl -u bunkerweb-scheduler`).

=== "All-in-one"

    Bei Verwendung des [All-in-one-Images](integrations.md#all-in-one-aio-image) haben Sie zwei Möglichkeiten, benutzerdefinierte Konfigurationen hinzuzufügen:

    -   Verwendung spezifischer Einstellungen `*_CUSTOM_CONF_*` als Umgebungsvariablen beim Ausführen des Containers (empfohlen).
    -   Schreiben von `.conf`-Dateien in das Verzeichnis `/data/configs/` innerhalb des an `/data` gemounteten Volumes.

    **Verwendung von Einstellungen (Umgebungsvariablen)**

    Die zu verwendenden Einstellungen müssen dem Muster `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>` folgen:

    -   `<SITE>`: Optionaler primärer Servername, wenn der Multisite-Modus aktiviert ist und die Konfiguration auf einen bestimmten Dienst angewendet werden soll.
    -   `<TYPE>`: Der Typ der Konfiguration, akzeptierte Werte sind `HTTP`, `DEFAULT_SERVER_HTTP`, `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER`, `STREAM` und `SERVER_STREAM`.
    -   `<NAME>`: Der Name der Konfiguration ohne die `.conf`-Endung.

    Hier ist ein Dummy-Beispiel beim Ausführen des All-in-one-Containers:

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -e "CUSTOM_CONF_SERVER_HTTP_hello-world=location /hello { \
            default_type 'text/plain'; \
            content_by_lua_block { \
              ngx.say('world'); \
            } \
          }" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen angewendet werden.

    **Verwendung von Dateien**

    Als Erstes müssen Sie die Ordner erstellen:

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Sie können nun Ihre Konfigurationen schreiben:

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Da der Scheduler als unprivilegierter Benutzer mit UID und GID 101 läuft, müssen Sie die Berechtigungen bearbeiten:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Beim Starten des Scheduler-Containers müssen Sie den Ordner an `/data` mounten:

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v ./bw-data:/data \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

=== "Docker"

    Bei Verwendung der [Docker-Integration](integrations.md#docker) haben Sie zwei Möglichkeiten, benutzerdefinierte Konfigurationen hinzuzufügen:

    -   Verwendung spezifischer Einstellungen `*_CUSTOM_CONF_*` als Umgebungsvariablen (empfohlen)
    -   Schreiben von `.conf`-Dateien in das an `/data` des Schedulers gemountete Volume

    **Verwendung von Einstellungen**

    Die zu verwendenden Einstellungen müssen dem Muster `<SITE>_CUSTOM_CONF_<TYPE>_<NAME>` folgen:

    -   `<SITE>`: Optionaler primärer Servername, wenn der Multisite-Modus aktiviert ist und die Konfiguration auf einen bestimmten Dienst angewendet werden soll
    -   `<TYPE>`: Der Typ der Konfiguration, akzeptierte Werte sind `HTTP`, `DEFAULT_SERVER_HTTP`, `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER`, `STREAM` und `SERVER_STREAM`
    -   `<NAME>`: Der Name der Konfiguration ohne die `.conf`-Endung

    Hier ist ein Dummy-Beispiel mit einer `docker-compose`-Datei:

    ```yaml
    ...
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      environment:
        - |
          CUSTOM_CONF_SERVER_HTTP_hello-world=
          location /hello {
            default_type 'text/plain';
            content_by_lua_block {
              ngx.say('world')
            }
          }
      ...
    ```

    **Verwendung von Dateien**

    Als Erstes müssen Sie die Ordner erstellen:

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Sie können nun Ihre Konfigurationen schreiben:

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Da der Scheduler als unprivilegierter Benutzer mit UID und GID 101 läuft, müssen Sie die Berechtigungen bearbeiten:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Beim Starten des Scheduler-Containers müssen Sie den Ordner an `/data` mounten:

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Docker autoconf"

    Bei Verwendung der [Docker-Autoconf-Integration](integrations.md#docker-autoconf) haben Sie zwei Möglichkeiten, benutzerdefinierte Konfigurationen hinzuzufügen:

    -   Verwendung spezifischer Einstellungen `*_CUSTOM_CONF_*` als Labels (am einfachsten)
    -   Schreiben von `.conf`-Dateien in das an `/data` des Schedulers gemountete Volume

    **Verwendung von Labels**

    !!! warning "Einschränkungen bei der Verwendung von Labels"
        Bei der Verwendung von Labels mit der Docker-Autoconf-Integration können Sie nur benutzerdefinierte Konfigurationen für den entsprechenden Webdienst anwenden. Das Anwenden von **http**-, **default-server-http**-, **stream**- oder globalen Konfigurationen (wie **server-http** oder **server-stream** für alle Dienste) ist nicht möglich: Dafür müssen Sie Dateien mounten.

    Die zu verwendenden Labels müssen dem Muster `bunkerweb.CUSTOM_CONF_<TYPE>_<NAME>` folgen:

    -   `<TYPE>`: Der Typ der Konfiguration, akzeptierte Werte sind `SERVER_HTTP`, `MODSEC`, `MODSEC_CRS`, `CRS_PLUGINS_BEFORE`, `CRS_PLUGINS_AFTER` und `SERVER_STREAM`
    -   `<NAME>`: Der Name der Konfiguration ohne die `.conf`-Endung

    Hier ist ein Dummy-Beispiel mit einer `docker-compose`-Datei:

    ```yaml
    myapp:
      image: bunkerity/bunkerweb-hello:v1.0
      labels:
        - |
          bunkerweb.CUSTOM_CONF_SERVER_HTTP_hello-world=
          location /hello {
            default_type 'text/plain';
            content_by_lua_block {
                ngx.say('world')
            }
          }
      ...
    ```

    **Verwendung von Dateien**

    Als Erstes müssen Sie die Ordner erstellen:

    ```shell
    mkdir -p ./bw-data/configs/server-http
    ```

    Sie können nun Ihre Konfigurationen schreiben:

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" > ./bw-data/configs/server-http/hello-world.conf
    ```

    Da der Scheduler als unprivilegierter Benutzer mit UID und GID 101 läuft, müssen Sie die Berechtigungen bearbeiten:

    ```shell
    chown -R root:101 bw-data && \
    chmod -R 770 bw-data
    ```

    Beim Starten des Scheduler-Containers müssen Sie den Ordner an `/data` mounten:

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      volumes:
        - ./bw-data:/data
      ...
    ```

=== "Kubernetes"

    Bei Verwendung der [Kubernetes-Integration](integrations.md#kubernetes)
    werden benutzerdefinierte Konfigurationen über [ConfigMap](https://kubernetes.io/docs/concepts/configuration/configmap/) verwaltet.

    Sie müssen die ConfigMap nicht in einen Pod einbinden (z. B. als Umgebungsvariable oder Volume).
    Der Autoconf-Pod lauscht auf ConfigMap-Ereignisse und aktualisiert die Konfiguration, sobald Änderungen erkannt werden.

    Annotieren Sie jede ConfigMap, die vom Ingress-Controller verwaltet werden soll:

    - `bunkerweb.io/CONFIG_TYPE`: Pflichtfeld. Wählen Sie einen unterstützten Typ (`http`, `server-http`, `default-server-http`, `modsec`,
      `modsec-crs`, `crs-plugins-before`, `crs-plugins-after`, `stream`, `server-stream` oder `settings`).
    - `bunkerweb.io/CONFIG_SITE`: Optional. Setzen Sie den primären Servernamen (wie in Ihrem `Ingress` deklariert),
      um die Konfiguration auf diesen Dienst zu beschränken; lassen Sie den Wert weg, um sie global anzuwenden.

    Hier ist das Beispiel:

    ```yaml
    apiVersion: v1
    kind: ConfigMap
    metadata:
      name: cfg-bunkerweb-all-server-http
      annotations:
        bunkerweb.io/CONFIG_TYPE: "server-http"
    data:
      myconf: |
      location /hello {
        default_type 'text/plain';
        content_by_lua_block {
          ngx.say('world')
        }
      }
    ```

    !!! info "So funktioniert die Synchronisierung"
        - Der Ingress-Controller überwacht fortlaufend alle annotierten ConfigMaps.
        - Wenn die Umgebungsvariable `NAMESPACES` gesetzt ist, werden nur ConfigMaps aus diesen Namespaces berücksichtigt.
        - Beim Erstellen oder Aktualisieren einer verwalteten ConfigMap wird die Konfiguration sofort neu geladen.
        - Das Löschen der ConfigMap – oder das Entfernen der Annotation `bunkerweb.io/CONFIG_TYPE` – entfernt die zugehörige benutzerdefinierte Konfiguration.
        - Wenn `bunkerweb.io/CONFIG_SITE` gesetzt ist, muss der referenzierte Dienst bereits existieren;
          andernfalls wird die ConfigMap ignoriert, bis der Dienst verfügbar ist.

    !!! tip "Benutzerdefinierte zusätzliche Konfiguration"
        Seit Version `1.6.0` können Sie Einstellungen hinzufügen oder überschreiben, indem Sie eine ConfigMap mit `bunkerweb.io/CONFIG_TYPE=settings` annotieren.
        Der Autoconf-Ingress-Controller liest jeden Eintrag unter `data` und behandelt ihn wie eine Umgebungsvariable:

        - Ohne `bunkerweb.io/CONFIG_SITE` werden alle Schlüssel global angewendet.
        - Wenn `bunkerweb.io/CONFIG_SITE` gesetzt ist, fügt der Controller nicht bereits spezifischen Schlüsseln automatisch das Präfix `<Servername>_` hinzu (alle `/` werden dabei durch `_` ersetzt). Fügen Sie das Präfix selbst hinzu, wenn Sie globale und dienstspezifische Schlüssel in derselben ConfigMap mischen möchten.
        - Ungültige Namen oder Werte werden übersprungen und als Warnung in den Autoconf-Protokollen ausgegeben.

        Hier ist ein Beispiel:

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: cfg-bunkerweb-extra-settings
          annotations:
            bunkerweb.io/CONFIG_TYPE: "settings"
        data:
          USE_ANTIBOT: "captcha" # Multisite-Einstellung, die auf alle Dienste angewendet wird, die sie nicht überschreiben
          USE_REDIS: "yes" # Globale Einstellung, die global angewendet wird
          ...
        ```

=== "Swarm"

    !!! warning "Veraltet"
        Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

        **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

    Bei Verwendung der [Swarm-Integration](integrations.md#swarm) werden benutzerdefinierte Konfigurationen über [Docker Configs](https://docs.docker.com/engine/swarm/configs/) verwaltet.

    Um es einfach zu halten, müssen Sie die Config nicht einmal an einen Dienst anhängen: Der Autoconf-Dienst lauscht auf Config-Ereignisse und aktualisiert die benutzerdefinierten Konfigurationen bei Bedarf.

    Beim Erstellen einer Config müssen Sie spezielle Labels hinzufügen:

    *   **bunkerweb.CONFIG_TYPE**: Muss auf einen gültigen Typ für benutzerdefinierte Konfigurationen gesetzt werden (http, server-http, default-server-http, modsec, modsec-crs, crs-plugins-before, crs-plugins-after, stream, server-stream oder settings)
    *   **bunkerweb.CONFIG_SITE**: Auf einen Servernamen setzen, um die Konfiguration auf diesen spezifischen Server anzuwenden (optional, wird global angewendet, wenn nicht gesetzt)

    Hier ist das Beispiel:

    ```nginx
    echo "location /hello {
      default_type 'text/plain';
      content_by_lua_block {
        ngx.say('world')
      }
    }" | docker config create -l bunkerweb.CONFIG_TYPE=server-http my-config -
    ```

    Es gibt keinen Aktualisierungsmechanismus: Die Alternative besteht darin, eine vorhandene Konfiguration mit `docker config rm` zu entfernen und sie dann neu zu erstellen.

### ModSecurity-Regel-IDs {#modsecurity-rule-ids}

Jede ModSecurity-Regel hat eine numerische ID, und ModSecurity lädt nicht zwei `SecRule`-Direktiven mit derselben ID: Das Neuladen bricht mit `Rule id: N is duplicated` ab. Die ID einer `SecAction` prüft es nicht. BunkerWeb, das OWASP Core Rule Set (CRS), die CRS-Plugins und Ihre eigenen Regeln teilen sich einen ID-Raum, daher hat jeder Eigentümer einen reservierten Bereich.

**Von anderen reservierte Bereiche**

| Bereich             | Eigentümer                                                                                         |
| ------------------- | -------------------------------------------------------------------------------------------------- |
| 1-99.999            | Nur für lokale Nutzung. Verwenden Sie diesen Bereich nie für Regeln, die Sie an andere weitergeben |
| 900.000-999.999     | OWASP CRS                                                                                          |
| 1.000.000-1.009.999 | Red Hat                                                                                            |
| 1.010.000-1.999.999 | Kemp                                                                                               |
| 2.000.000-2.999.999 | Trustwave SpiderLabs                                                                               |
| 9.500.000-9.999.999 | CRS-Plugins, in Blöcken von 1.000 IDs. Der Incubator hat 9.900.000-9.999.999                       |

Quellen: die [`id`-Aktion im ModSecurity-Referenzhandbuch](https://modsecurity.org/docs/3-reference-manual/3-5-actions/), die [CRS-Plugin-Registry](https://github.com/coreruleset/plugin-registry) und das [CRS-Template-Plugin](https://github.com/coreruleset/template-plugin).

**BunkerWeb-Bereich: 9.800.000-9.899.999**

BunkerWeb liefert seine eigenen Regeln im Teil 9.800.000-9.899.999 des CRS-Plugin-Bereichs aus, den kein registriertes Plugin nutzt. Zuerst kommt der BunkerWeb-Kern, dann die PRO-Plugins, die externen Plugins und die Community-Templates:

| Bereich             | Verwendet von                                                                                 |
| ------------------- | --------------------------------------------------------------------------------------------- |
| 9.800.000-9.809.999 | BunkerWeb OSS-Kern                                                                            |
| 9.810.000-9.839.999 | BunkerWeb PRO-Plugins                                                                         |
| 9.840.000-9.849.999 | Externe Plugins ([bunkerweb-plugins](https://github.com/bunkerity/bunkerweb-plugins))         |
| 9.850.000-9.899.999 | Community-Templates ([bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates)) |

Jede Komponente hat einen Block von 1.000 IDs. Innerhalb eines Blocks sind `000`-`099` für Initialisierungsregeln, `100`-`499` für Anfrageregeln und `500`-`999` für Antwortregeln vorgesehen. Neue Blöcke werden der Reihe nach vergeben. Vergebene Blöcke:

| Block        | Komponente                                            | Art                |
| ------------ | ----------------------------------------------------- | ------------------ |
| 9.800.000    | `modsecurity`                                         | OSS-Kern           |
| 9.801.000    | `antibot`                                             | OSS-Kern           |
| 9.802.000    | `ui`                                                  | OSS-Kern           |
| 9.803.000    | `templates` (integrierte Vorlagen)                    | OSS-Kern           |
| 9.810.000    | `custom_pages`                                        | PRO-Plugin         |
| 9.811.000    | `saml`                                                | PRO-Plugin         |
| 9.840.000    | `coraza`                                              | Externes Plugin    |
| Ab 9.850.000 | Ein Block pro Template, in alphabetischer Reihenfolge | Community-Template |

Das Projekt [bunkerweb-templates](https://github.com/bunkerity/bunkerweb-templates) vergibt die Template-Blöcke.

**Was Sie in Ihren Konfigurationen tun sollten**

- Geben Sie Ihren eigenen Regeln eine ID von 1 bis 99.999, die keine andere Ihrer benutzerdefinierten Konfigurationen verwendet. BunkerWeb liefert in diesem Bereich keine Regel aus.
- Schreiben Sie Laufzeit-Ausschlüsse (`ctl:ruleRemoveById`, `ctl:ruleRemoveByTag`, `ctl:ruleRemoveTargetById` und ähnliche) in eine benutzerdefinierte Konfiguration vom Typ `modsec-crs`, die vor dem CRS geladen wird, mit `phase:1,pass,t:none,nolog`. Ein Laufzeit-Ausschluss muss spätestens vor der Regel laufen, die er betrifft.
- Schreiben Sie Start-Ausschlüsse (`SecRuleRemoveById`, `SecRuleRemoveByTag`, `SecRuleUpdateTargetById` und `SecRuleUpdateTargetByTag`) in eine benutzerdefinierte Konfiguration vom Typ `modsec`, die nach dem CRS geladen wird.
- Setzen Sie nicht erneut, was BunkerWeb bereits setzt: die erlaubten Methoden (Regel `9800400`, verwenden Sie `ALLOWED_METHODS`) und, mit HTTP/3 bei CRS-Version 3, die erlaubten HTTP-Versionen (Regel `900230`). Beide sind `SecAction`, daher löst eine zweite Regel mit derselben ID keinen Fehler aus, und der Wert von BunkerWeb hat Vorrang vor Ihrem aus `modsec-crs`.

**In 1.6.18 geänderte IDs**

Frühere Versionen verwendeten IDs aus Bereichen, die anderen gehören. Wenn eine Ihrer Konfigurationen auf eine alte ID verweist, zum Beispiel `SecRuleRemoveById 200002`, ersetzen Sie sie durch die neue:

| Alte ID                                     | Neue ID                                     |
| ------------------------------------------- | ------------------------------------------- |
| 1000                                        | 9800000                                     |
| 200000, 200001                              | 9800010, 9800011                            |
| 1007783                                     | 9800100                                     |
| 200002 - 200006                             | 9800200 - 9800204                           |
| 1010                                        | 9801500                                     |
| 1007770 - 1007782                           | 9802100 - 9802112                           |
| 2007771, 2007772, 2007773, 2007775, 2007778 | 9803100, 9803101, 9803102, 9803103, 9803104 |

## Viele Dienste in der Produktion betreiben {#running-many-services-in-production}

### Globales CRS

!!! warning "CRS-Plugins"
    Wenn das CRS global geladen wird, werden **CRS-Plugins nicht unterstützt**. Wenn Sie sie verwenden müssen, müssen Sie das CRS pro Dienst laden.

Wenn Sie BunkerWeb in der Produktion mit einer großen Anzahl von Diensten verwenden und die **ModSecurity-Funktion global** mit CRS-Regeln aktivieren, kann die zum Laden der BunkerWeb-Konfigurationen erforderliche Zeit zu lang werden, was möglicherweise zu einem Timeout führt.

Die Problemumgehung besteht darin, die CRS-Regeln global anstatt pro Dienst zu laden. Dieses Verhalten ist aus Gründen der Abwärtskompatibilität standardmäßig nicht aktiviert und weil es einen Nachteil hat: Wenn Sie das globale Laden von CRS-Regeln aktivieren, **ist es nicht mehr möglich, modsec-crs-Regeln** (die vor den CRS-Regeln ausgeführt werden) pro Dienst zu definieren. Diese Einschränkung kann jedoch umgangen werden, indem globale `modsec-crs`-Ausschlussregeln wie diese geschrieben werden:

```
SecRule REQUEST_FILENAME "@rx ^/somewhere$" "nolog,phase:4,allow,id:100,chain"
SecRule REQUEST_HEADERS:Host "@rx ^app1\.example\.com$" "nolog"
```

Sie können das globale Laden von CRS-Regeln aktivieren, indem Sie `USE_MODSECURITY_GLOBAL_CRS` auf `yes` setzen.

### `max_allowed_packet` für MariaDB/MySQL anpassen

Es scheint, dass der Standardwert für den Parameter `max_allowed_packet` in MariaDB- und MySQL-Datenbankservern nicht ausreicht, wenn BunkerWeb mit einer großen Anzahl von Diensten verwendet wird.

Wenn Sie Fehler wie diesen feststellen, insbesondere auf dem Scheduler:

```
[Warning] Aborted connection 5 to db: 'db' user: 'bunkerweb' host: '172.20.0.4' (Got a packet bigger than 'max_allowed_packet' bytes)
```

Sie müssen den `max_allowed_packet` auf Ihrem Datenbankserver erhöhen.

Der empfohlene Wert ist `67108864` Bytes (64 MiB). Wenn die Datenbank in einem Container läuft, setzen Sie ihn über die `command:`-Direktive:

```yaml
bw-db:
    image: mariadb:11
    command: --max-allowed-packet=67108864
    ...
```

Bei einer lokal installierten oder externen Datenbank fügen Sie die Einstellung stattdessen zur Serverkonfiguration hinzu (zum Beispiel in einer eigenen Datei unter `/etc/mysql/mariadb.conf.d/` oder `/etc/my.cnf.d/`):

```ini
[mysqld]
max_allowed_packet = 64M
```

## Persistenz von Sperren und Berichten {#persistence-of-bans-and-reports}

Standardmäßig speichert BunkerWeb Sperren und Berichte in einem lokalen Lua-Datenspeicher. Obwohl dies einfach und effizient ist, bedeutet diese Einrichtung, dass Daten verloren gehen, wenn die Instanz neu gestartet wird. Um sicherzustellen, dass Sperren und Berichte über Neustarts hinweg bestehen bleiben, können Sie BunkerWeb so konfigurieren, dass ein entfernter [Redis](https://redis.io/)- oder [Valkey](https://valkey.io/)-Server verwendet wird.

**Warum Redis/Valkey verwenden?**

Redis und Valkey sind leistungsstarke In-Memory-Datenspeicher, die häufig als Datenbanken, Caches und Message Broker verwendet werden. Sie sind hoch skalierbar und unterstützen eine Vielzahl von Datenstrukturen, darunter:

-   **Strings**: Grundlegende Schlüssel-Wert-Paare.
-   **Hashes**: Feld-Wert-Paare innerhalb eines einzelnen Schlüssels.
-   **Listen**: Geordnete Sammlungen von Zeichenketten.
-   **Mengen**: Ungeordnete Sammlungen von eindeutigen Zeichenketten.
-   **Sortierte Mengen**: Geordnete Sammlungen mit Bewertungen.

Durch die Nutzung von Redis oder Valkey kann BunkerWeb Sperren, Berichte und Cache-Daten dauerhaft speichern und so Haltbarkeit und Skalierbarkeit gewährleisten.

**Aktivieren der Redis/Valkey-Unterstützung**

Um die Unterstützung für Redis oder Valkey zu aktivieren, konfigurieren Sie die folgenden Einstellungen in Ihrer BunkerWeb-Konfigurationsdatei:

```conf
# Redis/Valkey-Unterstützung aktivieren
USE_REDIS=yes

# Redis/Valkey-Server-Hostname oder IP-Adresse
REDIS_HOST=<hostname>

# Redis/Valkey-Server-Portnummer (Standard: 6379)
REDIS_PORT=6379

# Redis/Valkey-Datenbanknummer (Standard: 0)
REDIS_DATABASE=0
```

-   **`USE_REDIS`**: Auf `yes` setzen, um die Redis/Valkey-Integration zu aktivieren.
-   **`REDIS_HOST`**: Geben Sie den Hostnamen oder die IP-Adresse des Redis/Valkey-Servers an.
-   **`REDIS_PORT`**: Geben Sie die Portnummer für den Redis/Valkey-Server an. Standard ist `6379`.
-   **`REDIS_DATABASE`**: Geben Sie die zu verwendende Redis/Valkey-Datenbanknummer an. Standard ist `0`.

Wenn Sie erweiterte Einstellungen wie Authentifizierung, SSL/TLS-Unterstützung oder den Sentinel-Modus benötigen, finden Sie detaillierte Anleitungen in der [Dokumentation zu den Redis-Plugin-Einstellungen](features.md#redis).

### Sperren als JSON exportieren

Mit `bwcli bans --json` wird ein einzelnes JSON-Objekt auf der Standardausgabe ausgegeben, gruppiert nach Instanz und mit einem Eintrag `redis`, wenn Redis-Sperren abgerufen werden. Jede Quelle enthält ein nach `date` sortiertes Array von Sperreinträgen. Die von der Quelle gelieferten Felder bleiben erhalten, etwa `ip`, `country`, `date`, `exp`, `permanent`, `reason`, `service`, `ban_scope` und `kind`. Bei Erfolg endet der Befehl mit Status 0. Bei einem Fehler endet er mit einem Status ungleich null und schreibt eine Fehlermeldung auf die Standardfehlerausgabe. Ohne `--json` behält `bwcli bans` seine formatierte Ausgabe bei.

## UDP/TCP-Anwendungen schützen

!!! example "Experimentelles Feature"

      Dieses Feature ist nicht produktionsreif. Fühlen Sie sich frei, es zu testen und uns Fehler über [Issues](https://github.com/bunkerity/bunkerweb/issues) im GitHub-Repository zu melden.

BunkerWeb bietet die Möglichkeit, als **generischer UDP/TCP-Reverse-Proxy** zu fungieren, sodass Sie alle netzwerkbasierten Anwendungen schützen können, die mindestens auf Schicht 4 des OSI-Modells arbeiten. Anstelle des "klassischen" HTTP-Moduls verwendet BunkerWeb das [Stream-Modul](https://nginx.org/en/docs/stream/ngx_stream_core_module.html) von NGINX.

Es ist wichtig zu beachten, dass **nicht alle Einstellungen und Sicherheitsfunktionen bei Verwendung des Stream-Moduls verfügbar sind**. Weitere Informationen hierzu finden Sie in den [Features](features.md)-Abschnitten der Dokumentation.

Die Konfiguration eines einfachen Reverse-Proxys ist der HTTP-Einrichtung sehr ähnlich, da dieselben Einstellungen verwendet werden: `USE_REVERSE_PROXY=yes` und `REVERSE_PROXY_HOST=myapp:9000`. Selbst wenn BunkerWeb hinter einem Load Balancer positioniert ist, bleiben die Einstellungen gleich (wobei das **PROXY-Protokoll** aus offensichtlichen Gründen die unterstützte Option ist).

Darüber hinaus werden die folgenden spezifischen Einstellungen verwendet:

-   `SERVER_TYPE=stream`: aktiviert den `stream`-Modus (generisches UDP/TCP) anstelle des `http`-Modus (Standard)
-   `LISTEN_STREAM_PORT=4242`: der lauschende "einfache" (ohne SSL/TLS) Port, auf dem BunkerWeb lauschen wird
-   `LISTEN_STREAM_PORT_SSL=4343`: der lauschende "ssl/tls"-Port, auf dem BunkerWeb lauschen wird
-   `USE_UDP=no`: lauscht auf UDP-Pakete und leitet sie anstelle von TCP weiter

Eine vollständige Liste der Einstellungen für den `stream`-Modus finden Sie im Abschnitt [Features](features.md) der Dokumentation.

!!! tip "mehrere lauschende Ports"

    Seit Version `1.6.0` unterstützt BunkerWeb mehrere lauschende Ports für den `stream`-Modus. Sie können sie mit den Einstellungen `LISTEN_STREAM_PORT` und `LISTEN_STREAM_PORT_SSL` angeben.

    Hier ist ein Beispiel:

    ```conf
    ...
    LISTEN_STREAM_PORT=4242
    LISTEN_STREAM_PORT_SSL=4343
    LISTEN_STREAM_PORT_1=4244
    LISTEN_STREAM_PORT_SSL_1=4344
    ...
    ```

=== "All-in-one"

    Sie müssen die Einstellungen zu den Umgebungsvariablen hinzufügen, wenn Sie den All-in-one-Container ausführen. Sie müssen auch die Stream-Ports freigeben.

    Dieses Beispiel konfiguriert BunkerWeb, um zwei Stream-basierte Anwendungen, `app1.example.com` und `app2.example.com`, zu proxieren.

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -e SERVICE_UI="no" \
        -e SERVER_NAME="app1.example.com app2.example.com" \
        -e MULTISITE="yes" \
        -e USE_REVERSE_PROXY="yes" \
        -e SERVER_TYPE="stream" \
        -e app1.example.com_REVERSE_PROXY_HOST="myapp1:9000" \
        -e app1.example.com_LISTEN_STREAM_PORT="10000" \
        -e app2.example.com_REVERSE_PROXY_HOST="myapp2:9000" \
        -e app2.example.com_LISTEN_STREAM_PORT="20000" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        -p 10000:10000/tcp \
        -p 20000:20000/tcp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen angewendet werden.

    Ihre Anwendungen (`myapp1`, `myapp2`) sollten in separaten Containern laufen (oder anderweitig erreichbar sein) und ihre Hostnamen/IPs (z. B. `myapp1`, `myapp2`, die in `_REVERSE_PROXY_HOST` verwendet werden) müssen vom `bunkerweb-aio`-Container aus auflösbar und erreichbar sein. Dies geschieht typischerweise, indem sie mit einem gemeinsamen Docker-Netzwerk verbunden werden.

    !!! note "UI-Dienst deaktivieren"
        Es wird empfohlen, den UI-Dienst zu deaktivieren (z. B. durch Setzen von `SERVICE_UI=no` als Umgebungsvariable), da die Web-UI nicht mit `SERVER_TYPE=stream` kompatibel ist.

=== "Docker"

    Bei Verwendung der Docker-Integration ist der einfachste Weg, bestehende Netzwerkanwendungen zu schützen, die Dienste zum `bw-services`-Netzwerk hinzuzufügen:

    ```yaml
    x-bw-api-env: &bw-api-env
      # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für alle Dienste zu vermeiden
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"
      # Optionaler API-Token für authentifizierte API-Aufrufe
      API_TOKEN: ""

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080" # Behalten, wenn Sie die Let's Encrypt-Automatisierung mit dem http-Challenge-Typ verwenden möchten
          - "10000:10000" # app1
          - "20000:20000" # app2
        labels:
          - "bunkerweb.INSTANCE=yes"
        environment:
          <<: *bw-api-env
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Diese Einstellung ist obligatorisch, um die BunkerWeb-Instanz anzugeben
          SERVER_NAME: "app1.example.com app2.example.com"
          MULTISITE: "yes"
          USE_REVERSE_PROXY: "yes" # Wird auf alle Dienste angewendet
          SERVER_TYPE: "stream" # Wird auf alle Dienste angewendet
          app1.example.com_REVERSE_PROXY_HOST: "myapp1:9000"
          app1.example.com_LISTEN_STREAM_PORT: "10000"
          app2.example.com_REVERSE_PROXY_HOST: "myapp2:9000"
          app2.example.com_LISTEN_STREAM_PORT: "20000"
        volumes:
          - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe

      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services

    volumes:
      bw-storage:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
    ```

=== "Docker autoconf"

    Bevor Sie den [Docker-Autoconf-Integrations](integrations.md#docker-autoconf)-Stack auf Ihrer Maschine ausführen, müssen Sie die Ports bearbeiten:

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080" # Behalten, wenn Sie die Let's Encrypt-Automatisierung mit dem http-Challenge-Typ verwenden möchten
          - "10000:10000" # app1
          - "20000:20000" # app2
    ...
    ```

    Sobald der Stack läuft, können Sie Ihre bestehenden Anwendungen mit dem `bw-services`-Netzwerk verbinden und BunkerWeb mit Labels konfigurieren:

    ```yaml
    services:
      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services
        labels:
          - "bunkerweb.SERVER_NAME=app1.example.com"
          - "bunkerweb.SERVER_TYPE=stream"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_HOST=myapp1:9000"
          - "bunkerweb.LISTEN_STREAM_PORT=10000"

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services
        labels:
          - "bunkerweb.SERVER_NAME=app2.example.com"
          - "bunkerweb.SERVER_TYPE=stream"
          - "bunkerweb.USE_REVERSE_PROXY=yes"
          - "bunkerweb.REVERSE_PROXY_HOST=myapp2:9000"
          - "bunkerweb.LISTEN_STREAM_PORT=20000"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

=== "Kubernetes"

    !!! example "Experimentelles Feature"

        Im Moment unterstützen [Ingresses](https://kubernetes.io/docs/concepts/services-networking/ingress/) den `stream`-Modus nicht. **Was wir hier tun, ist ein Workaround, um es zum Laufen zu bringen.**

        Fühlen Sie sich frei, es zu testen und uns Fehler über [Issues](https://github.com/bunkerity/bunkerweb/issues) im GitHub-Repository zu melden.

    Bevor Sie den [Kubernetes-Integrations](integrations.md#kubernetes)-Stack auf Ihrer Maschine ausführen, müssen Sie die Ports an Ihrem Load Balancer öffnen:

    ```yaml
    apiVersion: v1
    kind: Service
    metadata:
      name: lb
    spec:
      type: LoadBalancer
      ports:
        - name: http # Behalten, wenn Sie die Let's Encrypt-Automatisierung mit dem http-Challenge-Typ verwenden möchten
          port: 80
          targetPort: 8080
        - name: app1
          port: 10000
          targetPort: 10000
        - name: app2
          port: 20000
          targetPort: 20000
      selector:
        app: bunkerweb
    ```

    Sobald der Stack läuft, können Sie Ihre Ingress-Ressourcen erstellen:

    ```yaml
    apiVersion: networking.k8s.io/v1
    kind: Ingress
    metadata:
      name: ingress
      namespace: services
      annotations:
        bunkerweb.io/SERVER_TYPE: "stream" # Wird auf alle Dienste angewendet
        bunkerweb.io/app1.example.com_LISTEN_STREAM_PORT: "10000"
        bunkerweb.io/app2.example.com_LISTEN_STREAM_PORT: "20000"
    spec:
      rules:
        - host: app1.example.com
          http:
            paths:
              - path: / # Wird im Stream-Modus nicht verwendet, ist aber erforderlich
                pathType: Prefix
                backend:
                  service:
                    name: svc-app1
                    port:
                      number: 9000
        - host: app2.example.com
          http:
            paths:
              - path: / # Wird im Stream-Modus nicht verwendet, ist aber erforderlich
                pathType: Prefix
                backend:
                  service:
                    name: svc-app2
                    port:
                      number: 9000
    ---
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app1
      namespace: services
      labels:
        app: app1
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app1
      template:
        metadata:
          labels:
            app: app1
        spec:
          containers:
            - name: app1
              image: istio/tcp-echo-server:1.3
              args: ["9000", "app1"]
              ports:
                - containerPort: 9000
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app1
      namespace: services
    spec:
      selector:
        app: app1
      ports:
        - protocol: TCP
          port: 9000
          targetPort: 9000
    ---
    apiVersion: apps/v1
    kind: Deployment
    metadata:
      name: app2
      namespace: services
      labels:
        app: app2
    spec:
      replicas: 1
      selector:
        matchLabels:
          app: app2
      template:
        metadata:
          labels:
            app: app2
        spec:
          containers:
            - name: app2
              image: istio/tcp-echo-server:1.3
              args: ["9000", "app2"]
              ports:
                - containerPort: 9000
    ---
    apiVersion: v1
    kind: Service
    metadata:
      name: svc-app2
      namespace: services
    spec:
      selector:
        app: app2
      ports:
        - protocol: TCP
          port: 9000
          targetPort: 9000
    ```

=== "Linux"

    Sie müssen die Einstellungen zur Datei `/etc/bunkerweb/variables.env` hinzufügen:

    ```conf
    ...
    SERVER_NAME=app1.example.com app2.example.com
    MULTISITE=yes
    USE_REVERSE_PROXY=yes
    SERVER_TYPE=stream
    app1.example.com_REVERSE_PROXY_HOST=myapp1.domain.or.ip:9000
    app1.example.com_LISTEN_STREAM_PORT=10000
    app2.example.com_REVERSE_PROXY_HOST=myapp2.domain.or.ip:9000
    app2.example.com_LISTEN_STREAM_PORT=20000
    ...
    ```

    Überprüfen wir nun den Status des Schedulers:

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    Wenn er bereits läuft, können wir ihn neu laden:

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Andernfalls müssen wir ihn starten:

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Veraltet"
        Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

        **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

    Bevor Sie den [Swarm-Integrations](integrations.md#swarm)-Stack auf Ihrer Maschine ausführen, müssen Sie die Ports bearbeiten:

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          # Behalten, wenn Sie die Let's Encrypt-Automatisierung mit dem http-Challenge-Typ verwenden möchten
          - published: 80
            target: 8080
            mode: host
            protocol: tcp
          # app1
          - published: 10000
            target: 10000
            mode: host
            protocol: tcp
          # app2
          - published: 20000
            target: 20000
            mode: host
            protocol: tcp
    ...
    ```

    Sobald der Stack läuft, können Sie Ihre bestehenden Anwendungen mit dem `bw-services`-Netzwerk verbinden und BunkerWeb mit Labels konfigurieren:

    ```yaml
    services:

      myapp1:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app1" ]
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
            - "bunkerweb.SERVER_NAME=app1.example.com"
            - "bunkerweb.SERVER_TYPE=stream"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_HOST=myapp1:9000"
            - "bunkerweb.LISTEN_STREAM_PORT=10000"

      myapp2:
        image: istio/tcp-echo-server:1.3
        command: [ "9000", "app2" ]
        networks:
          - bw-services
        deploy:
          placement:
            constraints:
              - "node.role==worker"
          labels:
            - "bunkerweb.SERVER_NAME=app2.example.com"
            - "bunkerweb.SERVER_TYPE=stream"
            - "bunkerweb.USE_REVERSE_PROXY=yes"
            - "bunkerweb.REVERSE_PROXY_HOST=myapp2:9000"
            - "bunkerweb.LISTEN_STREAM_PORT=20000"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## PHP

!!! example "Experimentelles Feature"
	  Im Moment ist die PHP-Unterstützung mit BunkerWeb noch in der Beta-Phase und wir empfehlen Ihnen, wenn möglich eine Reverse-Proxy-Architektur zu verwenden. Übrigens wird PHP für einige Integrationen wie Kubernetes überhaupt nicht unterstützt.

BunkerWeb unterstützt PHP über externe oder entfernte [PHP-FPM](https://www.php.net/manual/en/install.fpm.php)-Instanzen. Wir gehen davon aus, dass Sie bereits mit der Verwaltung solcher Dienste vertraut sind.

 Die folgenden Einstellungen können verwendet werden:

- `REMOTE_PHP` : Hostname der entfernten PHP-FPM-Instanz.
- `REMOTE_PHP_PATH` : Stammordner mit Dateien in der entfernten PHP-FPM-Instanz.
- `REMOTE_PHP_PORT` : Port der entfernten PHP-FPM-Instanz (*Standard ist 9000*).
- `LOCAL_PHP` : Pfad zur lokalen Socket-Datei der PHP-FPM-Instanz.
- `LOCAL_PHP_PATH` : Stammordner mit Dateien in der lokalen PHP-FPM-Instanz.

=== "All-in-one"

    Bei Verwendung des [All-in-one-Images](integrations.md#all-in-one-aio-image) müssen Sie zur Unterstützung von PHP-Anwendungen Folgendes tun:

    -   Mounten Sie Ihre PHP-Dateien in den Ordner `/var/www/html` von BunkerWeb.
    -   Richten Sie einen PHP-FPM-Container für Ihre Anwendung ein und mounten Sie den Ordner mit den PHP-Dateien.
    -   Verwenden Sie die spezifischen Einstellungen `REMOTE_PHP` und `REMOTE_PHP_PATH` als Umgebungsvariablen beim Ausführen von BunkerWeb.

    Wenn Sie den [Multisite-Modus](features.md#multisite-mode) aktivieren, müssen Sie separate Verzeichnisse für jede Ihrer Anwendungen erstellen. Jedes Unterverzeichnis sollte nach dem ersten Wert von `SERVER_NAME` benannt werden. Hier ist ein Dummy-Beispiel:

    ```
    www
    ├── app1.example.com
    │   └── index.php
    └── app2.example.com
        └── index.php

    2 Verzeichnisse, 2 Dateien
    ```

    Wir gehen davon aus, dass sich Ihre PHP-Apps in einem Ordner namens `www` befinden. Bitte beachten Sie, dass Sie die Berechtigungen korrigieren müssen, damit BunkerWeb (UID/GID 101) zumindest Dateien lesen und Ordner auflisten kann und PHP-FPM (UID/GID 33, wenn Sie das `php:fpm`-Image verwenden) der Eigentümer der Dateien und Ordner ist:

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Sie können nun BunkerWeb ausführen, es für Ihre PHP-Anwendung konfigurieren und auch die PHP-Apps ausführen. Sie müssen ein benutzerdefiniertes Docker-Netzwerk erstellen, damit BunkerWeb mit Ihren PHP-FPM-Containern kommunizieren kann.

    ```bash
    # Ein benutzerdefiniertes Netzwerk erstellen
    docker network create php-network

    # PHP-FPM-Container ausführen
    docker run -d --name myapp1-php --network php-network -v ./www/app1.example.com:/app php:fpm
    docker run -d --name myapp2-php --network php-network -v ./www/app2.example.com:/app php:fpm

    # BunkerWeb All-in-one ausführen
    docker run -d \
        --name bunkerweb-aio \
        --network php-network \
        -v ./www:/var/www/html \
        -v bw-storage:/data \
        -e SERVER_NAME="app1.example.com app2.example.com" \
        -e MULTISITE="yes" \
        -e REMOTE_PHP_PATH="/app" \
        -e app1.example.com_REMOTE_PHP="myapp1-php" \
        -e app2.example.com_REMOTE_PHP="myapp2-php" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Bitte beachten Sie, dass Sie, wenn Ihr Container bereits erstellt wurde, ihn löschen und neu erstellen müssen, damit die neuen Umgebungsvariablen angewendet werden.

=== "Docker"

    Bei Verwendung der [Docker-Integration](integrations.md#docker) müssen Sie zur Unterstützung von PHP-Anwendungen Folgendes tun:

    -   Mounten Sie Ihre PHP-Dateien in den Ordner `/var/www/html` von BunkerWeb
    -   Richten Sie einen PHP-FPM-Container für Ihre Anwendung ein und mounten Sie den Ordner mit den PHP-Dateien
    -   Verwenden Sie die spezifischen Einstellungen `REMOTE_PHP` und `REMOTE_PHP_PATH` als Umgebungsvariablen beim Starten von BunkerWeb

    Wenn Sie den [Multisite-Modus](features.md#multisite-mode) aktivieren, müssen Sie separate Verzeichnisse für jede Ihrer Anwendungen erstellen. Jedes Unterverzeichnis sollte nach dem ersten Wert von `SERVER_NAME` benannt werden. Hier ist ein Dummy-Beispiel:

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 Verzeichnisse, 3 Dateien
    ```

    Wir gehen davon aus, dass sich Ihre PHP-Apps in einem Ordner namens `www` befinden. Bitte beachten Sie, dass Sie die Berechtigungen korrigieren müssen, damit BunkerWeb (UID/GID 101) zumindest Dateien lesen und Ordner auflisten kann und PHP-FPM (UID/GID 33, wenn Sie das `php:fpm`-Image verwenden) der Eigentümer der Dateien und Ordner ist:

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Sie können nun BunkerWeb ausführen, es für Ihre PHP-Anwendung konfigurieren und auch die PHP-Apps ausführen:

    ```yaml
    x-bw-api-env: &bw-api-env
      # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für alle Dienste zu vermeiden
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # QUIC
        environment:
          <<: *bw-api-env
        volumes:
          - ./www:/var/www/html
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Diese Einstellung ist obligatorisch, um die BunkerWeb-Instanz anzugeben
          SERVER_NAME: "app1.example.com app2.example.com"
          MULTISITE: "yes"
          REMOTE_PHP_PATH: "/app" # Wird dank der MULTISITE-Einstellung auf alle Dienste angewendet
          app1.example.com_REMOTE_PHP: "myapp1"
          app2.example.com_REMOTE_PHP: "myapp2"
          app3.example.com_REMOTE_PHP: "myapp3"
        volumes:
          - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe

      myapp1:
        image: php:fpm
        volumes:
          - ./www/app1.example.com:/app
        networks:
          - bw-services

      myapp2:
        image: php:fpm
        volumes:
          - ./www/app2.example.com:/app
        networks:
          - bw-services

      myapp3:
        image: php:fpm
        volumes:
          - ./www/app3.example.com:/app
        networks:
          - bw-services

    volumes:
      bw-storage:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24
      bw-services:
        name: bw-services
    ```

=== "Docker autoconf"

    !!! info "Multisite-Modus aktiviert"
        Die [Docker-Autoconf-Integration](integrations.md#docker-autoconf) impliziert die Verwendung des Multisite-Modus: Das Schützen einer PHP-Anwendung ist dasselbe wie das Schützen mehrerer.

    Bei Verwendung der [Docker-Autoconf-Integration](integrations.md#docker-autoconf) müssen Sie zur Unterstützung von PHP-Anwendungen Folgendes tun:

    -   Mounten Sie Ihre PHP-Dateien in den Ordner `/var/www/html` von BunkerWeb
    -   Richten Sie PHP-FPM-Container für Ihre Anwendungen ein und mounten Sie den Ordner mit den PHP-Apps
    -   Verwenden Sie die spezifischen Einstellungen `REMOTE_PHP` und `REMOTE_PHP_PATH` als Labels für Ihren PHP-FPM-Container

    Da die Docker-Autoconf die Verwendung des [Multisite-Modus](features.md#multisite-mode) impliziert, müssen Sie separate Verzeichnisse für jede Ihrer Anwendungen erstellen. Jedes Unterverzeichnis sollte nach dem ersten Wert von `SERVER_NAME` benannt werden. Hier ist ein Dummy-Beispiel:

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 Verzeichnisse, 3 Dateien
    ```

    Sobald die Ordner erstellt sind, kopieren Sie Ihre Dateien und korrigieren Sie die Berechtigungen, damit BunkerWeb (UID/GID 101) zumindest Dateien lesen und Ordner auflisten kann und PHP-FPM (UID/GID 33, wenn Sie das `php:fpm`-Image verwenden) der Eigentümer der Dateien und Ordner ist:

    ```shell
    chown -R 33:101 ./www && \
    find ./www -type f -exec chmod 0640 {} \; && \
    find ./www -type d -exec chmod 0750 {} \;
    ```

    Wenn Sie den BunkerWeb-Autoconf-Stack starten, mounten Sie den Ordner `www` in `/var/www/html` für den **Scheduler**-Container:

    ```yaml
    x-bw-api-env: &bw-api-env
      # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für alle Dienste zu vermeiden
      AUTOCONF_MODE: "yes"
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24"

    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        labels:
          - "bunkerweb.INSTANCE=yes"
        environment:
          <<: *bw-api-env
        volumes:
          - ./www:/var/www/html
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-api-env
          BUNKERWEB_INSTANCES: "" # Wir müssen die BunkerWeb-Instanz hier nicht angeben, da sie automatisch vom Autoconf-Dienst erkannt werden
          SERVER_NAME: "" # Der Servername wird über Dienst-Labels gefüllt
          MULTISITE: "yes" # Obligatorische Einstellung für Autoconf
          DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
        volumes:
          - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-autoconf:
        image: bunkerity/bunkerweb-autoconf:1.6.21-rc1
        depends_on:
          - bunkerweb
          - bw-docker
        environment:
          AUTOCONF_MODE: "yes"
          DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
          DOCKER_HOST: "tcp://bw-docker:2375" # Der Docker-Socket
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-docker
          - bw-db

      bw-docker:
        image: tecnativa/docker-socket-proxy:nightly
        volumes:
          - /var/run/docker.sock:/var/run/docker.sock:ro
        environment:
          CONTAINERS: "1"
          LOG_LEVEL: "warning"
        networks:
          - bw-docker

      bw-db:
        image: mariadb:11
        # Wir setzen die maximal zulässige Paketgröße, um Probleme mit großen Abfragen zu vermeiden
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Denken Sie daran, ein stärkeres Passwort für die Datenbank festzulegen
        volumes:
          - bw-data:/var/lib/mysql
        networks:
          - bw-docker

    volumes:
      bw-data:
      bw-storage:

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
    ```

    Sie können nun Ihre PHP-FPM-Container erstellen, die richtigen Unterordner mounten und Labels verwenden, um BunkerWeb zu konfigurieren:

    ```yaml
    services:
      myapp1:
          image: php:fpm
          volumes:
            - ./www/app1.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp1
          labels:
            - "bunkerweb.SERVER_NAME=app1.example.com"
            - "bunkerweb.REMOTE_PHP=myapp1"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp2:
          image: php:fpm
          volumes:
            - ./www/app2.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp2
          labels:
            - "bunkerweb.SERVER_NAME=app2.example.com"
            - "bunkerweb.REMOTE_PHP=myapp2"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp3:
          image: php:fpm
          volumes:
            - ./www/app3.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp3
          labels:
            - "bunkerweb.SERVER_NAME=app3.example.com"
            - "bunkerweb.REMOTE_PHP=myapp3"
            - "bunkerweb.REMOTE_PHP_PATH=/app"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

=== "Kubernetes"

    !!! warning "PHP wird für Kubernetes nicht unterstützt"
        Die Kubernetes-Integration ermöglicht die Konfiguration über [Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) und der BunkerWeb-Controller unterstützt im Moment nur HTTP-Anwendungen.

=== "Linux"

    Wir gehen davon aus, dass Sie bereits den [Linux-Integrations](integrations.md#linux)-Stack auf Ihrer Maschine laufen haben.

    Standardmäßig sucht BunkerWeb nach Web-Dateien im Ordner `/var/www/html`. Sie können ihn verwenden, um Ihre PHP-Anwendungen zu speichern. Bitte beachten Sie, dass Sie Ihren PHP-FPM-Dienst so konfigurieren müssen, dass er den Benutzer/die Gruppe der laufenden Prozesse und die UNIX-Socket-Datei, die zur Kommunikation mit BunkerWeb verwendet wird, abruft oder festlegt.

    Zunächst müssen Sie sicherstellen, dass Ihre PHP-FPM-Instanz auf die Dateien im Ordner `/var/www/html` zugreifen kann und dass BunkerWeb auf die UNIX-Socket-Datei zugreifen kann, um mit PHP-FPM zu kommunizieren. Wir empfehlen, einen anderen Benutzer wie `www-data` für den PHP-FPM-Dienst festzulegen und der `nginx`-Gruppe Zugriff auf die UNIX-Socket-Datei zu geben. Hier ist die entsprechende PHP-FPM-Konfiguration:

    ```ini
    ...
    [www]
    user = www-data
    group = www-data
    listen = /run/php/php-fpm.sock
    listen.owner = www-data
    listen.group = nginx
    listen.mode = 0660
    ...
    ```

    Vergessen Sie nicht, Ihren PHP-FPM-Dienst neu zu starten:

    ```shell
    systemctl restart php-fpm
    ```

    Wenn Sie den [Multisite-Modus](features.md#multisite-mode) aktivieren, müssen Sie separate Verzeichnisse für jede Ihrer Anwendungen erstellen. Jedes Unterverzeichnis sollte nach dem ersten Wert von `SERVER_NAME` benannt werden. Hier ist ein Dummy-Beispiel:

    ```
    /var/www/html
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 Verzeichnisse, 3 Dateien
    ```

    Bitte beachten Sie, dass Sie die Berechtigungen korrigieren müssen, damit BunkerWeb (Gruppe `nginx`) zumindest Dateien lesen und Ordner auflisten kann und PHP-FPM (Benutzer `www-data`, kann je nach System unterschiedlich sein) der Eigentümer der Dateien und Ordner ist:

    ```shell
    chown -R www-data:nginx /var/www/html && \
    find /var/www/html -type f -exec chmod 0640 {} \; && \
    find /var/www/html -type d -exec chmod 0750 {} \;
    ```

    Sie können nun die Datei `/etc/bunkerweb/variable.env` bearbeiten:

    ```conf
    HTTP_PORT=80
    HTTPS_PORT=443
    DNS_RESOLVERS=86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1
    API_LISTEN_IP=127.0.0.1
    MULTISITE=yes
    SERVER_NAME=app1.example.com app2.example.com app3.example.com
    app1.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app1.example.com_LOCAL_PHP_PATH=/var/www/html/app1.example.com
    app2.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app2.example.com_LOCAL_PHP_PATH=/var/www/html/app2.example.com
    app3.example.com_LOCAL_PHP=/run/php/php-fpm.sock
    app3.example.com_LOCAL_PHP_PATH=/var/www/html/app3.example.com
    ```

    Überprüfen wir nun den Status des Schedulers:

    ```shell
    systemctl status bunkerweb-scheduler
    ```

    Wenn er bereits läuft, können wir ihn neu laden:

    ```shell
    systemctl reload bunkerweb-scheduler
    ```

    Andernfalls müssen wir ihn starten:

    ```shell
    systemctl start bunkerweb-scheduler
    ```

=== "Swarm"

    !!! warning "Veraltet"
        Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

        **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

    !!! info "Multisite-Modus aktiviert"
        Die [Swarm-Integration](integrations.md#docker-autoconf) impliziert die Verwendung des Multisite-Modus: Das Schützen einer PHP-Anwendung ist dasselbe wie das Schützen mehrerer.

    !!! info "Geteiltes Volume"
        Die Verwendung von PHP mit der Docker Swarm-Integration erfordert ein geteiltes Volume zwischen allen BunkerWeb- und PHP-FPM-Instanzen, was in dieser Dokumentation nicht behandelt wird.

    Bei Verwendung von [Swarm](integrations.md#swarm) müssen Sie zur Unterstützung von PHP-Anwendungen Folgendes tun:

    -   Mounten Sie Ihre PHP-Dateien in den Ordner `/var/www/html` von BunkerWeb
    -   Richten Sie PHP-FPM-Container für Ihre Anwendungen ein und mounten Sie den Ordner mit den PHP-Apps
    -   Verwenden Sie die spezifischen Einstellungen `REMOTE_PHP` und `REMOTE_PHP_PATH` als Labels für Ihren PHP-FPM-Container

    Da die Swarm-Integration die Verwendung des [Multisite-Modus](features.md#multisite-mode) impliziert, müssen Sie separate Verzeichnisse für jede Ihrer Anwendungen erstellen. Jedes Unterverzeichnis sollte nach dem ersten Wert von `SERVER_NAME` benannt werden. Hier ist ein Dummy-Beispiel:

    ```
    www
    ├── app1.example.com
    │   └── index.php
    ├── app2.example.com
    │   └── index.php
    └── app3.example.com
        └── index.php

    3 Verzeichnisse, 3 Dateien
    ```

    Als Beispiel gehen wir davon aus, dass Sie einen freigegebenen Ordner auf Ihren Worker-Knoten am Endpunkt `/shared` gemountet haben.

    Sobald die Ordner erstellt sind, kopieren Sie Ihre Dateien und korrigieren Sie die Berechtigungen, damit BunkerWeb (UID/GID 101) zumindest Dateien lesen und Ordner auflisten kann und PHP-FPM (UID/GID 33, wenn Sie das `php:fpm`-Image verwenden) der Eigentümer der Dateien und Ordner ist:

    ```shell
    chown -R 33:101 /shared/www && \
    find /shared/www -type f -exec chmod 0640 {} \; && \
    find /shared/www -type d -exec chmod 0750 {} \;
    ```

    Wenn Sie den BunkerWeb-Stack starten, mounten Sie den Ordner `/shared/www` in `/var/www/html` für den **Scheduler**-Container:

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        volumes:
          - /shared/www:/var/www/html
    ...
    ```

    Sie können nun Ihre PHP-FPM-Dienste erstellen, die richtigen Unterordner mounten und Labels verwenden, um BunkerWeb zu konfigurieren:

    ```yaml
    services:
      myapp1:
          image: php:fpm
          volumes:
            - ./www/app1.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp1
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app1.example.com"
              - "bunkerweb.REMOTE_PHP=myapp1"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp2:
          image: php:fpm
          volumes:
            - ./www/app2.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp2
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app2.example.com"
              - "bunkerweb.REMOTE_PHP=myapp2"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

      myapp3:
          image: php:fpm
          volumes:
            - ./www/app3.example.com:/app
          networks:
            bw-services:
                aliases:
                  - myapp3
          deploy:
            placement:
              constraints:
                - "node.role==worker"
            labels:
              - "bunkerweb.SERVER_NAME=app3.example.com"
              - "bunkerweb.REMOTE_PHP=myapp3"
              - "bunkerweb.REMOTE_PHP_PATH=/app"

    networks:
      bw-services:
        external: true
        name: bw-services
    ```

## IPv6

Standardmäßig lauscht BunkerWeb nur auf IPv4. Setzen Sie `USE_IPV6=yes` (der Name unterscheidet Groß- und Kleinschreibung), um neben den IPv4-Listenern auch IPv6-Listener für HTTP-, HTTPS-, HTTP/3- und Stream-Services hinzuzufügen und NGINX sowie den Lua-Resolver auch AAAA-Einträge abfragen zu lassen. Die Einstellung konfiguriert Ihr Netzwerk nicht: Adressen, Routing, veröffentlichte Ports und Firewall-Regeln bleiben Ihre Aufgabe. Die interne API, die Web-Oberfläche und die öffentliche API haben eigene Bind-Einstellungen (siehe [Reine IPv6-Netzwerke](#ipv6-only)). Ein Service kann auch mit einer IP-Adresse benannt werden (siehe [IP-Adressen als Servicenamen](#ip-service-names)).

!!! info "Testabdeckung"

    Die automatisierten Tests prüfen IPv6 unter Docker, in einem Dual-Stack-Netzwerk und in einem reinen IPv6-Netzwerk: HTTP- und HTTPS-Listener, die echte Client-IP aus `X-Forwarded-For`, IP-Zulassungs- und Sperrlisten (komprimierte, ausgeschriebene und IPv4-gemappte Schreibweise), Sperren über die interne API und `bwcli`, Ratenbegrenzung, ModSecurity, IPv6- und reine AAAA-Upstreams sowie ein eigenständiges Redis für Sperren und Limits.

    Nicht an einem echten IPv6-Setup getestet: Linux-Pakete, All-in-one, Autoconf, Swarm, Kubernetes und Gateway API (sie benötigen einen Dual-Stack-Cluster und `USE_KUBERNETES_FQDN=no`, wenn das DNS Ihres Clusters keine IPv6-Pod-Namen veröffentlicht), HTTP/3- und Stream-Services, Redis Sentinel und Cluster, die Web-Oberfläche und die öffentliche API, Länder-, ASN- und DNSBL-Prüfungen für öffentliche IPv6-Clients sowie die Zertifikatsausstellung. Dort gelten dieselben Einstellungen. Testen Sie Ihr Setup, bevor Sie sich darauf verlassen, und melden Sie Probleme über [Issues](https://github.com/bunkerity/bunkerweb/issues) im GitHub-Repository.

=== "Docker / Autoconf / Swarm"

    Docker aktiviert IPv6 pro Netzwerk. Bei aktuellen Versionen (getestet mit Docker 29.9.2, ohne jede `/etc/docker/daemon.json`) genügt es, auf dem Netzwerk, das den Client-Verkehr trägt, `enable_ipv6: true` und ein IPv6-Subnetz zu deklarieren: kein `experimental`-Flag und kein Neustart von Docker. Die Daemon-Optionen `ipv6`, `fixed-cidr-v6` und `ip6tables` betreffen vor allem das Standard-Bridge-Netzwerk, und ältere Docker-Versionen (nicht getestet) benötigen sie für benutzerdefinierte Netzwerke möglicherweise noch. Prüfen Sie die Docker-Dokumentation für Ihre Version.

    Ein privates IPv6-Subnetz ermöglicht IPv6 nur zwischen den Containern. Ob das Internet erreichbar ist oder Clients über veröffentlichte Ports per IPv6 bedient werden, hängt von IPv6-Routing, Firewall und NAT Ihres Hosts ab und liegt außerhalb dieser Dokumentation.

    Fügen Sie die Einstellung `USE_IPV6` zum Scheduler hinzu und aktivieren Sie IPv6 im Netzwerk `bw-services`. Wenn Sie für das Netzwerk ein IPv4-`subnet` deklarieren, behalten Sie es in derselben `ipam.config`-Liste:

    ```yaml
    services:
      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          USE_IPV6: "yes"

    ...

    networks:
      bw-services:
        name: bw-services
        enable_ipv6: true
        ipam:
          config:
            - subnet: fd00:13:37::/64
              gateway: fd00:13:37::1

    ...
    ```

=== "Linux"

    Sie müssen die Einstellungen zur Datei `/etc/bunkerweb/variables.env` hinzufügen:

    ```conf
    ...
    USE_IPV6=yes
    ...
    ```

    Überprüfen wir den Status von BunkerWeb:

    ```shell
    systemctl status bunkerweb
    ```

    Wenn er bereits läuft, können wir den Scheduler neu starten, damit die NGINX-Konfiguration mit aktiviertem IPv6 neu gerendert wird:

    ```shell
    systemctl restart bunkerweb-scheduler
    ```

    Andernfalls müssen wir ihn starten:

    ```shell
    systemctl start bunkerweb
    ```

### Prüfen, ob IPv6 funktioniert

Listen Sie die Listener auf, auf dem Linux-Host oder im BunkerWeb-Container (`docker compose exec bunkerweb ss -6 -ltn`). Die durch `HTTP_PORT` und `HTTPS_PORT` festgelegten Ports müssen auf `[::]` erscheinen:

```shell
ss -6 -ltn
```

Senden Sie dann eine Anfrage über IPv6 an die Adresse von BunkerWeb, mit dem `Host`-Header eines Ihrer Services (`-g` verhindert, dass curl die eckigen Klammern als Muster behandelt):

```shell
curl -g -6 -H "Host: www.example.com" "http://[<BUNKERWEB_IPV6_ADDRESS>]:<HTTP_PORT>/"
```

Das Zugriffsprotokoll zeigt dann die IPv6-Adresse des Clients.

### IP-Adressen als Servicenamen {#ip-service-names}

Ein Service kann statt mit einem DNS-Namen auch mit einer IPv4- oder IPv6-Adresse benannt werden. Schreiben Sie eine IPv6-Adresse ohne Klammern, in Kleinbuchstaben und in komprimierter Form, so wie ein Client sie im `Host`-Header sendet: `2001:db8::1`, nicht `[2001:db8::1]`, `2001:DB8::1` oder `2001:0db8::1`. BunkerWeb ergänzt die Schreibweise mit Klammern selbst im NGINX-`server_name`. Ein anders geschriebener Name passt nie zum `Host`-Header, und BunkerWeb protokolliert eine Warnung mit der kanonischen Schreibweise. ModSecurity bewertet die CRS-Regel 920350 („Host header is a numeric IP address“) nicht für eine Anfrage, deren `Host` eine der Adressen des Services ist; jeder andere numerische `Host` wird weiterhin bewertet.

!!! warning "Servicespezifische Einstellungen mit Docker Compose"

    Eine Compose-`env_file` kann die servicespezifischen Einstellungen eines mit IPv6 benannten Services nicht übertragen: `2001:db8::1_USE_ANTIBOT=yes` wird am ersten Doppelpunkt getrennt, und die Einstellung geht ohne Fehlermeldung verloren. Verwenden Sie stattdessen `environment:` (Map- oder Listenform), die Web-Oberfläche oder die API. Die Linux-Datei `variables.env` ist nicht betroffen.

Let's Encrypt stellt noch keine Zertifikate für IPv6-Adressen aus: Der Job überspringt einen mit IPv6 benannten Service und protokolliert dies.

### Reine IPv6-Netzwerke {#ipv6-only}

BunkerWeb läuft auch, wenn seine Container keine IPv4-Adresse haben. Das wurde unter Docker getestet, mit dem Core und dem Scheduler in Netzwerken, die mit `enable_ipv4: false` erstellt wurden (Docker 29.9.2, Compose 5.6.1). Beide Container benötigen dieselben Einstellungen sowie feste Adressen, damit die Zulassungsliste und `BUNKERWEB_INSTANCES` gültig bleiben:

```yaml
x-bw-ipv6-env: &bw-ipv6-env
  USE_IPV6: "yes"
  API_LISTEN_IP: "::"
  API_WHITELIST_IP: "::1/128 2001:db8:1::24/128"
  BUNKERWEB_INSTANCES: "[2001:db8:1::10]:5000"
  DNS_RESOLVERS: "[2001:db8:1::20]"

services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    dns:
      - 2001:db8:1::20
    environment:
      <<: *bw-ipv6-env
    networks:
      bw-universe:
        ipv6_address: 2001:db8:1::10

  bw-scheduler:
    image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
    dns:
      - 2001:db8:1::20
    environment:
      <<: *bw-ipv6-env
    networks:
      bw-universe:
        ipv6_address: 2001:db8:1::24

networks:
  bw-universe:
    name: bw-universe
    enable_ipv4: false
    enable_ipv6: true
    ipam:
      config:
        - subnet: 2001:db8:1::/64
```

| Einstellung           | Warum sie nötig ist                                                                                                                                      |
| :-------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_IPV6`            | IPv6-Listener und AAAA-Abfragen.                                                                                                                         |
| `API_LISTEN_IP`       | Die interne API lauscht standardmäßig auf `0.0.0.0`, also nur auf IPv4.                                                                                  |
| `API_WHITELIST_IP`    | Die interne API akzeptiert standardmäßig nur Loopback: Tragen Sie die IPv6-Adresse jedes Aufrufers ein (Scheduler sowie Web-Oberfläche oder Autoconf, falls genutzt). |
| `BUNKERWEB_INSTANCES` | Wo der Scheduler den Core findet. Eine IPv6-Adresse benötigt eckige Klammern und einen Port.                                                             |
| `DNS_RESOLVERS`       | Standard ist der IPv4-Resolver von Docker. NGINX und Lua benötigen einen IPv6-Resolver in eckigen Klammern.                                              |

Auch die `dns:`-Einträge sind wichtig: Der Scheduler und die Jobs nutzen den Resolver des Containers, nicht `DNS_RESOLVERS`. Backends werden dann über IPv6-Adresse oder über einen Namen mit AAAA-Eintrag erreicht: Ein Upstream-Name mit nur einem A-Eintrag scheitert mit einem `502`.

Einige ausgehende Funktionen kontaktieren Server, die bei unserer Prüfung (Oktober 2026) keinen AAAA-Eintrag hatten. Ohne IPv4-Ausgang oder NAT64/DNS64 schlagen ihre Jobs fehl oder nutzen weiter zwischengespeicherte Daten, während der Rest von BunkerWeb weiter ausliefert:

- BunkerNet und anonyme Nutzungsberichte (deaktivieren Sie sie mit `USE_BUNKERNET=no` und `SEND_ANONYMOUS_REPORT=no`).
- Der Download von PRO-Plugins.
- Die Prüfung auf eine neue BunkerWeb-Version.
- Aktualisierungen der Länder- und ASN-Datenbanken (die mitgelieferten oder zwischengespeicherten Datenbanken bleiben in Gebrauch).
- Optionale Funktionen: ZeroSSL-Zertifikate, Downloads von ModSecurity-CRS-Plugins von GitHub, hCaptcha und der mCaptcha-Demoserver.

Bekannte Einschränkung: In einem reinen IPv6-Netzwerk öffnet der Core weiterhin IPv4-Wildcard-Listener auf den TCP-Ports für HTTP und HTTPS sowie auf dem UDP-Port für HTTPS (HTTP/3). Sie transportieren keinen Verkehr, wenn das Netzwerk kein IPv4 hat, aber ein Scanner, der jeden IPv4-Listener beanstandet, meldet sie. Auch das IPv4-Loopback wird innerhalb der Container weiterhin genutzt (Health-Check, lokaler API-Listener). Die Tests deckten die Web-Oberfläche, eine Netzwerk-Datenbank und die anderen Integrationen in einem reinen IPv6-Netzwerk nicht ab.

## Protokollierungsoptionen

BunkerWeb bietet flexible Protokollierungsoptionen, mit denen Sie Protokolle gleichzeitig an mehrere Ziele (z. B. Dateien, stdout/stderr oder Syslog) senden können. Dies ist besonders nützlich, um die Integration mit externen Log-Collector-Diensten zu ermöglichen und gleichzeitig lokale Protokolle für die Web-UI beizubehalten.

Es gibt zwei Hauptkategorien von Protokollen, die konfiguriert werden können:

1. **Service-Protokolle**: Protokolle, die von BunkerWeb-Komponenten erzeugt werden (Scheduler, UI, Autoconf usw.). Pro Service steuerbar über `LOG_TYPES` (und optional `LOG_FILE_PATH`, `LOG_SYSLOG_ADDRESS`, `LOG_SYSLOG_TAG`).
2. **Zugriffs- & Fehlerprotokolle**: HTTP-Zugriffs- und Fehlerprotokolle, die von NGINX erzeugt werden. Diese betreffen ausschließlich den `bunkerweb`-Dienst (`ACCESS_LOG` / `ERROR_LOG` / `LOG_LEVEL`).

### Service-Protokolle

Service-Protokolle werden durch die Einstellung `LOG_TYPES` gesteuert, die mehrere Werte mit Leerzeichen getrennt akzeptiert (z. B. `LOG_TYPES="stderr syslog"`).

| Wert     | Beschreibung                                                                                                                                                                                                                                                                                                                                                                                   |
| :------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `file`   | Schreibt Protokolle in eine einfache Datei. Bei Linux-Installationen übernimmt `logrotate` die externe Rotation. In einem Container rotiert nichts eine Datei, die ein Dienst selbst schreibt: Die Aufbewahrung liegt dann beim Betreiber, also die Datei in ein Volume mounten und selbst rotieren oder dort `stderr`/`syslog` bevorzugen. Erforderlich für den Protokollanzeiger der Web-UI. |
| `stderr` | Schreibt Protokolle in Standardfehlerausgabe. Standard für containerisierte Umgebungen (`docker logs`).                                                                                                                                                                                                                                                                                        |
| `syslog` | Sendet Protokolle an einen Syslog-Server. Erfordert, dass `LOG_SYSLOG_ADDRESS` gesetzt ist.                                                                                                                                                                                                                                                                                                    |

Wenn Sie `file` verwenden, sollten Sie zusätzlich konfigurieren:

- `LOG_FILE_PATH`: Pfad, in den Logdateien geschrieben werden, wenn `LOG_TYPES` `file` enthält.

Wenn Sie `syslog` verwenden, sollten Sie zusätzlich konfigurieren:

- `LOG_SYSLOG_ADDRESS`: Adresse des Syslog-Servers (z. B. `udp://bw-syslog:514` oder `/dev/log`).
- `LOG_SYSLOG_TAG`: Ein eindeutiger Tag für den Dienst (z. B. `bw-scheduler`), damit Einträge unterschieden werden können.

### Zugriffs- und Fehlerprotokolle {#access-and-error-logs}

Dies sind Standard-NGINX-Protokolle, die ausschließlich über den `bunkerweb`-Dienst konfiguriert werden. Sie unterstützen mehrere Ziele, indem Sie die Einstellung mit nummerierten Suffixen versehen (z. B. `ACCESS_LOG`, `ACCESS_LOG_1` und die passenden `LOG_FORMAT`, `LOG_FORMAT_1` bzw. `ERROR_LOG`, `ERROR_LOG_1` und die entsprechenden `LOG_LEVEL`, `LOG_LEVEL_1`).

- `ACCESS_LOG`: Ziel für Zugriffsprotokolle (Standard: `/var/log/bunkerweb/access.log`). Akzeptiert Dateipfade, `syslog:server=host[:port][,param=value]`, Shared-Buffer `memory:name:size` oder `off`, um zu deaktivieren. Siehe [NGINX access_log Dokumentation](https://nginx.org/en/docs/http/ngx_http_log_module.html#access_log) für Details.
- `ERROR_LOG`: Ziel für Fehlerprotokolle (Standard: `/var/log/bunkerweb/error.log`). Akzeptiert Dateipfade, `stderr`, `syslog:server=host[:port][,param=value]` oder Shared-Buffer `memory:size`. Siehe [NGINX error_log Dokumentation](https://nginx.org/en/docs/ngx_core_module.html#error_log) für Details.
- `LOG_LEVEL`: Detailstufe der Fehlerprotokolle (Standard: `notice`).

Diese Einstellungen akzeptieren die üblichen NGINX-Werte (Dateipfade, `stderr`, `syslog:server=...`, Shared-Memory-Puffer). Sie unterstützen mehrere Ziele über nummerierte Suffixe (siehe [Multiple-Settings-Konvention](features.md#multiple-settings)). Andere Dienste (Scheduler, UI, Autoconf usw.) nutzen ausschließlich `LOG_TYPES`/`LOG_FILE_PATH`/`LOG_SYSLOG_*`.

**Benutzerfeld des Standard-Access-Logs:** Das fünfte Feld des Standard-`LOG_FORMAT` (`$bw_log_user`, an der Stelle, an der früher `$remote_user` stand) zeigt, wer die Anfrage gestellt hat. In dieser Reihenfolge ist es:

1. der Name, den ein Login-Plugin nach einer erfolgreichen Anmeldung gesetzt hat: das Plugin für die Basic-Authentifizierung und die PRO-Login-Plugins wie LDAP, OpenID Connect oder SAML;
2. wenn kein Plugin einen Namen gesetzt hat, der im Header `Authorization: Basic` gesendete Name, **auch wenn das Passwort falsch war oder der Dienst keine Authentifizierung hat**;
3. `-`, wenn es keinen Namen gibt, wenn der Name etwas anderes als Buchstaben, Ziffern und `. @ + _ % -` enthält oder wenn er länger als 256 Zeichen ist.

Die Zeile behält dieselbe Anzahl an Feldern, daher funktionieren Log-Parser wie die CrowdSec-Collection `bunkerity/bunkerweb` weiter. Das Feld ist kein Beweis dafür, dass eine Anfrage authentifiziert wurde: Bei einer fehlgeschlagenen Basic-Anmeldung steht dort der versuchte Name. Der Name ist ein personenbezogenes Datum. Er landet jetzt bei jedem PRO-Login in Access-Logs, Syslog-Zielen und SIEM-Pipelines. Wenden Sie dafür Ihre üblichen Aufbewahrungs- und Datenschutzregeln an. Ein eigenes `LOG_FORMAT` wird so gerendert, wie Sie es geschrieben haben: Verwenden Sie darin `$bw_log_user`, um denselben Wert auszugeben (in einer Docker-Compose-Datei `$$bw_log_user` schreiben). Das `$remote_user` von NGINX bleibt der vom Client gesendete Rohtext.

**Beispiel mit mehreren Access-/Error-Logs (nur `bunkerweb`, nummerierte Suffixe):**

```conf
ACCESS_LOG=/var/log/bunkerweb/access.log
ACCESS_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
LOG_FORMAT=$host $remote_addr - $request_id $bw_log_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"
LOG_FORMAT_1=$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent
ERROR_LOG=/var/log/bunkerweb/error.log
ERROR_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
LOG_LEVEL=notice
LOG_LEVEL_1=error
```

### Aufbewahrung der Protokolldateien {#log-file-retention}

Nur die Integrationen, die reale Protokolldateien führen, benötigen eine Aufbewahrungsregelung, und beide verwenden denselben Mechanismus: `logrotate`, mit der Richtlinie, die BunkerWeb unter `/etc/logrotate.d/bunkerweb` installiert. Sie rotiert jede Datei, die auf `/var/log/bunkerweb/*.log` passt, täglich oder früher, sobald die Datei 100 MB überschreitet, behält vierzehn nummerierte Generationen (`modsec_audit.log.1`, `.2.gz` und so weiter) und verwendet `copytruncate`.

- **Linux**: Die Pakete hängen von `logrotate` ab, und das System führt es über seinen eigenen Timer aus. Es ist nichts weiter zu tun.
- **All-in-one**: Das Image liefert `logrotate` mit und führt es stündlich unter supervisor aus, mit derselben Richtliniendatei.
- **Docker, Autoconf, Swarm und Kubernetes**: Es gibt nichts zu rotieren. `src/bw/Dockerfile` ersetzt `access.log`, `error.log` und `modsec_audit.log` beim Bauen des Images durch Symlinks auf die eigene Standardausgabe und den eigenen Standardfehlerkanal des Containers, sodass die Aufbewahrung dem Logging-Treiber Ihrer Laufzeitumgebung obliegt (siehe [Docker-Best-Practices für Protokolle](#docker-logging-best-practices) weiter unten).

`copytruncate` ist das, was eine einzige Richtlinie für alle passend macht. Es kopiert die Datei beiseite und leert das Original an Ort und Stelle, statt es umzubenennen, sodass ein Schreibprozess, der sein Protokoll nie erneut öffnet, weiterhin in die richtige Datei schreibt. ModSecurity ist genau so ein Schreibprozess: Es öffnet das Audit-Log einmal beim Laden der Konfiguration und hält den Deskriptor. Eine Rotation per Umbenennung würde dazu führen, dass es für immer in das Archiv schreibt, während die aktive Datei leer bleibt.

Bearbeiten Sie `/etc/logrotate.d/bunkerweb`, um den Schwellenwert oder die Anzahl der Generationen zu ändern, oder um ein `maxage` hinzuzufügen. Mounten Sie beim All-in-one Ihre eigene Datei über diesen Pfad.

Zwei Direktiven sind dort tragend. `maxsize` hält `daily` am Leben: Das ähnliche `size` schließt die Intervall-Direktiven aus und würde nur nach Größe rotieren. Und `dateext` würde jedes Archiv nach dem Datum benennen, sodass eine zweite Rotation am selben Datum mit `destination ... already exists, skipping rotation` fehlschlägt und die aktive Datei bis zum Datumswechsel unrotiert bleibt.

Der Speicherort des Audit-Logs wird über `MODSECURITY_SEC_AUDIT_LOG` festgelegt (multisite, Standard `/var/log/bunkerweb/modsec_audit.log`); siehe die [ModSecurity-Einstellungen](features.md#modsecurity). Wird er außerhalb von `/var/log/bunkerweb` gesetzt, fällt er aus der obigen Richtlinie heraus, und bei einer Container-Integration ersetzt er den Symlink durch eine reale Datei, die nichts rotiert. Wenn Sie ihn verschieben, mounten Sie ihn auf ein Volume und rotieren Sie ihn selbst. Die Einstellung akzeptiert nur einen Pfad unterhalb von `/var/log/bunkerweb` und kann daher nicht auf `/data` zeigen: Um den Audit-Verlauf über eine Neuerstellung des Containers hinweg zu behalten, mounten Sie ein Volume auf `/var/log/bunkerweb` selbst, was den gesamten Protokollsatz erhält und nicht nur das Audit-Log.

Mit dem Standardwert `BCFH` von `MODSECURITY_SEC_AUDIT_LOG_PARTS` legt Teil `C` den Anfragetext im Audit-Log ab. Behandeln Sie die Datei als sensibel, bevor Sie sie irgendwohin kopieren.

### Integrations-Defaults & Beispiele

=== "Linux"

    **Standardverhalten**: `LOG_TYPES="file"`. Protokolle werden unter `/var/log/bunkerweb/*.log` geschrieben. Die Rotation übernimmt die installierte System-`logrotate`-Konfiguration unter `/etc/logrotate.d/bunkerweb` (täglich oder ab 100 MB, vierzehn Generationen, Komprimierung per `copytruncate`).

    **Beispiel**: Lokale Dateien behalten (für die Web-UI) und zusätzlich an den System-Syslog spiegeln.

    ```conf
      # Service-Protokolle (in /etc/bunkerweb/variables.env oder in spezifischen Dienst-Umgebungsdateien setzen)
      LOG_TYPES="file syslog"
      LOG_SYSLOG_ADDRESS=/dev/log
      SCHEDULER_LOG_FILE_PATH=/var/log/bunkerweb/scheduler.log
      UI_LOG_FILE_PATH=/var/log/bunkerweb/ui.log
      # ...
      # LOG_SYSLOG_TAG wird automatisch pro Dienst gesetzt (bei Bedarf dienstspezifisch überschreiben)

      # NGINX-Protokolle (nur bunkerweb-Dienst; in /etc/bunkerweb/variables.env setzen)
      ACCESS_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb_access
      ERROR_LOG_1=syslog:server=unix:/dev/log,tag=bunkerweb
    ```

=== "Docker / Autoconf / Swarm"

    **Standardverhalten**: `LOG_TYPES="stderr"`. Protokolle sind über `docker logs` sichtbar.

    Diese Images haben von vornherein keine von BunkerWeb verwalteten Protokolldateien zu begrenzen: `src/bw/Dockerfile` löscht `access.log`, `error.log` und `modsec_audit.log` beim Bauen des Images und ersetzt alle drei durch Symlinks auf die eigene Standardausgabe und den eigenen Standardfehlerkanal des Containers, sodass `ACCESS_LOG`, `ERROR_LOG` und `MODSECURITY_SEC_AUDIT_LOG` standardmäßig direkt in den Log-Stream des Containers gelangen. Die Aufbewahrung liegt dort bei Ihrer Laufzeitumgebung, über den Logging-Treiber (siehe [Docker-Best-Practices für Protokolle](#docker-logging-best-practices) weiter unten) oder einen externen Collector; BunkerWeb liefert kein `logrotate` in seinen Images mit.

    **Beispiel (Adaptation aus dem Quickstart-Guide)**: Behalten Sie `docker logs` (stderr) BEI und senden Sie zusätzlich an einen zentralen Syslog-Container (benötigt für Web UI und CrowdSec).

    ```yaml
    x-bw-env: &bw-env # Wir verwenden einen Anker, um die Wiederholung derselben Einstellungen für beide Dienste zu vermeiden
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Stellen Sie sicher, dass Sie den richtigen IP-Bereich setzen, damit der Scheduler die Konfiguration an die Instanz senden kann
      # Optional: einen API-Token setzen und ihn in beiden Containern spiegeln
      API_TOKEN: ""
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Denken Sie daran, ein stärkeres Passwort für die Datenbank zu setzen
      # Service-Protokolle
      LOG_TYPES: "stderr syslog"
      LOG_SYSLOG_ADDRESS: "udp://bw-syslog:514"
      # LOG_SYSLOG_TAG wird automatisch pro Dienst gesetzt (bei Bedarf dienstspezifisch überschreiben)
      # NGINX-Protokolle: An Syslog senden (nur bunkerweb)
      ACCESS_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb_access"
      ERROR_LOG_1: "syslog:server=bw-syslog:514,tag=bunkerweb"

    services:
      bunkerweb:
        # Dies ist der Name, der zur Identifikation der Instanz im Scheduler verwendet wird
        image: bunkerity/bunkerweb:1.6.21-rc1
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Für QUIC / HTTP3-Unterstützung
        environment:
          <<: *bw-env # Wir verwenden den Anker, um dieselben Einstellungen für alle Dienste zu vermeiden
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Stellen Sie sicher, dass Sie den richtigen Instanznamen setzen
          SERVER_NAME: ""
          MULTISITE: "yes"
          UI_HOST: "http://bw-ui:7000" # Bei Bedarf anpassen
          USE_REDIS: "yes"
          REDIS_HOST: "redis"
        volumes:
          - bw-storage:/data # Wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-ui:
        image: bunkerity/bunkerweb-ui:1.6.21-rc1
        environment:
          <<: *bw-env
        volumes:
          - bw-logs:/var/log/bunkerweb # Wird verwendet, um die Syslog-Protokolle in der Web-UI zu lesen
          - bw-ui-data:/data # Dient dazu, die Geheimnisse der Weboberfläche zu erhalten (Flask-Secret, TOTP-Verschlüsselungsschlüssel, Biscuit-Schlüssel)
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-db:
        image: mariadb:11
        # Wir setzen die max_allowed_packet-Größe, um Probleme mit großen Abfragen zu vermeiden
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Denken Sie daran, ein stärkeres Passwort für die Datenbank zu setzen
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      redis: # Redis-Dienst zur Persistenz von Reports/Sperren/Statistiken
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

      bw-syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE # Bind an niedrige Ports
          - NET_BROADCAST # Sende Broadcasts
          - NET_RAW # Verwenden von Raw-Sockets
          - DAC_READ_SEARCH # Dateien bypassen, um lesen zu können
          - DAC_OVERRIDE # Dateirechte überschreiben
          - CHOWN # Eigentümer ändern
          - SYSLOG # Schreiben in Systemlogs
        volumes:
          - bw-logs:/var/log/bunkerweb # Laufwerk, das zur Speicherung der Protokolle genutzt wird
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # Syslog-ng-Konfigurationsdatei
        restart: "unless-stopped"
        networks:
          - bw-universe

    volumes:
      bw-data:
      bw-storage:
      redis-data:
      bw-logs:
      bw-ui-data:

    networks:
      bw-universe:
        name: bw-universe
        ipam:
          driver: default
          config:
            - subnet: 10.20.30.0/24 # Stellen Sie sicher, dass Sie den richtigen IP-Bereich setzen, damit der Scheduler die Konfiguration an die Instanz senden kann
      bw-services:
        name: bw-services
      bw-db:
        name: bw-db
    ```

=== "All-in-one"

    **Standardverhalten**: wie Docker (`LOG_TYPES="stderr"`), aber das All-in-one-Image behält `ACCESS_LOG`, `ERROR_LOG` und `MODSECURITY_SEC_AUDIT_LOG` als reguläre Dateien unter `/var/log/bunkerweb/` (dieselben Standardwerte wie unter Linux), weil sowohl das mitgelieferte CrowdSec als auch der Protokollanzeiger der Web-UI sie von der Festplatte lesen.

    BunkerWeb begrenzt sie dort für Sie: Das Image liefert `logrotate` mit und führt es stündlich unter supervisor aus, mit derselben Richtlinie, die auch die Linux-Pakete installieren (siehe [Aufbewahrung der Protokolldateien](#log-file-retention) weiter oben). Da die Rotation mit `copytruncate` erfolgt, behalten die Dateien ihren Inode, sodass der CrowdSec-Parser und der Protokollanzeiger ihnen über eine Rotation hinweg folgen, ohne neu starten zu müssen.

=== "Kubernetes"

    **Standardverhalten**: Protokolle werden nach `stderr` geschrieben und sind über `kubectl logs` sichtbar.

    **Beispiel**: Aktivieren Sie den integrierten Syslog-Sidecar im Helm-Chart, um Protokolle für die Web-UI zu sammeln (erfordert BunkerWeb 1.6.7+).

    ```yaml
    ui:
      logs:
        # Protokollsammlungs-Sidecar aktivieren
        enabled: true

        # Syslog-Adresse für Protokollweiterleitung
        # Wird automatisch auf den Sidecar-Service gesetzt, wenn leer
        syslogAddress: ""

        # Syslog-ng-Container für Protokollsammlung
        repository: docker.io/balabit/syslog-ng
        pullPolicy: Always
        tag: 4.8.0

        # Persistenter Speicher für Protokolle
        persistence:
          size: 5Gi
          storageClass: ""
    ```

    Sehen Sie das vollständige [logging.yaml-Beispiel](https://github.com/bunkerity/bunkerweb-helm/blob/dev/examples/logging.yaml) im [bunkerity/bunkerweb-helm-Repository](https://github.com/bunkerity/bunkerweb-helm).

### Syslog-ng-Konfiguration

Hier ein Beispiel für eine `syslog-ng.conf`-Datei, die Sie verwenden können, um die Protokolle in eine Datei weiterzuleiten:

```conf
@version: 4.10

# Quelle konfigurieren, um Logs von BunkerWeb-Diensten zu empfangen (ACCESS_LOG / ERROR_LOG und LOG_TYPES=syslog)
source s_net {
  udp(
    ip("0.0.0.0")
  );
};

# Template zur Formatierung der Lognachrichten
template t_imp {
  template("$MSG\n");
  template_escape(no);
};

# Zielkonfiguration, um Logs in dynamisch benannten Dateien zu schreiben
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

# Logpfad zur Weiterleitung der Logs in dynamisch benannte Dateien
log {
  source(s_net);
  destination(d_dyna_file);
};
```

### Protokolle an Splunk senden {#send-logs-to-splunk}

BunkerWeb benötigt kein Splunk-Plugin: Auf BunkerWeb wird nichts installiert. Auf der Splunk-Seite kommt das offizielle [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) (`TA-bunkerweb`, [Quellcode auf GitHub](https://github.com/bunkerity/bunkerweb-splunk-addon)) zum Einsatz. Es definiert die Sourcetypes `bunkerweb:access`, `bunkerweb:error` und `bunkerweb:modsec_audit`, mit Zeitstempeln, Zeilenumbruch, Feldextraktion zur Suchzeit und CIM-Zuordnungen für die Datenmodelle Web und Intrusion Detection.

Ein Splunk Universal Forwarder liest die Protokolldateien, und drei Einstellungen sorgen dafür, dass BunkerWeb sie in Formaten schreibt, die das Add-on auswertet: ein zweites Zugriffsprotokoll im Format `key=value`, das vorhandene Fehlerprotokoll und ein ModSecurity-Audit-Log im JSON-Format.

**1. Ein Zugriffsprotokoll für Splunk hinzufügen.** Jedes `ACCESS_LOG_N` gehört zu dem `LOG_FORMAT_N` mit demselben Suffix. So behält `access.log` sein Standardformat (die Weboberfläche liest es), und die neue Datei erhält ein eigenes Format. Fügen Sie Folgendes zu `/etc/bunkerweb/variables.env` hinzu, und verwenden Sie ein anderes Suffix, falls `_1` bereits belegt ist:

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
```

!!! warning "Werte genau wie gezeigt schreiben"
    BunkerWeb liest `variables.env` wörtlich: keine Anführungszeichen um einen Wert und kein Kommentar hinter einem Wert in derselben Zeile. Ein Kommentar am Zeilenende wird Teil des Werts. Die Einstellung wird dann mit `Ignoring variable ... doesn't match regex` im Scheduler-Log ignoriert, und der Standardwert gilt. Schreiben Sie Kommentare in eine eigene Zeile.

**2. Optional: Anfragekörper aus dem Audit-Log heraushalten.** Der Standardwert von `MODSECURITY_SEC_AUDIT_LOG_PARTS` ist `BCFH`, und Teil `C` schreibt den Anfragekörper in jeden Audit-Eintrag. Behandeln Sie die Datei als sensibel, oder entfernen Sie diesen Teil:

```conf
MODSECURITY_SEC_AUDIT_LOG_PARTS=BFH
```

**3. Das Audit-Log als JSON schreiben.** Fügen Sie dies zu `/etc/bunkerweb/variables.env` hinzu:

```conf
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

Frühere Versionen kennen diese Einstellung nicht: Legen Sie stattdessen `SecAuditLogFormat JSON` in einer benutzerdefinierten Konfiguration vom Typ `modsec` ab (zum Beispiel `/etc/bunkerweb/configs/modsec/audit-json.conf`, siehe [Benutzerdefinierte Konfigurationen](#custom-configurations)).

**4. Die Dienste neu starten.**

```shell
sudo systemctl restart bunkerweb && \
sudo systemctl restart bunkerweb-scheduler
```

**5. Die Dateien prüfen.** Senden Sie eine Anfrage, die ModSecurity blockiert, zum Beispiel eine URL mit `?q=<script>alert(1)</script>` und einem browserähnlichen `User-Agent` (ein nackter `User-Agent` wird vom Core Rule Set allein schon blockiert). Lesen Sie dann die letzte Zeile jeder Datei. Das Audit-Log enthält ein JSON-Objekt pro Zeile:

```shell
sudo tail -n 1 /var/log/bunkerweb/access-splunk.log
sudo tail -n 1 /var/log/bunkerweb/modsec_audit.log | jq .transaction.unique_id
```

**6. Das Add-on in Splunk installieren.** Installieren Sie das [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) auf dem Search Head sowie auf den Indexern (oder dem Heavy Forwarder, der die Daten auswertet). Der Universal Forwarder benötigt keine `props.conf`, und das Add-on braucht keine Konfiguration. Es setzt `KV_MODE = json` für `bunkerweb:modsec_audit` und erhöht `TRUNCATE` dafür und für `bunkerweb:error` auf `100000`, sodass Sie selbst keine `props.conf` schreiben müssen. Audit-Einträge sind lang: Eine einzelne XSS-Probe schrieb 7,3 KB, und eine Anfrage mit mehreren Angriffs-Payloads schrieb 20 KB, während das Standard-`TRUNCATE` Ereignisse bei 10.000 Bytes abschneidet.

Das Add-on extrahiert das Zugriffsprotokoll mit einem einzigen Muster, das die Feldreihenfolge von `LOG_FORMAT_1` oben erwartet. Behalten Sie dieses Format wie gezeigt bei.

**7. Den Forwarder konfigurieren.** Die BunkerWeb-Protokolldateien gehören `nginx:nginx`, und die Pakete beschränken den Zugriff auf diesen Benutzer und diese Gruppe. Nehmen Sie daher den Benutzer, der den Forwarder ausführt, in die Gruppe `nginx` auf. Überwachen Sie dann die drei Dateien in `inputs.conf`, jeweils mit einem eigenen Sourcetype:

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit.log]
sourcetype = bunkerweb:modsec_audit
```

`access-splunk.log` passt auf das Muster `/var/log/bunkerweb/*.log` der Richtlinie unter [Aufbewahrung der Protokolldateien](#log-file-retention), sodass `logrotate` die Datei wie die anderen behandelt.

**Felder des Zugriffsprotokolls**

Das Add-on legt den virtuellen Host in Splunk unter `site` und `dest` ab, weil `host` der Name des Rechners ist, der das Ereignis gesendet hat. Außerdem ordnet es `client` auf `src` zu.

| Feld           | Inhalt                                                                                                                                                                                                                |
| :------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `time`         | `$time_iso8601`                                                                                                                                                                                                       |
| `host`         | `$host`                                                                                                                                                                                                               |
| `client`       | `$remote_addr`                                                                                                                                                                                                        |
| `request_id`   | `$request_id`, derselbe Wert wie das vierte Feld der Standardzeile in `access.log`                                                                                                                                    |
| `method`       | `$request_method`                                                                                                                                                                                                     |
| `uri`          | `$request_uri`, mit Query-String                                                                                                                                                                                      |
| `status`       | `$status`                                                                                                                                                                                                             |
| `bytes`        | `$body_bytes_sent`                                                                                                                                                                                                    |
| `ua`           | `$http_user_agent`                                                                                                                                                                                                    |
| `reason`       | Die Plugin-ID, wenn ein Plugin die Anfrage abgelehnt hat (`blacklist`, `limit`, ...). Sonst leer, **auch wenn ModSecurity sie abgelehnt hat**                                                                         |
| `modsec_rules` | Von der CRS-Integration von BunkerWeb bereitgestellte Regel-IDs, durch Leerzeichen getrennt, mit führendem Leerzeichen (IDs können sich wiederholen). `-`, wenn nicht gesetzt; keine vollständige Liste aller Treffer |
| `modsec_score` | Der von der CRS-Integration von BunkerWeb bereitgestellte Anomaliewert, sonst `-`                                                                                                                                     |
| `modsec_id`    | Die von der CRS-Integration von BunkerWeb bereitgestellte ID, sonst `-`. Wenn gesetzt, entspricht sie `transaction.unique_id` des passenden Audit-Eintrags                                                            |

Drei Anfragen, wie sie in `access-splunk.log` erscheinen: eine erlaubte, eine vom Plugin `blacklist` abgelehnte und eine von ModSecurity abgelehnte (`ua` gekürzt).

```text
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=a1b31236225cf6d34fec07e089838f48 method=GET uri="/spl-allowed" status=404 bytes=69298 ua="Mozilla/5.0 ..." reason= modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=260b845a6bb21e46656c42e7a682f2a1 method=GET uri="/spl-blacklisted" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason=blacklist modsec_rules="-" modsec_score=- modsec_id=-
time=2026-11-10T08:11:02+00:00 host=www.example.com client=10.77.52.1 request_id=f3ddfff5a4652efdeb3daa645dee0827 method=GET uri="/spl-xss?q=<script>alert(1)</script>" status=403 bytes=69297 ua="Mozilla/5.0 ..." reason= modsec_rules=" 941100 941110 941160 941390" modsec_score=20 modsec_id=179429826266.143898
```

Die erste Anfrage liefert `404`, weil der Teststack kein Backend hat. Der passende Audit-Eintrag, gekürzt, beginnt mit derselben ID:

```json
{"transaction":{"client_ip":"10.77.52.1","time_stamp":"Tue Nov 10 08:11:02 2026","unique_id":"179429826266.143898","request":{"method":"GET","uri":"/spl-xss?q=<script>alert(1)</script>","body":""},"response":{"http_code":403},"messages":[{"message":"XSS Attack Detected via libinjection","details":{"ruleId":"941100","severity":"2"}}]}}
```

!!! warning "Grenzen"
    - **Kein JSON-Zugriffsprotokoll.** `LOG_FORMAT_N` wird in der NGINX-Konfiguration zwischen einfachen Anführungszeichen geschrieben, und es gibt keinen Platz für `escape=json`. Verwenden Sie `key=value` für das Zugriffsprotokoll und JSON nur für das Audit-Log.
    - **Kein einfaches Anführungszeichen in einem `LOG_FORMAT_N`-Wert.** NGINX lehnt die Konfiguration ab. NGINX maskiert ein doppeltes Anführungszeichen in einem protokollierten Wert als `\x22` (`ua="Mozilla/5.0 \x22quoted\x22"`).
    - **ModSecurity-Metadaten hängen von den Regeln ab.** Standardmäßige CRS-Anomalieblockierungen setzen `modsec_id`, `modsec_rules` und `modsec_score`; `reason` bleibt leer. Eine eigene `deny`-Regel ohne die entsprechenden `setvar`-Aktionen für `tx.bunkerweb_*` kann diese Felder auf `-` belassen. Das Zugriffsprotokoll allein erkennt eine solche Blockierung nicht; prüfen Sie das Fehler- oder Audit-Log.
    - **Das Audit-Log ist weder ein Anfrageprotokoll noch ein Beleg für eine Blockierung.** Der Standardwert von `MODSECURITY_SEC_AUDIT_ENGINE` (`RelevantOnly`) kann auch erlaubte Transaktionen erfassen, wenn eine Regel einen Treffer protokolliert (auch bei `DetectionOnly` oder unterhalb des Blockierungsschwellwerts) oder der Status auf `SecAuditLogRelevantStatus` zutrifft. Im obigen Test erzeugten nur die ModSecurity-Ablehnungen Einträge.
    - **Teil `C` enthält Anfragekörper**, einschließlich Formularfeldern und Zugangsdaten. Verwenden Sie `BFH`, sofern Sie die Körper nicht benötigen, und beschränken Sie, wer den Index lesen darf.

**Container: Docker, Autoconf, Swarm, Kubernetes und All-in-one**

Die obigen Schritte schreiben echte Dateien. Das Container-Image `bunkerweb` tut das nicht: `access.log`, `error.log` und `modsec_audit.log` sind symbolische Links auf die Standardausgabe und die Fehlerausgabe des Containers (siehe [Aufbewahrung der Protokolldateien](#log-file-retention)), die ein Forwarder nicht überwachen kann. Schreiben Sie die drei Splunk-Datenströme deshalb in **eigene Dateien** auf einem Volume, das der Container `bunkerweb` mit einem Splunk Universal Forwarder teilt. Die Standardströme bleiben bestehen, und `docker logs` bzw. `kubectl logs` funktionieren weiter. Nur `bunkerweb:access`, `bunkerweb:error` und `bunkerweb:modsec_audit` werden vom [BunkerWeb Add-on for Splunk](https://splunkbase.splunk.com/app/10342) ausgewertet.

BunkerWeb kann auf dieses Volume schreiben: `/var/log/bunkerweb` gehört `root:nginx` mit dem Modus `770`, und der Container läuft als `nginx` (UID und GID `101`). Mounten Sie das Volume bei einem schreibgeschützten Root-Dateisystem auf `/var/log/bunkerweb`: Dieser Mount ist dort dann der einzige beschreibbare Pfad.

Setzen Sie diese Einstellungen wie jede andere auf dem **Scheduler**. Er erzeugt die NGINX-Konfiguration und schickt sie an die Instanzen:

```conf
ACCESS_LOG_1=/var/log/bunkerweb/access-splunk.log
LOG_FORMAT_1=time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id
ERROR_LOG_1=/var/log/bunkerweb/error-splunk.log
MODSECURITY_SEC_AUDIT_LOG=/var/log/bunkerweb/modsec_audit-splunk.log
MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON
```

`ERROR_LOG_1` fügt neben dem Standard ein zweites Fehlerprotokoll hinzu. `MODSECURITY_SEC_AUDIT_LOG` muss eine Datei sein, die auf `.log` endet und direkt unter `/var/log/bunkerweb/` liegt, und sie braucht einen anderen Namen als das standardmäßige `modsec_audit.log`, das ein symbolischer Link ist. Schreiben Sie in einer Compose-Datei jedes `$` von `LOG_FORMAT_1` als `$$`. Vor 1.6.18 ersetzen Sie `MODSECURITY_SEC_AUDIT_LOG_FORMAT` durch die benutzerdefinierte Konfiguration `modsec` aus Schritt 3.

Der Forwarder überwacht diese Dateien, jeweils mit einem Sourcetype. Die Dateien gehören `nginx` (UID und GID `101`): Starten Sie den Forwarder-Container mit einem Benutzer oder einer Gruppe, die sie lesen kann, und prüfen Sie das mit `ls -ln` auf dem Volume:

```conf
[monitor:///var/log/bunkerweb/access-splunk.log]
sourcetype = bunkerweb:access

[monitor:///var/log/bunkerweb/error-splunk.log]
sourcetype = bunkerweb:error

[monitor:///var/log/bunkerweb/modsec_audit-splunk.log]
sourcetype = bunkerweb:modsec_audit
```

Das Repository des Add-ons enthält pro Integration ein Einrichtungsbeispiel: [BunkerWeb Add-on for Splunk, Setup](https://github.com/bunkerity/bunkerweb-splunk-addon#setup).

=== "Docker / Autoconf / Swarm"

    Mounten Sie dasselbe Volume im Container `bunkerweb` und im Forwarder, und setzen Sie die Variablen auf dem Scheduler:

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        volumes:
          - bw-splunk-logs:/var/log/bunkerweb

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
        environment:
          ACCESS_LOG_1: "/var/log/bunkerweb/access-splunk.log"
          LOG_FORMAT_1: 'time=$$time_iso8601 host=$$host client=$$remote_addr request_id=$$request_id method=$$request_method uri="$$request_uri" status=$$status bytes=$$body_bytes_sent ua="$$http_user_agent" reason=$$reason modsec_rules="$$modsecurity_rules" modsec_score=$$modsecurity_anomaly_score modsec_id=$$modsecurity_unique_id'
          ERROR_LOG_1: "/var/log/bunkerweb/error-splunk.log"
          MODSECURITY_SEC_AUDIT_LOG: "/var/log/bunkerweb/modsec_audit-splunk.log"
          MODSECURITY_SEC_AUDIT_LOG_FORMAT: "JSON"

      splunk-uf:
        image: "<your Splunk Universal Forwarder image>"
        volumes:
          - bw-splunk-logs:/var/log/bunkerweb:ro
          # plus your inputs.conf and outputs.conf

    volumes:
      bw-splunk-logs:
    ```

    Unter Swarm ist ein benanntes Volume lokal auf seinem Knoten: Betreiben Sie BunkerWeb und den Forwarder als `global`-Dienste, damit die beiden Tasks eines Knotens das Volume dieses Knotens teilen.

    **Sie rotieren diese Dateien.** Die Images enthalten kein `logrotate`, und die Container-Laufzeit begrenzt nur die Datenströme von Standardausgabe und Fehlerausgabe. Siehe „Die Dateien rotieren“ weiter unten.

=== "Kubernetes"

    Die BunkerWeb-Pods teilen ein `emptyDir`-Volume zwischen dem Container `bunkerweb` und einem Forwarder-Container im selben Pod. Das Helm-Chart bietet `bunkerweb.volumes` und `bunkerweb.volumeMounts` für das Volume, aber keinen Schlüssel für einen zusätzlichen Container. Deklarieren Sie den Forwarder ab Kubernetes 1.29 in `bunkerweb.initContainers` mit `restartPolicy: Always`, dann führt Kubernetes ihn als Sidecar aus. Auf älteren Clustern fügen Sie den Container mit einem Kustomize-Patch hinzu.

    ```yaml
    bunkerweb:
      volumes:
        - name: bw-splunk-logs
          emptyDir: {}
      volumeMounts:
        - name: bw-splunk-logs
          mountPath: /var/log/bunkerweb
      initContainers:
        - name: splunk-uf
          image: "<your Splunk Universal Forwarder image>"
          restartPolicy: Always
          volumeMounts:
            - name: bw-splunk-logs
              mountPath: /var/log/bunkerweb
              readOnly: true
    ```

    Der Scheduler liest die Einstellungen, nicht die BunkerWeb-Pods. Setzen Sie sie mit dem Helm-Chart über `scheduler.extraEnvs`:

    ```yaml
    scheduler:
      extraEnvs:
        - name: ACCESS_LOG_1
          value: "/var/log/bunkerweb/access-splunk.log"
        - name: LOG_FORMAT_1
          value: 'time=$time_iso8601 host=$host client=$remote_addr request_id=$request_id method=$request_method uri="$request_uri" status=$status bytes=$body_bytes_sent ua="$http_user_agent" reason=$reason modsec_rules="$modsecurity_rules" modsec_score=$modsecurity_anomaly_score modsec_id=$modsecurity_unique_id'
        - name: ERROR_LOG_1
          value: "/var/log/bunkerweb/error-splunk.log"
        - name: MODSECURITY_SEC_AUDIT_LOG
          value: "/var/log/bunkerweb/modsec_audit-splunk.log"
        - name: MODSECURITY_SEC_AUDIT_LOG_FORMAT
          value: "JSON"
    ```

    **Sie rotieren diese Dateien.** Nichts im BunkerWeb-Image übernimmt das. Fügen Sie auf dieselbe Weise einen zweiten Sidecar hinzu, der das Volume ohne `readOnly` mountet und `logrotate` in einer Schleife ausführt, wie es das All-in-one-Image tut (`while :; do logrotate ...; sleep 3600; done`). Siehe „Die Dateien rotieren“ weiter unten.

=== "All-in-one"

    Das All-in-one-Image behält `access.log`, `error.log` und `modsec_audit.log` als echte Dateien unter `/var/log/bunkerweb/`. Teilen Sie dieses Verzeichnis über ein Volume mit dem Forwarder, und setzen Sie nur die beiden Einstellungen, die das Format ändern: `ACCESS_LOG_1` mit `LOG_FORMAT_1` aus Schritt 1 und `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON`. Verwenden Sie die `inputs.conf` aus Schritt 7. Das mitgelieferte CrowdSec liest ebenfalls `modsec_audit.log`, und die Formatumstellung gilt für diese Datei.

    **BunkerWeb rotiert diese Dateien.** Das Image führt `logrotate` stündlich unter Supervisor aus, mit der Richtlinie der Linux-Pakete (`/etc/logrotate.d/bunkerweb`). Sie erfasst `/var/log/bunkerweb/*.log`, also auch `access-splunk.log`, und nutzt `copytruncate`, sodass der Forwarder über eine Rotation hinweg weiterliest. Siehe [Aufbewahrung der Protokolldateien](#log-file-retention).

**Die Dateien rotieren (Docker, Autoconf, Swarm, Kubernetes).** Die Rotation muss `copytruncate` verwenden. ModSecurity öffnet sein Audit-Log nur einmal und öffnet es nie erneut: Eine Rotation, die die Datei umbenennt, lässt ModSecurity ins Archiv schreiben, und die aktive Datei bleibt leer. Erfassen Sie nur die Splunk-Dateien, denn `access.log`, `error.log` und `modsec_audit.log` können auf demselben Volume symbolische Links sein. Diese Regel behält sieben komprimierte Generationen mit jeweils höchstens 100 MB:

```conf
/path/to/the/volume/*-splunk.log {
    size 100M
    rotate 7
    compress
    copytruncate
    missingok
    notifempty
}
```

Verwenden Sie auf einem Docker-Host den `Mountpoint` des Volumes (aus `docker volume inspect`) als Pfad und das `logrotate` des Hosts. In einem Rotations-Container verwenden Sie `/var/log/bunkerweb/*-splunk.log`. `logrotate` prüft `size` nur, wenn es läuft, und die meisten Hosts starten es einmal am Tag: Starten Sie es öfter, wenn die Dateien schneller wachsen.

!!! info "Logging-Treiber (Ausweichlösung)"
    Wenn Sie kein Volume teilen können, sendet der [Docker-Logging-Treiber `splunk`](https://docs.docker.com/engine/logging/drivers/splunk/) mit einem HTTP-Event-Collector-Token die Datenströme des Containers. Er sendet Zugriffs-, Fehler- und Audit-Zeilen gemeinsam unter einem Sourcetype, sodass sie sich nur am Inhalt unterscheiden lassen. Das Add-on wertet nur `bunkerweb:access`, `bunkerweb:error` und `bunkerweb:modsec_audit` aus: Als `bunkerweb:docker` gesendete Ereignisse erhalten daher weder Feldextraktion noch CIM-Zuordnung. Setzen Sie das Format `key=value` auf `LOG_FORMAT` (ohne Suffix), damit die gestreamten Zugriffszeilen es tragen. Das ersetzt das Standardformat in `access.log`. Setzen Sie `MODSECURITY_SEC_AUDIT_LOG_FORMAT=JSON` auf dem Scheduler: Die Audit-Einträge erscheinen dann in `docker logs` zwischen den Zeilen des Fehlerprotokolls, und die Zeilen, die mit `{` beginnen, sind die Audit-Einträge.

    ```yaml
    services:
      bunkerweb:
        image: bunkerity/bunkerweb:1.6.21-rc1
        logging:
          driver: splunk
          options:
            splunk-url: "https://splunk.example.com:8088"
            splunk-token: "<HEC token>"
            splunk-format: raw
            splunk-sourcetype: "bunkerweb:docker"
    ```

## Docker Logging Best Practices {#docker-logging-best-practices}

Bei der Verwendung von Docker ist es wichtig, die Container-Protokolle zu verwalten, um zu verhindern, dass sie übermäßig viel Speicherplatz beanspruchen. Standardmäßig verwendet Docker den `json-file`-Protokollierungstreiber, der bei fehlender Konfiguration zu sehr großen Protokolldateien führen kann.

Um dies zu vermeiden, können Sie die Protokollrotation konfigurieren. Dies kann für bestimmte Dienste in Ihrer `docker-compose.yml`-Datei oder global für den Docker-Daemon erfolgen.

**Konfiguration pro Dienst**

Sie können den Protokollierungstreiber für Ihre Dienste in Ihrer `docker-compose.yml`-Datei so konfigurieren, dass die Protokolle automatisch rotiert werden. Hier ist ein Beispiel, das bis zu 10 Protokolldateien mit jeweils 20 MB aufbewahrt:

```yaml
services:
  bunkerweb:
    image: bunkerity/bunkerweb:1.6.21-rc1
    logging:
      driver: "json-file"
      options:
        max-size: "20m"
        max-file: "10"
    ...
```

Diese Konfiguration stellt sicher, dass die Protokolle rotiert werden, und verhindert, dass sie Ihre Festplatte füllen. Sie können dies auf jeden Dienst in Ihrer Docker Compose-Einrichtung anwenden.

**Globale Einstellungen (daemon.json)**

Wenn Sie diese Protokollierungseinstellungen standardmäßig auf alle Container auf dem Host anwenden möchten, können Sie den Docker-Daemon konfigurieren, indem Sie die Datei `/etc/docker/daemon.json` bearbeiten (oder erstellen):

```json
{
  "log-driver": "json-file",
  "log-opts": {
    "max-size": "20m",
    "max-file": "10"
  }
}
```

Nachdem Sie `daemon.json` geändert haben, müssen Sie den Docker-Daemon neu starten, damit die Änderungen wirksam werden:

```shell
sudo systemctl restart docker
```

Diese globalen Einstellungen werden von allen Containern übernommen. Jede pro Dienst in einer `docker-compose.yml`-Datei definierte Protokollierungskonfiguration überschreibt jedoch die globalen Einstellungen in `daemon.json`.

## Sicherheits-Tuning {#security-tuning}

BunkerWeb bietet viele Sicherheitsfunktionen, die Sie mit [Features](features.md) konfigurieren können. Auch wenn die Standardwerte der Einstellungen eine minimale "Sicherheit von Haus aus" gewährleisten, empfehlen wir dringend, sie anzupassen. Dadurch können Sie das Sicherheitsniveau Ihrer Wahl sicherstellen und auch Fehlalarme verwalten.

!!! tip "Andere Funktionen"
    Dieser Abschnitt konzentriert sich nur auf das Sicherheits-Tuning, siehe den Abschnitt [Features](features.md) der Dokumentation für andere Einstellungen.

<figure markdown>
  ![Übersicht](assets/img/core-order.svg){ align=center }
  <figcaption>Übersicht und Reihenfolge der Kern-Sicherheits-Plugins</figcaption>
</figure>

## CrowdSec Console-Integration

Wenn Sie noch nicht mit der CrowdSec Console-Integration vertraut sind, [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) nutzt crowdsourced Intelligenz, um Cyber-Bedrohungen zu bekämpfen. Stellen Sie es sich wie das "Waze der Cybersicherheit" vor – wenn ein Server angegriffen wird, werden andere Systeme weltweit alarmiert und vor denselben Angreifern geschützt. Mehr darüber erfahren Sie [hier](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

**Herzlichen Glückwunsch, Ihre BunkerWeb-Instanz ist jetzt in Ihrer CrowdSec Console registriert!**

Pro-Tipp: Wenn Sie Ihre Warnungen anzeigen, klicken Sie auf die Option "Spalten" und aktivieren Sie das Kontrollkästchen "Kontext", um auf BunkerWeb-spezifische Daten zuzugreifen.

<figure markdown>
  ![Übersicht](assets/img/crowdity4.png){ align=center }
  <figcaption>BunkerWeb-Daten, die in der Kontextspalte angezeigt werden</figcaption>
</figure>

## Forward-Proxy für ausgehenden Traffic {#forward-proxy-outgoing-traffic}

Wenn Ihre Umgebung ausgehenden HTTP(S)-Traffic über einen Forward-Proxy leiten muss (z. B. einen Unternehmensproxy oder Squid), können Sie die Standard-Proxy-Umgebungsvariablen verwenden. Es gibt dafür keine dedizierte BunkerWeb-Einstellung.

**NGINX selbst verwendet diese Variablen nicht für Upstream-Traffic**, daher betrifft die Forward-Proxy-Konfiguration nur Komponenten, die ausgehende Requests initiieren. In der Praxis setzen Sie sie beim **Scheduler**, da er periodische Aufgaben wie Let's-Encrypt-Zertifikatserneuerungen, externe API-Aufrufe und Webhooks ausführt.

Die üblichen Variablen sind:

- `HTTP_PROXY` / `HTTPS_PROXY`: Proxy-URL, optional mit Zugangsdaten.
- `NO_PROXY`: durch Kommas getrennte Liste von Hosts, Domains oder CIDRs, die den Proxy umgehen sollen (an die Integration anpassen: Servicenamen in Docker/Swarm, Cluster-Domains in Kubernetes oder nur localhost unter Linux).
- `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE`: optional, erforderlich wenn der Proxy eine eigene CA nutzt. Mounten Sie das CA-Bundle in den Container und verweisen Sie die Variablen darauf, damit Python-Requests TLS validieren können (Pfad an das Basis-Image anpassen).

!!! warning "NO_PROXY ist für internen Traffic erforderlich"
    Wenn Sie interne Bereiche oder Servicenamen weglassen, kann interner Traffic über den Proxy laufen und fehlschlagen. Passen Sie die Liste an Ihre Integration an (z. B. Docker-Servicenamen, Kubernetes-Cluster-Domains oder nur localhost unter Linux).

=== "Linux"

    Fügen Sie die Variablen in `/etc/bunkerweb/variables.env` ein. Diese Datei wird von beiden Diensten geladen, aber nur der Scheduler verwendet sie:

    ```conf
    HTTP_PROXY=http://proxy.example.local:3128
    HTTPS_PROXY=http://proxy.example.local:3128
    NO_PROXY=localhost,127.0.0.1
    REQUESTS_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
    ```

    Starten Sie die Dienste neu, damit die Umgebung geladen wird:

    ```shell
    sudo systemctl restart bunkerweb && \
    sudo systemctl restart bunkerweb-scheduler
    ```

=== "All-in-one"

    Geben Sie die Variablen beim Erstellen des Containers an (und mounten Sie das CA-Bundle falls nötig). Das All-in-one-Image enthält den Scheduler, damit sind ausgehende Aufgaben abgedeckt:

    ```bash
    docker run -d \
        --name bunkerweb-aio \
        -v bw-storage:/data \
        -v /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro \
        -e HTTP_PROXY="http://proxy.example.local:3128" \
        -e HTTPS_PROXY="http://proxy.example.local:3128" \
        -e NO_PROXY="localhost,127.0.0.1" \
        -e REQUESTS_CA_BUNDLE="/etc/ssl/certs/ca-certificates.crt" \
        -e SSL_CERT_FILE="/etc/ssl/certs/ca-certificates.crt" \
        -p 80:8080/tcp \
        -p 443:8443/tcp \
        -p 443:8443/udp \
        bunkerity/bunkerweb-all-in-one:1.6.21-rc1
    ```

    Wenn der Container bereits existiert, erstellen Sie ihn neu, um die neue Umgebung anzuwenden.

=== "Docker"

    Fügen Sie die Variablen dem Scheduler-Container hinzu:

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

=== "Docker autoconf"

    Wenden Sie die Variablen auf den Scheduler-Container an:

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

=== "Kubernetes"

    Fügen Sie die Variablen dem Scheduler-Pod über `extraEnvs` hinzu. Wenn Sie eine benutzerdefinierte CA benötigen, mounten Sie sie über `extraVolumes`/`extraVolumeMounts` und verweisen Sie die Variablen auf den gemounteten Pfad:

    ```yaml
    scheduler:
      extraEnvs:
        - name: HTTP_PROXY
          value: "http://proxy.example.local:3128"
        - name: HTTPS_PROXY
          value: "http://proxy.example.local:3128"
        - name: NO_PROXY
          value: "localhost,127.0.0.1,.svc,.cluster.local"
        - name: REQUESTS_CA_BUNDLE
          value: "/etc/ssl/certs/ca-certificates.crt"
        - name: SSL_CERT_FILE
          value: "/etc/ssl/certs/ca-certificates.crt"
    ```

=== "Swarm"

    !!! warning "Veraltet"
        Die Swarm-Integration ist veraltet und wird in einer zukünftigen Version entfernt. Bitte erwägen Sie stattdessen die Verwendung der [Kubernetes-Integration](integrations.md#kubernetes).

        **Weitere Informationen finden Sie in der [Swarm-Integrationsdokumentation](integrations.md#swarm).**

    Fügen Sie die Variablen dem Scheduler-Service hinzu:

    ```yaml
    bw-scheduler:
      image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
      ...
      environment:
        HTTP_PROXY: "http://proxy.example.local:3128"
        HTTPS_PROXY: "http://proxy.example.local:3128"
        NO_PROXY: "localhost,127.0.0.1,bunkerweb,bw-scheduler,redis,db"
        REQUESTS_CA_BUNDLE: "/etc/ssl/certs/ca-certificates.crt"
        SSL_CERT_FILE: "/etc/ssl/certs/ca-certificates.crt"
      volumes:
        - /etc/ssl/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro
      ...
    ```

## Überwachung und Berichterstattung

### Überwachung <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM-Unterstützung :x:

Das Überwachungs-Plugin ermöglicht es Ihnen, Metriken über BunkerWeb zu sammeln und abzurufen. Durch die Aktivierung beginnen Ihre Instanz(en), verschiedene Daten zu Angriffen, Anfragen und Leistung zu sammeln. Sie können sie dann durch Aufrufen des API-Endpunkts `/monitoring` regelmäßig abrufen oder andere Plugins wie den Prometheus-Exporter verwenden.

**Liste der Funktionen**

-   Aktivierung der Sammlung verschiedener BunkerWeb-Metriken
-   Abrufen von Metriken von der API
-   Verwendung in Kombination mit anderen Plugins (z. B. Prometheus-Exporter)
-   Dedizierte UI-Seite zur Überwachung Ihrer Instanz(en)

**Liste der Einstellungen**

| Einstellung                    | Standard | Kontext | Mehrfach | Beschreibung                                                                                                       |
| ------------------------------ | -------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| `USE_MONITORING`               | `yes`    | global  | nein     | Aktiviert die Überwachung von BunkerWeb.                                                                           |
| `MONITORING_METRICS_DICT_SIZE` | `10M`    | global  | nein     | Größe des Diktionärs zum Speichern von Überwachungsmetriken.                                                       |
| `MONITORING_IGNORE_URLS`       |          | global  | nein     | Leerzeichengetrennte Liste von URL-Pfaden, die von der Überwachung ausgeschlossen werden (z. B. `/health /ready`). |

### Prometheus-Exporter <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM-Unterstützung :x:

Das Prometheus-Exporter-Plugin fügt einen [Prometheus-Exporter](https://prometheus.io/docs/instrumenting/exporters/) zu Ihrer/n BunkerWeb-Instanz(en) hinzu. Wenn aktiviert, können Sie Ihre Prometheus-Instanz(en) so konfigurieren, dass sie einen bestimmten Endpunkt auf BunkerWeb abrufen und interne Metriken sammeln.

Wir stellen auch ein [Grafana-Dashboard](https://grafana.com/grafana/dashboards/20755-bunkerweb/) zur Verfügung, das Sie in Ihre eigene Instanz importieren und mit Ihrer eigenen Prometheus-Datenquelle verbinden können.

**Bitte beachten Sie, dass die Verwendung des Prometheus-Exporter-Plugins die Aktivierung des Überwachungs-Plugins erfordert (`USE_MONITORING=yes`)**

**Liste der Funktionen**

-   Prometheus-Exporter, der interne BunkerWeb-Metriken bereitstellt
-   Dedizierter und konfigurierbarer Port, lauschende IP und URL
-   Whitelist-IP/Netzwerk für maximale Sicherheit

**Liste der Einstellungen**

| Einstellung                    | Standard                                              | Kontext | Mehrfach | Beschreibung                                                                      |
| ------------------------------ | ----------------------------------------------------- | ------- | -------- | --------------------------------------------------------------------------------- |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global  | nein     | Aktiviert den Prometheus-Export.                                                  |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global  | nein     | Lauschende IP des Prometheus-Exporters.                                           |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global  | nein     | Lauschender Port des Prometheus-Exporters.                                        |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global  | nein     | HTTP-URL des Prometheus-Exporters.                                                |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global  | nein     | Liste der IP/Netzwerke, die den Prometheus-Exporter-Endpunkt kontaktieren dürfen. |

Aktivieren Sie `USE_MONITORING=yes` und `USE_PROMETHEUS_EXPORTER=yes`. Verwenden Sie für den Abruf Port `9113` und den Pfad `/metrics` oder Ihre konfigurierten Werte. Beschränken Sie `PROMETHEUS_EXPORTER_ALLOW_IP` auf die Abrufadressen. Für authentifizierte HTTPS-Abrufe setzen Sie `PROMETHEUS_EXPORTER_TOKEN` und `PROMETHEUS_EXPORTER_SSL=yes`, hinterlegen ein Zertifikat mit Schlüssel und konfigurieren die ausstellende CA als vertrauenswürdig.

### Berichterstattung <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM-Unterstützung :x:

!!! warning "Überwachungs-Plugin erforderlich"
    Dieses Plugin erfordert, dass das Monitoring Pro-Plugin installiert und mit der Einstellung `USE_MONITORING` auf `yes` gesetzt ist.

Das Reporting-Plugin bietet eine umfassende Lösung für die regelmäßige Berichterstattung wichtiger Daten aus BunkerWeb, einschließlich globaler Statistiken, Angriffe, Sperren, Anfragen, Gründe und AS-Informationen. Es bietet eine breite Palette von Funktionen, einschließlich automatischer Berichterstellung, Anpassungsoptionen und nahtloser Integration mit dem Monitoring Pro-Plugin. Mit dem Reporting-Plugin können Sie Berichte einfach erstellen und verwalten, um die Leistung und Sicherheit Ihrer Anwendung zu überwachen.

**Liste der Funktionen**

-   Regelmäßige Berichterstattung wichtiger Daten aus BunkerWeb, einschließlich globaler Statistiken, Angriffe, Sperren, Anfragen, Gründe und AS-Informationen.
-   Integration mit dem Monitoring Pro-Plugin für nahtlose Integration und erweiterte Berichtsfunktionen.
-   Unterstützung für Webhooks (klassisch, Discord und Slack) für Echtzeit-Benachrichtigungen.
-   Unterstützung für SMTP für E-Mail-Benachrichtigungen.
-   Konfigurationsoptionen zur Anpassung und Flexibilität.

**Liste der Einstellungen**

| Einstellung                    | Standard           | Kontext | Beschreibung                                                                                 |
| ------------------------------ | ------------------ | ------- | -------------------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global  | Versand des Berichts per E-Mail (HTML) aktivieren.                                           |
| `USE_REPORTING_WEBHOOK`        | `no`               | global  | Versand des Berichts über Webhook (Markdown) aktivieren.                                     |
| `REPORTING_SCHEDULE`           | `weekly`           | global  | Berichtszyklus: `daily`, `weekly` oder `monthly`.                                            |
| `REPORTING_WEBHOOK_URLS`       |                    | global  | Mit Leerzeichen getrennte Webhook-URLs; Discord und Slack werden automatisch erkannt.        |
| `REPORTING_SMTP_EMAILS`        |                    | global  | Mit Leerzeichen getrennte E-Mail-Empfänger.                                                  |
| `REPORTING_SMTP_HOST`          |                    | global  | SMTP-Servername oder IP.                                                                     |
| `REPORTING_SMTP_PORT`          | `465`              | global  | SMTP-Port. Verwende `465` für SSL, `587` für TLS.                                            |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global  | Absenderadresse (2FA falls nötig deaktivieren).                                              |
| `REPORTING_SMTP_FROM_USER`     |                    | global  | SMTP-Benutzername (fällt auf die Absenderadresse zurück, wenn nur das Passwort gesetzt ist). |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global  | SMTP-Passwort.                                                                               |
| `REPORTING_SMTP_SSL`           | `SSL`              | global  | Verbindungssicherheit: `no`, `SSL` oder `TLS`.                                               |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global  | Betreffzeile für den E-Mail-Versand.                                                         |

!!! info "Information und Verhalten"
    - `REPORTING_SMTP_EMAILS` ist erforderlich, wenn SMTP aktiviert ist; `REPORTING_WEBHOOK_URLS` ist erforderlich, wenn Webhooks aktiviert sind.
    - Wenn Webhooks und SMTP fehlschlagen, erfolgt der nächste Zustellversuch beim nächsten geplanten Lauf.
    - Die HTML- und Markdown-Vorlagen liegen in `reporting/files/`; nur vorsichtig anpassen, damit Platzhalter erhalten bleiben.

## Sicherung und Wiederherstellung

### Sicherung S3 <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO)

STREAM-Unterstützung :white_check_mark:

Das Backup S3-Tool automatisiert nahtlos den Datenschutz, ähnlich dem Community-Backup-Plugin. Es zeichnet sich jedoch dadurch aus, dass es Backups direkt und sicher in einem S3-Bucket speichert.

Durch die Aktivierung dieser Funktion schützen Sie proaktiv die **Integrität Ihrer Daten**. Das Speichern von Backups **remote** schützt wichtige Informationen vor Bedrohungen wie **Hardwareausfällen**, **Cyberangriffen** oder **Naturkatastrophen**. Dies gewährleistet sowohl **Sicherheit** als auch **Verfügbarkeit**, ermöglicht eine schnelle Wiederherstellung bei **unerwarteten Ereignissen**, bewahrt die **betriebliche Kontinuität** und sorgt für **Sorgenfreiheit**.

??? warning "Informationen für Benutzer von Red Hat Enterprise Linux (RHEL) 8.9"
    Wenn Sie **RHEL 8.9** verwenden und eine **externe Datenbank** nutzen möchten, müssen Sie das Paket `mysql-community-client` installieren, um sicherzustellen, dass der Befehl `mysqldump` verfügbar ist. Sie können das Paket mit den folgenden Befehlen installieren:

    === "MySQL/MariaDB"

        1. **Installieren Sie das MySQL-Repository-Konfigurationspaket**

            ```bash
            sudo dnf install https://dev.mysql.com/get/mysql80-community-release-el8-9.noarch.rpm
            ```

        2. **Aktivieren Sie das MySQL-Repository**

            ```bash
            sudo dnf config-manager --enable mysql80-community
            ```

        3. **Installieren Sie den MySQL-Client**

            ```bash
            sudo dnf install mysql-community-client
            ```

    === "PostgreSQL"

        1. **Installieren Sie das PostgreSQL-Repository-Konfigurationspaket**

            ```bash
            dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
            ```

        2. **Installieren Sie den PostgreSQL-Client**

            ```bash
            dnf install postgresql<version>
            ```

**Liste der Funktionen**

-   Automatische Datensicherung in einem S3-Bucket
-   Flexible Planungsoptionen: täglich, wöchentlich oder monatlich
-   Rotationsmanagement zur Steuerung der Anzahl der aufzubewahrenden Backups
-   Anpassbarer Komprimierungsgrad für Backup-Dateien

**Liste der Einstellungen**

| Einstellung                   | Standard | Kontext | Beschreibung                                      |
| ----------------------------- | -------- | ------- | ------------------------------------------------- |
| `USE_BACKUP_S3`               | `no`     | global  | Aktiviert oder deaktiviert die S3-Backup-Funktion |
| `BACKUP_S3_SCHEDULE`          | `daily`  | global  | Die Häufigkeit des Backups                        |
| `BACKUP_S3_ROTATION`          | `7`      | global  | Die Anzahl der aufzubewahrenden Backups           |
| `BACKUP_S3_ENDPOINT`          |          | global  | Der S3-Endpunkt                                   |
| `BACKUP_S3_BUCKET`            |          | global  | Der S3-Bucket                                     |
| `BACKUP_S3_DIR`               |          | global  | Das S3-Verzeichnis                                |
| `BACKUP_S3_REGION`            |          | global  | Die S3-Region                                     |
| `BACKUP_S3_ACCESS_KEY_ID`     |          | global  | Die S3-Zugriffsschlüssel-ID                       |
| `BACKUP_S3_ACCESS_KEY_SECRET` |          | global  | Das S3-Zugriffsschlüsselgeheimnis                 |
| `BACKUP_S3_COMP_LEVEL`        | `6`      | global  | Der Komprimierungsgrad der Backup-Zip-Datei       |

#### Manuelle Sicherung

Um eine Sicherung manuell zu starten, führen Sie den folgenden Befehl aus:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 save
    ```

Dieser Befehl erstellt eine Sicherung Ihrer Datenbank und speichert sie im S3-Bucket, der in der Einstellung `BACKUP_S3_BUCKET` angegeben ist.

Sie können auch einen benutzerdefinierten S3-Bucket für die Sicherung angeben, indem Sie die Umgebungsvariable `BACKUP_S3_BUCKET` bei der Ausführung des Befehls bereitstellen:

=== "Linux"

    ```bash
    BACKUP_S3_BUCKET=your-bucket-name bwcli plugin backup_s3 save
    ```

=== "Docker"

    ```bash
    docker exec -it -e BACKUP_S3_BUCKET=your-bucket-name <scheduler_container> bwcli plugin backup_s3 save
    ```

!!! note "MariaDB/MySQL-Client-Kompatibilität"

    Die Docker-Images von BunkerWeb enthalten die von MySQLs `caching_sha2_password` benötigten Authentifizierungs-Plugins von MariaDB Connector/C. Wenn der Client unter Linux meldet, dass `caching_sha2_password` nicht geladen werden konnte, installieren Sie die MariaDB Connector/C-Authentifizierungs-Plugins Ihrer Distribution oder einen kompatiblen MySQL-Client. Stellen Sie das Datenbankkonto nicht auf `mysql_native_password` um, da dieses Plugin in MySQL `v9` nicht verfügbar ist.

#### Manuelle Wiederherstellung

Um eine Wiederherstellung manuell zu starten, führen Sie den folgenden Befehl aus:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
    ```

Dieser Befehl erstellt eine temporäre Sicherung Ihrer Datenbank im S3-Bucket, der in der Einstellung `BACKUP_S3_BUCKET` angegeben ist, und stellt Ihre Datenbank auf die neueste im Bucket verfügbare Sicherung wieder her.

Sie können auch eine benutzerdefinierte Sicherungsdatei für die Wiederherstellung angeben, indem Sie den Pfad dazu als Argument bei der Ausführung des Befehls angeben:

=== "Linux"

    ```bash
    bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

=== "Docker"

    ```bash
    docker exec -it <scheduler_container> bwcli plugin backup_s3 restore s3_backup_file.zip
    ```

!!! example "Im Falle eines Fehlers"

    Machen Sie sich keine Sorgen, wenn die Wiederherstellung fehlschlägt, Sie können Ihre Datenbank jederzeit auf den vorherigen Zustand zurücksetzen, indem Sie den Befehl erneut ausführen, da vor der Wiederherstellung eine Sicherung erstellt wird:

    === "Linux"

        ```bash
        bwcli plugin backup_s3 restore
        ```

    === "Docker"

        ```bash
        docker exec -it <scheduler_container> bwcli plugin backup_s3 restore
        ```

## MCP-Server

Der **BunkerWeb MCP-Server** ermöglicht es KI-Assistenten wie **Claude Code** und **Claude Desktop**, Ihre BunkerWeb-Installation über das [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) zu verwalten.

!!! warning "Voraussetzung"
    Der MCP-Server erfordert die Bereitstellung der **externen BunkerWeb-API** (`bunkerity/bunkerweb-api`). Er kommuniziert ausschließlich über diese API mit BunkerWeb.

### Funktionen

- **43 Tools** zur Verwaltung von Instanzen, Diensten, Konfigurationen, Sperren, Plugins, Jobs und Cache
- **MCP-Ressourcen** für schreibgeschützten Zugriff (`@config://global`, `@bans://active`, usw.)
- **Mehrere Transporte**: Stdio, HTTP, WebSocket

### Docker Compose Beispiel

Ein vollständiges Beispiel ist in [`examples/mcp-stack/`](https://github.com/bunkerity/bunkerweb/tree/v1.6.21-rc1/examples/mcp-stack) verfügbar:

```yaml
services:
  bw-api:
    image: bunkerity/bunkerweb-api:1.6.21-rc1
    environment:
      API_TOKEN: "my-bearer-token-for-mcp"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db"
      FORWARDED_ALLOW_IPS: "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    networks:
      - bw-universe
      - bw-db
      - bw-mcp

  bw-mcp:
    image: bunkerity/bunkerweb-mcp:0.2.0
    ports:
      - "127.0.0.1:8080:8080"
    environment:
      BUNKERWEB_BASE_URL: "http://bw-api:8888"
      BUNKERWEB_API_TOKEN: "my-bearer-token-for-mcp"
      BUNKERWEB_LOG_LEVEL: INFO
    networks:
      - bw-mcp
```

### Verwendung mit Claude Code

=== "Projektkonfiguration"

    Fügen Sie eine `.mcp.json`-Datei im Projektstammverzeichnis hinzu (oder in `~/.claude/.mcp.json` für eine globale Konfiguration):

    ```json
    {
      "mcpServers": {
        "bunkerweb": {
          "type": "http",
          "url": "http://127.0.0.1:8080/mcp/"
        }
      }
    }
    ```

Beispielanfragen:

```
> Liste alle BunkerWeb-Instanzen auf
> Zeige mir die aktuellen Sperren
> Analysiere @config://global und schlage Sicherheitsverbesserungen vor
```

### Kubernetes-Integration

Der MCP-Server kann zusammen mit BunkerWeb mithilfe des offiziellen Helm-Charts bereitgestellt werden. Ein vollständiges Beispiel ist verfügbar unter [`examples/mcp-integration.yaml`](https://github.com/bunkerity/bunkerweb-helm/blob/main/examples/mcp-integration.yaml).

#### Helm-Werte

```yaml
mcp:
  # MCP-Server aktivieren
  enabled: true

  # Container-Image-Konfiguration
  repository: docker.io/bunkerity/bunkerweb-mcp
  tag: 0.2.0

  # MCP-Server-Einstellungen
  config:
    logLevel: "INFO"
    enableDnsRebindingProtection: true
    allowedHosts: "localhost,127.0.0.1,mcp.example.com"
    cacheEnabled: true

  # Anmeldedaten für die MCP-Authentifizierung bei der BunkerWeb-API
  secrets:
    bunkerwebApiToken: "ihr-sicheres-api-token"

  # Ingress-Konfiguration (optional)
  ingress:
    enabled: false
    ingressClassName: "bunkerweb"
    serverName: "mcp.example.com"
    annotations:
      bunkerweb.io/AUTO_LETS_ENCRYPT: "yes"
      bunkerweb.io/USE_REVERSE_PROXY: "yes"
      bunkerweb.io/REVERSE_PROXY_URL: "/"
      bunkerweb.io/REVERSE_PROXY_HOST: "http://mcp-bunkerweb.bunkerweb.svc.cluster.local:8080"
      # SICHERHEIT: Zugriff nur auf vertrauenswürdige IPs beschränken
      bunkerweb.io/USE_WHITELIST: "yes"
      bunkerweb.io/WHITELIST_IP: "10.0.0.0/8 192.168.0.0/16"
```

#### Bereitstellung

```bash
# BunkerWeb mit aktiviertem MCP bereitstellen
helm install bunkerweb bunkerweb/bunkerweb -f mcp-integration.yaml

# Lokaler Zugriff auf MCP via Port-Forward (empfohlen für Sicherheit)
kubectl port-forward svc/mcp-bunkerweb 8080:8080

# Claude Code mit http://localhost:8080/mcp konfigurieren
```

!!! warning "Sicherheit"
    Der MCP-Server hat keine integrierte Authentifizierung für den `/mcp`-Endpoint. Sichern Sie den Zugriff mit:

    - **IP-Whitelist** über BunkerWeb-Annotationen (`USE_WHITELIST`, `WHITELIST_IP`)
    - **Netzwerkrichtlinien** zur Einschränkung der Pod-zu-Pod-Kommunikation
    - **Port-Forward** anstelle von externem Zugriff (empfohlen für Entwicklung)

Die vollständige Dokumentation finden Sie im [BunkerWeb MCP Repository](https://github.com/bunkerity/bunkerweb-mcp).

## Migration <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#migration-pro}

STREAM support :white_check_mark:

Mit Migration übertragen Sie die BunkerWeb-Konfiguration und Daten zwischen Installationen mit SQLite, MySQL, MariaDB oder PostgreSQL. Melden Sie sich in der Weboberfläche als **Super-Admin** an, um auf der Seite **Migration** ein Backup herunterzuladen oder wiederherzustellen. Das Archiv enthält sensible Daten. Gewähren Sie nur den Personen Zugriff, die die Migration durchführen.

### Eine Migrationsdatei erstellen

Übergeben Sie `create` ein Verzeichnis. Der Befehl schreibt `backup.zip` in dieses Verzeichnis.

=== "Linux"

    ```bash
    bwcli plugin migration create /path/to/backup-dir
    ```

=== "Docker"

    ```bash
    docker exec <scheduler_container> bwcli plugin migration create /tmp/bunkerweb-migration
    docker cp <scheduler_container>:/tmp/bunkerweb-migration/backup.zip ./backup.zip
    ```

!!! note "MariaDB/MySQL-Client-Kompatibilität"

    Die Docker-Images von BunkerWeb enthalten die von MySQLs `caching_sha2_password` benötigten Authentifizierungs-Plugins von MariaDB Connector/C. Wenn der Client unter Linux meldet, dass `caching_sha2_password` nicht geladen werden konnte, installieren Sie die MariaDB Connector/C-Authentifizierungs-Plugins Ihrer Distribution oder einen kompatiblen MySQL-Client. Stellen Sie das Datenbankkonto nicht auf `mysql_native_password` um, da dieses Plugin in MySQL `v9` nicht verfügbar ist.

### Eine Migration initialisieren

Sichern Sie die Zielinstallation vor der Wiederherstellung. Übergeben Sie dort die ZIP-Datei an `migrate`. Prüfen Sie nach Übernahme der Konfiguration das Routing der Dienste und den Administratorzugang. Benutzer müssen die Zwei-Faktor-Authentifizierung erneut einrichten.

=== "Linux"

    ```bash
    bwcli plugin migration migrate /path/to/backup-dir/backup.zip
    ```

=== "Docker"

    ```bash
    docker cp ./backup.zip <scheduler_container>:/tmp/backup.zip
    docker exec <scheduler_container> bwcli plugin migration migrate /tmp/backup.zip
    ```

=== "All-in-one"

    ```bash
    docker cp ./backup.zip bunkerweb-aio:/tmp/backup.zip
    docker exec bunkerweb-aio bwcli plugin migration migrate /tmp/backup.zip
    ```

## Anti-DDoS <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#anti-ddos-pro}

STREAM-Unterstützung :x:

Das **Anti-DDoS**-Plugin bietet fortschrittlichen Schutz gegen Distributed Denial of Service (DDoS)-Angriffe, indem es verdächtigen Verkehr in Echtzeit überwacht, analysiert und filtert.

Durch die Verwendung eines **gleitenden Fenstermechanismus** unterhält das Plugin ein In-Memory-Wörterbuch mit Zeitstempeln von Anfragen, um anormale Verkehrsspitzen von einzelnen IP-Adressen zu erkennen. Basierend auf dem konfigurierten Sicherheitsmodus kann es entweder die beleidigenden Verbindungen blockieren oder die verdächtige Aktivität zur weiteren Überprüfung protokollieren.

### Funktionen

-   **Echtzeit-Verkehrsanalyse:** Überwacht kontinuierlich eingehende Anfragen, um potenzielle DDoS-Angriffe zu erkennen.
-   **Gleitender Fenstermechanismus:** Verfolgt die jüngsten Anforderungsaktivitäten innerhalb eines konfigurierbaren Zeitfensters.
-   **Konfigurierbare Schwellenwerte:** Ermöglicht die Definition der maximalen Anzahl verdächtiger Anfragen pro IP.
-   **Fortschrittliche Blockierungslogik:** Wertet sowohl die Anzahl der Anfragen pro IP als auch die Anzahl der unterschiedlichen IPs aus, die den Schwellenwert überschreiten.
-   **Flexible Sicherheitsmodi:** Wählen Sie zwischen sofortiger Verbindungsblockierung oder dem reinen Erkennungsmodus (Protokollierung).
-   **Optimierter In-Memory-Datenspeicher:** Gewährleistet Hochgeschwindigkeits-Lookups und effizientes Metrik-Tracking.
-   **Automatische Bereinigung:** Löscht regelmäßig veraltete Daten, um eine optimale Leistung zu gewährleisten.

### Konfiguration

Passen Sie das Verhalten des Plugins mit den folgenden Einstellungen an:

| Einstellung                  | Standard      | Kontext | Mehrfach | Beschreibung                                                                                                                 |
| ---------------------------- | ------------- | ------- | -------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global  | nein     | Aktiviert oder deaktiviert den Anti-DDoS-Schutz. Setzen Sie auf `"yes"`, um das Plugin zu aktivieren.                        |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global  | nein     | Größe des In-Memory-Datenspeichers zur Verfolgung von DDoS-Metriken (z. B. `10M`, `500k`).                                   |
| `ANTIDDOS_THRESHOLD`         | `100`         | global  | nein     | Maximale Anzahl verdächtiger Anfragen pro IP innerhalb des definierten Zeitfensters.                                         |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global  | nein     | Zeitfenster in Sekunden, in dem verdächtige Anfragen gezählt werden.                                                         |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global  | nein     | HTTP-Statuscodes, die als verdächtig gelten und zur Auslösung von Anti-DDoS-Aktionen verwendet werden.                       |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global  | nein     | Mindestanzahl unterschiedlicher IPs, die den Schwellenwert überschreiten müssen, bevor der Blockierungsmodus erzwungen wird. |

### Bewährte Verfahren

-   **Schwellenwert-Tuning:** Passen Sie `ANTIDDOS_THRESHOLD` und `ANTIDDOS_WINDOW_TIME` basierend auf Ihren typischen Verkehrsmustern an.
-   **Statuscode-Überprüfung:** Aktualisieren Sie `ANTIDDOS_STATUS_CODES` regelmäßig, um neue oder sich entwickelnde verdächtige Verhaltensweisen zu erfassen.
-   **Überwachung:** Analysieren Sie Protokolle und Metriken regelmäßig, um die Einstellungen zu optimieren und den Gesamtschutz zu verbessern.

## User Manager <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#user-manager-pro}

STREAM-Unterstützung :x:

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/EIohiUf9Fg4" title="User Manager" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Das **User Manager** Plugin bietet eine robuste Schnittstelle zur Verwaltung von Benutzerkonten in Ihrem System.

Mit diesem Plugin können Administratoren mühelos Benutzerkonten erstellen, aktualisieren und deaktivieren, Benutzerrollen verwalten, die Zwei-Faktor-Authentifizierung (2FA) umschalten und detaillierte Benutzerinformationen wie letzte Anmeldezeitstempel und Kontostatus (aktiv oder inaktiv) anzeigen. Dieses Plugin wurde mit Blick auf Sicherheit und Benutzerfreundlichkeit entwickelt und vereinfacht routinemäßige Benutzerverwaltungsaufgaben, während es gleichzeitig die Einhaltung von Vorschriften und die Überprüfbarkeit gewährleistet.

### Funktionen

- **Benutzerkonto-Operationen:** Import im CSV/XLSX-Format, Erstellen, Bearbeiten und Löschen von Benutzerkonten mit Leichtigkeit.
- **Rollenbasierte Zugriffskontrolle:** Weisen Sie Benutzerrollen zu und ändern Sie sie, um Berechtigungen und Zugriffsebenen zu verwalten.
- **2FA-Verwaltung:** Deaktivieren Sie die Zwei-Faktor-Authentifizierung basierend auf administrativen Entscheidungen.
- **Umfassende Benutzereinblicke:** Überwachen Sie wichtige Benutzerdaten, einschließlich letzter Anmeldezeiten, Kontoerstellungsdaten und Aktiv/Inaktiv-Status.
- **Audit-Protokollierung:** Führen Sie eine Audit-Spur für alle Benutzerverwaltungsaktionen für verbesserte Sicherheit und Compliance.

### Konfiguration

| Einstellung         | Standard | Kontext | Mehrfach | Beschreibung                                               |
| ------------------- | -------- | ------- | -------- | ---------------------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`     | global  | nein     | Zwei-Faktor-Authentifizierung für alle Benutzer erzwingen. |

<figure markdown>
  ![Übersicht](assets/img/user-manager.png){ align=center }
  <figcaption>User Manager-Seite</figcaption>
</figure>

<figure markdown>
  ![Benutzererstellungsformular](assets/img/user-manager-create.png){ align=center }
  <figcaption>User Manager - Benutzererstellungsformular</figcaption>
</figure>

<figure markdown>
  ![Aktivitätenseite](assets/img/user-manager-activities.png){ align=center }
  <figcaption>User Manager - Aktivitätenseite</figcaption>
</figure>

## UI Single Sign-On <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ui-single-sign-on-pro}

STREAM-Unterstützung :x:

Das **UI Single Sign-On** Plugin ermöglicht SSO-Authentifizierung für die BunkerWeb-Weboberfläche, indem es Header liest, die von einem vorgeschalteten Authentifizierungs-Proxy (wie Authentik, Authelia, Keycloak oder Traefik Forward Auth) gesetzt werden.

Anstatt separate Zugangsdaten für BunkerWeb zu verwalten, können Administratoren die Authentifizierung an einen bestehenden Identity Provider delegieren. Der Authentifizierungs-Proxy übernimmt die Benutzeranmeldung und injiziert Identity-Header, bevor er Anfragen an die BunkerWeb-Weboberfläche weiterleitet.

!!! danger "Risiko der Header-Fälschung"
    Beschränken Sie `UI_SSO_TRUSTED_IPS` auf die Adressen des Authentifizierungsproxys. Entfernen Sie dort eingehende Identitäts-Header und setzen Sie eigene Header nach der Authentifizierung. Halten Sie den direkten Zugriff auf das Backend der Weboberfläche privat. `127.0.0.1,::1` vertraut standardmäßig nur Loopback-Adressen. Verwenden Sie bei Docker, Swarm oder Kubernetes die IP-Adresse des Proxys oder einen dafür reservierten CIDR-Bereich. Erlauben Sie nie `0.0.0.0/0` oder `::/0`.

### Funktionen

- **Header-basierte Authentifizierung:** liest Benutzername, E-Mail, Anzeigename und Gruppen aus den Headern des Authentifizierungs-Proxys.
- **Gruppen-zu-Rollen-Zuordnung:** bildet IdP-Gruppen auf BunkerWeb-Rollen ab (Admin, Writer, Reader).
- **Automatische Benutzeranlage:** erstellt lokale Konten beim ersten SSO-Login mit konfigurierbarer Standardrolle.
- **Kontoverknüpfung:** ordnet eingehende SSO-Benutzer anhand von Benutzername oder E-Mail vorhandenen lokalen Konten zu.
- **Vertrauenswürdige IP-Durchsetzung:** akzeptiert SSO-Header nur von konfigurierten IP-Adressen oder CIDR-Bereichen.
- **Fallback auf normale Anmeldung:** ermöglicht optional die passwortbasierte Anmeldung, wenn keine SSO-Header vorhanden sind.
- **Logout-Redirect:** leitet Benutzer nach dem lokalen Logout zum Logout-Endpoint des SSO-Providers weiter.

### Konfiguration

| Einstellung                   | Standard            | Kontext | Mehrfach | Beschreibung                                                                                          |
| ----------------------------- | ------------------- | ------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                  | `no`                | global  | nein     | UI Single Sign-On-Authentifizierung für die Weboberfläche aktivieren oder deaktivieren.               |
| `UI_SSO_HEADER_USERNAME`      | `X-User`            | global  | nein     | HTTP-Header mit dem authentifizierten Benutzernamen.                                                  |
| `UI_SSO_HEADER_EMAIL`         | `X-Email`           | global  | nein     | HTTP-Header mit der E-Mail-Adresse des Benutzers.                                                     |
| `UI_SSO_HEADER_GROUPS`        | `X-Groups`          | global  | nein     | HTTP-Header mit den Gruppen des Benutzers (komma- oder leerzeichengetrennt).                          |
| `UI_SSO_HEADER_NAME`          | `X-Name`            | global  | nein     | HTTP-Header mit dem Anzeigenamen des Benutzers.                                                       |
| `UI_SSO_TRUSTED_IPS`          | `127.0.0.1,::1`     | global  | nein     | Kommagetrennte Liste vertrauenswürdiger IP-Adressen oder CIDR-Bereiche, die SSO-Header senden dürfen. |
| `UI_SSO_AUTO_CREATE_USERS`    | `yes`               | global  | nein     | Neue Benutzer automatisch anlegen, wenn sie sich zum ersten Mal über SSO authentifizieren.            |
| `UI_SSO_DEFAULT_ROLE`         | `reader`            | global  | nein     | Standardrolle für neue SSO-Benutzer, wenn keine Gruppenzuordnung greift.                              |
| `UI_SSO_GROUP_ADMIN`          |                     | global  | nein     | Gruppenname, der die Admin-Rolle gewährt (höchste Priorität).                                         |
| `UI_SSO_GROUP_WRITER`         |                     | global  | nein     | Gruppenname, der die Writer-Rolle gewährt.                                                            |
| `UI_SSO_GROUP_READER`         |                     | global  | nein     | Gruppenname, der die Reader-Rolle gewährt.                                                            |
| `UI_SSO_FALLBACK_TO_LOGIN`    | `yes`               | global  | nein     | Fallback auf normale Anmeldung erlauben, wenn keine SSO-Header vorhanden sind.                        |
| `UI_SSO_UPDATE_USER_ON_LOGIN` | `yes`               | global  | nein     | Beim Anmelden die E-Mail-Adresse des Kontos aus den SSO-Headern aktualisieren. |
| `UI_SSO_ACCOUNT_LINKING`      | `username_or_email` | global  | nein     | Zuordnung eingehender SSO-Benutzer zu lokalen Konten (`username_only` oder `username_or_email`).      |
| `UI_SSO_LOGOUT_REDIRECT_URL`  |                     | global  | nein     | URL, zu der Benutzer nach dem Logout weitergeleitet werden (z. B. Logout-Endpoint des SSO-Providers). |

Die [vollständigen UI-SSO-Einstellungen](features.md#ui-single-sign-on-pro) enthalten Anbieterprofile und die Einstellungen zur Rollensynchronisierung.

### Schnellstart

1. Platzieren Sie einen Authentifizierungs-Proxy (Authentik, Authelia, Keycloak usw.) vor der BunkerWeb-Weboberfläche.
2. Aktivieren Sie das Plugin: `USE_UI_SSO=yes`.
3. Stellen Sie sicher, dass der Proxy die erwarteten Header setzt (`X-User`, `X-Email`, `X-Groups`, `X-Name`) — oder passen Sie die Header-Namen über die `UI_SSO_HEADER_*`-Einstellungen an.
4. Beschränken Sie vertrauenswürdige Quellen: setzen Sie `UI_SSO_TRUSTED_IPS` auf die IP-Adresse(n) des Authentifizierungs-Proxys.
5. Ordnen Sie Gruppen Rollen zu: setzen Sie `UI_SSO_GROUP_ADMIN`, `UI_SSO_GROUP_WRITER` und `UI_SSO_GROUP_READER` passend zu den Gruppennamen Ihres IdP.

### Nutzungstipps

- Setzen Sie `UI_SSO_FALLBACK_TO_LOGIN=no` in der Produktion, um reinen SSO-Zugang zu erzwingen. Wenn die Einstellung auf `yes` (Standard) belassen wird, können Benutzer SSO umgehen und sich mit lokalen Zugangsdaten anmelden — dabei werden MFA- oder Session-Richtlinien des Identity Providers übersprungen.
- `UI_SSO_UPDATE_USER_ON_LOGIN` aktualisiert E-Mail-Adressen. Aktivieren Sie `UI_SSO_SYNC_ROLES=yes`, leiten Sie den Gruppen-Header weiter und konfigurieren Sie mindestens eine Gruppenzuordnung, um Rollen zu synchronisieren. Bei bereits vorhandenen Konten kann die Synchronisierung nur eine niedrigere Rolle zuweisen. `UI_SSO_SYNC_ROLES_PROTECT_ADMIN=yes` schützt auch Administratoren vor einer Herabstufung.
- Mit `UI_SSO_ACCOUNT_LINKING=username_or_email` sucht die erste SSO-Anmeldung zunächst nach dem Benutzernamen, dann nach der E-Mail-Adresse. Bestehende Administratorkonten ohne SSO-Eintrag benötigen die lokale Anmeldung. Verwenden Sie `username_only`, wenn Ihr Identitätsanbieter Änderungen der E-Mail-Adresse ohne Verifizierung erlaubt.

## Easy Resolve <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#easy-resolve-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/45vX0WJqjxo" title="Easy Resolve" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Das Easy Resolve Plugin ermöglicht es Ihnen, Fehlalarme und wiederkehrende Probleme direkt von der Berichtsseite aus schnell zu beheben. Es wandelt geführte "Resolve"-Aktionen in sichere, bereichsbezogene Konfigurationsupdates um – ohne manuelle Bearbeitung.

### Funktionen

- Ein-Klick-Aktionen aus Berichten und Berichtsdetails.
- Kontextbezogene Vorschläge für ModSecurity, Blacklist, DNSBL, Ratenbegrenzung, erlaubte HTTP-Methoden und Whitelisted/Blacklisted Länder.
- Generiert sichere ModSecurity-Ausschlüsse oder aktualisiert Ignorierlisten.
- Wendet Änderungen auf Dienst- oder globaler Ebene mit Berechtigungsprüfungen an.
- Optionales automatisches Öffnen der zugehörigen Konfigurationsseite nach der Anwendung.

<figure markdown>
  ![Übersicht](assets/img/easy-resolve.png){ align=center }
  <figcaption>Berichtsseite - mit Easy Resolve</figcaption>
</figure>

## Load Balancer <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#load-balancer-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag" title="Load Balancer" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Das Load Balancer Plugin verwandelt BunkerWeb in einen Traffic-Director mit Schutzvorrichtungen. Deklarieren Sie Upstream-Pools einmal, leiten Sie Ihren Reverse-Proxy darauf und lassen Sie das health-aware Balancing die Benutzer auf reaktionsfähigen Backends halten. Der Sticky-Cookie-Modus gibt automatisch einen `BWLBID`-Cookie aus, damit Sitzungen dort verankert bleiben, wo Sie möchten.

### Features

- Per-Upstream-Blöcke: Pools benennen und über Reverse-Proxy-Hosts wiederverwenden.
- Flexibles Balancing: Round-Robin standardmäßig oder Sticky über IP oder signiertem Cookie.
- Smarte Ziele: Optionale DNS-Auflösung für Hostname-Backends plus Keepalive-Tuning.
- Eingebaute Gesundheit: HTTP/HTTPS-Probes mit benutzerdefinierten Pfaden, Intervallen, Statuscodes und SSL-Checks.
- Sitzungskontinuität: Automatischer `BWLBID`-Cookie bei Aktivierung des Sticky-Cookie-Modus.

### Konfiguration

**Upstream-Definition**

| Einstellung                               | Standard      | Kontext | Mehrfach | Beschreibung                                                                           |
| ----------------------------------------- | ------------- | ------- | -------- | -------------------------------------------------------------------------------------- |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global  | ja       | Upstream-Bezeichner (referenziert von `REVERSE_PROXY_HOST`).                           |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global  | ja       | Leerzeichen-getrennte Liste von Backend-Adressen (z.B. `10.0.0.1:8080 10.0.0.2:8080`). |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global  | ja       | Balancing-Strategie (`round-robin` oder `sticky`).                                     |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global  | ja       | Sticky-Methode (`ip` oder `cookie`). Cookie-Modus gibt `BWLBID` aus.                   |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global  | ja       | Upstream-Hostnamen über DNS auflösen.                                                  |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global  | ja       | Keepalive-Verbindungen pro Worker.                                                     |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global  | ja       | Idle-Timeout für Keepalive-Verbindungen.                                               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global  | ja       | Maximale Lebensdauer für Keepalive-Verbindungen.                                       |

**Gesundheitsprüfungen**

| Einstellung                               | Standard  | Kontext | Mehrfach | Beschreibung                                                    |
| ----------------------------------------- | --------- | ------- | -------- | --------------------------------------------------------------- |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`     | global  | nein     | Shared Dictionary-Größe für Gesundheitsprüfungsstatus.          |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status` | global  | ja       | Pfad zum Sondieren auf jedem Backend.                           |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`    | global  | ja       | Intervall zwischen Prüfungen (ms).                              |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`    | global  | ja       | Timeout pro Prüfung (ms).                                       |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`       | global  | ja       | Aufeinanderfolgende Fehler vor dem Markieren als down.          |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`       | global  | ja       | Aufeinanderfolgende Erfolge vor dem Markieren als up.           |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`     | global  | ja       | Leerzeichen-getrennte Liste gültiger HTTP-Statuscodes.          |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`      | global  | ja       | Maximale gleichzeitige Sonden.                                  |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`    | global  | ja       | Protokoll für Gesundheitsprüfungen (`http` oder `https`).       |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`     | global  | ja       | TLS-Zertifikate bei HTTPS-Prüfungen verifizieren.               |
| `LOADBALANCER_HEALTHCHECK_HOST`           |           | global  | ja       | Host-Header während Prüfungen überschreiben (nützlich für SNI). |

### Schnellstart

1. Definieren Sie Ihren Pool: Setzen Sie `LOADBALANCER_UPSTREAM_NAME=my-app` und listen Sie Ziele in `LOADBALANCER_UPSTREAM_SERVERS` (z.B. `10.0.0.1:8080 10.0.0.2:8080`).
2. Leiten Sie Traffic: Setzen Sie `REVERSE_PROXY_HOST=http://my-app`, damit der Reverse-Proxy den benannten Upstream verwendet.
3. Wählen Sie einen Modus: Behalten Sie das Standard-Round-Robin bei oder setzen Sie `LOADBALANCER_UPSTREAM_MODE=sticky` mit `LOADBALANCER_UPSTREAM_STICKY_METHOD=cookie` oder `ip`.
4. Fügen Sie Gesundheit hinzu: Behalten Sie `/status` bei oder passen Sie URLs, Intervalle und gültige Statuscodes an, um Ihr App-Verhalten widerzuspiegeln.
5. Stimmen Sie Verbindungen ab: Konfigurieren Sie Keepalive-Werte, um Backend-Verbindungen wiederzuverwenden und Handshake-Overhead zu reduzieren.

### Nutzungstipps

- Passen Sie `REVERSE_PROXY_HOST` an `LOADBALANCER_UPSTREAM_NAME` an, wenn Sie Sticky-Cookies verwenden, damit Clients an den richtigen Pool gebunden werden.
- Halten Sie Gesundheitsprüfungsintervalle und Timeouts ausgewogen, um Flattern auf langsamen Links zu vermeiden.
- Aktivieren Sie `LOADBALANCER_UPSTREAM_RESOLVE`, wenn Sie auf Hostnamen zeigen, die sich über DNS ändern können.
- Stimmen Sie Keepalive-Werte ab, um Backend-Kapazität und Ziele für die Wiederverwendung von Verbindungen widerzuspiegeln.

## Custom Pages <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#custom-pages-pro}

Das Custom Pages Plugin ermöglicht es Ihnen, die eingebauten Seiten von BunkerWeb (Fehlerseiten, Standard-Server-Seite und Antibot-Challenge-Seiten) durch Ihre eigenen benutzerdefinierten HTML- oder Lua-Vorlagen zu ersetzen. Dies ermöglicht es Ihnen, ein einheitliches Branding auf allen benutzerseitigen Seiten von BunkerWeb beizubehalten.

Informationen zum Verhalten und zur Anpassung von Maintenance finden Sie im [erweiterten Maintenance-Leitfaden](advanced.md#maintenance-pro).

### Funktionen

- **Benutzerdefinierte Fehlerseiten pro Service** und **Antibot-Challenge-Seiten** (Captcha, JavaScript-Prüfung, reCAPTCHA, hCaptcha, Turnstile, mCaptcha, Cap.js).
- **Globale benutzerdefinierte Standard-Server-Seite** für den Fallback/Standard-vhost.
- **HTML-Parsing und Lua-Vorlagen-Tag-Balanceprüfungen** bevor eine Vorlage akzeptiert wird.
- **Automatisches Caching** nach `/var/cache/bunkerweb/custom_pages` mit Änderungserkennung für Neuladen.
- **Pro-Site oder globale Konfiguration** über Einstellungen/UI oder Umgebungsvariablen.

### Wie es funktioniert

1. Beim Start (oder wenn sich Einstellungen ändern) liest der `custom-pages.py`-Job die konfigurierten Vorlagenpfade.
2. Jede Datei muss existieren und vom Scheduler lesbar sein; der Job validiert HTML-Struktur und ausgeglichene Lua-Vorlagen-Tags (`{% %}`, `{{ }}`, `{* *}`).
3. Akzeptierte Dateien werden unter `/var/cache/bunkerweb/custom_pages/<type>.html` zwischengespeichert; fehlende/leere Einstellungen entfernen die gecachte Datei.
4. NGINX wird über `$template_root` auf das Cache-Verzeichnis verwiesen, wenn mindestens eine gecachte Seite existiert, sodass Ihre Vorlagen anstelle der Standardseiten ausgeliefert werden.

### Konfigurationseinstellungen

| Einstellung                      | Standard | Kontext   | Beschreibung                                                            |
| -------------------------------- | -------- | --------- | ----------------------------------------------------------------------- |
| `CUSTOM_MAINTENANCE_PAGE`        |          | multisite | Absoluter Pfad zur benutzerdefinierten Maintenance-Seiten-Vorlage.      |
| `CUSTOM_ERROR_PAGE`              |          | multisite | Absoluter Pfad zur benutzerdefinierten Fehlerseiten-Vorlage.            |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |          | global    | Absoluter Pfad zur benutzerdefinierten Standard-Server-Seiten-Vorlage.  |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-CAPTCHA-Challenge-Seite. |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-JavaScript-Prüfseite.    |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-reCAPTCHA-Seite.         |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-hCaptcha-Seite.          |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-Turnstile-Seite.         |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-mCaptcha-Seite.          |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |          | multisite | Absoluter Pfad zur benutzerdefinierten Antibot-Cap.js-Seite.            |

### Vorlagenvariablen-Referenz

BunkerWeb-Vorlagen verwenden die [lua-resty-template](https://github.com/bungle/lua-resty-template) Engine. Die folgenden Variablen sind je nach Seitentyp verfügbar:

#### Fehlerseiten-Variablen

Diese Variablen sind in benutzerdefinierten Fehlerseiten-Vorlagen (`CUSTOM_ERROR_PAGE`) verfügbar:

| Variable         | Typ    | Beschreibung                                                |
| ---------------- | ------ | ----------------------------------------------------------- |
| `title`          | string | Vollständiger Seitentitel (z.B. `403                        | Forbidden`) |
| `error_title`    | string | Fehlertiteltext (z.B. `Forbidden`)                          |
| `error_code`     | string | HTTP-Statuscode (z.B. `403`, `404`, `500`)                  |
| `error_text`     | string | Beschreibende Fehlermeldung                                 |
| `error_type`     | string | Fehlerkategorie: `client` (4xx) oder `server` (5xx)         |
| `error_solution` | string | Vorgeschlagener Lösungstext                                 |
| `nonce_script`   | string | Nonce-Wert für Inline-`<script>`-Tags (CSP-Konformität)     |
| `nonce_style`    | string | Nonce-Wert für Inline-`<style>`-Tags (CSP-Konformität)      |
| `request_id`     | string | Eindeutige Request-ID für Debugging                         |
| `client_ip`      | string | IP-Adresse des Clients                                      |
| `request_time`   | string | Zeitstempel der Anfrage (Format: `YYYY-MM-DD HH:MM:SS UTC`) |

#### Standard-Server-Seiten-Variablen

Diese Variablen sind in benutzerdefinierten Standard-Server-Seiten-Vorlagen (`CUSTOM_DEFAULT_SERVER_PAGE`) verfügbar:

| Variable      | Typ    | Beschreibung                                           |
| ------------- | ------ | ------------------------------------------------------ |
| `nonce_style` | string | Nonce-Wert für Inline-`<style>`-Tags (CSP-Konformität) |

#### Antibot-Challenge-Seiten-Variablen

Diese Variablen sind in Antibot-Challenge-Seiten-Vorlagen verfügbar:

**Gemeinsame Variablen (alle Antibot-Seiten):**

| Variable       | Typ    | Beschreibung                                            |
| -------------- | ------ | ------------------------------------------------------- |
| `antibot_uri`  | string | Formular-Action-URI zum Absenden der Challenge          |
| `nonce_script` | string | Nonce-Wert für Inline-`<script>`-Tags (CSP-Konformität) |
| `nonce_style`  | string | Nonce-Wert für Inline-`<style>`-Tags (CSP-Konformität)  |

**JavaScript-Challenge (`CUSTOM_ANTIBOT_JAVASCRIPT_PAGE`):**

| Variable | Typ    | Beschreibung                               |
| -------- | ------ | ------------------------------------------ |
| `random` | string | Zufälliger String für Proof-of-Work-Lösung |

**Captcha (`CUSTOM_ANTIBOT_CAPTCHA_PAGE`):**

| Variable  | Typ    | Beschreibung                                |
| --------- | ------ | ------------------------------------------- |
| `captcha` | string | Base64-kodiertes Captcha-Bild (JPEG-Format) |

**reCAPTCHA (`CUSTOM_ANTIBOT_RECAPTCHA_PAGE`):**

| Variable            | Typ     | Beschreibung                                     |
| ------------------- | ------- | ------------------------------------------------ |
| `recaptcha_sitekey` | string  | Ihr reCAPTCHA-Site-Key                           |
| `recaptcha_classic` | boolean | `true` bei klassischem reCAPTCHA, `false` für v3 |

**hCaptcha (`CUSTOM_ANTIBOT_HCAPTCHA_PAGE`):**

| Variable           | Typ    | Beschreibung          |
| ------------------ | ------ | --------------------- |
| `hcaptcha_sitekey` | string | Ihr hCaptcha-Site-Key |

**Turnstile (`CUSTOM_ANTIBOT_TURNSTILE_PAGE`):**

| Variable            | Typ    | Beschreibung                      |
| ------------------- | ------ | --------------------------------- |
| `turnstile_sitekey` | string | Ihr Cloudflare Turnstile-Site-Key |

**mCaptcha (`CUSTOM_ANTIBOT_MCAPTCHA_PAGE`):**

| Variable           | Typ    | Beschreibung          |
| ------------------ | ------ | --------------------- |
| `mcaptcha_sitekey` | string | Ihr mCaptcha-Site-Key |
| `mcaptcha_url`     | string | Ihre mCaptcha-URL     |

**Cap.js (`CUSTOM_ANTIBOT_CAPJS_PAGE`):**

| Variable        | Typ    | Beschreibung                   |
| --------------- | ------ | ------------------------------ |
| `capjs_sitekey` | string | Ihr Cap.js-Site-Key            |
| `capjs_url`     | string | Ihre Cap.js-Frontend-Basis-URL |

### Vorlagensyntax

Vorlagen verwenden Lua-Vorlagensyntax mit den folgenden Trennzeichen:

- `{{ variable }}` – Variable ausgeben (HTML-escaped)
- `{* variable *}` – Variable ausgeben (roh, nicht escaped)
- `{% lua_code %}` – Lua-Code ausführen (Bedingungen, Schleifen, etc.)
- `{-raw-}` ... `{-raw-}` – Rohblock (keine Verarbeitung)

**Wichtig**: Verwenden Sie immer Nonce-Attribute für Inline-Skripte und Styles, um die Content Security Policy (CSP) einzuhalten:

```html
<style nonce="{*nonce_style*}">
  /* Ihr CSS hier */
</style>
<script nonce="{*nonce_script*}">
  // Ihr JavaScript hier
</script>
```

### Beispiele

=== "Benutzerdefinierte Fehlerseite"

    Erstellen Sie eine benutzerdefinierte Fehlerseiten-Vorlage unter `/etc/bunkerweb/templates/error.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="de">
      <head>
        <meta charset="utf-8" />
        <title>{{ title }}</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: #f5f5f5;
            color: #333;
          }
          .container {
            text-align: center;
            padding: 2rem;
          }
          .error-code {
            font-size: 6rem;
            font-weight: bold;
            color: {% if error_type == "server" %}#dc3545{% else %}#ffc107{% end %};
            margin: 0;
          }
          .error-title {
            font-size: 1.5rem;
            margin: 1rem 0;
          }
          .error-text {
            color: #666;
            margin-bottom: 1rem;
          }
          .request-info {
            font-size: 0.8rem;
            color: #999;
            margin-top: 2rem;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="container">
          <p class="error-code">{{ error_code }}</p>
          <h1 class="error-title">{{ error_title }}</h1>
          <p class="error-text">{{ error_text }}</p>
          <p class="error-text">{{ error_solution }}</p>
          <div class="request-info">
            {% if request_id %}
            <p>Anfrage-ID: <code>{{ request_id }}</code></p>
            {% end %}
            {% if request_time %}
            <p>Zeit: {{ request_time }}</p>
            {% end %}
          </div>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Benutzerdefinierte Captcha-Seite"

    Erstellen Sie eine benutzerdefinierte Captcha-Challenge-Seite unter `/etc/bunkerweb/templates/captcha.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="de">
      <head>
        <meta charset="utf-8" />
        <title>Sicherheitsprüfung</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
          }
          .card {
            background: white;
            padding: 2rem;
            border-radius: 1rem;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            text-align: center;
            max-width: 400px;
          }
          h1 {
            color: #333;
            margin-bottom: 1rem;
          }
          .captcha-img {
            margin: 1rem 0;
            border-radius: 0.5rem;
          }
          input[type="text"] {
            width: 100%;
            padding: 0.75rem;
            font-size: 1.2rem;
            border: 2px solid #ddd;
            border-radius: 0.5rem;
            text-align: center;
            box-sizing: border-box;
          }
          button {
            margin-top: 1rem;
            padding: 0.75rem 2rem;
            font-size: 1rem;
            background: #667eea;
            color: white;
            border: none;
            border-radius: 0.5rem;
            cursor: pointer;
          }
          button:hover {
            background: #5a6fd6;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="card">
          <h1>🔒 Sicherheitsprüfung</h1>
          <p>Bitte geben Sie den Text ein, den Sie unten sehen, um fortzufahren.</p>
          {-raw-}
          <form method="POST" action="{*antibot_uri*}">
            <img class="captcha-img" src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
            {-raw-}
            <input type="text" name="captcha" placeholder="Code eingeben" required autocomplete="off" />
            <button type="submit">Verifizieren</button>
          </form>
        </div>
      </body>
    </html>
    {-raw-}
    ```

=== "Benutzerdefinierte Standard-Server-Seite"

    Erstellen Sie eine benutzerdefinierte Standard-Server-Seite unter `/etc/bunkerweb/templates/default.html`:

    ```html
    {-raw-}<!doctype html>
    <html lang="de">
      <head>
        <meta charset="utf-8" />
        <title>Willkommen</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        {-raw-}
        <style nonce="{*nonce_style*}">
          body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            margin: 0;
            background: #1a1a2e;
            color: #eee;
          }
          .container {
            text-align: center;
          }
          h1 {
            font-size: 3rem;
            margin-bottom: 0.5rem;
          }
          p {
            color: #888;
          }
        </style>
        {-raw-}
      </head>
      <body>
        <div class="container">
          <h1>🛡️ Geschützt durch BunkerWeb</h1>
          <p>Dieser Server ist sicher und bereit.</p>
        </div>
      </body>
    </html>
    {-raw-}
    ```

### Bereitstellungsbeispiele

=== "Linux"

    1. Erstellen Sie Ihre Vorlagendateien in einem Verzeichnis Ihrer Wahl (z.B. `/opt/bunkerweb/templates/`):

        ```bash
        sudo mkdir -p /opt/bunkerweb/templates
        sudo nano /opt/bunkerweb/templates/error.html
        # Fügen Sie Ihre benutzerdefinierte Fehlerseiten-Vorlage ein
        ```

    2. Konfigurieren Sie BunkerWeb durch Bearbeiten von `/etc/bunkerweb/variables.env`:

        ```conf
        # Benutzerdefinierte Fehlerseite für alle Dienste (oder pro Dienst mit Präfix)
        CUSTOM_ERROR_PAGE=/opt/bunkerweb/templates/error.html

        # Benutzerdefinierte Standard-Server-Seite (nur global)
        CUSTOM_DEFAULT_SERVER_PAGE=/opt/bunkerweb/templates/default.html

        # Benutzerdefinierte Captcha-Seite (pro Dienst oder global)
        CUSTOM_ANTIBOT_CAPTCHA_PAGE=/opt/bunkerweb/templates/captcha.html
        ```

    3. Den BunkerWeb-Scheduler neu laden, damit er die neuen Vorlagen übernimmt:

        ```bash
        sudo systemctl reload bunkerweb-scheduler
        ```

=== "Docker"

    Der **Scheduler** ist für das Lesen, Validieren und Cachen Ihrer benutzerdefinierten Vorlagen verantwortlich. Nur der Scheduler benötigt Zugriff auf die Vorlagendateien—BunkerWeb erhält die validierte Konfiguration automatisch.

    1. Erstellen Sie Ihre Vorlagendateien in einem lokalen Verzeichnis (z.B. `./templates/`) und setzen Sie die korrekten Berechtigungen:

        ```bash
        mkdir templates && \
        chown root:101 templates && \
        chmod 770 templates
        ```

        !!! info "Warum UID/GID 101?"
            Der Scheduler-Container läuft als **unprivilegierter Benutzer mit UID 101 und GID 101**. Das Verzeichnis muss für diesen Benutzer lesbar sein, damit der Scheduler auf Ihre Vorlagen zugreifen kann.

        Wenn der Ordner bereits existiert:

        ```bash
        chown -R root:101 templates && \
        chmod -R 770 templates
        ```

        Bei Verwendung von [Docker im Rootless-Modus](https://docs.docker.com/engine/security/rootless) oder [Podman](https://podman.io/) werden Container-UIDs/GIDs neu zugeordnet. Überprüfen Sie Ihre subuid/subgid-Bereiche:

        ```bash
        grep ^$(whoami): /etc/subuid && \
        grep ^$(whoami): /etc/subgid
        ```

        Wenn der Bereich beispielsweise bei **100000** beginnt, wird die effektive GID zu **100100** (100000 + 100):

        ```bash
        mkdir templates && \
        sudo chgrp 100100 templates && \
        chmod 770 templates
        ```

    2. Mounten Sie das Vorlagenverzeichnis zum **Scheduler** und konfigurieren Sie die Einstellungen am Scheduler (der Scheduler fungiert als Manager und verteilt die Konfiguration an BunkerWeb-Worker). Sie können die Vorlagen an jeden beliebigen Pfad im Container mounten:

        ```yaml
        services:
          bunkerweb:
            image: bunkerity/bunkerweb:1.6.21-rc1
            # ... andere Einstellungen (keine Umgebungsvariablen für Custom Pages hier benötigt)

          bw-scheduler:
            image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
            volumes:
              - ./templates:/custom_templates:ro
            environment:
              - CUSTOM_ERROR_PAGE=/custom_templates/error.html
              - CUSTOM_DEFAULT_SERVER_PAGE=/custom_templates/default.html
              - CUSTOM_ANTIBOT_CAPTCHA_PAGE=/custom_templates/captcha.html
              # ... andere Einstellungen
        ```

    !!! warning "Scheduler-Zugriff erforderlich"
        Wenn der Scheduler die Vorlagendateien nicht lesen kann (wegen fehlendem Mount oder falschen Berechtigungen), werden die Vorlagen stillschweigend ignoriert und die Standardseiten stattdessen verwendet. Überprüfen Sie die Scheduler-Logs auf Validierungsfehler.

=== "Kubernetes"

    Der **Scheduler** ist für das Lesen, Validieren und Cachen Ihrer benutzerdefinierten Vorlagen verantwortlich. Sie müssen die Vorlagen zum Scheduler-Pod mounten.

    1. Erstellen Sie eine ConfigMap mit Ihren Vorlagen:

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: bunkerweb-custom-templates
        data:
          error.html: |
            {-raw-}<!doctype html>
            <html lang="de">
              <head>
                <meta charset="utf-8" />
                <title>{{ title }}</title>
                {-raw-}
                <style nonce="{*nonce_style*}">
                  body { font-family: sans-serif; text-align: center; padding: 2rem; }
                  .error-code { font-size: 4rem; color: #dc3545; }
                </style>
                {-raw-}
              </head>
              <body>
                <p class="error-code">{{ error_code }}</p>
                <h1>{{ error_title }}</h1>
                <p>{{ error_text }}</p>
              </body>
            </html>
            {-raw-}
          captcha.html: |
            {-raw-}<!doctype html>
            <html lang="de">
              <head>
                <meta charset="utf-8" />
                <title>Sicherheitsprüfung</title>
                {-raw-}
                <style nonce="{*nonce_style*}">
                  body { font-family: sans-serif; text-align: center; padding: 2rem; }
                </style>
                {-raw-}
              </head>
              <body>
                <h1>Bitte bestätigen Sie, dass Sie ein Mensch sind</h1>
                {-raw-}
                <form method="POST" action="{*antibot_uri*}">
                  <img src="data:image/jpeg;base64,{*captcha*}" alt="Captcha" />
                  {-raw-}
                  <input type="text" name="captcha" placeholder="Code eingeben" required />
                  <button type="submit">Verifizieren</button>
                </form>
              </body>
            </html>
            {-raw-}
        ```

    2. Mounten Sie die Vorlagen-ConfigMap zum **Scheduler**-Pod und konfigurieren Sie die Einstellungen als Umgebungsvariablen:

        ```yaml
        apiVersion: apps/v1
        kind: Deployment
        metadata:
          name: bunkerweb-scheduler
        spec:
          template:
            spec:
              containers:
                - name: bunkerweb-scheduler
                  image: bunkerity/bunkerweb-scheduler:1.6.21-rc1
                  env:
                    - name: CUSTOM_ERROR_PAGE
                      value: "/custom_templates/error.html"
                    - name: CUSTOM_ANTIBOT_CAPTCHA_PAGE
                      value: "/custom_templates/captcha.html"
                    # ... andere Einstellungen
                  volumeMounts:
                    - name: custom-templates
                      mountPath: /custom_templates
                      readOnly: true
                  # ... andere Container-Einstellungen
              volumes:
                - name: custom-templates
                  configMap:
                    name: bunkerweb-custom-templates
              # ... andere Pod-Einstellungen
        ```

    !!! tip "Verwendung des BunkerWeb Ingress Controllers"
        Wenn Sie den BunkerWeb Ingress Controller verwenden, ist der Scheduler im Controller eingebettet. Mounten Sie die ConfigMap stattdessen zum Controller-Pod.

### Hinweise und Fehlerbehebung

- **Pfade müssen absolut sein** und mit einem Dateinamen enden; leere Werte deaktivieren die entsprechende benutzerdefinierte Seite und entfernen ihren Cache.
- **Wenn die Validierung fehlschlägt** (fehlerhaftes HTML oder unausgeglichene Lua-Tags), wird die Vorlage übersprungen und die Standardseite bleibt aktiv. Überprüfen Sie die Scheduler-Logs für Details.
- **Gecachte Dateien** befinden sich in `/var/cache/bunkerweb/custom_pages`; das Aktualisieren der Quelldatei reicht aus—der Job erkennt den neuen Hash und lädt NGINX automatisch neu.
- **CSP-Konformität**: Verwenden Sie immer die Variablen `nonce_script` und `nonce_style` für Inline-Skripte und Styles, um eine ordnungsgemäße Content Security Policy-Handhabung sicherzustellen.
- **Vorlagen testen**: Sie können Ihre Vorlagen lokal mit einer Lua-Template-Engine rendern, bevor Sie sie in BunkerWeb bereitstellen.

## Maintenance <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#maintenance-pro}

<p align="center">
  <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/CdBKM77po_c" title="Maintenance" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Maintenance ersetzt Antworten aus den von der Standard-Reverse-Proxy-Konfiguration erzeugten Locations durch eine Maintenance-Seite, während die Anwendung nicht verfügbar ist. Sie wird pro Service aktiviert, liefert `503 Service Unavailable` zurück und erreicht den Upstream nie. Die Multisite-Einstellung hat standardmäßig den Wert `no`.

### Maintenance-Modus aktivieren und anwenden

Setzen Sie `USE_MAINTENANCE` für einen vorhandenen Multisite-Service, der den Standard-Reverse-Proxy verwendet, auf `yes`. Dieses Fragment zeigt die relevanten Umgebungsvariablen; fügen Sie es in Ihre Scheduler-Konfiguration ein, statt es als vollständige Compose-Datei zu behandeln:

```yaml
# Fragment: Scheduler-Umgebung für einen Service mit Reverse-Proxy
environment:
  app.example.com_USE_REVERSE_PROXY: "yes"
  app.example.com_REVERSE_PROXY_HOST: "http://app:8080"
  app.example.com_USE_MAINTENANCE: "yes"
```

Wenden Sie die Einstellung über Ihre normale BunkerWeb-Integration an. Der Scheduler erzeugt die Service-Konfiguration und lädt die Worker neu. Setzen Sie `app.example.com_USE_MAINTENANCE` auf `no` und wenden Sie sie erneut an, um das Proxying wiederherzustellen. Wenn die Reverse-Proxy-Einstellungen bereits vorhanden sind, ist nur diese Einstellung erforderlich.

Die Weboberfläche bietet zwei Schnellschalter: die Schaltfläche mit Schraubenschlüsselsymbol in der Spalte **Maintenance** auf der Services-Seite und die schwebende Schraubenschlüssel-Schaltfläche auf der Bearbeitungsseite eines Services. Beide aktualisieren die Service-Einstellung und wenden sie ohne Seitenneuladen an. Das Bearbeitungsformular bleibt synchron, einschließlich Easy-/Advanced-Modus und Roh-Editor, während unabhängige ungespeicherte Änderungen erhalten bleiben.

Die Schalter erfordern eine beschreibbare Datenbank und Schreibzugriff auf den Service. Sie sind für Benutzer mit Nur-Lese-Zugriff, Nur-Lese-Datenbanken und Services mit `USE_UI=yes` deaktiviert, damit die integrierte UI verfügbar bleibt. Sie überschreiben keinen extern verwalteten `USE_MAINTENANCE`-Wert; ändern Sie ihn über dessen Besitzer. Ein Schalter wird abgelehnt, solange eine Anwendung läuft.

### Verhalten und Umfang der Anfragen

Maintenance gilt nur für Locations, die aus BunkerWebs Standard-Reverse-Proxy-Konfiguration erzeugt werden, einschließlich `REVERSE_PROXY_HOST` und seiner nummerierten Varianten. Sie fügt keine Proxy-Locations hinzu, ändert keine benutzerdefinierten Locations und übernimmt keine manuellen Rewrite-Handler. Wenn eine benutzerdefinierte Konfiguration diese Handler oder Backendvariablen ersetzt, integrieren Sie die Maintenance-Antwort selbst.

Maintenance bewahrt die bestehende HTTPS-Richtlinie, daher erfolgt eine aktivierte HTTP-zu-HTTPS-Weiterleitung zuerst. Auf der effektiven HTTPS-Origin liefert sie `503` mit `Cache-Control: no-store`, einer restriktiven Content Security Policy und `X-Content-Type-Options: nosniff`.

GET, POST, OPTIONS und WebSocket-Handshakes erhalten die Maintenance-Seite. BunkerWeb verwirft den Request-Body, daher wird ein POST-Body niemals weitergeleitet oder erneut abgespielt. HEAD erhält denselben Status und dieselben Header ohne Body. Bestehende WebSockets werden nicht ausdrücklich geschlossen; beim Reload gilt das normale Herunterfahren der Worker.

Maintenance läuft vor Authentifizierung, Antibot und anderen Zugriffskontrollen, daher erhalten auch freigeschaltete Clients und Services im Erkennungsmodus die Seite. Lokale NGINX-Locations, die interne API und Health-Endpunkte behalten ihr normales Verhalten. Dasselbe gilt für `/.well-known/acme-challenge/` und konfiguriertes Let's-Encrypt-Passthrough. Maintenance bewahrt diese Ausnahme; sie stellt weder Zertifikate aus noch erstellt sie einen ACME-Handler.

### Maintenance-Seite anpassen

Die mitgelieferte Seite funktioniert ohne Custom Pages. Um sie mit Custom Pages anzupassen, öffnen Sie den Custom-Pages-Editor und wählen **Maintenance**. Im **Easy Mode** bearbeiten Sie den Maintenance-Titel und die Nachricht, das Favicon, das Footer-Logo bzw. den Footer-Text und die SVG-Illustration. Der Titel aktualisiert den Browser-Titel und die Überschrift; ein leerer Titel oder eine leere Illustration behält den Standard bei. Bewahren Sie die SVG-Klassen `maintenance-top` und `maintenance-tool` für die Animation der Illustration.

Im **Advanced Mode** bearbeiten Sie die vollständige HTML-/Lua-Vorlage. Die verfügbaren Variablen sind:

| Variable       | Zweck                                                                 |
| -------------- | --------------------------------------------------------------------- |
| `title`        | `Site under maintenance`, der vom Plugin bereitgestellte Seitentitel. |
| `nonce_style`  | CSP-Nonce pro Antwort für Inline-`<style>`-Elemente.                  |
| `nonce_script` | CSP-Nonce pro Antwort für Inline-`<script>`-Elemente.                 |

Verwenden Sie die Nonce-Werte in jedem Inline-Style und -Skript, zum Beispiel `nonce="{* nonce_style *}"`. Die Antwort erlaubt eingebettete Bilder, SVG und Schriftarten über `data:`-URLs und blockiert andere Ursprünge. Binden Sie Ressourcen inline oder als Daten-URLs ein; URLs zu Anwendungsressourcen erhalten ebenfalls Maintenance und können keine Abhängigkeiten laden.

Für eine dateiverwaltete Seite setzen Sie `CUSTOM_MAINTENANCE_PAGE` auf einen absoluten, für den Scheduler lesbaren Pfad. Dieser Wert hat Vorrang vor einer UI-Vorlage und sperrt diesen Geltungsbereich im Editor. Ohne ihn verwendet ein Service seine eigene UI-Vorlage oder erbt die globale Vorlage. **Löschen** entfernt eine Service-Überschreibung und stellt die Vererbung wieder her. **Zurücksetzen** entfernt die UI-Vorlage und erzwingt die mitgelieferte Seite, selbst wenn eine globale Anpassung existiert. Beim Speichern einer neuen Service-Überschreibung wird deren Zurücksetzungsmarker gelöscht. Aktivieren oder deaktivieren Sie Maintenance unabhängig davon mit `USE_MAINTENANCE`.

Der Custom-Pages-Job validiert HTML und schützt vor bekannten Gefahren bei der Kompilierung von Lua-Vorlagen, bevor er sie cached. Eine ungültige Quelle lässt den zuletzt akzeptierten Cache bestehen. Bei einer nicht verfügbaren oder fehlerhaften aktiven Seite wird auf die mitgelieferte Seite und anschließend auf eine minimale Notfallseite zurückgefallen. Ein Rendering-Fehler stellt den Proxy-Traffic nie wieder her.

### Maintenance-Fehlerbehebung

- **Der Schalter ist deaktiviert oder wird abgelehnt:** Prüfen Sie Schreibrechte, `USE_UI` und die externe Verwaltung von `USE_MAINTENANCE`; ändern Sie extern verwaltete Werte über deren Besitzer.
- **Die Anwendung antwortet weiterhin:** Stellen Sie sicher, dass eine Standard-Reverse-Proxy-Location `USE_REVERSE_PROXY=yes` und `USE_MAINTENANCE=yes` besitzt. Lokale und ACME-Pfade sind Ausnahmen.
- **Sie erhalten eine Weiterleitung statt `503`:** Die bestehende HTTPS-Richtlinie leitet zuerst weiter; folgen Sie der HTTPS-URL.
- **Die mitgelieferte Seite wird verwendet:** Prüfen Sie die für den Scheduler lesbare Datei, die Vorlagenvalidierung und das Scheduler-Log; eine Dateieinstellung sperrt die UI-Vorlage.
- **Inline-Ressourcen oder -Skripte fehlen:** Binden Sie sie ein und verwenden Sie `nonce_style` oder `nonce_script`; Anwendungs-URLs sind nicht verfügbar.

## OpenID Connect <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openid-connect-pro}

<p align="center">
  <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/0e4lcXTIIfs" title="OpenID Connect" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Das **OpenID Connect**-Plugin (PRO) fügt Single Sign-On (SSO) vor Ihrer Anwendung hinzu, indem es den standardisierten OAuth 2.0 / OIDC-Flow **Authorization Code** verwendet.

Es läuft innerhalb von BunkerWeb (NGINX/Lua) und erzwingt die Authentifizierung in der **access phase**, sodass nicht authentifizierte Anfragen gestoppt werden, *bevor* sie Ihren Upstream erreichen.

### Wie der Request-Flow funktioniert

Wenn ein Browser eine geschützte URL anfordert:

1. Wenn keine gültige Session vorhanden ist, leitet BunkerWeb den Benutzer zum Identity Provider (IdP) um.
2. Der IdP authentifiziert den Benutzer und leitet mit einem Authorization Code zurück zu BunkerWeb auf `OPENIDC_REDIRECT_URI` (Standard: `/callback`).
3. BunkerWeb tauscht den Code am Token-Endpoint des IdP gegen Tokens.
4. Tokens werden validiert (Issuer, Audience, Ablaufzeit, `iat` mit Toleranz sowie Signatur über JWKS).
5. Eine Session wird erstellt und der Browser wird zurück zur ursprünglichen URL umgeleitet.

```mermaid
sequenceDiagram
  participant B as Browser
  participant BW as BunkerWeb (OpenIDC)
  participant IdP as Identitätsanbieter
  participant Up as Upstream

  B->>BW: GET /protected
  alt Nicht authentifiziert
  BW-->>B: 302 Redirect zum Autorisierungs-Endpoint des IdP
  B->>IdP: Autorisierungsanfrage (Nonce/PKCE optional)
  IdP-->>B: 302 Redirect zu /callback?code=...
  B->>BW: GET /callback?code=...
  BW->>IdP: Token-Anfrage (Code Exchange)
  IdP-->>BW: ID Token + Access Token (+ Refresh Token)
  BW-->>B: 302 Redirect zurück zur ursprünglichen URL
  end
  B->>BW: GET /protected (authentifiziert)
  BW->>Up: Request weiterleiten (+ optionaler Identity-Header)
  Up-->>BW: Antwort
  BW-->>B: Antwort
```

!!! warning "Callback-URL muss mit der IdP-Client-Konfiguration übereinstimmen"
    Registrieren Sie die vollständige Callback-URL beim IdP (Schema + Host + Pfad). Zum Beispiel mit Standardwerten: `https://app.example.com/callback`.

### Einstellungen (erklärt)

!!! info "Erforderliche Einstellungen"
    Mindestens `OPENIDC_DISCOVERY` und `OPENIDC_CLIENT_ID` müssen gesetzt sein, damit das Plugin funktionieren kann.

#### Grundlegende Aktivierung

- `USE_OPENIDC` (Standard: `no`): OpenID Connect-Authentifizierung für die Site aktivieren oder deaktivieren.

#### Identity Provider (IdP) + Client-Registrierung

- `OPENIDC_DISCOVERY`: Discovery-URL (z. B. `https://idp.example.com/.well-known/openid-configuration`).
- `OPENIDC_CLIENT_ID`: OAuth 2.0 Client-ID, die beim IdP registriert ist.
- `OPENIDC_CLIENT_SECRET`: OAuth 2.0 Client-Secret (verwendet von `basic`, `post` und `secret_jwt`).

#### Callback / Redirect

- `OPENIDC_REDIRECT_URI` (Standard: `/callback`): Callback-Pfad, den der IdP nach erfolgreicher Authentifizierung aufruft (muss beim IdP registriert sein).

#### Scopes und Authorization-Parameter

- `OPENIDC_SCOPE` (Standard: `openid email profile`): durch Leerzeichen getrennte Liste der anzufordernden Scopes.
- `OPENIDC_AUTHORIZATION_PARAMS`: zusätzliche Authorization-Parameter als kommagetrennte `key=value` Paare.

#### Security-Härtung

- `OPENIDC_USE_NONCE` (Standard: `yes`): Nonce zu Authorization-Anfragen hinzufügen.
- `OPENIDC_USE_PKCE` (Standard: `no`): PKCE für den Authorization-Code-Flow aktivieren.
- `OPENIDC_IAT_SLACK` (Standard: `120`): erlaubte Uhrzeitabweichung (Sekunden) bei der Token-Validierung.
- `OPENIDC_ACCEPT_UNSUPPORTED_ALG` (Standard: `no`): Tokens mit nicht unterstützten Algorithmen akzeptieren (nicht empfohlen).
- `OPENIDC_FORCE_REAUTHORIZE` (Standard: `no`): bei jeder Anfrage Re-Authorization erzwingen (nur Debug).

#### Claim-basierte Zugriffskontrolle (ACL)

Claims sind Schlüssel-Wert-Paare im OIDC-Token, die den Benutzer beschreiben (z. B. `email`, `groups`, `sub`). Die ACL-Funktion ermöglicht es, den Zugriff auf Basis bestimmter Claim-Werte einzuschränken.

| Einstellung               | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                 |
| ------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `OPENIDC_USE_ACL`         | `no`     | multisite | nein     | Claim-basierte Zugriffskontrolle nach OIDC-Authentifizierung aktivieren. Nur Benutzer, deren Claims den konfigurierten Regeln entsprechen, erhalten Zugang.  |
| `OPENIDC_ACL_MATCH_MODE`  | `all`    | multisite | nein     | Auswertung mehrerer ACL-Regeln. `all` = jede Regel muss erfüllt sein (UND). `any` = mindestens eine Regel muss erfüllt sein (ODER).                          |
| `OPENIDC_ACL_DENIED_URL`  |          | multisite | nein     | URL, zu der bei ACL-Verweigerung weitergeleitet wird. Wenn leer, wird eine 403-Forbidden-Antwort zurückgegeben.                                              |
| `OPENIDC_ACL_CLAIM`       |          | multisite | ja       | Name des zu prüfenden OIDC-Claims (z. B. `groups`, `email`, `sub`). Wird mit `OPENIDC_ACL_CLAIM_VALUE` gepaart.                                              |
| `OPENIDC_ACL_CLAIM_VALUE` |          | multisite | ja       | Erwarteter Wert für den Claim. Bei Array-Claims (z. B. `groups`) wird die Mitgliedschaft geprüft. Bei String-Claims wird auf exakte Übereinstimmung geprüft. |

!!! tip "Mehrere ACL-Regeln"
    Verwenden Sie numerische Suffixe, um mehrere Regeln zu definieren. Jedes Paar `OPENIDC_ACL_CLAIM` / `OPENIDC_ACL_CLAIM_VALUE` bildet eine Regel:

    ```yaml
    OPENIDC_USE_ACL: "yes"
    OPENIDC_ACL_MATCH_MODE: "any"
    OPENIDC_ACL_CLAIM: "groups"
    OPENIDC_ACL_CLAIM_VALUE: "engineering"
    OPENIDC_ACL_CLAIM_1: "email"
    OPENIDC_ACL_CLAIM_VALUE_1: "admin@example.com"
    ```

    Mit `OPENIDC_ACL_MATCH_MODE=any` wird der Zugang gewährt, wenn der Benutzer in der Gruppe `engineering` ist **oder** die E-Mail `admin@example.com` hat. Mit `all` müssen beide Bedingungen erfüllt sein.

#### Session-/Token-Lebenszyklus

- `OPENIDC_REFRESH_SESSION_INTERVAL`: Intervall in Sekunden, um die Session still zu erneuern (leer = deaktiviert).
- `OPENIDC_ACCESS_TOKEN_EXPIRES_IN` (Standard: `3600`): Standard-Lebensdauer des Access Tokens, wenn der IdP nichts liefert.
- `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY` (Standard: `yes`): Access Token bei Ablauf via Refresh Token erneuern.

#### Token-Endpoint-Authentifizierungseinstellungen

- `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD` (Standard: `basic`): `basic`, `post`, `secret_jwt`, `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY`: erforderlich bei `private_key_jwt`.
- `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`: optionales `kid` für `private_key_jwt`.
- `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN`: Lebensdauer der JWT-Assertion in Sekunden.

#### Logout-Verhalten

- `OPENIDC_LOGOUT_PATH` (Standard: `/logout`): lokaler Logout-Pfad, der von BunkerWeb verarbeitet wird.
- `OPENIDC_REVOKE_TOKENS_ON_LOGOUT` (Standard: `no`): Tokens beim IdP beim Logout widerrufen.
- `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`: Redirect nach lokalem Logout (leer = IdP-Default).
- `OPENIDC_POST_LOGOUT_REDIRECT_URI`: Redirect nach abgeschlossenem IdP-Logout (falls unterstützt).

#### Konnektivität und TLS zum IdP

- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` (Standard: jeweils `10000` ms): Timeouts für HTTP-Aufrufe zum IdP.
- `OPENIDC_SSL_VERIFY` (Standard: `yes`): TLS-Zertifikate des IdP prüfen.
- `OPENIDC_KEEPALIVE` (Standard: `yes`): Keepalive für IdP-Verbindungen.
- `OPENIDC_HTTP_PROXY` / `OPENIDC_HTTPS_PROXY`: Proxys für IdP-Aufrufe.

#### Weitergabe der Identität an Upstreams

- `OPENIDC_USER_HEADER` (Standard: `X-User`): Header zur Weitergabe der Identität an den Upstream (leer = deaktiviert).
- `OPENIDC_USER_HEADER_CLAIM` (Standard: `sub`): Claim, der für den User-Header extrahiert wird.
- `OPENIDC_DISPLAY_CLAIM` (Standard: `preferred_username`): Claim für Anzeige in Logs/Metriken.

#### Caching

- `OPENIDC_DISCOVERY_DICT_SIZE` (Standard: `1m`): Shared-Dict-Größe für Discovery-Cache.
- `OPENIDC_JWKS_DICT_SIZE` (Standard: `1m`): Shared-Dict-Größe für JWKS-Cache.

!!! tip "Redis Session Storage"
    Wenn `USE_REDIS=yes` global in BunkerWeb konfiguriert ist, speichert das OpenIDC-Plugin Sessions in Redis statt in Cookies (mit automatischem Fallback auf Cookies, falls Redis nicht verfügbar ist). Das ist der empfohlene Modus für Multi-Instance-/HA-Deployments.

### Discovery + JWKS-Caching

Das Plugin verwendet `OPENIDC_DISCOVERY` (die IdP `.well-known/openid-configuration` URL), um Endpoints zu entdecken, und lädt anschließend JWKS-Keys, um Token-Signaturen zu validieren.

Discovery- und JWKS-Daten werden in NGINX Shared Dictionaries gecacht. Wenn Sie viele Tenants/IdPs oder große Key-Sets haben, erhöhen Sie:

- `OPENIDC_DISCOVERY_DICT_SIZE` (global)
- `OPENIDC_JWKS_DICT_SIZE` (global)

### Sessions (Cookies vs Redis)

Standardmäßig werden Sessions als sichere Cookies gespeichert, die von der OpenID-Connect-Bibliothek verwaltet werden.

Wenn `USE_REDIS=yes` global aktiviert ist und Redis konfiguriert wurde, wechselt das Plugin automatisch zu **Redis-basierten Sessions** (mit automatischem Fallback auf Cookie-Sessions, wenn Redis vorübergehend nicht verfügbar ist). Das ist für Load Balancing / HA empfehlenswert und vermeidet Cookie-Größenlimits bei großen Token-Payloads.

### Weitergabe der Benutzeridentität an den Upstream

Wenn `OPENIDC_USER_HEADER` gesetzt ist (Standard: `X-User`), injiziert das Plugin einen Header-Wert aus einem Claim (Standard: `OPENIDC_USER_HEADER_CLAIM=sub`).

Wichtiges Security-Verhalten:

- Das Plugin **löscht eingehende** Header mit dem Namen `OPENIDC_USER_HEADER`, um Spoofing zu verhindern.
- Fehlt der konfigurierte Claim, wird der Header nicht gesetzt.
- Setzen Sie `OPENIDC_USER_HEADER` auf einen leeren Wert, um die Identitätsweitergabe zu deaktivieren.

!!! tip "Claim auswählen"
    Bevorzugen Sie stabile Identifier, die in Tokens vorhanden sind (z. B. `sub`, `email`, `preferred_username`). Claims werden zuerst aus dem ID Token gelesen, danach aus userinfo (falls vorhanden).

### Logout

Logout-Anfragen werden auf `OPENIDC_LOGOUT_PATH` (Standard: `/logout`) verarbeitet.

- Um Tokens beim IdP beim Logout zu widerrufen, setzen Sie `OPENIDC_REVOKE_TOKENS_ON_LOGOUT=yes`.
- Verwenden Sie `OPENIDC_REDIRECT_AFTER_LOGOUT_URI` und `OPENIDC_POST_LOGOUT_REDIRECT_URI`, um Redirects nach dem Logout zu steuern.

### Token-Endpoint-Authentifizierung

Die meisten IdPs funktionieren mit dem Standard `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD=basic` (Client Secret via HTTP Basic Auth). Zusätzlich werden unterstützt:

- `post`
- `secret_jwt`
- `private_key_jwt` (erfordert `OPENIDC_CLIENT_RSA_PRIVATE_KEY`, optional `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`)

### Minimale Konfigurationsbeispiele

Minimale erforderliche Einstellungen pro geschütztem Service:

- `USE_OPENIDC=yes`
- `OPENIDC_DISCOVERY=...`
- `OPENIDC_CLIENT_ID=...`
- `OPENIDC_CLIENT_SECRET=...` (oder JWT-Key-Konfiguration für `private_key_jwt`)

Häufige Hardening-/Tuning-Optionen:

- `OPENIDC_USE_NONCE=yes` (Standard)
- `OPENIDC_USE_PKCE=yes`
- `OPENIDC_IAT_SLACK=...` bei Clock Skew
- `OPENIDC_TIMEOUT_CONNECT|SEND|READ` passend zur IdP-Latenz
- `OPENIDC_SSL_VERIFY=yes` (Standard)

### Fehlerbehebung

- **403 mit "Authentication failed"**: meist falsche Discovery-URL, Callback-URL-Mismatch in der IdP-Client-Konfiguration oder IdP nicht erreichbar.
- **Clock skew / "token not yet valid"**: NTP aktivieren; `OPENIDC_IAT_SLACK` bei Bedarf anpassen.
- **Kein User-Header gesetzt**: prüfen, ob der Claim aus `OPENIDC_USER_HEADER_CLAIM` im ID Token/userinfo vorhanden ist.
- **Multi-Instance-Deployments**: `USE_REDIS=yes` aktivieren und `REDIS_HOST` (oder Sentinel) konfigurieren, damit Sessions geteilt werden.

## SAML <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#saml-pro}

Das **SAML**-Plugin (PRO) macht BunkerWeb zu einem SAML-2.0-Service-Provider (SP) für Browser-SSO. Es akzeptiert eine IdP-Antwort, deren Assertion von einer vertrauenswürdigen Signatur abgedeckt ist, erstellt eine Session und kann ausgewählte Attribute als Header an den geschützten Upstream weitergeben. Es unterstützt BunkerWeb 1.6.14 und spätere 1.6.x-Releases.

### Voraussetzungen und Vertrauensmaterial

Verwenden Sie für jeden geschützten Service eine öffentliche HTTPS-Origin wie `https://app.example.com`, ohne abschließenden Schrägstrich, Pfad oder Query-String. Ein nicht standardmäßiger HTTPS-Port ist zulässig. SAML benötigt drei PEM-Bestandteile:

- einen **unverschlüsselten privaten RSA-Schlüssel** für den SP;
- das passende SP-Zertifikat im PEM-Format;
- das PEM-Signaturzertifikat des IdP, dem BunkerWeb bei der Assertion-Überprüfung vertraut.

SP-Schlüssel und -Zertifikat müssen zusammenpassen und RSA-Schlüssel mit mindestens 2048 Bit sein. Die IdP-SSO-URL und, falls angegeben, die IdP-SLO-URL müssen HTTPS verwenden. Halten Sie den privaten Schlüssel geheim; BunkerWeb verwendet ihn zum Signieren von Authentifizierungs- und Abmeldeanfragen.

### SAML in der UI konfigurieren

Öffnen Sie **SAML** für den Zielservice und wählen Sie seinen Geltungsbereich. Das Formular gruppiert die Einstellungen in die Bereiche IdP, SP, Session, Identitäts-Header und ACL. Gehen Sie in dieser Reihenfolge vor:

1. Aktivieren Sie `USE_SAML` für den Service.
2. Geben Sie die öffentliche SP-Origin, die SP-Entity-ID, das SP-Zertifikat und den unverschlüsselten privaten RSA-Schlüssel ein.
3. Geben Sie die IdP-Entity-ID, die HTTPS-SSO-URL, das vertrauenswürdige PEM-Signaturzertifikat und optional die HTTPS-SLO-URL ein. Eine leere SLO-URL verwendet die SSO-URL.
4. Behalten Sie die lokalen Standardpfade bei, sofern sie nicht mit einer vorhandenen Route kollidieren. Speichern und übernehmen Sie die Konfiguration.
5. Verwenden Sie **Export metadata**, um BunkerWebs SP-Metadaten herunterzuladen oder anzuzeigen, und registrieren Sie anschließend diese Metadaten sowie die exakten ACS-/SLO-URLs beim IdP.
6. Konfigurieren Sie Identitätsattribute und ACL-Regeln, speichern Sie erneut und übernehmen Sie die Konfiguration.

BunkerWeb exportiert SP-Metadaten; es importiert IdP-Metadaten nicht und aktualisiert sie nicht automatisch. Konfigurieren Sie zuerst die IdP-Felder und Zertifikate und exportieren Sie anschließend die Metadaten, um eine zirkuläre Einrichtung zu vermeiden.

### Browser-Request-Flow

Eine vom SP initiierte Anmeldung signiert die AuthnRequest mit dem privaten SP-Schlüssel und sendet sie per HTTP-Redirect an den IdP. Der IdP sendet eine Antwort, deren Assertion durch seine Signatur abgedeckt ist, per HTTP-POST an den ACS. BunkerWeb prüft Korrelation, Ziel, Aussteller, Assertion-Zeitstempel, Signatur und Replay-Status, bevor es eine Session erstellt. Der ursprüngliche Request-Body wird nicht erneut gesendet.

```mermaid
sequenceDiagram
  participant B as Browser
  participant BW as BunkerWeb (SAML-SP)
  participant IdP as Identity Provider
  participant Up as Upstream

  B->>BW: GET /protected
  BW-->>B: 302 signierte HTTP-Redirect-AuthnRequest
  B->>IdP: GET SSO-URL mit SAMLRequest
  IdP-->>B: 200/POST SAMLResponse mit signaturgeschützter Assertion
  B->>BW: POST ACS mit SAMLResponse
  BW->>BW: Signatur, Aussteller, Ziel, Ablauf, Replay prüfen
  BW-->>B: 302 /protected mit Session-Cookie
  B->>BW: GET /protected
  BW->>Up: Request plus konfigurierte Identitäts-Header
  Up-->>BW: Antwort
  BW-->>B: Antwort
```

### Endpoints

Alle Endpoint-Pfade sind lokale Pfade auf der öffentlichen SP-Origin. Die Standardwerte sind Multisite-Einstellungen und können geändert werden, wenn sie für den Service verfügbar sind.

| Endpoint                         | Einstellung          | Standard         | Methode und Zweck                                                                                       |
| -------------------------------- | -------------------- | ---------------- | ------------------------------------------------------------------------------------------------------- |
| SP-Metadaten                     | `SAML_METADATA_PATH` | `/saml/metadata` | `GET` oder `HEAD`; veröffentlicht SP-Entity-, ACS-, SLO- und Signaturzertifikat-Metadaten.              |
| Assertion Consumer Service (ACS) | `SAML_ACS_PATH`      | `/saml/acs`      | `POST`; empfängt die IdP-Antwort, deren Assertion durch ihre Signatur abgedeckt ist.                    |
| Lokale Abmeldung                 | `SAML_LOGOUT_PATH`   | `/saml/logout`   | Startet die lokale Abmeldung; eine authentifizierte Session löst eine signierte IdP-Abmeldeanfrage aus. |
| Single Logout Service (SLS)      | `SAML_SLS_PATH`      | `/saml/sls`      | `GET` oder `POST`; empfängt eine IdP-Abmeldeanfrage oder -antwort.                                      |

`SAML_LOGOUT_REDIRECT` (Standard `/`) ist der lokale Pfad nach der Abmeldung. Halten Sie alle vier Endpoint-Pfade verschieden und frei von Query-Strings, Fragmenten, Backslashes, Leerzeichen oder Traversal-Segmenten.

### Keycloak-Registrierung 26.5.2

Der [Keycloak-26.5.2-Leitfaden für SAML-Clients](https://github.com/keycloak/keycloak/blob/26.5.2/docs/documentation/server_admin/topics/clients/saml/proc-creating-saml-client.adoc) verwendet die Client-Tabs **Settings**, **Keys** und **Advanced**. Verwenden Sie die folgenden Werte für BunkerWebs Standard-Endpoint-Aufbau. Ersetzen Sie `https://app.example.com` durch den exakten Wert von `SAML_SP_BASE_URL`.

Erstellen Sie einen aktivierten SAML-Client mit diesen Registrierungswerten. In der Keycloak-Oberfläche sind **Enabled** und **Front channel logout** aktiviert (`true`); das Client-Protokoll ist `SAML`.

| Client-Einstellung   | Wert                                                                      |
| -------------------- | ------------------------------------------------------------------------- |
| Client ID            | `https://app.example.com/saml/metadata`                                   |
| Protocol             | `SAML`                                                                    |
| Enabled              | `true`                                                                    |
| Front channel logout | `true`                                                                    |
| Valid redirect URIs  | `https://app.example.com/saml/acs` und `https://app.example.com/saml/sls` |

Verlangen Sie in den Client-Einstellungen signierte Assertions und Dokumente, verlangen Sie Client-Signaturen, wählen Sie **RSA_SHA256** und aktivieren Sie **Force POST Binding**. Lassen Sie **Encrypt Assertions** ausgeschaltet: BunkerWeb verlangt, dass die Assertion von einer vertrauenswürdigen IdP-Signatur abgedeckt ist, entweder auf der Assertion oder auf der gesamten Antwort, und akzeptiert keine verschlüsselten Assertions. Aktivieren Sie unter **Keys** die Option **Client Signature Required**. Setzen Sie **Use metadata descriptor URL** auf **OFF** und geben Sie das SP-Zertifikat manuell an, damit Keycloak BunkerWebs signierte Anfragen ohne einen IdP-Metadatenimport-Zyklus prüfen kann. Setzen Sie unter **Advanced** die **Assertion Consumer Service POST Binding URL** auf `/saml/acs` sowie die **Logout Service POST Binding URL** und **Logout Service Redirect Binding URL** auf `/saml/sls` auf der öffentlichen Origin. Setzen Sie das Name-ID-Format auf `username` und erzwingen Sie dieses Format.

Die entsprechenden Client-Attribute sind:

```yaml
saml.assertion.signature: "true"
saml.server.signature: "true"
saml.client.signature: "true"
saml.encrypt: "false"
saml.force.post.binding: "true"
saml.authnstatement: "true"
saml.signature.algorithm: "RSA_SHA256"
saml_name_id_format: "username"
saml_force_name_id_format: "true"
saml.signing.certificate: "SP_CERTIFICATE_BODY_WITHOUT_PEM_WRAPPERS"
saml_assertion_consumer_url_post: "https://app.example.com/saml/acs"
saml_single_logout_service_url_post: "https://app.example.com/saml/sls"
saml_single_logout_service_url_redirect: "https://app.example.com/saml/sls"
```

Fügen Sie Protokoll-Mapper für `email`, `groups` und `name` hinzu. Verwenden Sie für jeden Mapper `protocol: "saml"`, `protocolMapper: "saml-user-attribute-mapper"` und `consentRequired: false`; setzen Sie `config.user.attribute` und `config.attribute.name` auf dasselbe Attribut und `config.attribute.nameformat` auf `Basic`. Stellen Sie sicher, dass der IdP-Benutzer diese Attribute tatsächlich besitzt; ein fehlender Claim erzeugt keinen entsprechenden Upstream-Header.

### Einstellungen (erklärt)

Die folgenden Standardwerte stammen aus den Einstellungen des SAML-Plugins. Leere Standardwerte werden als `empty` angezeigt.

#### Aktivierung, Vertrauen und Routen

| Einstellung            | Standard         | Zweck                                                             |
| ---------------------- | ---------------- | ----------------------------------------------------------------- |
| `USE_SAML`             | `no`             | Aktiviert SAML für den Service.                                   |
| `SAML_SP_ENTITY_ID`    | `empty`          | SP-Aussteller und Client-ID.                                      |
| `SAML_SP_BASE_URL`     | `empty`          | Öffentliche HTTPS-Origin ohne Pfad oder Query.                    |
| `SAML_IDP_ENTITY_ID`   | `empty`          | Vertrauenswürdiger IdP-Aussteller.                                |
| `SAML_IDP_SSO_URL`     | `empty`          | HTTPS-Login-Endpoint des IdP.                                     |
| `SAML_IDP_SLO_URL`     | `empty`          | HTTPS-Abmelde-Endpoint des IdP; leer wird SSO verwendet.          |
| `SAML_SP_CERT`         | `empty`          | Passendes SP-Zertifikat im PEM-Format.                            |
| `SAML_SP_PRIVATE_KEY`  | `empty`          | Unverschlüsselter passender privater RSA-Schlüssel im PEM-Format. |
| `SAML_IDP_CERT`        | `empty`          | Vertrauenswürdiges IdP-Signaturzertifikat im PEM-Format.          |
| `SAML_ACS_PATH`        | `/saml/acs`      | Lokaler ACS-Pfad.                                                 |
| `SAML_LOGOUT_PATH`     | `/saml/logout`   | Lokaler Abmeldepfad.                                              |
| `SAML_SLS_PATH`        | `/saml/sls`      | Lokaler SLS-Callback-Pfad.                                        |
| `SAML_METADATA_PATH`   | `/saml/metadata` | Lokaler SP-Metadatenpfad.                                         |
| `SAML_LOGOUT_REDIRECT` | `/`              | Lokaler Pfad nach der Abmeldung.                                  |

#### Sessions und Identitäts-Header

| Einstellung                     | Standard | Zweck                                                                  |
| ------------------------------- | -------- | ---------------------------------------------------------------------- |
| `SAML_CLOCK_SKEW`               | `60`     | Zulässige Assertion-Uhrabweichung in Sekunden; gültiger Bereich 0–300. |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`    | Leerlaufzeit der Session in Sekunden; gültiger Bereich 1–86400.        |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`   | Maximale Session-Lebensdauer in Sekunden; gültiger Bereich 1–86400.    |
| `SAML_USER_HEADER`              | `X-User` | Upstream-Header für den Benutzerwert; leer deaktiviert ihn.            |
| `SAML_USER_ATTRIBUTE`           | `NameID` | Attribut für den Benutzerwert; `NameID` bezeichnet die Subject-ID.     |
| `SAML_EMAIL_HEADER`             | `empty`  | Upstream-Header für E-Mail; leer deaktiviert ihn.                      |
| `SAML_EMAIL_ATTRIBUTE`          | `email`  | Attribut für E-Mail; `NameID` bezeichnet die Subject-ID.               |
| `SAML_GROUPS_HEADER`            | `empty`  | Upstream-Header für Gruppen; leer deaktiviert ihn.                     |
| `SAML_GROUPS_ATTRIBUTE`         | `groups` | Attribut für Gruppen; `NameID` bezeichnet die Subject-ID.              |
| `SAML_NAME_HEADER`              | `empty`  | Upstream-Header für den Anzeigenamen; leer deaktiviert ihn.            |
| `SAML_NAME_ATTRIBUTE`           | `name`   | Attribut für den Anzeigenamen; `NameID` bezeichnet die Subject-ID.     |
| `SAML_GROUPS_SEPARATOR`         | `,`      | Verbindet mehrere Werte in einem Header.                               |

Vor der Authentifizierung löscht BunkerWeb jeden konfigurierten SAML-Identitäts-Header aus dem eingehenden Request. Es fügt einen Header erst nach einer gültigen Antwort und nur dann hinzu, wenn das gemappte Attribut vorhanden ist. Header-Namen müssen eindeutig und syntaktisch gültig sein und dürfen keine Routing- oder sicherheitssensitiven Präfixe wie `X-Forwarded-*`, `Proxy-*` oder `Sec-*` verwenden. Diese Header übertragen die Identität an den geschützten Upstream; sie melden einen Benutzer nicht an der BunkerWeb-Weboberfläche an.

#### Attribut-ACL

| Einstellung           | Standard | Zweck                                                                       |
| --------------------- | -------- | --------------------------------------------------------------------------- |
| `SAML_ACL_RULE_COUNT` | `empty`  | Explizite Anzahl nummerierter Regeln; `0` leert die Liste.                  |
| `SAML_USE_ACL`        | `no`     | Aktiviert die attributbasierte Zugriffskontrolle nach der SAML-Validierung. |
| `SAML_ACL_MATCH_MODE` | `all`    | Kombiniert Regeln mit `all` oder `any`.                                     |
| `SAML_ACL_DENIED_URL` | `empty`  | Weiterleitung bei Ablehnung; leer wird der Ablehnungsstatus zurückgegeben.  |
| `SAML_ACL_ATTRIBUTE`  | `empty`  | Attributname für eine ACL-Regel.                                            |
| `SAML_ACL_VALUE`      | `empty`  | Erforderlicher Wert für eine ACL-Regel.                                     |

Dieses Beispiel verlangt sowohl die Mitgliedschaft in `engineering` als auch die Administrator-E-Mail:

```yaml
app.example.com_USE_SAML: "yes"
app.example.com_SAML_USE_ACL: "yes"
app.example.com_SAML_ACL_RULE_COUNT: "2"
app.example.com_SAML_ACL_MATCH_MODE: "all"
app.example.com_SAML_ACL_ATTRIBUTE_1: "groups"
app.example.com_SAML_ACL_VALUE_1: "engineering"
app.example.com_SAML_ACL_ATTRIBUTE_2: "email"
app.example.com_SAML_ACL_VALUE_2: "admin@example.com"
```

Das erste Paar ist `_1`, das zweite `_2`; die UI nummeriert Regeln ab 1. Bei einer expliziten Anzahl von `2` sind beide Paare erforderlich; ein fehlendes Attribut verweigert den Zugriff, während ein leer konfigurierter Wert eine Ablehnung bedeutet. Bei `all` müssen alle Regeln übereinstimmen; bei `any` genügt eine passende Regel. Ohne Regeln sind alle authentifizierten Benutzer zugelassen. Auf Service-Ebene übernimmt die UI die globale Regelliste, bis Sie eine Serviceliste auswählen; das Speichern einer Serviceliste ersetzt die geerbte Liste, auch wenn die Ersetzung ausdrücklich leer ist. Lassen Sie `SAML_ACL_RULE_COUNT` leer, um nummerierte Regeln bis zum ersten von 100 Slots zu erkennen. Setzen Sie den Wert auf `0`, um alle Regeln zu löschen. Ein ungültiger Modus oder eine fehlerhafte explizite Liste schlägt geschlossen fehl. `SAML_ACL_DENIED_URL` leitet bei gesetztem Wert weiter; andernfalls gibt BunkerWeb seinen Ablehnungsstatus zurück.

#### Replay-Schutz

| Einstellung             | Standard | Kontext | Zweck                                                        |
| ----------------------- | -------- | ------- | ------------------------------------------------------------ |
| `SAML_REPLAY_DICT_SIZE` | `10m`    | global  | Shared-Memory-Kapazität für Replay-Schutz auf einer Instanz. |

Jede akzeptierte Assertion-ID wird für die Zeit, in der sie noch akzeptiert werden könnte, atomar in den Replay-Speicher aufgenommen. Die ausstehende AuthnRequest-ID ist ein separates Session-Korrelationsmerkmal. Erhöhen Sie auf einer Instanz `SAML_REPLAY_DICT_SIZE`, wenn das Shared Dictionary zu klein ist. Aktivieren Sie für Replikate den Core-Sessionmodus `USE_REDIS=yes` und verweisen Sie jede Instanz auf denselben Redis-Service, damit Replay-Schlüssel den gemeinsamen Speicher verwenden. Halten Sie außerdem `SESSIONS_SECRET` des Cores auf jedem Replikat identisch; andernfalls kann eine von einem Worker erstellte Session von einem anderen nicht gelesen werden. Sessions verwenden standardmäßig sichere, hostgebundene Cookies mit `HttpOnly`, `Secure` und `SameSite=None`. Bei aktiviertem Redis werden die Session-Daten statt im Cookie in einem namespace-bezogenen Redis-Speicher abgelegt. Das `SessionNotOnOrAfter` des IdP kann eine Session früher als die konfigurierten Zeitüberschreitungen beenden. Eine verbrauchte Assertion bleibt verbraucht, wenn ein späterer Callback-Schritt fehlschlägt.

### Abmeldung

Eine Anfrage an `SAML_LOGOUT_PATH` löscht den authentifizierten Zustand, speichert eine ausstehende Abmeldekorrelation und startet Front-Channel-SLO. BunkerWeb sendet eine signierte Abmeldeanfrage mit Redirect-Binding. Nach einer gültigen signierten `LogoutResponse` zerstört es die lokale Session und leitet den Browser zu `SAML_LOGOUT_REDIRECT` weiter. Eine vom IdP initiierte `LogoutRequest` kann an `SAML_SLS_PATH` eingehen; der SLS validiert Aussteller, Ziel, NameID, Session-Index und Replay-Status, zerstört die lokale Session und sendet eine signierte Antwort an den IdP. Wenn keine lokale Session vorhanden ist, zerstört die Abmelderoute die leere Session und leitet lokal weiter.

### Grenzen und Fehlerbehebung

SAML unterstützt derzeit die vom SP initiierte Browser-Anmeldung mit einer signierten Redirect-AuthnRequest und einer POST-ACS-Antwort. Es unterstützt keine vom IdP initiierte Anmeldung, keine verschlüsselten Assertions und keinen automatischen Import oder die automatische Aktualisierung von IdP-Metadaten. Lassen Sie den IdP Dokumente/Assertions signieren und die Antwort mit POST-Binding senden. Authentifizierungs- und Abmelde-POST-Bodies sind auf 256 KiB begrenzt; zu große Requests werden vor der Verarbeitung abgelehnt.

- **Die UI aktiviert SAML nicht:** Prüfen Sie die HTTPS-Origin, alle drei Zertifikate/Schlüssel, den passenden RSA-Schlüssel und das passende Zertifikat, die IdP-Entity-/SSO-Werte und die vier verschiedenen lokalen Pfade. Eine ungültige Konfiguration wird abgelehnt und der Request schlägt mit `503` geschlossen fehl; kein Request erreicht den Upstream.
- **Der IdP lehnt die AuthnRequest ab:** Vergleichen Sie SP-Entity-ID, exakte ACS-/SLS-URLs, SP-Zertifikat, RSA-SHA256-Einstellung und die Anforderung der Client-Signatur. Prüfen Sie in Keycloak, dass **Use metadata descriptor URL** deaktiviert ist und das manuell bereitgestellte SP-Zertifikat aktuell ist.
- **Der ACS liefert einen Fehler oder `503`:** Prüfen Sie das IdP-Signaturzertifikat, den Signaturumfang der Assertion, Aussteller, Ziel, Uhrzeitsynchronisierung, Response-Binding, die Korrelation der ausstehenden Anfrage und ob die Assertion-ID bereits verbraucht wurde. Prüfen Sie, dass der IdP die gemappten Attribute sendet.
- **Ein Benutzer authentifiziert sich, erhält aber eine Ablehnung:** Aktivieren Sie die erwarteten ACL-Attribute, bestätigen Sie nummerierte Paare und `SAML_ACL_RULE_COUNT` und prüfen Sie `all` gegenüber `any`. Ein leerer Attributwert oder ein fehlender Claim kann absichtlich ablehnen.
- **Eine Session verschwindet hinter einem Load Balancer:** Verwenden Sie denselben Redis-Speicher und dasselbe Core-Session-Secret auf jedem Replikat. Redis muss verfügbar sein, wenn `USE_REDIS=yes` gilt; Replay-Schutz und Sessions fallen nicht unbemerkt auf einen Worker-lokalen Zustand zurück.

## LDAP SSO <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#ldap-sso-pro}

STREAM-Unterstützung :x:

Das **LDAP SSO** Plugin fügt LDAP-basiertes Single Sign-On zu Ihren BunkerWeb-Diensten hinzu. Es stellt ein Login-Formular bereit, authentifiziert Benutzer gegen ein LDAP-Verzeichnis, erstellt eine Session und leitet optional den authentifizierten Benutzernamen über einen konfigurierbaren Header an Ihren Upstream weiter.

Das Plugin unterstützt zwei Authentifizierungsmodi:

- **Search-then-Bind-Modus** (empfohlen, auch als „Enterprise Search Mode" bezeichnet): Ein Service-Konto durchsucht das Verzeichnis nach dem Benutzer und bindet anschließend mit dem gefundenen DN, um das Passwort zu verifizieren. Aktiviert, wenn `LDAP_USER_SEARCH_BASE_DN` gesetzt ist.
- **Direct-Bind-Modus**: Erstellt den Benutzer-DN aus einer Vorlage (`LDAP_USER_DN_TEMPLATE`) und bindet direkt. Wird als Fallback verwendet, wenn der Search-Modus nicht konfiguriert ist.

### Funktionen

- **LDAP/LDAPS/STARTTLS:** Verbindung über einfaches LDAP, LDAPS (TLS von Anfang an) oder STARTTLS-Upgrade.
- **Search-then-Bind-Modus:** Service-Konto führt Benutzersuche mit konfigurierbarer Suchbasis, Filter, Scope sowie Größen- und Zeitlimits durch.
- **Direct-Bind-Fallback:** DN-Template-basierte Authentifizierung, wenn der Search-Modus nicht benötigt wird.
- **Authorization-Filter:** optionaler zusätzlicher LDAP-Filter zur Einschränkung des Zugriffs über die reine Authentifizierung hinaus.
- **Connection Pooling:** Keepalive mit konfigurierbarer Pool-Größe und Timeout zur Reduzierung von LDAP-Roundtrips.
- **Session-Verwaltung:** konfigurierbarer TTL mit automatischer Session-Bereinigung.
- **User-Header-Weiterleitung:** gibt den authentifizierten Benutzernamen über einen konfigurierbaren Header an Upstreams weiter (Standard: `X-User`).
- **Login-/Logout-Pfade:** dedizierte Endpunkte für Authentifizierung und Session-Beendigung.

!!! danger "Zugangsdaten werden standardmäßig im Klartext übertragen"
    Mit den Standardeinstellungen (`LDAP_LDAPS=no`, `LDAP_STARTTLS=no`) werden Benutzerpasswörter im Klartext an den LDAP-Server übertragen. **Aktivieren Sie in der Produktion immer `LDAP_LDAPS=yes` (mit `LDAP_PORT=636`) oder `LDAP_STARTTLS=yes`.** Behalten Sie `LDAP_SSL_VERIFY=yes` bei, um TLS-Downgrade-Angriffe zu verhindern.

### Konfiguration

**Grundlegende Einstellungen**

| Einstellung       | Standard | Kontext   | Mehrfach | Beschreibung                                                  |
| ----------------- | -------- | --------- | -------- | ------------------------------------------------------------- |
| `USE_LDAP`        | `no`     | multisite | nein     | LDAP-SSO-Authentifizierung aktivieren oder deaktivieren.      |
| `LDAP_HOST`       |          | multisite | nein     | Hostname oder IP-Adresse des LDAP-Servers.                    |
| `LDAP_PORT`       | `389`    | multisite | nein     | Port des LDAP-Servers (389 für LDAP/STARTTLS, 636 für LDAPS). |
| `LDAP_LDAPS`      | `no`     | multisite | nein     | LDAPS verwenden (TLS ab Verbindungsaufbau).                   |
| `LDAP_STARTTLS`   | `no`     | multisite | nein     | STARTTLS-Upgrade für die LDAP-Verbindung verwenden.           |
| `LDAP_SSL_VERIFY` | `yes`    | multisite | nein     | TLS-Zertifikat des Servers überprüfen.                        |
| `LDAP_TIMEOUT`    | `10000`  | multisite | nein     | LDAP-Socket-Timeout in Millisekunden.                         |

**Connection Pooling**

| Einstellung                | Standard | Kontext   | Mehrfach | Beschreibung                                                     |
| -------------------------- | -------- | --------- | -------- | ---------------------------------------------------------------- |
| `LDAP_KEEPALIVE_TIMEOUT`   | `60000`  | multisite | nein     | LDAP-Keepalive-Timeout in Millisekunden.                         |
| `LDAP_KEEPALIVE_POOL_SIZE` | `10`     | multisite | nein     | LDAP-Keepalive-Verbindungspool-Größe.                            |
| `LDAP_KEEPALIVE_POOL_NAME` |          | multisite | nein     | Optionaler benutzerdefinierter Name für den LDAP-Keepalive-Pool. |

**Enterprise-Search-Modus**

| Einstellung                       | Standard                                                                                                                | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                     |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | nein     | DN des Service-Kontos für LDAP-Benutzersuchen.                                                                                                                                                   |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | nein     | Passwort für das LDAP-Bind-DN-Service-Konto.                                                                                                                                                     |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | nein     | Basis-DN für die Benutzersuche (aktiviert den Enterprise-Search-Modus, wenn gesetzt).                                                                                                            |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | nein     | LDAP-Suchfilter-Vorlage. Verwenden Sie den Platzhalter `{username}`.                                                                                                                             |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | nein     | Optionaler zusätzlicher LDAP-Authorization-Filter (UND-verknüpft mit dem Benutzer-Suchfilter).                                                                                                   |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | nein     | LDAP-Suchbereich: `base`, `onelevel` oder `subtree`.                                                                                                                                             |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | nein     | LDAP-Alias-Dereferenzierungsmodus: `always`, `never`, `in_searching` oder `finding_base`.                                                                                                        |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | nein     | Maximale Anzahl der von der Benutzersuche zurückgegebenen LDAP-Einträge.                                                                                                                         |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | nein     | Maximale Dauer der LDAP-Benutzersuche in Sekunden.                                                                                                                                               |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | nein     | Während der Benutzersuche angeforderte Attribute (leerzeichengetrennt).                                                                                                                          |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | nein     | Feldname in der Suchantwort zur Extraktion des Benutzer-DN. Der Standard `object_name` ist das DN-Feld der zugrundeliegenden LDAP-Bibliothek; eine Änderung ist in der Regel nicht erforderlich. |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | nein     | Erfordert genau ein Suchergebnis, bevor der Benutzer authentifiziert wird.                                                                                                                       |

**Direct-Bind-Modus**

| Einstellung             | Standard                                     | Kontext   | Mehrfach | Beschreibung                                                                    |
| ----------------------- | -------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------- |
| `LDAP_USER_DN_TEMPLATE` | `uid={username},ou=people,dc=example,dc=com` | multisite | nein     | Benutzer-DN-Vorlage für Direct Bind. Muss `{username}` enthalten, wenn gesetzt. |

**Session und Pfade**

| Einstellung                  | Standard             | Kontext   | Mehrfach | Beschreibung                                                                                        |
| ---------------------------- | -------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
| `LDAP_USERNAME_REGEX`        | `^[A-Za-z0-9@._-]+$` | multisite | nein     | PCRE-Regex zur Validierung eingegebener Benutzernamen.                                              |
| `LDAP_LOGIN_PATH`            | `/ldap/login`        | multisite | nein     | Login-Seiten-Pfad des LDAP-Plugins.                                                                 |
| `LDAP_LOGOUT_PATH`           | `/ldap/logout`       | multisite | nein     | Logout-Pfad des LDAP-Plugins.                                                                       |
| `LDAP_SESSION_TTL`           | `3600`               | multisite | nein     | Gültigkeitsdauer der LDAP-Session in Sekunden.                                                      |
| `LDAP_REALM`                 | `LDAP SSO`           | multisite | nein     | Authentifizierungs-Realm, der auf dem LDAP-Login-Formular angezeigt wird.                           |
| `LDAP_USER_HEADER`           | `X-User`             | multisite | nein     | Header zur Weitergabe des authentifizierten Benutzernamens an den Upstream (leer zum Deaktivieren). |
| `LDAP_REDIRECT_AFTER_LOGIN`  | `/`                  | multisite | nein     | Fallback-Pfad (relativ) nach erfolgreicher Anmeldung, wenn kein Redirect-Ziel angegeben ist.        |
| `LDAP_REDIRECT_AFTER_LOGOUT` | `/`                  | multisite | nein     | Relativer Pfad, zu dem Benutzer nach dem Logout weitergeleitet werden.                              |

### Schnellstart

1. Setzen Sie die Mindestwerte pro geschütztem Service:
    - `USE_LDAP=yes`
    - `LDAP_HOST=ldap.example.com`
2. Für den Enterprise-Search-Modus (empfohlen) setzen Sie zusätzlich:
    - `LDAP_BIND_DN=cn=readonly,dc=example,dc=com`
    - `LDAP_BIND_PASSWORD=secret` (verwenden Sie [Docker Secrets](integrations.md#docker) in der Produktion)
    - `LDAP_USER_SEARCH_BASE_DN=ou=people,dc=example,dc=com`
3. Für den Direct-Bind-Modus passen Sie `LDAP_USER_DN_TEMPLATE` an Ihre Verzeichnisstruktur an.
4. Optional können Sie den Zugriff mit `LDAP_AUTHZ_FILTER` einschränken (z. B. `(memberOf=cn=allowed,ou=groups,dc=example,dc=com)`).

### Nutzungstipps

- Bevorzugen Sie den Search-then-Bind-Modus gegenüber Direct Bind — er unterstützt flexible Benutzersuchen über mehrere Attribute (uid, mail, sAMAccountName, UPN).
- Verwenden Sie LDAPS (`LDAP_LDAPS=yes`) oder STARTTLS (`LDAP_STARTTLS=yes`) in der Produktion, um Zugangsdaten bei der Übertragung zu verschlüsseln.
- Wenn Sie LDAPS aktivieren (`LDAP_LDAPS=yes`), denken Sie daran, auch `LDAP_PORT=636` zu setzen. Der Port ändert sich nicht automatisch.
- Behalten Sie `LDAP_SSL_VERIFY=yes` bei, es sei denn, Sie testen mit selbstsignierten Zertifikaten.
- Passen Sie `LDAP_KEEPALIVE_POOL_SIZE` an das erwartete gleichzeitige Benutzeraufkommen an, um den LDAP-Verbindungsoverhead zu reduzieren.
- Setzen Sie `LDAP_USER_HEADER` auf einen leeren Wert, um die Identitätsweitergabe an Upstreams zu deaktivieren.

## OpenAPI Validator <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#openapi-validator-pro}

<p align="center">
    <iframe style="display: block;" width="560" height="315" data-src="https://www.youtube-nocookie.com/embed/3oZOO1XdSlc" title="OpenAPI Validator" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen></iframe>
</p>

Das **OpenAPI Validator** Plugin setzt Ihren API-Vertrag durch, indem es eingehende Anfragen gegen eine OpenAPI / Swagger Spezifikation validiert. Es stellt sicher, dass der angeforderte Pfad existiert, die HTTP-Methode erlaubt ist und validiert optional Abfrage-, Header-, Cookie- und Pfadparameter gegen deren Schema-Definitionen.

### Funktionsweise

1. Der Job `openapi-download.py` läuft stündlich. Er lädt und speichert das Dokument, wenn der Cache fehlt oder sich die Quelle oder der Basispfad geändert hat.
2. Zum NGINX-Initialisierungszeitpunkt kompiliert das Plugin Routen aus der zwischengespeicherten Spezifikation und speichert sie im gemeinsamen internen Speicher.
3. Während der Anfrageverarbeitung gleicht das Plugin die Anfrage mit den kompilierten Routen ab und wendet die Validierung an.

### Funktionen

- Pfad- und Methodenvalidierung mit einer `405`-Antwort, wenn die Methode nicht erlaubt ist.
- Optionale Parametervalidierung für Abfrage-, Header-, Cookie- und Pfadparameter.
- Überschreiben des Basispfads über `OPENAPI_BASE_PATH` oder automatische Ableitung aus der Spezifikation.
- Erlauben oder Ablehnen von Anfragen an Pfade, die nicht in der Spezifikation aufgeführt sind.
- Konfigurierbare Ignorierliste für Endpunkte wie Dokumentationen oder Spezifikationsdateien.
- Anfragen nutzen die gespeicherten Routen ohne Abruf der Spezifikation.

### Konfiguration

| Einstellung                  | Standard                             | Kontext   | Mehrfach | Beschreibung                                                                         |
| ---------------------------- | ------------------------------------ | --------- | -------- | ------------------------------------------------------------------------------------ |
| `USE_OPENAPI_VALIDATOR`      | `no`                                 | multisite | nein     | Aktiviert die OpenAPI-Routenvalidierung für diese Seite.                             |
| `OPENAPI_SPEC`               |                                      | multisite | nein     | Absoluter Pfad oder HTTP(S)-URL zum OpenAPI-Dokument im JSON/YAML-Format.            |
| `OPENAPI_BASE_PATH`          |                                      | multisite | nein     | Optionaler Basispfad-Präfix, der jedem Pfad in der Spezifikation vorangestellt wird. |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                 | multisite | nein     | Erlaubt Anfragen an Pfade, die nicht in der Spezifikation aufgeführt sind.           |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                 | multisite | nein     | Erlaubt das Abrufen der OpenAPI-Spezifikation über einfaches HTTP (nicht empfohlen). |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\\.json$` | multisite | nein     | Leerzeichengetrennte Liste von URL-Regexes zur Umgehung der OpenAPI-Validierung.     |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                 | global    | nein     | Maximal erlaubte Größe des OpenAPI-Dokuments (akzeptiert Suffixe k/M/G).             |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                                | multisite | nein     | Validiert Abfrage-, Header-, Cookie- und Pfadparameter gegen die Spezifikation.      |

### Verhaltenshinweise

- `OPENAPI_SPEC` kann eine lokale Datei oder eine HTTPS-URL sein. HTTP-URLs werden blockiert, sofern nicht `OPENAPI_ALLOW_INSECURE_URL=yes` gesetzt ist.
- Wenn `OPENAPI_BASE_PATH` leer ist, leitet das Plugin den Basispfad von `servers[*].url` (OpenAPI 3) oder `basePath` (Swagger 2) ab, falls vorhanden.
- `HEAD`-Anfragen werden akzeptiert, wenn `GET` für denselben Pfad definiert ist, und der Pfadabgleich toleriert einen abschließenden Schrägstrich.
- Wenn ein Pfad in der Spezifikation fehlt und `OPENAPI_ALLOW_UNSPECIFIED=no` ist, wird die Anfrage mit dem konfigurierten Ablehnungsstatus abgelehnt.
- Parametervalidierungsfehler werden abgelehnt und nur der erste Fehler wird aufgezeichnet, um die Protokolle übersichtlich zu halten.

### Schnellstart

Legen Sie die Mindestwerte pro geschütztem Dienst fest:

- `USE_OPENAPI_VALIDATOR=yes`
- `OPENAPI_SPEC=/pfad/zu/openapi.yaml` (oder `https://...`)

Erlauben Sie optional unbekannte Pfade während der Einführung:

- `OPENAPI_ALLOW_UNSPECIFIED=yes`

In `SECURITY_MODE=block` lehnt der Validator zu prüfende Anfragen ab, solange keine Routen geladen sind und `OPENAPI_ALLOW_UNSPECIFIED=no` gilt. Lässt sich die gespeicherte Spezifikation nicht dekodieren oder tritt bei der Kompilierung ein Fehler auf, wird die Anfrage auch mit `OPENAPI_ALLOW_UNSPECIFIED=yes` abgelehnt. Schlägt ein Download fehl, behält das Plugin die zuvor gespeicherte Spezifikation. Prüfen Sie den Job `openapi-download` auf der Seite **Jobs**.

Der stündliche Job `openapi-download` verwendet die gespeicherte Spezifikation weiter, solange `OPENAPI_SPEC` und `OPENAPI_BASE_PATH` unverändert sind. Geben Sie für eine neue Version eine neue URL oder einen neuen Dateipfad in `OPENAPI_SPEC` an.

## Cache <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#cache-pro}

STREAM-Unterstützung :x:

Das Cache-PRO-Plugin aktiviert das Caching von Antworten auf Reverse-Proxy-Ebene mithilfe der NGINX-Direktiven `proxy_cache*`. Es ist nützlich, um wiederholte Zugriffe auf cachebare Inhalte abzufangen, Upstreams bei Lastspitzen zu entlasten und bei kurzen Backend-Ausfällen veraltete Inhalte auszuliefern.

**Funktionsweise**

1. Jeder globale Wert `CACHE_PATH*` erzeugt eine `proxy_cache_path`-Direktive im HTTP-Kontext.
2. Ein Service verwendet den Cache nur dann, wenn `CACHE_ZONE` auf eine der in `CACHE_PATH*` definierten Zonen gesetzt ist.
3. Einstellungen auf Service-Ebene steuern anschließend Cache-Key, Bypass-/No-Cache-Bedingungen, Locking, Stale-Verhalten und Gültigkeitsregeln.
4. Wenn `CACHE_HEADER` gesetzt ist, fügt BunkerWeb einen Response-Header hinzu, der `$upstream_cache_status` wie `HIT`, `MISS`, `BYPASS`, `EXPIRED` oder `STALE` anzeigt.

**Liste der Funktionen**

- Reverse-Proxy-Response-Caching mit konfigurierbaren Cache-Pfaden und Zonen.
- Aktivierung des Caches pro Service über `CACHE_ZONE`.
- Optionaler Header zur Anzeige des Cache-Status mit `$upstream_cache_status`.
- Feingranulare Steuerung für Bypass, No-Cache, Schlüsselbildung, Methoden, Locking, Stale-Nutzung und Revalidierung.
- Mehrere Gültigkeitsregeln über wiederholte `CACHE_VALID*`-Einstellungen.

**Liste der Einstellungen**

| Einstellung                 | Standard                          | Kontext   | Mehrfach | Beschreibung                                                                       |
| --------------------------- | --------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------- |
| `CACHE_PATH`                |                                   | global    | ja       | Pfad und Parameter für einen Cache.                                                |
| `CACHE_ZONE`                |                                   | multisite | nein     | Name der zu verwendenden Cache-Zone (definiert in einer `CACHE_PATH`-Einstellung). |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | nein     | Fügt einen Header hinzu, der den Cache-Status anzeigt.                             |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | nein     | Aktiviert oder deaktiviert die Aktualisierung des Caches im Hintergrund.           |
| `CACHE_BYPASS`              |                                   | multisite | nein     | Liste von Variablen, die den Cache umgehen.                                        |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | nein     | Speichert Antworten nicht im Cache, wenn Variablen gesetzt sind.                   |
| `CACHE_KEY`                 | `$scheme$host$request_uri`  | multisite | nein     | Schlüssel zur Identifizierung gecachter Elemente.                                  |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | nein     | Konvertiert HEAD-Anfragen beim Caching zu GET.                                     |
| `CACHE_LOCK`                | `no`                              | multisite | nein     | Sperrt konkurrierende Anfragen beim Befüllen des Caches.                           |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | nein     | Leitet Anfragen an den Upstream weiter, wenn der Cache so lange gesperrt ist.      |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | nein     | Leitet Anfragen an den Upstream weiter, wenn die Sperre so lange anhält.           |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | nein     | Cacht Antworten nur für diese HTTP-Methoden.                                       |
| `CACHE_MIN_USES`            | `1`                               | multisite | nein     | Anzahl gleicher Anfragen, bevor die Antwort gecacht wird.                          |
| `CACHE_REVALIDATE`          | `no`                              | multisite | nein     | Revalidiert abgelaufene Einträge mit bedingten Upstream-Anfragen.                  |
| `CACHE_USE_STALE`           | `off`                             | multisite | nein     | Legt fest, wann veraltete Inhalte ausgeliefert werden dürfen.                      |
| `CACHE_VALID`               | `10m`                             | multisite | ja       | Definiert die Cache-Dauer optional mit einem oder mehreren Statuscodes.            |

**Anwendungsbeispiel**

1. Definieren Sie einen globalen Cache-Pfad und eine Zone:

   ```yaml
   CACHE_PATH: "/var/cache/bunkerweb/proxy levels=1:2 keys_zone=htmlcache:10m max_size=1g inactive=60m use_temp_path=off"
   ```

2. Aktivieren Sie den Reverse Proxy und verknüpfen Sie die Zone mit einem Service:

   ```yaml
   www.example.com_USE_REVERSE_PROXY: "yes"
   www.example.com_REVERSE_PROXY_HOST: "http://app:8080"
   www.example.com_CACHE_ZONE: "htmlcache"
   www.example.com_CACHE_HEADER: "X-Cache"
   www.example.com_CACHE_VALID: "200 301 302 10m"
   www.example.com_CACHE_VALID_1: "404 1m"
   ```

3. Fügen Sie bei Bedarf optionale Steuerungen hinzu:

   ```yaml
   www.example.com_CACHE_BYPASS: "$cookie_nocache $arg_nocache"
   www.example.com_CACHE_NO_CACHE: "$http_pragma $http_authorization"
   www.example.com_CACHE_LOCK: "yes"
   www.example.com_CACHE_BACKGROUND_UPDATE: "yes"
   www.example.com_CACHE_USE_STALE: "error timeout updating http_500 http_502 http_503 http_504"
   ```

!!! info "Wichtiges Verhalten"
    - Dieses Plugin gilt nur für Reverse-Proxy-Traffic. Direkt aus lokalen statischen Dateien oder über Stream-/TCP-Dienste ausgelieferte Inhalte werden nicht gecacht.
    - `CACHE_ZONE` muss mit einer in `CACHE_PATH*` definierten Zone über `keys_zone=<name>:<größe>` übereinstimmen.
    - Wenn `CACHE_ZONE` für einen Service leer ist, werden für diesen Service keine Cache-Direktiven angewendet.
    - Verwenden Sie numerische Suffixe für wiederholte Werte wie `CACHE_PATH_1`, `CACHE_PATH_2`, `CACHE_VALID_1` und `CACHE_VALID_2`.
    - Authentifizierter oder benutzerspezifischer Traffic sollte nicht gecacht werden, es sei denn, Ihr `CACHE_KEY` variiert ausdrücklich nach diesem Zustand.
    - `CACHE_LOCK=yes` und `CACHE_BACKGROUND_UPDATE=yes` helfen, Lastspitzen auf dem Origin zu reduzieren.

## ACME <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#acme}

STREAM-Unterstützung :white_check_mark:

Das **ACME** Plugin bietet erweiterte Zertifikatsverwaltung über das ACME-Protokoll mit Unterstützung für benutzerdefinierte Certificate Authorities (Step CA, Vault PKI, Sectigo, Google Trust Services usw.). Es ergänzt das integrierte Let's Encrypt Plugin um benutzerdefinierte CA-Unterstützung, DNS-01- und TLS-ALPN-01-Challenges, Wildcard-Zertifikate, Zertifikatsüberwachung mit Ablaufwarnungen, Certificate Transparency Log-Überwachung und erweitertes OCSP-Stapling.

!!! tip "Wann ACME statt des integrierten Let's Encrypt Plugins verwenden"
    Verwenden Sie das integrierte Let's-Encrypt-Plugin für Let's-Encrypt-Zertifikate, auch mit DNS-01 und Wildcard-Zertifikaten. Verwenden Sie ACME PRO für eine eigene Zertifizierungsstelle, TLS-ALPN-01 oder das Zertifikats-Dashboard mit Benachrichtigungen.

### Funktionen

- **Benutzerdefinierte CA-Unterstützung:** Verwendung jeder ACME-kompatiblen Certificate Authority, nicht nur Let's Encrypt.
- **Mehrere Challenge-Typen:** HTTP-01, DNS-01 (erforderlich für Wildcards) und TLS-ALPN-01.
- **DNS-Provider-Integration:** integrierte Unterstützung für Cloudflare, Route53, DigitalOcean, OVH und weitere.
- **External Account Binding (EAB):** für CAs, die vorregistrierte Schlüssel erfordern (Sectigo, Google Trust Services).
- **Wildcard-Zertifikate:** über DNS-01-Challenge.
- **Zertifikatsüberwachung:** verfolgt den Ablauf aller verwalteten Zertifikate (einschließlich OSS Let's Encrypt) mit konfigurierbaren Warnschwellen.
- **Ablaufwarnungen:** Benachrichtigungen per Webhook oder E-Mail, wenn Zertifikate dem Ablauf nahekommen.
- **Certificate Transparency-Überwachung:** fragt crt.sh ab, um unautorisierte Zertifikatsausstellungen für Ihre Domains zu erkennen.
- **Erweitertes OCSP-Stapling:** proaktives Abrufen und Caching von OCSP-Antworten.
- **Konfigurierbare Schlüsseltypen:** ECDSA (256/384) oder RSA (2048/4096).

### Voraussetzungen

#### HTTP-01-Challenge erfordert `LETS_ENCRYPT_PASSTHROUGH=yes`

Bei Verwendung von `ACME_CHALLENGE=http` (dem Standard) **müssen** Sie `LETS_ENCRYPT_PASSTHROUGH=yes` für denselben Service setzen.

Das integrierte Let's Encrypt Plugin von BunkerWeb enthält sowohl einen NGINX-Location-Block als auch einen Lua-Access-Handler für `/.well-known/acme-challenge/`. Da der NGINX-Location-Block vor jeglichem Lua-Plugin-Code greift, fängt er Challenge-Anfragen ab, bevor ACME PRO sie bedienen kann. Durch Setzen von `LETS_ENCRYPT_PASSTHROUGH=yes` werden beide Mechanismen deaktiviert, sodass ACME PRO HTTP-01-Challenge-Tokens korrekt verarbeiten kann.

Dies ist **nur für HTTP-01** erforderlich. DNS-01- und TLS-ALPN-01-Challenges sind nicht betroffen.

#### Upstream-ACME-Passthrough (`ACME_PASSTHROUGH`)

Wenn der Upstream-Server hinter BunkerWeb bereits einen eigenen ACME-Client betreibt und die HTTP-01-Validierung selbst durchführen soll, setzen Sie `ACME_PASSTHROUGH=yes` für den Service. ACME PRO rendert dann seinen `/.well-known/acme-challenge/`-Location-Block nicht mehr und nimmt Challenge-Pfade auch nicht mehr in der `access`-Phase in die Whitelist auf, sodass vom Upstream bereitgestellte Validierungsdateien die CA unverändert erreichen.

Belassen Sie `ACME_PASSTHROUGH=no` (den Standard), wenn ACME PRO die Zertifikate selbst anfordern und erneuern soll. Die Standardkombination für HTTP-01 mit ACME PRO-verwalteten Services ist `LETS_ENCRYPT_PASSTHROUGH=yes` (damit das OSS-Core-Let's-Encrypt-Plugin seinen Challenge-Location-Block frei gibt) zusammen mit `ACME_PASSTHROUGH=no`. Setzen Sie `ACME_PASSTHROUGH=yes` nur dann, wenn der Upstream den gesamten Zertifikatslebenszyklus besitzt — BunkerWeb wird in diesem Modus kein Zertifikat für den Service ausstellen.

Diese Einstellung spiegelt das Verhalten des OSS-Core-`LETS_ENCRYPT_PASSTHROUGH` wider und betrifft nur HTTP-01; DNS-01 und TLS-ALPN-01 sind unberührt.

#### Plugin-Ausführungsreihenfolge

Das ACME-Plugin ordnet sich automatisch um, damit es zuerst in der NGINX-Phase `ssl_certificate` ausgeführt wird. Dadurch wird sichergestellt, dass TLS-ALPN-01-Challenge-Zertifikate bereitgestellt werden, bevor andere zertifikatsgebende Plugins (selfsigned, letsencrypt, customcert) die Schleife abbrechen können.

Wenn Sie ACME zusammen mit anderen PRO-Plugins verwenden, die gültiges TLS voraussetzen (z. B. OpenID Connect, UI SSO), wird empfohlen, `acme` explizit direkt nach `customcert` in den entsprechenden Phase-Ordering-Einstellungen aufzuführen:

```env
PLUGINS_ORDER_SSL_CERTIFICATE=customcert acme letsencrypt selfsigned
PLUGINS_ORDER_INIT=sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert acme letsencrypt selfsigned
```

Externe/PRO-Plugins, die nicht in den `PLUGINS_ORDER_*`-Einstellungen aufgeführt sind, werden alphabetisch nach den explizit geordneten Core-Plugins angehängt.

!!! warning "Aktivieren Sie nicht gleichzeitig `USE_ACME` und `AUTO_LETS_ENCRYPT` für denselben Service"
    Das ACME-Plugin und das integrierte Let's Encrypt Plugin verwenden separaten Speicher und Challenge-Pfade, aber die gleichzeitige Aktivierung für denselben Service führt zu Konflikten. Verwenden Sie pro Service nur eines der beiden. Im Multisite-Modus können verschiedene Services verschiedene Plugins nutzen — beispielsweise `app1.example.com_USE_ACME=yes` und `app2.example.com_AUTO_LETS_ENCRYPT=yes`.

### Konfiguration

**Grundlegende ACME-Einstellungen**

| Einstellung            | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                  |
| ---------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------- |
| `USE_ACME`             | `no`     | multisite | nein     | ACME-Zertifikatsverwaltung für diesen Service aktivieren.                                                     |
| `ACME_PASSTHROUGH`     | `no`     | multisite | nein     | HTTP-01-Challenge-Anfragen an den Upstream-Server durchreichen (Upstream betreibt einen eigenen ACME-Client). |
| `ACME_DIRECTORY_URL`   |          | multisite | nein     | ACME-Directory-URL der Certificate Authority.                                                                 |
| `ACME_EMAIL`           |          | multisite | nein     | E-Mail-Adresse für die ACME-Kontoregistrierung und Benachrichtigungen.                                        |
| `ACME_CHALLENGE`       | `http`   | multisite | nein     | ACME-Challenge-Typ: `http`, `dns` oder `alpn`.                                                                |
| `ACME_KEY_TYPE`        | `ecdsa`  | multisite | nein     | Schlüsseltyp für das Zertifikat: `ecdsa` oder `rsa`.                                                          |
| `ACME_KEY_SIZE`        | `256`    | multisite | nein     | Schlüsselgröße in Bit. ECDSA: `256` oder `384`. RSA: `2048` oder `4096`.                                      |
| `ACME_RENEWAL_DAYS`    | `30`     | multisite | nein     | Erneuerungsschwelle in Tagen für TLS-ALPN-01. Certbot verwendet einen eigenen Zeitplan. |
| `ACME_SSL_VERIFY`      | `yes`    | multisite | nein     | SSL-Zertifikate bei der Kommunikation mit dem ACME-Server überprüfen.                                         |
| `ACME_WILDCARD`        | `no`     | multisite | nein     | Wildcard-Zertifikat anfordern (erfordert DNS-01-Challenge).                                                   |
| `ACME_MUST_STAPLE`     | `no`     | multisite | nein     | OCSP Must-Staple-Erweiterung im Zertifikat anfordern.                                                         |
| `ACME_MAX_RETRIES`     | `3`      | multisite | nein     | Anzahl der Wiederholungsversuche bei fehlgeschlagener Zertifikatsgenerierung (0 deaktiviert Wiederholungen).  |
| `ACME_PREFERRED_CHAIN` |          | multisite | nein     | Bevorzugter Zertifikatsketten-Issuer-CN, wenn die CA mehrere Ketten anbietet.                                 |
| `ACME_CA_CERT_PATH`    |          | multisite | nein     | Dateipfad zum Root-CA-Zertifikat für private ACME-Server.                                                     |

**External Account Binding (EAB)**

| Einstellung         | Standard | Kontext   | Mehrfach | Beschreibung                                                |
| ------------------- | -------- | --------- | -------- | ----------------------------------------------------------- |
| `ACME_EAB_KID`      |          | multisite | nein     | External Account Binding Key ID (von einigen CAs benötigt). |
| `ACME_EAB_HMAC_KEY` |          | multisite | nein     | External Account Binding HMAC-Schlüssel (base64-kodiert).   |

**DNS-01-Challenge**

| Einstellung                         | Standard  | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                            |
| ----------------------------------- | --------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ACME_DNS_PROVIDER`                 |           | multisite | nein     | DNS-Anbieter für DNS-01. Hosttech benötigt BunkerWeb 1.6.18 oder neuer. |
| `ACME_DNS_CREDENTIAL_ITEM`          |           | multisite | ja       | DNS-Provider-Anmeldedaten im Format `key value` (z. B. `cloudflare_api_token IHR_TOKEN`). Verwenden Sie numerische Suffixe für mehrere Einträge (z. B. `ACME_DNS_CREDENTIAL_ITEM_1`). Werte können base64-kodiert sein. |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`     | multisite | ja       | Automatische Dekodierung von base64-kodierten DNS-Provider-Anmeldedaten. Deaktivieren, wenn Ihre Anmeldedaten Klartext sind, der zufällig gültiges Base64 darstellt.                                                    |
| `ACME_DNS_PROPAGATION`              | `default` | multisite | nein     | Wartezeit für die DNS-Propagation in Sekunden (`default` oder eine Zahl).                                                                                                                                               |

**Zertifikatsüberwachung**

| Einstellung           | Standard    | Kontext | Mehrfach | Beschreibung                                                                                      |
| --------------------- | ----------- | ------- | -------- | ------------------------------------------------------------------------------------------------- |
| `USE_ACME_MONITORING` | `yes`       | global  | nein     | Ablaufüberwachung für alle verwalteten Zertifikate aktivieren (einschließlich OSS Let's Encrypt). |
| `ACME_ALERT_DAYS`     | `30 14 7 1` | global  | nein     | Leerzeichengetrennte Liste von Tages-Schwellenwerten, die Ablaufwarnungen auslösen.               |

**Benachrichtigungen (Webhook)**

| Einstellung               | Standard | Kontext | Mehrfach | Beschreibung                                               |
| ------------------------- | -------- | ------- | -------- | ---------------------------------------------------------- |
| `USE_ACME_ALERT_WEBHOOK`  | `no`     | global  | nein     | Zertifikatswarnungen per Webhook senden.                   |
| `ACME_ALERT_WEBHOOK_URLS` |          | global  | nein     | Leerzeichengetrennte Liste von Webhook-URLs für Warnungen. |

**Benachrichtigungen (E-Mail)**

| Einstellung                     | Standard | Kontext | Mehrfach | Beschreibung                                      |
| ------------------------------- | -------- | ------- | -------- | ------------------------------------------------- |
| `USE_ACME_ALERT_EMAIL`          | `no`     | global  | nein     | Zertifikatswarnungen per E-Mail senden.           |
| `ACME_ALERT_SMTP_EMAILS`        |          | global  | nein     | Leerzeichengetrennte Liste von E-Mail-Empfängern. |
| `ACME_ALERT_SMTP_HOST`          |          | global  | nein     | SMTP-Host für Zertifikatswarn-E-Mails.            |
| `ACME_ALERT_SMTP_PORT`          | `465`    | global  | nein     | SMTP-Port (SSL=465, TLS=587).                     |
| `ACME_ALERT_SMTP_FROM_EMAIL`    |          | global  | nein     | Absender-E-Mail-Adresse für Zertifikatswarnungen. |
| `ACME_ALERT_SMTP_FROM_USER`     |          | global  | nein     | SMTP-Authentifizierungsbenutzer.                  |
| `ACME_ALERT_SMTP_FROM_PASSWORD` |          | global  | nein     | SMTP-Authentifizierungspasswort.                  |
| `ACME_ALERT_SMTP_SSL`           | `SSL`    | global  | nein     | Verbindungstyp: `no`, `SSL` oder `TLS`.           |

**Certificate Transparency-Überwachung**

| Einstellung                 | Standard | Kontext | Mehrfach | Beschreibung                                                                                       |
| --------------------------- | -------- | ------- | -------- | -------------------------------------------------------------------------------------------------- |
| `USE_ACME_CT_MONITORING`    | `no`     | global  | nein     | CT-Log-Überwachung über crt.sh aktivieren, um unautorisierte Zertifikatsausstellungen zu erkennen. |
| `ACME_CT_MONITORED_DOMAINS` |          | global  | nein     | Leerzeichengetrennte Liste der zu überwachenden Domains. Leer lassen für automatische Erkennung.   |

**OCSP-Stapling**

| Einstellung              | Standard | Kontext   | Mehrfach | Beschreibung                                                                           |
| ------------------------ | -------- | --------- | -------- | -------------------------------------------------------------------------------------- |
| `USE_ACME_OCSP_STAPLING` | `no`     | multisite | nein     | Erweitertes OCSP-Stapling mit proaktivem Abrufen und Caching von Antworten aktivieren. |
| `ACME_OCSP_CACHE_SIZE`   | `1m`     | global    | nein     | Größe des Shared Dictionary für das Caching von OCSP-Antworten.                        |

### Schnellstart

1. Setzen Sie die Mindestwerte pro geschütztem Service:
    - `USE_ACME=yes`
    - `ACME_DIRECTORY_URL=https://ca.example.com/acme/directory`
    - `ACME_EMAIL=admin@example.com`
2. Für Wildcard-Zertifikate wechseln Sie zur DNS-01-Challenge:
    - `ACME_CHALLENGE=dns`
    - `ACME_DNS_PROVIDER=cloudflare`
    - `ACME_DNS_CREDENTIAL_ITEM=cloudflare_api_token IHR_TOKEN` (verwenden Sie [Docker Secrets](integrations.md#docker) in der Produktion)
    - `ACME_WILDCARD=yes`
3. Für CAs, die External Account Binding erfordern:
    - `ACME_EAB_KID=your-key-id`
    - `ACME_EAB_HMAC_KEY=your-base64-hmac-key` (verwenden Sie [Docker Secrets](integrations.md#docker) in der Produktion)
4. Für private CAs mit selbstsignierten Root-Zertifikaten:
    - `ACME_CA_CERT_PATH=/path/to/ca-root.pem`
    - `ACME_SSL_VERIFY=yes` (die Angabe von `ACME_CA_CERT_PATH` ermöglicht die Verifizierung gegenüber privaten CAs, ohne die SSL-Überprüfung zu deaktivieren)

### Nutzungstipps

- Die Zertifikatsüberwachung (`USE_ACME_MONITORING`) ist standardmäßig aktiviert und überwacht auch OSS Let's Encrypt-Zertifikate. Konfigurieren Sie `ACME_ALERT_DAYS`-Schwellenwerte und mindestens einen Benachrichtigungskanal (Webhook oder E-Mail), um Ablaufwarnungen zu erhalten.
- Aktivieren Sie die CT-Überwachung (`USE_ACME_CT_MONITORING=yes`), um unautorisierte Zertifikate für Ihre Domains über Certificate Transparency Logs zu erkennen.
- Verwenden Sie ECDSA-Schlüssel (Standard) für kleinere, schnellere Zertifikate. Wechseln Sie nur zu RSA, wenn Kompatibilität mit älteren Clients erforderlich ist.
- Bei Verwendung von DNS-01-Challenges passen Sie `ACME_DNS_PROPAGATION` an, wenn Ihr DNS-Provider langsam bei der Propagation von Einträgen ist.
- Setzen Sie `ACME_MAX_RETRIES=0`, um automatische Wiederholungen zu deaktivieren, falls Sie Fehler manuell untersuchen möchten.

### Koexistenz mit dem integrierten Let's Encrypt

ACME PRO und das OSS Let's Encrypt Plugin verwenden vollständig separaten Speicher, API-Endpunkte und Cache-Keys. Beide können im Multisite-Modus gleichzeitig auf verschiedenen Services aktiv sein:

```yaml
MULTISITE: "yes"
SERVER_NAME: "app1.example.com app2.example.com"

# ACME PRO für app1 (private CA)
app1.example.com_USE_ACME: "yes"
app1.example.com_ACME_DIRECTORY_URL: "https://ca.internal:9000/acme/acme/directory"
app1.example.com_ACME_CA_CERT_PATH: "/certs/step-ca-root.pem"
app1.example.com_LETS_ENCRYPT_PASSTHROUGH: "yes"  # benötigt für HTTP-01

# Integriertes Let's Encrypt für app2
app2.example.com_AUTO_LETS_ENCRYPT: "yes"
```

### Fehlerbehebung

- **HTTP-01-Challenge schlägt fehl**: Stellen Sie sicher, dass `LETS_ENCRYPT_PASSTHROUGH=yes` gesetzt ist — ohne diese Einstellung fängt der Core-Location-Block von BunkerWeb Challenge-Anfragen ab, bevor ACME PRO sie bedienen kann. Überprüfen Sie auch, ob Port 80 vom ACME-Server erreichbar ist und ob `AUTO_LETS_ENCRYPT` nicht ebenfalls für denselben Service aktiviert ist.
- **TLS-ALPN-01-Challenge schlägt fehl**: Stellen Sie sicher, dass Port 443 vom ACME-Server erreichbar ist und kein anderes Plugin vor ACME in der `ssl_certificate`-Phase ein Zertifikat bereitstellt. Überprüfen Sie bei Zweifeln `PLUGINS_ORDER_SSL_CERTIFICATE`.
- **DNS-01-Challenge schlägt fehl**: Überprüfen Sie die DNS-Provider-Anmeldedaten in `ACME_DNS_CREDENTIAL_ITEM` und passen Sie `ACME_DNS_PROPAGATION` an, wenn Ihr Provider langsam bei der Propagation ist.
- **Zertifikat wird nicht erneuert**: Prüfen Sie `acme-renew` in den Scheduler-Protokollen. Prüfen Sie bei TLS-ALPN-01 auch `ACME_RENEWAL_DAYS`. Certbot verwendet einen eigenen Zeitplan.

## Wildcard <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style="transform : translateY(3px);"> (PRO) {#wildcard-pro}

STREAM-Unterstützung :x:

Das **Wildcard**-Plugin ermöglicht es einem einzelnen BunkerWeb-Dienst, auf Folgendes zu antworten:

* seinen exakten Hostnamen
* jede **direkte Subdomain** dieses Hostnamens

Wenn es aktiviert ist, nimmt das Plugin den **ersten Eintrag** aus `SERVER_NAME` und fügt der generierten NGINX-Konfiguration ein Wildcard-`server_name` hinzu.

Wenn der erste Eintrag zum Beispiel `example.com` ist, fügt das Plugin Folgendes hinzu:

```nginx
server_name *.example.com;
```

Dadurch antwortet der Dienst auf:

* `example.com`
* `www.example.com`
* `api.example.com`

Dies ist ein minimales, rein konfigurationsbasiertes Plugin:

* keine Jobs
* kein Lua
* keine UI

---

### Wie es funktioniert

Das Plugin leitet den Wildcard-Hostnamen aus dem **ersten Wert** in `SERVER_NAME` ab und fügt während der Konfigurationsgenerierung einen normalen NGINX-Wildcard-Servernamen ein.

Es verändert die Request-Verarbeitung über das Hostname-Matching hinaus nicht.

!!! info "Wildcard-Hosts sind keine Wildcard-Zertifikate"
    Dieses Plugin beeinflusst nur das **HTTP-Routing**. Es legt fest, welche Hostnamen der Dienst in NGINX akzeptiert.

    Es stellt **kein** Wildcard-TLS-Zertifikat bereit.

    Um `*.example.com` per HTTPS bereitzustellen, benötigen Sie weiterhin ein passendes Wildcard-Zertifikat, typischerweise mit einer der folgenden Optionen:

    - `USE_LETS_ENCRYPT_WILDCARD=yes` mit dem integrierten Let's Encrypt Plugin
    - `ACME_WILDCARD=yes` mit dem [ACME PRO](#acme)-Plugin unter Verwendung einer DNS-01-Challenge

---

### Funktionen

* **Einfache Aktivierung**: Aktivieren Sie Wildcard-Routing mit `USE_WILDCARD=yes`
* **Automatische Ableitung**: Der Wildcard-Host wird aus dem ersten Eintrag in `SERVER_NAME` gebildet
* **Native NGINX-Semantik**: Das Matching folgt dem Standardverhalten von `server_name`
* **Multisite-fähig**: Jeder Dienst kann Wildcard-Routing unabhängig aktivieren oder deaktivieren

---

### Konfiguration

| Einstellung    | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                                      |
| -------------- | ------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`         | multisite | nein     | Aktiviert einen Wildcard-`server_name` für den Dienst, indem `*.domain` für den ersten Eintrag in `SERVER_NAME` hinzugefügt wird. |

---

### Schnellstart

1. Platzieren Sie die Domain, die als Wildcard verwendet werden soll, **an erster Stelle** in `SERVER_NAME`
2. Setzen Sie `USE_WILDCARD=yes`
3. Lassen Sie den Wildcard-DNS-Eintrag auf BunkerWeb zeigen, üblicherweise über einen Wildcard-`A`- oder `AAAA`-Record
4. Wenn Sie HTTPS benötigen, stellen Sie separat ein Wildcard-Zertifikat bereit
5. Laden Sie BunkerWeb neu oder starten Sie es neu

---

### Beispiele

#### Single-site

```yaml
SERVER_NAME: "example.com"
USE_WILDCARD: "yes"
```

Dieser Dienst antwortet auf:

* `example.com`
* `www.example.com`
* `api.example.com`
* jeden anderen `*.example.com`-Hostnamen, der zu BunkerWeb aufgelöst wird

#### Multisite

```yaml
MULTISITE: "yes"
SERVER_NAME: "app.example.com docs.example.org"

# Nur app.example.com erhält Wildcard-Routing
app.example.com_USE_WILDCARD: "yes"
```

In diesem Setup gilt:

* `app.example.com` und `*.app.example.com` gehen an den ersten Dienst
* `docs.example.org` behält ausschließlich exaktes Hostname-Matching

---

### Wichtiges Verhalten

!!! warning "Nur die erste Domain wird als Wildcard behandelt"
    Wenn `SERVER_NAME` so gesetzt ist:

    ```yaml
    SERVER_NAME: "example.com example.org"
    ```

    wird nur `*.example.com` hinzugefügt.

    Platzieren Sie die Domain, die als Wildcard verwendet werden soll, an erster Stelle.

!!! note "Vorhandene Wildcard-Einträge bleiben erhalten"
    Wenn die erste Domain bereits mit `*.` beginnt, zum Beispiel:

    ```yaml
    SERVER_NAME: "*.example.com"
    ```

    erzeugt das Plugin nichts.

!!! note "Wildcard-Matching gilt nur für eine Ebene"
    `*.example.com` passt zu `foo.example.com`, aber nicht zu `a.b.example.com`.

    Für tiefere Subdomains verwenden Sie einen expliziten `SERVER_NAME`-Eintrag oder einen separaten Dienst.

!!! note "Exakte Treffer haben Vorrang"
    Wenn ein anderer Dienst `foo.example.com` explizit definiert, leitet NGINX diesen Hostnamen zuerst an den exakten Treffer weiter.

---

### Empfohlen mit Let's Encrypt Wildcard-Zertifikaten

Wenn Sie dieses Plugin zusammen mit `USE_LETS_ENCRYPT_WILDCARD=yes` verwenden, nutzen Sie dieses Muster:

```yaml
SERVER_NAME: "<root_domain> <any_app>.<root_domain>"
```

Die **Root-Domain muss an erster Stelle stehen**.

Beispiel:

```yaml
SERVER_NAME: "example.com app.example.com"
USE_WILDCARD: "yes"
AUTO_LETS_ENCRYPT: "yes"
EMAIL_LETS_ENCRYPT: "admin@example.com"
LETS_ENCRYPT_CHALLENGE: "dns"
LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
USE_LETS_ENCRYPT_WILDCARD: "yes"
```

!!! tip "Warum dieses Muster wichtig ist"
    - **Nur der erste `SERVER_NAME`-Eintrag wird als Wildcard behandelt**

    Wenn `example.com` zuerst steht, erzeugt das Plugin `*.example.com`.

    Wenn `app.example.com` zuerst steht, erzeugt es `*.app.example.com`, was in der Regel die falsche Wildcard-Ebene ist.

    - **Der zweite Eintrag hilft Let's Encrypt, die korrekte Basisdomain zu erkennen**
      Mit nur einer Apex-Domain kann die Erkennung von Wildcard-Zertifikaten bei manchen Public-Suffix-Domains wie `example.co.uk` fehlschlagen.

    - **Der zweite Hostname benötigt kein echtes Backend**
      Verwenden Sie einen beliebigen stabilen Wert wie `app.example.com` oder `www.example.com`.

#### Multisite mit Let's Encrypt Wildcard

```yaml
MULTISITE: "yes"
SERVER_NAME: "example.com app.example.com"
example.com_USE_WILDCARD: "yes"
example.com_USE_LETS_ENCRYPT_WILDCARD: "yes"
example.com_LETS_ENCRYPT_CHALLENGE: "dns"
example.com_LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
example.com_LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token YOUR_API_TOKEN"
```

---

### Nutzungstipps

* **Planen Sie TLS separat**
  Wildcard-Routing allein reicht für HTTPS nicht aus. Sie benötigen weiterhin Zertifikatsabdeckung für Subdomains.

* **Halten Sie die Reihenfolge von `SERVER_NAME` stabil**
  Eine geänderte Reihenfolge bestimmt, welche Domain zum Wildcard-Ziel wird.

* **Funktioniert gut mit `REVERSE_PROXY_HOST`**
  Das ist nützlich, wenn viele Subdomains über ein gemeinsames Upstream wie einen Tenant-Router geleitet werden.

* **Seien Sie vorsichtig bei überlappenden Diensten**
  NGINX bevorzugt immer den spezifischsten `server_name`-Treffer.
