# Aufrüsten

## Upgrade von 1.6.X

### Wiederholungsschutz der Zwei-Faktor-Authentifizierung

Aktualisieren Sie alle Web-UI-Replikate gemeinsam: Der Wiederholungsschutz für Zwei-Faktor-Codes wird jetzt in der gemeinsamen Datenbank gespeichert und gilt nur für Replikate, die diese Version ausführen. Während der Migration kann ein bereits angezeigter Authentifizierungscode bis zu 33 Sekunden lang abgelehnt werden; verwenden Sie danach einen neueren Code. Halten Sie die vorhandenen TOTP-Verschlüsselungsschlüssel für jedes UI-Replikat verfügbar, wie unter [Fehlerbehebung der Web-UI](troubleshooting.md#web-ui) beschrieben. Der Wiederholungszähler ersetzt diese Schlüssel nicht. Solange die Datenbank schreibgeschützt ist, werden Codes ohne Wiederholungsschutz akzeptiert, bis sie wieder beschreibbar ist.

### Benutzerfeld des Standard-Access-Logs

Das Standard-`LOG_FORMAT` gibt jetzt `$bw_log_user` aus, wo bisher `$remote_user` stand. Die Zeile behält dieselben Felder, aber der Wert ändert sich: Ein von einem Login-Plugin gesetzter Name (Basic-Authentifizierung, PRO-Login-Plugins) erscheint jetzt, und ein im Header `Authorization: Basic` gesendeter Name, der etwas anderes als Buchstaben, Ziffern und `. @ + _ % -` enthält oder länger als 256 Zeichen ist, wird als `-` statt als Rohtext ausgegeben. Ein eigenes `LOG_FORMAT` bleibt unverändert. Namen von PRO-Logins landen jetzt in Ihren Access-Logs, in Syslog und in SIEM-Pipelines. Siehe [Access- und Error-Logs](advanced.md#access-and-error-logs).

### Änderungen mit möglichen Auswirkungen beim Upgrade auf 1.6.21

- Jede API-Anfrage mit HTTP-Basic-Zugangsdaten zählt sowohl für das Limit der jeweiligen Route als auch für `API_RATE_LIMIT_AUTH` (Standardwert `10r/m`). Dieses zweite Limit gilt pro Client über alle Routen hinweg. Wenn Ihre Skripte bei jedem Aufruf Basic-Authentifizierung verwenden, erhöhen Sie `API_RATE_LIMIT_AUTH` oder rufen Sie einmal `POST /auth` auf und verwenden Sie das zurückgegebene [Biscuit-Token](api.md#authentifizierung-und-autorisierung) bei weiteren Aufrufen als Bearer-Token.
- Wie die API ersetzt die Web-UI beim Start ihre Schlüsseldateien durch das über Umgebungsvariablen oder Docker-Secrets bereitgestellte Schlüsselpaar `BISCUIT_PUBLIC_KEY` und `BISCUIT_PRIVATE_KEY`. Die Web-UI startet nicht, wenn nur ein Schlüssel gesetzt ist, ein Schlüssel ein ungültiges Format hat oder die Schlüssel nicht zusammenpassen. Lassen Sie beide Variablen ungesetzt, um vorhandene gültige Schlüsseldateien weiterzuverwenden.
- **ModSecurity 3.0.19 und ModSecurity-nginx 1.0.6** (Sicherheitsversionen der Ursprungsprojekte): XML mit interner `DOCTYPE`-Teilmenge, anderer Version als `1.0` oder nicht ASCII-kompatibler Kodierung sowie mehrdeutige Multipart-Bodys (Boundary ohne Anführungszeichen mit `=`, `:` oder `/`, verschachtelter Multipart-Teil wie eine `.mht`-Datei, `;` nach dem Dateinamen) werden jetzt mit 400 abgelehnt. Eine eigene `error_page` auf eine benannte Location ohne `modsecurity off;` wird bei einer abgelehnten Anfrage durch die Seite von NGINX ersetzt, außer die Location antwortet mit `return` oder einer Weiterleitung. Ergänzen Sie `modsecurity off;` in dieser Location nur, wenn sie die Seite selbst ausliefert: Mit `proxy_pass` würden abgelehnte Anfragen das Backend erreichen. Eigene Regeln sehen `SERVER_NAME` kleingeschrieben und `FILES_TMPNAMES` nach Feldnamen. Testen Sie nach dem Upgrade Uploads und XML-Clients.
    - `Range` wird bei statischen und zwischengespeicherten Antworten ignoriert (Ausnahme pro Pfad: siehe [ModSecurity](features.md#modsecurity)). In eigenen Regeln gilt eine Regex-Ausnahme nur noch für ihre eigene Sammlung, und Regeln der Phase 2 laufen auch mit `SecRequestBodyAccess Off`.
    - Ein externes `@inspectFile`-Prüfprogramm, das kein Urteil liefert (es startet nicht, seine Ausgabe ist nicht lesbar oder es gibt nichts aus), gilt jetzt als Treffer: Eine `deny`-Regel blockiert die Anfrage.
    - Mit `SecParseXmlIntoArgs` werden XML-Attribute jetzt zu Argumenten, und ein Body, der eine benannte Entität aus einer externen DTD verwendet (etwa `&nbsp;` in XHTML), wird mit 400 abgelehnt.
    - Unter den Direktiven `modsecurity_rules` und `modsecurity_rules_file` eines Blocks gewinnt jetzt das spätere `SecRuleEngine`, `SecDefaultAction` oder Limit. Bisher galten das erste `SecRuleEngine` und das erste Limit. Prüfen Sie Ihre eigenen Direktiven:
        - In einer benutzerdefinierten Konfiguration vom Typ `server-http` wird Ihre Direktive vor den Regeln von BunkerWeb gelesen. Ein `modsecurity_rules 'SecRuleEngine Off';` dort schaltet die Prüfung nicht mehr ab: Anfragen, die dort durchkamen, können jetzt blockiert werden. Setzen Sie `SecRuleEngine Off` stattdessen in eine benutzerdefinierte Konfiguration vom Typ `modsec`.
        - In einer benutzerdefinierten Konfiguration vom Typ `http` mit dem globalen CRS wird Ihre Direktive nach den Regeln von BunkerWeb gelesen. Ein `modsecurity_rules 'SecRuleEngine Off';` dort wurde ignoriert. Es schaltet die Prüfung jetzt auf dem Standardserver ab: Anfragen, die dort blockiert wurden, kommen durch.
- **OWASP CRS 4.32.0** erwartet jeden Eintrag von `tx.allowed_methods` und `tx.allowed_http_versions` zwischen senkrechten Strichen (`|GET| |POST|`). BunkerWeb schreibt die Methodenliste aus `ALLOWED_METHODS`, betroffen sind also nur Ihre eigenen benutzerdefinierten Konfigurationen vom Typ `modsec-crs` und `crs-plugins-before`. Eine durch Leerzeichen getrennte Liste wird weiterhin gelesen, Sie müssen Ihre Liste also nicht umschreiben. Solange die Komponenten unterschiedliche Versionen haben, werden Anfragen weiterhin mit der Konfiguration geprüft, die BunkerWeb vor dem Upgrade erzeugt hat. Wenn Sie eigene ModSecurity-Konfigurationen haben, aktualisieren Sie den Scheduler und die Instanzen gemeinsam. CRS-Version 3 behält das alte Format.
    - `ALLOWED_METHODS` hat jetzt Vorrang vor einem eigenen `tx.allowed_methods`, auch mit `USE_MODSECURITY_GLOBAL_CRS=yes`, wie bisher schon pro Dienst. Löschen Sie Ihre Einstellung und verwenden Sie `ALLOWED_METHODS`. Die Regel von BunkerWeb hat jetzt die ID `9800400`, ein vorhandenes `SecRuleRemoveById 900200` wirkt also nicht mehr darauf.
    - Wenn Sie Regel `942190` wegen eines Fehlalarms ausgeschlossen haben, schließen Sie auch `942570` aus: Ein Teil ihrer Prüfungen wurde dorthin verschoben.
    - Neu blockiert: URLs, die auf `.lock` enden (Regel `920440`), ein User-Agent, der genau `useragent` lautet (`913100`), eine Antwort mit der PHP-Meldung `Session object destruction failed` (`953100`), ein Pfad mit einem Unicode-Zeilenendezeichen (`921290`) und die von `phpinfo()` erzeugte Seite (`953130`). Um eine `.lock`-Datei auszuliefern, fügen Sie diese benutzerdefinierte Konfiguration vom Typ `modsec-crs` hinzu (`yarn.lock` und `composer.lock` wurden bereits von der Regel `930130` abgelehnt, die diese Konfiguration nicht entfernt):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

- **PRO-SAML mit Redis-Sitzungen:** Eine Anmeldung, die während des Upgrades läuft, schlägt einmal fehl und muss neu gestartet werden.

### Änderungen mit möglichen Auswirkungen beim Upgrade auf 1.6.19

Prüfen Sie vor einem Upgrade von 1.6.18 oder älter folgende Punkte:

- **Biscuit-Schlüssel der API:** `BISCUIT_PRIVATE_KEY` und `BISCUIT_PUBLIC_KEY` ersetzen die gespeicherten Schlüsseldateien. Weichen die gesetzten Werte von den Dateien ab, werden vor dem Upgrade ausgestellte Token ungültig. Siehe [Authentifizierung und Autorisierung](api.md#authentifizierung-und-autorisierung).
- **ACL-Startdatei der API:** Ein Eintrag mit `false` entzieht die Berechtigung. `"admin": false` entfernt den Administratorstatus. Werte, die keine JSON-Booleschen Werte sind, werden mit einer Warnung ignoriert. In 1.6.18 galt `"admin": "false"` als wahr. Prüfen Sie die Datei und die gespeicherten Rechte. Siehe [Berechtigungen und ACL](api.md#berechtigungen-und-acl).
- **mTLS und HTTP:** Anfragen, die mTLS schützen soll, werden auf HTTPS umgeleitet. Mit `MTLS_HTTP_POLICY=allow` stellen Sie das frühere Verhalten wieder her. Siehe [Mutual TLS](features.md#mutual-tls).
- **mTLS und Whitelist:** Auch Clients auf der Whitelist brauchen ein Clientzertifikat, wenn mTLS eines verlangt. Mit `PLUGINS_ORDER_ACCESS=ssl whitelist mtls` stellen Sie die frühere Reihenfolge wieder her. Die Reihenfolge betrifft nur die Pfadprüfung in Lua; sie hebt das von NGINX serverweit verlangte Clientzertifikat nicht auf. Siehe [Mutual TLS](features.md#mutual-tls).
- **Web-UI und Redis mit TLS:** Die Web-UI berücksichtigt `REDIS_SSL_VERIFY` (Standard: `no`) jetzt für alle TLS-Verbindungen zu Redis. Soll die Zertifikatsprüfung aktiv bleiben, setzen Sie vor dem Upgrade `REDIS_SSL_VERIFY=yes` und stellen Sie sicher, dass die Web-UI der ausstellenden Zertifizierungsstelle vertraut. Siehe [Redis](features.md#redis).

### Vorgehensweise

=== "Docker"

    === "Einfaches Upgrade mit dem Installationsskript"

        Dasselbe Skript, das Docker-Installationen erstellt, führt auch das Upgrade
        eines von ihm erzeugten Stacks durch. Führen Sie es in dem Verzeichnis aus,
        das Ihre `docker-compose.yml` und `.env` enthält (oder geben Sie es mit
        `--compose-dir` an):

        ```bash
        # Skript und Prüfsumme herunterladen
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

        # Prüfsumme überprüfen
        sha256sum -c install-bunkerweb.sh.sha256

        # Bei erfolgreicher Prüfung das Skript ausführen
        chmod +x install-bunkerweb.sh
        sudo ./install-bunkerweb.sh --docker --compose-dir /path/to/your/stack
        ```

        !!! danger "Sicherheitshinweis"
            **Überprüfen Sie immer die Integrität des Installationsskripts, bevor Sie es ausführen.**

            Laden Sie die Prüfsummendatei herunter und bestätigen Sie mit einem Werkzeug wie `sha256sum`, dass das Skript nicht verändert oder manipuliert wurde.

            Schlägt die Überprüfung fehl, **führen Sie das Skript nicht aus** — es könnte unsicher sein.

        !!! warning "Nur für Stacks, die dieses Skript erstellt hat"
            Der Upgrade-Pfad erkennt einen Stack an der Kopfzeile
            `generated by install-bunkerweb.sh` in seiner `.env`-Datei. Eine von Hand
            geschriebene `docker-compose.yml`, ein All-In-One-Container oder eine
            Swarm-/Kubernetes-Bereitstellung wird vom Skript nicht aktualisiert —
            verwenden Sie dafür den Reiter **Manuell**.

        * **Funktionsweise**:

            1. Erkennung
                * Liest den Installationstyp (full, manager, worker, scheduler, ui, api) aus der `.env` zurück, sodass Sie Ihre Topologie nie erneut angeben müssen.
                * Übernimmt Geheimnisse, Host-Ports, Worker-Liste und Compose-Projektnamen aus der `.env`. Ein Upgrade kann so weder das Datenbankpasswort rotieren noch gespeicherte 2FA-Geheimnisse ungültig machen oder Ihre veröffentlichten Ports verschieben. Wird ein Schlüssel mehrfach gesetzt, gilt die letzte Zuweisung; ein optionales `export` wird akzeptiert, und explizite Kommandozeilenwerte haben weiterhin Vorrang. Anführungszeichen, Variablenersetzung, Escapes und andere nicht unterstützte dotenv-Syntax werden abgewiesen, bevor die Datei neu geschrieben wird; verwenden Sie für solche Dateien den manuellen Upgrade-Weg.
                * Behält die Datenbank-Engine bei, mit der der Stack installiert wurde (ein Stack, der vor der Auswahl über `--database` erstellt wurde, gilt als MariaDB). Die Anforderung einer anderen Engine mit `--database` beendet das Skript, bevor es etwas ändert, weil die Daten nicht migriert werden.
                * Liest die tatsächlich laufende Version aus dem Container statt dem Image-Tag zu vertrauen. So werden ein gleitender Tag ([alle Tags](integrations.md#docker-image-tags): `latest`, `testing`, `1.6`, das neueste 1.6.x-Release, das auf 1.6 bleibt, wenn 1.7 erscheint, oder `1.6-edge`, der neueste 1.6.x-Release-Candidate oder das neueste 1.6.x-Release) und ein zuvor abgebrochenes Upgrade zuverlässig erkannt.
            2. Upgrade-Entscheidung
                * Gleiche Version läuft bereits: Der Status wird ausgegeben und das Skript beendet sich.
                * Ältere Zielversion: **Abbruch**. BunkerWeb besitzt keine Downgrade-Migration; der Scheduler würde nicht starten und in einer Neustartschleife enden. Siehe [Rollback](#rollback) für den unterstützten Weg zurück.
                * Sonst: Rückfrage zur Bestätigung (oder direkter Ablauf mit `-y`).
            3. Sicherung vor dem Upgrade
                * Führt `bwcli plugin backup save` im Scheduler-Container aus und kopiert das Archiv auf den Host.
                * Ziel: `--backup-dir` oder ein erzeugter Pfad wie `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Bricht das Upgrade ab, wenn die Sicherung fehlschlägt — es sei denn, Sie übergeben `--no-auto-backup`.
                * Entfällt bei `worker`-, `ui`- und `api`-Stacks, die keine eigene Datenbank besitzen.
            4. Dateiaktualisierung
                * Die `.env` wird mit dem neuen Image-Tag neu geschrieben; von Hand ergänzte Einträge werden übernommen.
                * Die `docker-compose.yml` wird nur neu erzeugt, wenn sie noch dem entspricht, was das Skript geschrieben hat — lokale Änderungen bleiben also erhalten. Mit `--overwrite-compose` wird eine reguläre Datei trotzdem neu erzeugt. Symbolisch verlinkte Compose-Dateien bleiben immer erhalten. Eine Kopie `.bak.<Zeitstempel>` wird in beiden Fällen angelegt.
            5. Anwenden und Überprüfen
                * `docker compose pull`, danach `docker compose up -d` — nur Container mit geändertem Image werden neu erstellt, die Ausfallzeit ist also kürzer als bei einem vollständigen `down`/`up`.
                * Schlägt ein Schritt vor der Neuerstellung fehl, werden sowohl die vorherige `.env` als auch die `docker-compose.yml` wiederhergestellt. Sobald die Neuerstellung begonnen hat, setzt das Skript die Binaries nicht automatisch zurück, weil sich das Datenbankschema bereits geändert haben kann.
                * Anschließend prüft das Skript die erwarteten Image-IDs, den Gesundheitszustand der Container und Änderungen der Neustartzähler. Es verlangt zwei gesunde Beobachtungen im Abstand von mindestens zehn Sekunden, bevor es Erfolg meldet; frühere Neustarts eines weiterverwendeten Containers lassen ein Upgrade für sich allein nicht fehlschlagen.
                * Werden die Dienste innerhalb der Wartezeit nicht als gesund bestätigt, läuft der Stack weiter, nichts wird zurückgesetzt, und das Skript beendet sich mit Status 2, statt ein fehlgeschlagenes Upgrade zu melden; mit `--docker-wait-timeout N` geben Sie einem langsamen ersten Start mehr Zeit.

        * **Nützliche Optionen**:

            | Option                  | Wirkung                                                                                           |
            | ----------------------- | ------------------------------------------------------------------------------------------------- |
            | `--compose-dir PATH`    | Verzeichnis des Stacks (Standard: aktuelles Verzeichnis)                                          |
            | `-v, --version VERSION` | Zielversion; der Image-Tag wird daraus abgeleitet                                                 |
            | `--image-tag TAG`       | Ziel-Image-Tag direkt angeben, statt ihn abzuleiten                                               |
            | `--backup-dir PATH`     | Ablageort der Sicherung vor dem Upgrade                                                           |
            | `--no-auto-backup`      | Automatische Sicherung überspringen (die manuelle Sicherung liegt dann bei Ihnen)                 |
            | `--overwrite-compose`   | `docker-compose.yml` auch dann neu erzeugen, wenn sie lokal bearbeitet wurde                      |
            | `--force-type-change`   | Topologiewechsel des Stacks zulassen (destruktiv)                                                 |
            | `--no-pull`             | Images vor dem Neuerstellen nicht herunterladen                                                   |
            | `--docker-wait-timeout N` | Wartezeit in Sekunden, bis der Stack gesund ist (Standard: 600)                                |
            | `-y, --yes`             | Unbeaufsichtigter Lauf; per Pipe gestartete Aufrufe ohne diese Option brechen mit einem Fehler ab |

    === "Manuell"

        1. **Sichern Sie die Datenbank**:

            - Bevor Sie mit dem Datenbank-Upgrade fortfahren, stellen Sie sicher, dass Sie eine vollständige Sicherung des aktuellen Zustands der Datenbank durchführen.
            - Verwenden Sie geeignete Werkzeuge, um die gesamte Datenbank zu sichern, einschließlich Daten, Schemata und Konfigurationen.

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/pfad/zum/sicherungsverzeichnis <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/pfad/zum/sicherungsverzeichnis /pfad/zum/sicherungsverzeichnis
            ```

        2. **Aktualisieren Sie BunkerWeb**:
            - Aktualisieren Sie BunkerWeb auf die neueste Version.
                1. **Aktualisieren Sie die Docker Compose-Datei**: Aktualisieren Sie die Docker Compose-Datei, um die neue Version des BunkerWeb-Images zu verwenden.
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

                2. **Starten Sie die Container neu**: Starten Sie die Container neu, um die Änderungen zu übernehmen.
                    ```bash
                    docker compose down
                    docker compose up -d
                    ```

        3. **Überprüfen Sie die Protokolle**: Überprüfen Sie die Protokolle des Scheduler-Dienstes, um sicherzustellen, dass die Migration erfolgreich war.

            ```bash
            docker compose logs <scheduler_container>
            ```

        4. **Überprüfen Sie die Datenbank**: Überprüfen Sie, ob das Datenbank-Upgrade erfolgreich war, indem Sie die Daten und Konfigurationen im neuen Datenbankcontainer überprüfen.

=== "All-in-one"

    Das [All-In-One-Image](integrations.md#all-in-one-aio-image) bündelt BunkerWeb, den Scheduler, die Weboberfläche und optional API, Redis und CrowdSec in einem **einzigen Container**, der standardmäßig `bunkerweb-aio` heißt. Der gesamte persistente Zustand — SQLite-Datenbank, Cache, benutzerdefinierte Konfigurationen, Plugins, Sicherungen und Redis-/CrowdSec-Daten — liegt im Volume `/data`; beim Upgrade wird daher der Container ersetzt, während dieses Volume erhalten bleibt.

    1. **Voraussetzungen**:

        - Notieren Sie den aktuell verwendeten Image-Tag und den Namen des `/data`-Volumes (oder Bind-Mounts), damit Sie nach dem Upgrade exakt dasselbe wiederverwenden.

        !!! warning "Volume `/data` beibehalten"
            **Entfernen Sie das Volume `/data` während eines Upgrades niemals.** Es enthält die Datenbank, den eingebetteten Redis- und CrowdSec-Zustand, Ihre benutzerdefinierten Konfigurationen und Ihre Sicherungen. Den Container zu ersetzen ist sicher; das Volume zu löschen nicht.

        !!! tip "Externe Datenbanken"
            Wenn Sie AIO mit einer externen Datenbank betreiben (`DATABASE_URI` zeigt auf MySQL/MariaDB/PostgreSQL), wird die SQLite-Datei unter `/data` nicht verwendet — sichern Sie diese externe Datenbank ebenfalls mit Ihren üblichen Werkzeugen.

    2. **Sichern Sie die Datenbank**:

        - Bevor Sie mit dem Datenbank-Upgrade fortfahren, stellen Sie sicher, dass Sie eine vollständige Sicherung des aktuellen Zustands der Datenbank durchführen. Der Scheduler läuft im Container `bunkerweb-aio`, daher wird der Sicherungsbefehl dort direkt ausgeführt.

        ```bash
        docker exec -it -e BACKUP_DIRECTORY=/path/to/backup/directory bunkerweb-aio bwcli plugin backup save
        ```

        ```bash
        docker cp bunkerweb-aio:/path/to/backup/directory /path/to/backup/directory
        ```

    3. **Aktualisieren Sie BunkerWeb**:

        === "docker run"

            3. **Stoppen und entfernen Sie den aktuellen Container** (das `/data`-Volume bleibt erhalten):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Laden Sie das neue Image herunter**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                ```

            5. **Erstellen Sie den Container neu** mit denselben Optionen und verwenden Sie dasselbe `/data`-Volume, dieselben Ports und dieselben Umgebungsvariablen wie zuvor:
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

            6. **Aktualisieren Sie die Docker Compose-Datei**: Aktualisieren Sie die Docker Compose-Datei, um die neue Version des All-In-One-Images zu verwenden.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.6.21-rc1
                        ...
                ```

            7. **Starten Sie den Container neu**: Starten Sie den Container neu, um die Änderungen zu übernehmen. Das `/data`-Volume wird automatisch wieder angehängt.
                ```bash
                docker compose down
                docker compose up -d
                ```

    4. **Überprüfen Sie die Protokolle**: Überprüfen Sie die Container-Protokolle, um sicherzustellen, dass die vom eingebetteten Scheduler ausgeführte Migration erfolgreich war.

        ```bash
        docker logs bunkerweb-aio
        ```

    5. **Überprüfen Sie das Upgrade**:
        - Bestätigen Sie, dass der Container läuft und gesund ist:
            ```bash
            docker ps --filter name=bunkerweb-aio
            ```
            Die Spalte `STATUS` sollte `(healthy)` anzeigen, sobald die Startprüfungen abgeschlossen sind.
        - Bestätigen Sie die laufende Version:
            ```bash
            docker exec bunkerweb-aio cat /usr/share/bunkerweb/VERSION
            ```
            Die Version kann auch in der Weboberfläche unter *Support* geprüft werden.
        - Prüfen Sie in der Weboberfläche, dass Ihre Dienste, Einstellungen und benutzerdefinierten Konfigurationen intakt sind und Ihre Sites weiterhin über HTTP/HTTPS ausgeliefert werden.

=== "Linux"

    === "Einfaches Upgrade mit dem Installationsskript"

        * **Schnellstart**:

            Um zu beginnen, laden Sie das Installationsskript und seine Prüfsumme herunter und überprüfen Sie dann die Integrität des Skripts, bevor Sie es ausführen.

            ```bash
            # Download the script and its checksum
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/v1.6.21-rc1/install-bunkerweb.sh.sha256

            # Verify the checksum
            sha256sum -c install-bunkerweb.sh.sha256

            # Nach erfolgreicher Prüfung das Skript ausführen
            chmod +x install-bunkerweb.sh
            sudo ./install-bunkerweb.sh
            ```

            !!! danger "Sicherheitshinweis"
                **Überprüfen Sie immer die Integrität des Installationsskripts, bevor Sie es ausführen.**

                Laden Sie die Prüfsummendatei herunter und verwenden Sie ein Werkzeug wie `sha256sum`, um zu bestätigen, dass das Skript nicht verändert oder manipuliert wurde.

                Wenn die Überprüfung der Prüfsumme fehlschlägt, **führen Sie das Skript nicht aus** – es könnte unsicher sein.

        !!! tip "Interaktive Upgrade-Oberfläche"
            Der Upgrade-Ablauf verwendet dieselbe TUI wie Neuinstallationen: Inline-Eingabeaufforderungen mit [gum](https://github.com/charmbracelet/gum), mit Rückfall auf `whiptail`-Dialogboxen und schließlich auf Klartext-Eingaben, falls gum nicht bezogen werden kann. Das `gum`-Binary wird aus der offiziellen [GitHub-Release](https://github.com/charmbracelet/gum/releases) heruntergeladen (SHA256-gepinnt, cosign-verifiziert, wenn cosign installiert ist) und aus einem Temp-Verzeichnis ausgeführt, das beim Beenden entfernt wird — es wird kein Systempaket installiert und keine apt/dnf-Quelle hinzugefügt. Übergeben Sie `--no-tui` (oder setzen Sie `BW_INSTALL_TUI=no`), um alle TUI-Ebenen zu überspringen, oder `--tui`, um eine funktionierende TUI zu erzwingen. Für vollständig unbeaufsichtigte Upgrades übergeben Sie `-y` / `--yes` mit den entsprechenden Flags – Pipe-Aufrufe (`curl … | bash`) brechen mit einer klaren Fehlermeldung ab, statt jede Vorgabe stillschweigend zu übernehmen. **Air-gapped-Upgrades**: kombinieren Sie `--no-tui --yes`, damit für die TUI-Schicht kein Netzwerkaufruf ausgeführt wird.

        * **Wie es funktioniert**:

            Das gleiche vielseitige Installationsskript, das für Neuinstallationen verwendet wird, kann auch ein In-Place-Upgrade durchführen. Wenn es eine bestehende Installation und eine andere Zielversion erkennt, wechselt es in den Upgrade-Modus und wendet den folgenden Arbeitsablauf an:

            1. Erkennung & Validierung
                * Erkennt Betriebssystem / Version und bestätigt die Unterstützungsmatrix.
                * Liest die aktuell installierte BunkerWeb-Version aus `/usr/share/bunkerweb/VERSION`.
            2. Entscheidung über das Upgrade
                * Ist die Zielversion bereits installiert, endet das Skript ohne Änderungen. Im interaktiven Modus können Sie den Status anzeigen.
                * Eine ältere Zielversion wird abgelehnt, bevor Pakete, Sperren oder Dienste geändert werden, da die Datenbank nicht zurückgesetzt wird. Stellen Sie für eine Rückkehr eine Sicherung wie im Abschnitt Rollback beschrieben wieder her.
                * Bei einer neueren Zielversion beginnt das Upgrade.
            3. Paketprüfung
                * Ermittelt die benötigten Versionen von BunkerWeb und NGINX für das Zielpaket.
                * Sichert die Sperren von `apt-mark hold` bzw. `dnf versionlock` für `bunkerweb` und `nginx` und entfernt sie für die Installation der Zielversionen.
                * Prüft durch einen reinen Download beider Pakete deren Verfügbarkeit. Fehlt ein Paket oder lässt es sich nicht auflösen, bricht das Upgrade ab, bevor Dienste gestoppt werden.
            4. (Optional) Automatisches Pre-Upgrade-Backup
                * Wenn `bwcli` und der Scheduler verfügbar sind und die automatische Sicherung aktiviert ist, wird eine Sicherung über das integrierte Backup-Plugin erstellt.
                * Ziel: entweder das von Ihnen mit `--backup-dir` angegebene Verzeichnis oder ein generierter Pfad wie `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Sie können dies mit `--no-auto-backup` deaktivieren (die manuelle Sicherung liegt dann in Ihrer Verantwortung).
                * Schlägt der Sicherungsbefehl fehl, bricht das Skript ab, bevor es Pakete ersetzt. Bei einem interaktiven Lauf können Sie wählen, ohne Sicherung fortzufahren. Wird `bwcli` nicht gefunden oder lässt sich das Sicherungsverzeichnis nicht anlegen, gibt das Skript eine Warnung aus, überspringt die Sicherung und setzt das Upgrade fort.
            5. Dienste anhalten
                * Stoppt für das Upgrade die laufenden Dienste `bunkerweb`, `bunkerweb-api`, `bunkerweb-ui` und `bunkerweb-scheduler`, wie beim manuellen Verfahren.
            6. Upgrade ausführen
                * Installiert das neue BunkerWeb-Paket und die benötigte NGINX-Version, auch wenn NGINX zuvor gesperrt war.
                * Setzt die Paketsperren erneut, um die aktualisierten Versionen zu fixieren.
                * Startet die vor dem Upgrade laufenden Dienste erneut.
            7. Abschluss & Status
                * Zeigt den systemd-Status für Kerndienste und die nächsten Schritte an.
                * Der Anwendungscode und die verwalteten Dateien werden ersetzt. Ihre Konfigurationsdateien bleiben erhalten, und der Scheduler migriert das Datenbankschema auf die neue Version, sobald er startet.

            Wichtige Verhaltensweisen / Hinweise:

            * Das Skript ändert Ihre `/etc/bunkerweb/variables.env` nicht, aber der Scheduler führt beim Start mit der neuen Version die Datenbankmigration aus (`alembic upgrade head`), und das Schema wird nie zurückgesetzt.
            * Ein Rollback setzt eine geprüfte Sicherung vor dem Upgrade voraus. Wurde die automatische Sicherung übersprungen, ist sie fehlgeschlagen oder war sie deaktiviert, erstellen und prüfen Sie vor dem Upgrade eine manuelle Sicherung und stellen Sie sie mit dem Rollback-Abschnitt unten wieder her.
            * Schlägt die Paketinstallation fehl, startet das Skript die zuvor gestoppten Dienste neu und stellt die ursprünglichen Paketsperren wieder her, sofern es den Paketzustand prüfen kann. Andernfalls belässt es den Zustand und gibt die Befehle zur Wiederherstellung aus.
            * Protokolle zur Fehlerbehebung bleiben in `/var/log/bunkerweb/`.

        * **Verhaltensweisen je nach Installationsmodus**:

            - Das Upgrade behält Ihren Installationstyp bei. Es liest die Markierung `/usr/share/bunkerweb/INSTALL_TYPE` und leitet den Typ auf älteren Hosts ohne diese Datei aus den systemd-Units ab. Mit `--full`, `--manager`, `--worker`, `--scheduler-only`, `--ui-only` oder `--api-only` wählen Sie den Typ ausdrücklich aus. Weicht er vom erkannten Typ ab, ist `--force-type-change` erforderlich.
            - Der Installer prüft die Argumente, bevor er ein Upgrade erkennt. Wenn Sie im nicht interaktiven Modus `--worker` angeben, ist beispielsweise `--manager-ip` erforderlich. Beim Upgrade überspringt der Installer die Konfiguration für Neuinstallationen und startet die zuvor aktiven Dienste wieder.

            Zusammenfassung des Rollbacks:

            * Verwenden Sie das generierte Sicherungsverzeichnis (oder Ihre manuelle Sicherung) + die Schritte im Rollback-Abschnitt, um die DB wiederherzustellen, installieren Sie dann die vorherige Image-/Paketversion neu und sperren Sie die Pakete erneut.

        * **Befehlszeilenoptionen**:

            Sie können unbeaufsichtigte Upgrades mit den gleichen Flags wie bei der Installation steuern. Die relevantesten für Upgrades:

            | Option                  | Zweck                                                                                                                          |
            | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
            | `-v, --version <X.Y.Z>` | Ziel-BunkerWeb-Version, auf die aktualisiert werden soll.                                                                      |
            | `-y, --yes`             | Nicht-interaktiv (geht von Upgrade-Bestätigung aus und aktiviert die automatische Sicherung, es sei denn, `--no-auto-backup`). |
            | `--tui`                 | Erzwingt eine TUI (gum oder whiptail). Bricht ab, wenn keine installiert werden kann.                                          |
            | `--no-tui`              | Überspringt alle TUI-Ebenen und verwendet Klartext-Eingaben. Entspricht `BW_INSTALL_TUI=no`.                                   |
            | `--backup-dir <PFAD>`   | Ziel für die automatische Pre-Upgrade-Sicherung. Wird erstellt, wenn es fehlt.                                                 |
            | `--no-auto-backup`      | Überspringt die automatische Sicherung (NICHT empfohlen). Sie müssen eine manuelle Sicherung haben.                            |
            | `-q, --quiet`           | Unterdrückt die Ausgabe (mit Protokollierung / Überwachung kombinieren).                                                       |
            | `-f, --force`           | Fährt mit einer ansonsten nicht unterstützten Betriebssystemversion fort.                                                      |
            | `--dry-run`             | Zeigt die erkannte Umgebung, die beabsichtigten Aktionen an und beendet dann, ohne etwas zu ändern.                            |

            Beispiele:

            ```bash
            # Interaktiv auf 1.6.21~rc1 aktualisieren (fragt nach Sicherung)
            sudo ./install-bunkerweb.sh --version 1.6.21~rc1

            # Nicht-interaktives Upgrade mit automatischer Sicherung in ein benutzerdefiniertes Verzeichnis
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --backup-dir /var/backups/bw-2025-01 -y

            # Stilles unbeaufsichtigtes Upgrade (Protokolle unterdrückt) – verlässt sich auf die standardmäßige automatische Sicherung
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 -y -q

            # Einen Probelauf (Plan) durchführen, ohne Änderungen anzuwenden
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --dry-run

            # Upgrade unter Überspringen der automatischen Sicherung (NICHT empfohlen)
            sudo ./install-bunkerweb.sh -v 1.6.21~rc1 --no-auto-backup -y
            ```

            !!! warning "Überspringen von Sicherungen"
                Die Verwendung von `--no-auto-backup` ohne eine verifizierte manuelle Sicherung kann zu irreversiblem Datenverlust führen, wenn beim Upgrade Probleme auftreten. Halten Sie immer mindestens eine aktuelle, getestete Sicherung bereit.

    === "Manuell"

        1. **Sichern Sie die Datenbank**:

            - Bevor Sie mit dem Datenbank-Upgrade fortfahren, stellen Sie sicher, dass Sie eine vollständige Sicherung des aktuellen Zustands der Datenbank durchführen.
            - Verwenden Sie geeignete Werkzeuge, um die gesamte Datenbank zu sichern, einschließlich Daten, Schemata und Konfigurationen.

            ??? warning "Informationen für Benutzer von Red Hat Enterprise Linux (RHEL) 8.10"
                Wenn Sie **RHEL 8.10** verwenden und eine **externe Datenbank** nutzen möchten, müssen Sie das Paket `mysql-community-client` installieren, um sicherzustellen, dass der Befehl `mysqldump` verfügbar ist. Sie können das Paket mit den folgenden Befehlen installieren:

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

                    4. **Installieren Sie das PostgreSQL-Repository-Konfigurationspaket**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Installieren Sie den PostgreSQL-Client**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/pfad/zum/sicherungsverzeichnis bwcli plugin backup save
            ```

        1. **Aktualisieren Sie BunkerWeb**:
            - Aktualisieren Sie BunkerWeb auf die neueste Version.

                1. **Stoppen Sie die Dienste**:
                    ```bash
                    sudo systemctl stop bunkerweb
                    sudo systemctl stop bunkerweb-ui
                    sudo systemctl stop bunkerweb-scheduler
                    ```

                2. **Aktualisieren Sie BunkerWeb**:

                    === "Debian/Ubuntu"

                        Wenn Sie das BunkerWeb-Paket zuvor gehalten haben, heben Sie die Sperre auf:

                        Sie können eine Liste der gehaltenen Pakete mit `apt-mark showhold` anzeigen

                        ```shell
                        sudo apt-mark unhold bunkerweb nginx
                        ```

                        Dann können Sie das BunkerWeb-Paket aktualisieren:

                        ```shell
                        sudo apt update && \
                        sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                        ```

                        Um zu verhindern, dass das BunkerWeb-Paket bei der Ausführung von `apt upgrade` aktualisiert wird, können Sie den folgenden Befehl verwenden:

                        ```shell
                        sudo apt-mark hold bunkerweb nginx
                        ```

                        Weitere Details auf der Seite [Integration Linux](integrations.md#__tabbed_1_1).

                    === "Fedora/RedHat"

                        Wenn Sie das BunkerWeb-Paket zuvor gehalten haben, heben Sie die Sperre auf:

                        Sie können eine Liste der gehaltenen Pakete mit `dnf versionlock list` anzeigen

                        ```shell
                        sudo dnf versionlock delete package bunkerweb && \
                        sudo dnf versionlock delete package nginx
                        ```

                        Dann können Sie das BunkerWeb-Paket aktualisieren:

                        ```shell
                        sudo dnf makecache && \
                        sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                        ```

                        Um zu verhindern, dass das BunkerWeb-Paket bei der Ausführung von `dnf upgrade` aktualisiert wird, können Sie den folgenden Befehl verwenden:

                        ```shell
                        sudo dnf versionlock add bunkerweb && \
                        sudo dnf versionlock add nginx
                        ```

                        Weitere Details auf der Seite [Integration Linux](integrations.md#__tabbed_1_3).

                3. **Starten Sie die Dienste**:
                        ```bash
                        sudo systemctl start bunkerweb
                        sudo systemctl start bunkerweb-ui
                        sudo systemctl start bunkerweb-scheduler
                        ```
                        Oder starten Sie das System neu:
                        ```bash
                        sudo reboot
                        ```


        3. **Überprüfen Sie die Protokolle**: Überprüfen Sie die Protokolle des Scheduler-Dienstes, um sicherzustellen, dass die Migration erfolgreich war.

            ```bash
            journalctl -u bunkerweb --no-pager
            ```

        4. **Überprüfen Sie die Datenbank**: Überprüfen Sie, ob das Datenbank-Upgrade erfolgreich war, indem Sie die Daten und Konfigurationen im neuen Datenbankcontainer überprüfen.
### Rollback

!!! failure "Bei Problemen"

    Wenn während des Upgrades Probleme auftreten, können Sie auf die vorherige Version der Datenbank zurückgreifen, indem Sie die in [Schritt 1](#__tabbed_1_1) erstellte Sicherung wiederherstellen.

    Holen Sie sich Unterstützung und weitere Informationen:

    - [Professionellen Support bestellen](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Ein Issue auf GitHub erstellen](https://github.com/bunkerity/bunkerweb/issues)
    - [Treten Sie dem BunkerWeb Discord-Server bei](https://discord.bunkerity.com)

=== "Docker"

    1. **Entpacken Sie die Sicherung, falls sie gezippt ist**.

        Entpacken Sie zuerst die Sicherungs-Zip-Datei:

        ```bash
        unzip /pfad/zum/sicherungsverzeichnis/backup.zip -d /pfad/zum/sicherungsverzeichnis/
        ```

    2. **Stellen Sie die Sicherung wieder her**.

        === "SQLite"

            1. **Entfernen Sie die vorhandene Datenbankdatei.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            3. **Korrigieren Sie die Berechtigungen.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -e MYSQL_PWD=<ihr_passwort> -i <database_container> mysql -u <username> <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            2. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Entfernen Sie die vorhandene Datenbank.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Erstellen Sie die Datenbank neu.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            4. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

    3. **Downgrade von BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<alte_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<alte_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<alte_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<alte_version>
                ...
        ```

    4. **Starten Sie die Container**.

        ```bash
        docker compose up -d
        ```

=== "All-in-one"

    Der Scheduler läuft im Container `bunkerweb-aio`, daher werden die Wiederherstellungsbefehle direkt dort ausgeführt. Das Volume `/data` (Datenbank, Konfigurationen, Plugins, Sicherungen) bleibt währenddessen erhalten — nur das Container-Image wird zurückgerollt.

    !!! tip "Externe Datenbanken"
        Wenn Sie AIO mit einer externen Datenbank betreiben (`DATABASE_URI` zeigt auf MySQL/MariaDB/PostgreSQL), wird die SQLite-Datei unter `/data` nicht verwendet. Stellen Sie diese externe Datenbank mit Ihren üblichen Werkzeugen wieder her — oder mit den MySQL/MariaDB/PostgreSQL-Befehlen im **Docker**-Tab, auf Ihren Datenbankhost gerichtet — und überspringen Sie die SQLite-Schritte unten.

    1. **Entpacken Sie die Sicherung, falls sie gezippt ist**.

        ```bash
        unzip /path/to/backup/directory/backup.zip -d /path/to/backup/directory/
        ```

    2. **Stellen Sie die Sicherung wieder her** (eingebettetes SQLite):

        1. **Entfernen Sie die vorhandene Datenbankdatei.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio rm -f /var/lib/bunkerweb/db.sqlite3
            ```

        2. **Stellen Sie die Sicherung wieder her.**

            ```bash
            docker exec -i bunkerweb-aio sqlite3 /var/lib/bunkerweb/db.sqlite3 < /path/to/backup/directory/backup.sql
            ```

        3. **Korrigieren Sie die Berechtigungen.**

            ```bash
            docker exec -u 0 -i bunkerweb-aio chown root:nginx /var/lib/bunkerweb/db.sqlite3
            docker exec -u 0 -i bunkerweb-aio chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

    3. **Rollen Sie das Image zurück** und verwenden Sie dasselbe `/data`-Volume wieder:

        === "docker run"

            3. **Stoppen und entfernen Sie den aktuellen Container** (das `/data`-Volume bleibt erhalten):
                ```bash
                docker stop bunkerweb-aio
                docker rm bunkerweb-aio
                ```

            4. **Laden Sie das vorherige Image herunter**:
                ```bash
                docker pull bunkerity/bunkerweb-all-in-one:<old_version>
                ```

            5. **Erstellen Sie den Container neu** mit denselben Optionen, Ports und demselben `/data`-Volume wie zuvor:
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

            6. **Aktualisieren Sie die Docker Compose-Datei**, um das vorherige All-In-One-Image zu verwenden:
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:<old_version>
                        ...
                ```

            7. **Starten Sie den Container neu**. Das `/data`-Volume wird automatisch wieder angehängt:
                ```bash
                docker compose down
                docker compose up -d
                ```

=== "Linux"

    4. **Entpacken Sie die Sicherung, falls sie gezippt ist**.

        Entpacken Sie zuerst die Sicherungs-Zip-Datei:

        ```bash
        unzip /pfad/zum/sicherungsverzeichnis/backup.zip -d /pfad/zum/sicherungsverzeichnis/
        ```

    5. **Stoppen Sie die Dienste**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6. **Stellen Sie die Sicherung wieder her**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /pfad/zum/sicherungsverzeichnis/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
            ```

        === "PostgreSQL"

            1. **Entfernen Sie die vorhandene Datenbank.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Erstellen Sie die Datenbank neu.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Stellen Sie die Sicherung wieder her.**

                ```bash
                psql -U <username> -d <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

    7. **Starten Sie die Dienste**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Downgrade von BunkerWeb**.
        - Führen Sie ein Downgrade von BunkerWeb auf die vorherige Version durch, indem Sie die gleichen Schritte wie beim Upgrade von BunkerWeb auf der Seite [Integration Linux](integrations.md#linux) befolgen.

## Upgrade von 1.5.X

### Was hat sich geändert?

#### Scheduler

Im Gegensatz zu den 1.5.X-Versionen verwendet der Scheduler-Dienst **nicht mehr den *Docker-Socket-Proxy*, um BunkerWeb-Instanzen abzurufen**. Stattdessen verwendet er die neue Umgebungsvariable `BUNKERWEB_INSTANCES`.

!!! info "Über die Umgebungsvariable `BUNKERWEB_INSTANCES`"

    Diese neue Variable ist eine durch Leerzeichen getrennte Liste von BunkerWeb-Instanzen in diesem Format: `http://bunkerweb:5000 bunkerweb1:5000 bunkerweb2:5000 ...`. Der Scheduler verwendet dann diese Liste, um die Konfiguration der Instanzen abzurufen und die Konfiguration an sie zu senden.

    * Der Präfix `http://` ist optional.
    * Der Port ist optional und standardmäßig der Wert der Umgebungsvariable `API_HTTP_PORT`.
    * Der Standardwert der Umgebungsvariable `BUNKERWEB_INSTANCES` ist `127.0.0.1`.

Mit anderen Worten, das neue System ist vollständig agnostisch und generisch: Der Scheduler ist für die Verwaltung einer Liste von BunkerWeb-Instanzen zuständig und muss sich nicht um die Umgebung kümmern.

!!! tip "Autoconf/Kubernetes/Swarm-Integrationen"

    Wenn Sie die Integrationen `Autoconf`, `Kubernetes` oder `Swarm` verwenden, können Sie die Umgebungsvariable `BUNKERWEB_INSTANCES` auf eine leere Zeichenfolge setzen (damit nicht versucht wird, die Konfiguration an die Standardinstanz `127.0.0.1` zu senden).

    **Die Instanzen werden automatisch vom Controller abgerufen**. Sie können auch benutzerdefinierte Instanzen zur Liste hinzufügen, die möglicherweise nicht vom Controller erfasst werden.

Seit `1.6` verfügt der Scheduler auch über ein neues [integriertes System zur Zustandsprüfung](concepts.md), das den Zustand der Instanzen überprüft. Wenn eine Instanz ungesund wird, sendet der Scheduler die Konfiguration nicht mehr an sie. Wenn die Instanz wieder gesund wird, beginnt der Scheduler wieder, die Konfiguration an sie zu senden.

#### BunkerWeb-Container

Eine weitere wichtige Änderung ist, dass die **Einstellungen**, die zuvor im BunkerWeb-Container deklariert wurden, **jetzt im Scheduler deklariert werden**. Das bedeutet, dass Sie Ihre Einstellungen vom BunkerWeb-Container in den Scheduler-Container verschieben müssen.

Obwohl die Einstellungen jetzt im Scheduler-Container deklariert werden, **müssen Sie immer noch API-bezogene obligatorische Einstellungen im BunkerWeb-Container deklarieren**, wie die Einstellung `API_WHITELIST_IP`, die verwendet wird, um die IP-Adresse des Schedulers auf die Whitelist zu setzen, damit er die Konfiguration an die Instanz senden kann. Wenn Sie `API_TOKEN` verwenden, müssen Sie es auch im BunkerWeb-Container setzen (und im Scheduler spiegeln), um authentifizierte API-Aufrufe zu ermöglichen.

!!! warning "Einstellungen des BunkerWeb-Containers"

    Jede API-bezogene Einstellung, die Sie im BunkerWeb-Container deklarieren, **muss im Scheduler-Container gespiegelt werden**, damit sie weiterhin funktioniert, da die Konfiguration durch die vom Scheduler generierte Konfiguration überschrieben wird.

#### Standardwerte und neue Einstellungen

Wir haben unser Bestes getan, um die Standardwerte nicht zu ändern, aber wir haben viele andere Einstellungen hinzugefügt. Es wird dringend empfohlen, die Abschnitte [Sicherheits-Tuning](advanced.md#security-tuning) und [Einstellungen](features.md) der Dokumentation zu lesen.

!!! warning "`MODSECURITY_CRS_PLUGIN_URLS` wurde in `MODSECURITY_CRS_PLUGINS` umbenannt"

    Wenn Sie `MODSECURITY_CRS_PLUGIN_URLS` gesetzt und vor 1.6.18 auf PostgreSQL, MariaDB oder MySQL auf 1.6 aktualisiert haben, ging der gespeicherte Wert verloren. Prüfen Sie `MODSECURITY_CRS_PLUGINS` und setzen Sie die Einstellung erneut, falls sie leer ist. Ab 1.6.18 bleiben die Werte beim Upgrade erhalten.

#### Vorlagen

Wir haben eine neue Funktion namens **Vorlagen** hinzugefügt. Vorlagen bieten einen strukturierten und standardisierten Ansatz zur Definition von Einstellungen und benutzerdefinierten Konfigurationen. Weitere Informationen finden Sie im Abschnitt [Konzepte/Vorlagen](concepts.md#templates).

#### Autoconf-Namespaces

Wir haben eine **Namespace**-Funktion zu den Autoconf-Integrationen hinzugefügt. Mit Namespaces können Sie Ihre Instanzen gruppieren und Einstellungen nur auf sie anwenden. Weitere Informationen finden Sie in den folgenden Abschnitten entsprechend Ihrer Integration:

- [Autoconf/Namespaces](integrations.md#namespaces)
- [Kubernetes/Namespaces](integrations.md#namespaces_1)
- [Swarm/Namespaces](integrations.md#namespaces_2)

### Vorgehensweise

1. **Sichern Sie die Datenbank**:
      - Bevor Sie mit dem Datenbank-Upgrade fortfahren, stellen Sie sicher, dass Sie eine vollständige Sicherung des aktuellen Zustands der Datenbank durchführen.
      - Verwenden Sie geeignete Werkzeuge, um die gesamte Datenbank zu sichern, einschließlich Daten, Schemata und Konfigurationen.

    === "1.5.7 und später"

        === "Docker"

            ```bash
            docker exec -it -e BACKUP_DIRECTORY=/pfad/zum/sicherungsverzeichnis <scheduler_container> bwcli plugin backup save
            ```

            ```bash
            docker cp <scheduler_container>:/pfad/zum/sicherungsverzeichnis /pfad/zum/sicherungsverzeichnis
            ```

        === "Linux"

            ??? warning "Informationen für Benutzer von Red Hat Enterprise Linux (RHEL) 8.10"
                Wenn Sie **RHEL 8.10** verwenden und eine **externe Datenbank** nutzen möchten, müssen Sie das Paket `mysql-community-client` installieren, um sicherzustellen, dass der Befehl `mysqldump` verfügbar ist. Sie können das Paket mit den folgenden Befehlen installieren:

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

                    4. **Installieren Sie das PostgreSQL-Repository-Konfigurationspaket**

                        ```bash
                        dnf install "https://download.postgresql.org/pub/repos/yum/reporpms/EL-8-$(uname -m)/pgdg-redhat-repo-latest.noarch.rpm"
                        ```

                    5. **Installieren Sie den PostgreSQL-Client**

                        ```bash
                        dnf install postgresql<version>
                        ```

            ```bash
            BACKUP_DIRECTORY=/pfad/zum/sicherungsverzeichnis bwcli plugin backup save
            ```

    === "1.5.6 und früher"

        === "SQLite"

            === "Docker"

                Zuerst müssen wir das `sqlite`-Paket im Container installieren.

                ```bash
                docker exec -u 0 -it <scheduler_container> apk add sqlite
                ```

                Dann sichern Sie die Datenbank.

                ```bash
                docker exec -it <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            === "Linux"

                ```bash
                sqlite3 /var/lib/bunkerweb/db.sqlite3 ".dump" > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

        === "MariaDB"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mariadb-dump -u <username> <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mariadb-dump -u <username> <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

        === "MySQL"

            === "Docker"

                ```bash
                docker exec -it -e MYSQL_PWD=<database_password> <database_container> mysqldump -u <username> <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            === "Linux"

                ```bash
                MYSQL_PWD=<database_password> mysqldump -u <username> <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

        === "PostgreSQL"

            === "Docker"

                ```bash
                docker exec -it -e PGPASSWORD=<database_password> <database_container> pg_dump -U <username> -d <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            === "Linux"

                ```bash
                PGPASSWORD=<database_password> pg_dump -U <username> -d <database_name> > /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

2. **Aktualisieren Sie BunkerWeb**:
      - Aktualisieren Sie BunkerWeb auf die neueste Version.

        === "Docker"

            1. **Aktualisieren Sie die Docker Compose-Datei**: Aktualisieren Sie die Docker Compose-Datei, um die neue Version des BunkerWeb-Images zu verwenden.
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

            2. **Starten Sie die Container neu**: Starten Sie die Container neu, um die Änderungen zu übernehmen.
                ```bash
                docker compose down
                docker compose up -d
                ```

        === "Linux"

            3. **Stoppen Sie die Dienste**:
                ```bash
                sudo systemctl stop bunkerweb
                sudo systemctl stop bunkerweb-ui
                sudo systemctl stop bunkerweb-scheduler
                ```

            4. **Aktualisieren Sie BunkerWeb**:

                === "Debian/Ubuntu"

                    Wenn Sie das BunkerWeb-Paket zuvor gehalten haben, heben Sie die Sperre auf:

                    Sie können eine Liste der gehaltenen Pakete mit `apt-mark showhold` anzeigen

                    ```shell
                    sudo apt-mark unhold bunkerweb nginx
                    ```

                    Dann können Sie das BunkerWeb-Paket aktualisieren:

                    ```shell
                    sudo apt update && \
                    sudo apt install -y --allow-downgrades bunkerweb=1.6.21~rc1
                    ```

                    Um zu verhindern, dass das BunkerWeb-Paket bei der Ausführung von `apt upgrade` aktualisiert wird, können Sie den folgenden Befehl verwenden:

                    ```shell
                    sudo apt-mark hold bunkerweb nginx
                    ```

                    Weitere Details auf der Seite [Integration Linux](integrations.md#__tabbed_1_1).

                === "Fedora/RedHat"

                    Wenn Sie das BunkerWeb-Paket zuvor gehalten haben, heben Sie die Sperre auf:

                    Sie können eine Liste der gehaltenen Pakete mit `dnf versionlock list` anzeigen

                    ```shell
                    sudo dnf versionlock delete package bunkerweb && \
                    sudo dnf versionlock delete package nginx
                    ```

                    Dann können Sie das BunkerWeb-Paket aktualisieren:

                    ```shell
                    sudo dnf makecache && \
                    sudo dnf install -y --allowerasing bunkerweb-1.6.21~rc1
                    ```

                    Um zu verhindern, dass das BunkerWeb-Paket bei der Ausführung von `dnf upgrade` aktualisiert wird, können Sie den folgenden Befehl verwenden:

                    ```shell
                    sudo dnf versionlock add bunkerweb && \
                    sudo dnf versionlock add nginx
                    ```

                    Weitere Details auf der Seite [Integration Linux](integrations.md#__tabbed_1_3).

            5. **Starten Sie die Dienste**:
                    ```bash
                    sudo systemctl start bunkerweb
                    sudo systemctl start bunkerweb-ui
                    sudo systemctl start bunkerweb-scheduler
                    ```
                    Oder starten Sie das System neu:
                    ```bash
                    sudo reboot
                    ```


3. **Überprüfen Sie die Protokolle**: Überprüfen Sie die Protokolle des Scheduler-Dienstes, um sicherzustellen, dass die Migration erfolgreich war.

    === "Docker"

        ```bash
        docker compose logs <scheduler_container>
        ```

    === "Linux"

        ```bash
        journalctl -u bunkerweb --no-pager
        ```

4. **Überprüfen Sie die Datenbank**: Überprüfen Sie, ob das Datenbank-Upgrade erfolgreich war, indem Sie die Daten und Konfigurationen im neuen Datenbankcontainer überprüfen.

### Rollback

!!! failure "Bei Problemen"

    Wenn während des Upgrades Probleme auftreten, können Sie auf die vorherige Version der Datenbank zurückgreifen, indem Sie die in [Schritt 1](#__tabbed_1_1) erstellte Sicherung wiederherstellen.

    Holen Sie sich Unterstützung und weitere Informationen:

    - [Professionellen Support bestellen](https://panel.bunkerweb.io/?utm_source=doc&utm_campaign=self)
    - [Ein Issue auf GitHub erstellen](https://github.com/bunkerity/bunkerweb/issues)
    - [Treten Sie dem BunkerWeb Discord-Server bei](https://discord.bunkerity.com)

=== "Docker"

    1. **Entpacken Sie die Sicherung, falls sie gezippt ist**.

        Entpacken Sie zuerst die Sicherungs-Zip-Datei:

        ```bash
        unzip /pfad/zum/sicherungsverzeichnis/backup.zip -d /pfad/zum/sicherungsverzeichnis/
        ```

    2. **Stellen Sie die Sicherung wieder her**.

        === "SQLite"

            1. **Entfernen Sie die vorhandene Datenbankdatei.**

                ```bash
                docker exec -u 0 -i <scheduler_container> rm -f /var/lib/bunkerweb/db.sqlite3
                ```

            2. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -i <scheduler_container> sqlite3 /var/lib/bunkerweb/db.sqlite3 < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            3. **Korrigieren Sie die Berechtigungen.**

                ```bash
                docker exec -u 0 -i <scheduler_container> chown root:nginx /var/lib/bunkerweb/db.sqlite3
                docker exec -u 0 -i <scheduler_container> chmod 770 /var/lib/bunkerweb/db.sqlite3
                ```

            4. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

        === "MySQL/MariaDB"

            1. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -e MYSQL_PWD=<ihr_passwort> -i <database_container> mysql -u <username> <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            2. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

        === "PostgreSQL"

            1. **Entfernen Sie die vorhandene Datenbank.**

                ```bash
                docker exec -i <database_container> dropdb -U <username> --force <database_name>
                ```

            2. **Erstellen Sie die Datenbank neu.**

                ```bash
                docker exec -i <database_container> createdb -U <username> <database_name>
                ```

            3. **Stellen Sie die Sicherung wieder her.**

                ```bash
                docker exec -i <database_container> psql -U <username> -d <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

            4. **Stoppen Sie den Stack.**

                ```bash
                docker compose down
                ```

    3. **Downgrade von BunkerWeb**.

        ```yaml
        services:
            bunkerweb:
                image: bunkerity/bunkerweb:<alte_version>
                ...
            bw-scheduler:
                image: bunkerity/bunkerweb-scheduler:<alte_version>
                ...
            bw-autoconf:
                image: bunkerity/bunkerweb-autoconf:<alte_version>
                ...
            bw-ui:
                image: bunkerity/bunkerweb-ui:<alte_version>
                ...
        ```

    4. **Starten Sie die Container**.

        ```bash
        docker compose up -d
        ```

=== "Linux"

    4. **Entpacken Sie die Sicherung, falls sie gezippt ist**.

        Entpacken Sie zuerst die Sicherungs-Zip-Datei:

        ```bash
        unzip /pfad/zum/sicherungsverzeichnis/backup.zip -d /pfad/zum/sicherungsverzeichnis/
        ```

    5. **Stoppen Sie die Dienste**.

        ```bash
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    6. **Stellen Sie die Sicherung wieder her**.

        === "SQLite"

            ```bash
            sudo rm -f /var/lib/bunkerweb/db.sqlite3
            sudo sqlite3 /var/lib/bunkerweb/db.sqlite3 < /pfad/zum/sicherungsverzeichnis/backup.sql
            sudo chown root:nginx /var/lib/bunkerweb/db.sqlite3
            sudo chmod 770 /var/lib/bunkerweb/db.sqlite3
            ```

        === "MySQL/MariaDB"

            ```bash
            mysql -u <username> -p <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
            ```

        === "PostgreSQL"

            1. **Entfernen Sie die vorhandene Datenbank.**

                ```bash
                dropdb -U <username> --force <database_name>
                ```

            2. **Erstellen Sie die Datenbank neu.**

                ```bash
                createdb -U <username> <database_name>
                ```

            3. **Stellen Sie die Sicherung wieder her.**

                ```bash
                psql -U <username> -d <database_name> < /pfad/zum/sicherungsverzeichnis/backup.sql
                ```

    7. **Starten Sie die Dienste**.

        ```bash
        sudo systemctl start bunkerweb bunkerweb-ui bunkerweb-scheduler
        ```

    8. **Downgrade von BunkerWeb**.
        - Führen Sie ein Downgrade von BunkerWeb auf die vorherige Version durch, indem Sie die gleichen Schritte wie beim Upgrade von BunkerWeb auf der Seite [Integration Linux](integrations.md#linux) befolgen.

## Eine Version überprüfen

Prüfen Sie, was Sie herunterladen, bevor Sie installieren oder aufrüsten. Eine Version ist auf drei Ebenen signiert:

- Der Git-Tag ist mit dem GPG-Schlüssel eines Release-Verantwortlichen signiert, und der Release-Workflow baut keinen Tag, den GitHub nicht verifizieren kann;
- die Container-Images und die Linux-Pakete tragen eine signierte Build-Provenance-Attestierung, die der Release-Workflow selbst erstellt;
- das GitHub-Release listet die SHA-256-Prüfsumme jedes Pakets auf.

Attestierungen sind schlüssellos: Sie nutzen [Sigstore](https://www.sigstore.dev/) und die Identität des GitHub-Actions-Workflows, sodass es nirgends einen privaten Signaturschlüssel gibt. Die Prüfung stellt sicher, dass das Artefakt von `.github/workflows/release.yml` aus `bunkerity/bunkerweb` gebaut wurde, für den Release-Tag und aus dem getaggten Commit.

!!! info "Attestierungen beginnen mit 1.6.18 rc2"
    Frühere Versionen haben nur einen signierten Tag. Die folgenden Befehle benötigen die [GitHub CLI](https://cli.github.com/) ab Version 2.68, angemeldet mit `gh auth login`.

Die Befehle verwenden zwei gemeinsame Variablen. Setzen Sie sie auf die Version, die Sie prüfen möchten:

```bash
VERSION=1.6.21~rc1
TAG="v${VERSION//\~/-}"
```

### Tag-Signatur

Die öffentlichen Schlüssel der Release-Verantwortlichen sind auf deren GitHub-Konten veröffentlicht. Eine GPG-Warnung, dass der Schlüssel nicht zertifiziert ist, ist zu erwarten: Vergleichen Sie stattdessen den ausgegebenen Fingerabdruck mit den beiden unten genannten.

```bash
curl -fsSL https://github.com/TheophileDiot.gpg | gpg --import
curl -fsSL https://github.com/fl0ppy-d1sk.gpg | gpg --import

git init -q bunkerweb-verify && cd bunkerweb-verify
git fetch --depth 1 https://github.com/bunkerity/bunkerweb.git tag "$TAG"
git verify-tag "$TAG"
```

Die Ausgabe muss `Good signature` und den Fingerabdruck des Hauptschlüssels der Person enthalten, die den Tag erstellt hat: `4821 439D 531B 030E 5DCC  F1F7 7C44 E4D7 7426 28F8` für Théophile Diot, `BBB2 5DF4 31F9 C568 D56C  748D D34B 4FF9 11F7 40D1` für Florian Pitance.

### Container-Images

Die Attestierung gehört zum Digest des Image-Index und ist daher auf Docker Hub, der GitHub Container Registry und dem GitLab-Mirror identisch. Geben Sie den Digest des heruntergeladenen Images aus und verifizieren Sie ihn dann:

```bash
docker buildx imagetools inspect "bunkerity/bunkerweb:${TAG#v}" --format '{{json .Manifest.Digest}}'

gh attestation verify "oci://docker.io/bunkerity/bunkerweb:${TAG#v}" \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

`Verification succeeded!` bedeutet, dass der Digest vom Release-Workflow für diesen Tag signiert wurde. Der Befehl schlägt fehl, wenn das Image keine Attestierung hat oder ein anderer Workflow oder ein anderes Repository es signiert hat. Ersetzen Sie den Image-Namen, um `bunkerweb-scheduler`, `bunkerweb-autoconf`, `bunkerweb-ui`, `bunkerweb-api` oder `bunkerweb-all-in-one` zu prüfen, und verwenden Sie `ghcr.io/bunkerity/...` oder `registry.gitlab.com/bunkerity/bunkerweb/...` für die anderen Registries. Verwenden Sie `oci://docker.io/bunkerity/bunkerweb@sha256:<digest>`, um genau das Image zu prüfen, das Sie betreiben.

### Linux-Pakete

Die Pakete werden auf packagecloud veröffentlicht. Laden Sie die `.deb`- oder `.rpm`-Datei herunter, die Sie installieren möchten, und verifizieren Sie sie:

```bash
gh attestation verify ./bunkerweb_${VERSION}-1_amd64.deb \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref "refs/tags/$TAG"
```

Das Release listet außerdem die SHA-256-Prüfsumme jedes Pakets in `release-manifest.json` auf. Prüfen Sie das Manifest gegen seine eigene Prüfsumme und anschließend das Paket gegen das Manifest, indem Sie den Eintrag Ihrer Distribution (`ubuntu`, `ubuntu-noble`, `ubuntu-jammy`, `debian-bookworm`, `debian-trixie`, `fedora-44`, `fedora-45`, `rhel-8`, `rhel-9` oder `rhel-10`) und Plattform (`linux/amd64` oder `linux/arm64`) wählen:

```bash
curl -fsSL -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json" \
  -O "https://github.com/bunkerity/bunkerweb/releases/download/${TAG}/release-manifest.json.sha256"
sha256sum -c release-manifest.json.sha256

jq -r '.packages[] | select(.distro == "debian-bookworm" and .platform == "linux/amd64") | "\(.sha256)  \(.filename)"' release-manifest.json | sha256sum -c
```

Führen Sie den letzten Befehl in dem Verzeichnis aus, das das Paket enthält. Das Manifest listet nur Prüfsummen: Die Attestierung belegt, wer das Paket gebaut hat.

Das GitHub-Release enthält außerdem `bunkerweb-${TAG#v}.intoto.jsonl`, die Attestierungs-Bundles aller Images und Pakete. `gh attestation verify <Datei> --bundle bunkerweb-${TAG#v}.intoto.jsonl --repo bunkerity/bunkerweb` prüft ein heruntergeladenes Paket anhand dieser Datei, ohne die Attestierung bei GitHub abzurufen.
