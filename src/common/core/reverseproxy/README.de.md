Das Reverse-Proxy-Plugin bietet nahtlose Proxy-Funktionen für BunkerWeb, mit denen Sie Anfragen an Backend-Server und -Dienste weiterleiten können. Mit dieser Funktion kann BunkerWeb als sicheres Frontend für Ihre Anwendungen fungieren und gleichzeitig zusätzliche Vorteile wie SSL-Terminierung und Sicherheitsfilterung bieten.

**So funktioniert es:**

1.  Wenn ein Client eine Anfrage an BunkerWeb sendet, leitet das Reverse-Proxy-Plugin die Anfrage an Ihren konfigurierten Backend-Server weiter.
2.  BunkerWeb fügt Sicherheitsheader hinzu, wendet WAF-Regeln an und führt andere Sicherheitsprüfungen durch, bevor die Anfragen an Ihre Anwendung weitergeleitet werden.
3.  Der Backend-Server verarbeitet die Anfrage und gibt eine Antwort an BunkerWeb zurück.
4.  BunkerWeb wendet zusätzliche Sicherheitsmaßnahmen auf die Antwort an, bevor sie an den Client zurückgesendet wird.
5.  Das Plugin unterstützt sowohl HTTP- als auch TCP/UDP-Stream-Proxying und ermöglicht so eine breite Palette von Anwendungen, einschließlich WebSockets und anderen Nicht-HTTP-Protokollen.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Reverse-Proxy-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `USE_REVERSE_PROXY` auf `yes`, um die Reverse-Proxy-Funktionalität zu aktivieren.
2.  **Konfigurieren Sie Ihre Backend-Server:** Geben Sie die Upstream-Server mit der Einstellung `REVERSE_PROXY_HOST` an.
3.  **Proxy-Einstellungen anpassen:** Optimieren Sie das Verhalten mit optionalen Einstellungen für Zeitüberschreitungen, Puffergrößen und andere Parameter.
4.  **Protokollspezifische Optionen konfigurieren:** Passen Sie für WebSockets oder spezielle HTTP-Anforderungen die entsprechenden Einstellungen an.
5.  **Caching einrichten (optional):** Aktivieren und konfigurieren Sie das Proxy-Caching, um die Leistung für häufig aufgerufene Inhalte zu verbessern.

### Wiederverwendbare Upstreams

Die Einstellungen unten richten ein `location` auf einen einzelnen Backend-Server. Wenn mehrere Backends dieselbe Anwendung bedienen oder mehrere Dienste sich dieselben Backends teilen, können Sie stattdessen einen **benannten, wiederverwendbaren Pool** — einen Upstream — auf der Seite **Upstreams** in der Weboberfläche oder über die `/upstreams`-API-Endpunkte deklarieren und ihn an beliebig viele Dienste anhängen. Eine Änderung am Pool aktualisiert jeden Dienst, an dem er hängt.

- Ein Pool trägt einen Namen, ein **Protokoll**, eine Lastverteilungsmethode (`round_robin`, `least_conn` oder `ip_hash`), eine optionale Anzahl von `keepalive`-Verbindungen und einen oder mehrere Server.
- Jeder Server trägt seine Adresse (`host` oder `host:port`, ohne Schema), ein `weight` sowie die passiven Health-Check-Parameter `max_fails` und `fail_timeout`; er kann außerdem als `backup` (nur genutzt, wenn die anderen ausfallen) oder `down` (vorübergehend herausgenommen) markiert werden.
- Das **Protokoll** entscheidet, welcher Konsument den Pool nutzt und wie er angehängt wird:
    - `http` — der Reverse Proxy (`proxy_pass`). An einen **Dienst und einen Pfad** angehängt, so dass ein Dienst `/` an den einen und `/api` an einen anderen Pool weitergeben kann.
    - `grpc` — das gRPC-Plugin (`grpc_pass`), auf dieselbe Weise angehängt. HTTP- und gRPC-Pools teilen sich einen Pfad-Namensraum, da beide ein `location` in denselben Server rendern.
    - `stream` — ein TCP/UDP-Dienst. Es gibt keinen Pfad: der Pool übernimmt den ganzen Dienst und ersetzt das einzelne implizite Backend, das die Stream-Konfiguration aus `REVERSE_PROXY_HOST` baut. Ein Dienst kann nur einen tragen, und `keepalive` gilt nicht.
- Der Schalter `backend_ssl` wählt TLS zu den Servern: `https://` statt `http://`, `grpcs://` statt `grpc://`.
- Das Protokoll muss zum Dienst passen: ein HTTP- oder gRPC-Pool gehört an einen Dienst mit `SERVER_TYPE` `http`, ein Stream-Pool an einen mit `SERVER_TYPE` `stream`. Die Weboberfläche bietet nur die passenden Dienste an; die API lehnt die übrigen mit einer Erklärung ab.
- Inline-Einstellungen `REVERSE_PROXY_HOST` und `GRPC_HOST` funktionieren genau wie bisher. Angehängte Pools werden **danach** gerendert und belegen die nächsten freien Suffixe, so dass bestehende Konfigurationen unverändert bleiben und keine Migration nötig ist. Bei einem Dienst mit angehängtem Pool wird `USE_REVERSE_PROXY` (bzw. `USE_GRPC`) automatisch aktiviert.
- **Ein Pfad, ein Eigentümer.** Reverse Proxy, gRPC und **Weiterleitungen** rendern alle ein `location` in denselben Server, und NGINX lehnt zwei `location`-Blöcke mit derselben URI ab. Ein Pfad ist daher über alle drei hinweg belegt — ob von einem angehängten Pool, einer angehängten Weiterleitung oder einer Inline-Einstellung — und die kollidierende Änderung wird mit einer Meldung abgelehnt, die nennt, was ihn bereits hält.
- Ein an nichts angehängter Pool rendert nichts, und das Löschen eines Pools wird abgelehnt, solange er noch an einem Dienst hängt; hängen Sie ihn zuerst ab. Das Ändern des Protokolls eines angehängten Pools wird aus demselben Grund abgelehnt.
- Pool-Namen akzeptieren nur Buchstaben, Ziffern, Bindestriche und Unterstriche. Punkte werden bewusst abgelehnt: NGINX löst einen Namen vor dem DNS-Resolver gegen die deklarierten Upstreams auf, so dass ein Pool mit dem Namen eines echten Hosts den für ihn bestimmten Verkehr abfangen würde.

### Gegenseitiges TLS zum Upstream

Die `REVERSE_PROXY_SSL_VERIFY`-Einstellungen unten prüfen das Zertifikat *des Backends*. Um dem Backend auch selbst ein Zertifikat vorzulegen — gegenseitiges TLS — setzen Sie das Client-Paar:

- `REVERSE_PROXY_SSL_CLIENT_CERT` / `REVERSE_PROXY_SSL_CLIENT_KEY` für Dateipfade, die der Scheduler lesen kann, oder `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` / `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` für Base64- oder Klartext-PEM, ausgewählt über `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` (`file` oder `data`).
- Das Paar wird mit OpenSSL validiert, zwischengespeichert und von demselben Job an jede Instanz verteilt, der auch die vertrauenswürdige CA behandelt, und dort mit Rechten nur für Eigentümer und Gruppe geschrieben. BunkerWeb validiert jedes Zertifikat in einem CA-Bundle und prüft, ob das Client-Zertifikat des Upstreams zu seinem Schlüssel passt; vorübergehende Lesefehler bei Dateien behalten das zwischengespeicherte TLS-Material und melden einen Job-Fehler, während gelöschte Einstellungen oder ungültiges Material den betroffenen Cache entfernen.
- **Beide Hälften sind erforderlich.** Ein Zertifikat ohne seinen Schlüssel (oder umgekehrt) wird abgelehnt statt halb angewendet, weil NGINX beide Direktiven braucht oder keine.
- Die Reverse-Proxy-Client-Identität gilt pro Dienst und wird von dessen HTTP- und Stream-Reverse-Proxys verwendet. gRPC hat eine eigene Identität, konfiguriert über `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` oder deren `_DATA`-Gegenstücke, ausgewählt über `GRPC_SSL_CLIENT_CERT_PRIORITY`.
- Im Stream-Kontext aktiviert ein zwischengespeichertes Client-Zertifikat/Schlüssel-Paar, `REVERSE_PROXY_SSL_VERIFY=yes`, ein nicht leeres Protokoll- oder Cipher-Setting TLS zum Backend (`proxy_ssl on`). Ein Dienst ohne eines davon behält sein bisheriges Klartextverhalten. Nur einen CA-Pfad oder SNI zu setzen, aktiviert kein Stream-TLS.
- Werden die Einstellungen geleert, entfernt der nächste Lauf die Dateien, womit gegenseitiges TLS wieder aus ist.

Dies ist unabhängig vom `mtls`-Plugin, das *Clients authentifiziert, die sich mit BunkerWeb verbinden* — die entgegengesetzte Richtung.

!!! warning "Nicht auflösbare Backends lassen das Neuladen scheitern"
    NGINX löst die Adressen von Upstream-Servern beim Laden seiner Konfiguration auf. Kann ein Server eines angehängten Pools nicht aufgelöst werden, wird die gesamte Konfiguration abgelehnt und BunkerWeb behält die letzte gültige. Verwenden Sie eine Adresse, die zum Zeitpunkt des Neuladens auflösbar ist, oder markieren Sie den Server als `down`, solange er nicht verfügbar ist.

!!! info "Eine Backend-Adresse ohne Neuladen ändern"
    Wird nur die Adresse oder der Port in `REVERSE_PROXY_HOST` geändert, kann dies [ohne Neuladen von NGINX wirksam werden](concepts.md#applying-a-change). TCP/UDP-Dienste laden weiterhin neu. Das gilt nicht für einen Wert, der eine NGINX-Variable oder einen Backslash enthält. Zwischengespeicherte DNS-Antworten bleiben bis zu ihrem Ablauf gültig. Eine Anfrage, die NGINX während der Änderung intern weiterleitet, kann das neue Backend erreichen. Änderungen an Schema, Pfad, einem Upstream-Pool oder TLS-Einstellungen laden weiterhin neu, wenn sie die erzeugte Konfiguration ändern.

### Konfigurationsanleitung

=== "Grundlegende Konfiguration"

    **Kerneinstellungen**

    Die wesentlichen Konfigurationseinstellungen aktivieren und steuern die Grundfunktionalität der Reverse-Proxy-Funktion.

    !!! success "Vorteile des Reverse-Proxy"
        - **Sicherheitsverbesserung:** Der gesamte Datenverkehr durchläuft die Sicherheitsschichten von BunkerWeb, bevor er Ihre Anwendungen erreicht
        - **SSL-Terminierung:** Verwalten Sie SSL/TLS-Zertifikate zentral, während Backend-Dienste unverschlüsselte Verbindungen verwenden können
        - **Protokollbehandlung:** Unterstützung für HTTP, HTTPS, WebSockets und andere Protokolle
        - **Fehlerabfang:** Passen Sie Fehlerseiten für ein einheitliches Benutzererlebnis an

    | Einstellung                       | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                       |
    | --------------------------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_REVERSE_PROXY`               | `no`     | multisite | nein     | **Reverse-Proxy aktivieren:** Auf `yes` setzen, um die Reverse-Proxy-Funktionalität zu aktivieren.                                                                                                                                 |
    | `REVERSE_PROXY_HOST`              |          | multisite | ja       | **Backend-Host:** Vollständige URL der weitergeleiteten Ressource (proxy_pass).                                                                                                                                                    |
    | `REVERSE_PROXY_URL`               | `/`      | multisite | ja       | **Standort-URL:** Pfad, der zum Backend-Server weitergeleitet wird. Ein Wert, der mit `^` beginnt oder mit `$` endet, wird als Regex-Location behandelt. Optional kann ein Präfix `~`, `~*`, `=` oder `^~` gefolgt von einem Leerzeichen den nginx-Location-Modifikator explizit setzen; an anderer Stelle im Wert sind keine Leerzeichen, `;`, `{` oder `}` erlaubt.                                                                            |
    | `REVERSE_PROXY_BUFFERING`         | `yes`    | multisite | ja       | **Antwort-Pufferung:** Aktiviert oder deaktiviert die Pufferung von Antworten von der weitergeleiteten Ressource.                                                                                                                  |
    | `REVERSE_PROXY_REQUEST_BUFFERING` | `yes`    | multisite | ja       | **Anfrage-Pufferung:** Aktiviert oder deaktiviert die Pufferung von Anfragen an die weitergeleitete Ressource.                                                                                                                     |
    | `REVERSE_PROXY_KEEPALIVE`         | `no`     | multisite | ja       | **Keep-Alive:** Sendet die konfigurierte HTTP-Version (standardmäßig `1.1`) und einen leeren `Connection`-Header an die weitergeleitete Ressource. Das legt für sich allein keinen Verbindungspool an: Um Verbindungen wiederzuverwenden, lassen Sie `REVERSE_PROXY_HOST` auf einen benannten `upstream` mit `keepalive` zeigen, der in einer benutzerdefinierten `http`-Konfiguration deklariert ist. |
    | `REVERSE_PROXY_HTTP_VERSION`      | `1.1`    | multisite | ja       | **HTTP-Version:** HTTP-Protokollversion für die Kommunikation mit dem Upstream (`1.0`, `1.1` oder `2`). Auf `2` setzen, um HTTP/2-Multiplexing auf der Upstream-Verbindung zu aktivieren. Der WebSocket-Zweig verwendet immer 1.1. |
    | `REVERSE_PROXY_CUSTOM_HOST`       |          | multisite | nein     | **Benutzerdefinierter Host:** Überschreibt den an den Upstream-Server gesendeten Host-Header.                                                                                                                                      |
    | `REVERSE_PROXY_INTERCEPT_ERRORS`  | `yes`    | multisite | nein     | **Fehler abfangen:** Ob Fehlerantworten vom Backend abgefangen und neu geschrieben werden sollen. Siehe [Fehlerantworten von Upstream-APIs beibehalten](#errors).                                                                                                                                  |

    !!! tip "Bewährte Praktiken"
        - Geben Sie in `REVERSE_PROXY_HOST` immer die vollständige URL an, einschließlich des Protokolls (http:// oder https://)
        - Verwenden Sie `REVERSE_PROXY_INTERCEPT_ERRORS`, um konsistente Fehlerseiten für alle Ihre Dienste bereitzustellen
        - Verwenden Sie bei der Konfiguration mehrerer Backends das nummerierte Suffixformat (z. B. `REVERSE_PROXY_HOST_2`, `REVERSE_PROXY_URL_2`)

    !!! warning "Verhalten der Anfrage-Pufferung"
        Das Deaktivieren von `REVERSE_PROXY_REQUEST_BUFFERING` hat nur Wirkung, wenn ModSecurity deaktiviert ist, da die Anfrage-Pufferung ansonsten erzwungen wird.

    !!! info "Backend-Verbindungen wiederverwenden"
        `REVERSE_PROXY_KEEPALIVE=yes` sorgt nur dafür, dass BunkerWeb die konfigurierte HTTP-Version (standardmäßig `1.1`) und einen leeren `Connection`-Header an das Backend sendet. Einen Verbindungspool legt die Einstellung nicht an: Bei einer gewöhnlichen `REVERSE_PROXY_HOST`-URL öffnet NGINX für jede Anfrage eine neue Verbindung zum Backend.

        Um Backend-Verbindungen wiederzuverwenden, deklarieren Sie in einer [benutzerdefinierten `http`-Konfiguration](advanced.md#custom-configurations) einen benannten `upstream` mit `keepalive` und lassen `REVERSE_PROXY_HOST` auf den Gruppennamen **ohne Port** zeigen: Der Port gehört in die `server`-Zeile des `upstream`.

        ```nginx
        upstream app_pool {
            server backend.internal:8443;
            keepalive 32;
        }
        ```

        ```conf
        REVERSE_PROXY_HOST=https://app_pool
        REVERSE_PROXY_KEEPALIVE=yes
        # Nur HTTPS: den Namen des Ursprungsservers als SNI senden und dagegen prüfen
        REVERSE_PROXY_SSL_SNI=yes
        REVERSE_PROXY_SSL_SNI_NAME=backend.example.com
        # nur wenn das Backend den Host-Header prüft
        REVERSE_PROXY_CUSTOM_HOST=backend.example.com
        ```

        - Der Name des `upstream` muss eindeutig sein, und der Hostname in der `server`-Zeile muss sich auflösen lassen, wenn NGINX die Konfiguration lädt.
        - Bei HTTPS verwendet NGINX den Gruppennamen als SNI- und Prüfnamen, solange `REVERSE_PROXY_SSL_SNI_NAME` leer ist; diese Einstellung wird ignoriert, solange `REVERSE_PROXY_SSL_SNI` auf `no` steht. Setzen Sie wie oben beide, damit das Backend seinen echten Namen sieht.
        - Der `Host`-Header bleibt der `$host` des Clients; setzen Sie `REVERSE_PROXY_CUSTOM_HOST`, wenn das Backend einen anderen Namen erwartet.

        Alternativ können Sie die oben beschriebenen wiederverwendbaren Upstreams nutzen: Setzen Sie die `keepalive`-Anzahl des Pools, hängen Sie ihn an den Dienst an und aktivieren Sie `REVERSE_PROXY_KEEPALIVE` für diesen Standort. Benutzerdefinierte `Connection`-Header und WebSocket-Einstellungen haben Vorrang.

=== "Verbindungseinstellungen"

    **Konfiguration von Verbindungen und Zeitüberschreitungen**

    Diese Einstellungen steuern das Verbindungsverhalten, die Pufferung und die Zeitüberschreitungswerte für die weitergeleiteten Verbindungen.

    !!! success "Vorteile"
        - **Optimierte Leistung:** Passen Sie Puffergrößen und Verbindungseinstellungen an die Bedürfnisse Ihrer Anwendung an
        - **Ressourcenmanagement:** Kontrollieren Sie die Speichernutzung durch geeignete Pufferkonfigurationen
        - **Zuverlässigkeit:** Konfigurieren Sie geeignete Zeitüberschreitungen, um langsame Verbindungen oder Backend-Probleme zu bewältigen

    | Einstellung                     | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                             |
    | ------------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------ |
    | `REVERSE_PROXY_CONNECT_TIMEOUT` | `60s`    | multisite | ja       | **Verbindungs-Timeout:** Maximale Zeit zum Herstellen einer Verbindung zum Backend-Server.                               |
    | `REVERSE_PROXY_STREAM_HALF_CLOSE` | `no` | multisite | ja | **Stream Half Close:** Auf `yes` gesetzt, bleibt die Verbindung zum Backend offen, nachdem der Client seine Schreibseite geschlossen hat. Erforderlich für TCP-Protokolle, bei denen der Client halb schließt und dann auf die Antwort wartet; nginx schließt standardmäßig beide Richtungen. Nur für Stream-Dienste (TCP/UDP). |
    | `REVERSE_PROXY_READ_TIMEOUT`    | `60s`    | multisite | ja       | **Lese-Timeout:** Maximale Zeit zwischen der Übertragung von zwei aufeinanderfolgenden Paketen vom Backend-Server.       |
    | `REVERSE_PROXY_SEND_TIMEOUT`    | `60s`    | multisite | ja       | **Sende-Timeout:** Maximale Zeit zwischen der Übertragung von zwei aufeinanderfolgenden Paketen zum Backend-Server.      |
    | `PROXY_BUFFERS`                 |          | multisite | nein     | **Puffer:** Anzahl und Größe der Puffer zum Lesen der Antwort vom Backend-Server.                                        |
    | `PROXY_BUFFER_SIZE`             |          | multisite | nein     | **Puffergröße:** Größe des Puffers zum Lesen des ersten Teils der Antwort vom Backend-Server.                            |
    | `PROXY_BUSY_BUFFERS_SIZE`       |          | multisite | nein     | **Größe der belegten Puffer:** Größe der Puffer, die mit dem Senden einer Antwort an den Client beschäftigt sein können. |

    !!! warning "Überlegungen zu Zeitüberschreitungen"
        - Zu kurze Zeitüberschreitungen können legitime, aber langsame Verbindungen unterbrechen
        - Zu lange Zeitüberschreitungen können Verbindungen unnötig offen lassen und möglicherweise Ressourcen erschöpfen
        - Bei WebSocket-Anwendungen sollten Sie die Lese- und Sende-Timeouts deutlich erhöhen (300s oder mehr empfohlen)

=== "SSL/TLS-Konfiguration"

    **SSL/TLS-Einstellungen für Backend-Verbindungen**

    Diese Einstellungen steuern, wie BunkerWeb sichere Verbindungen zu Backend-Servern herstellt.

    !!! success "Vorteile"
        - **Ende-zu-Ende-Verschlüsselung:** Behalten Sie verschlüsselte Verbindungen vom Client zum Backend bei
        - **Zertifikatsvalidierung:** Kontrollieren Sie, wie Backend-Serverzertifikate validiert werden
        - **SNI-Unterstützung:** Geben Sie die Server Name Indication für Backends an, die mehrere Websites hosten

    | Einstellung                  | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                  |
    | ---------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_SSL_SNI`      | `no`     | multisite | nein     | **SSL SNI:** Aktiviert oder deaktiviert das Senden von SNI (Server Name Indication) an den Upstream.          |
    | `REVERSE_PROXY_SSL_SNI_NAME` |          | multisite | nein     | **SSL SNI-Name:** Legt den SNI-Hostnamen fest, der an den Upstream gesendet wird, wenn SSL SNI aktiviert ist. |
    | `REVERSE_PROXY_SSL_VERIFY`                       | `no`   | multisite | nein     | **SSL Verify:** Aktiviert oder deaktiviert die Überprüfung des SSL-Zertifikats des Upstream-Servers.        |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file` | multisite | nein     | **Priorität des vertrauenswürdigen Zertifikats:** Quelle der vertrauenswürdigen CA: `file` (Pfad) oder `data` (base64/PEM). |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`          |        | multisite | nein     | **Pfad des vertrauenswürdigen SSL-Zertifikats:** Pfad zu einem PEM-CA-Bundle (für den Scheduler lesbar), das zur Überprüfung des Upstreams verwendet wird. |
    | `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`     |        | multisite | nein     | **Daten des vertrauenswürdigen SSL-Zertifikats:** Vertrauenswürdige CA direkt als base64 oder PEM (z. B. über die Web-UI). |
    | `REVERSE_PROXY_SSL_VERIFY_DEPTH`                 | `1`    | multisite | nein     | **SSL Verify Depth:** Überprüfungstiefe in der Zertifikatskette des Upstream-Servers.                       |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY` | `file` | multisite | nein | **Priorität des Client-Zertifikats:** Quelle des Zertifikats und Schlüssels, die dem Upstream vorgelegt werden: `file` (Pfad) oder `data` (Base64/PEM). |
    | `REVERSE_PROXY_SSL_CLIENT_CERT` | | multisite | nein | **Pfad des Client-Zertifikats:** Pfad zum PEM-Client-Zertifikat, das BunkerWeb dem Upstream vorlegt, lesbar für den Scheduler. Erfordert den passenden Schlüssel. |
    | `REVERSE_PROXY_SSL_CLIENT_CERT_DATA` | | multisite | nein | **Daten des Client-Zertifikats:** Client-Zertifikat direkt als Base64 oder PEM angegeben (z. B. über die Weboberfläche). |
    | `REVERSE_PROXY_SSL_CLIENT_KEY` | | multisite | nein | **Pfad des Client-Schlüssels:** Pfad zum privaten PEM-Schlüssel, der zum Client-Zertifikat passt, lesbar für den Scheduler. |
    | `REVERSE_PROXY_SSL_CLIENT_KEY_DATA` | | multisite | nein | **Daten des Client-Schlüssels:** Privater Client-Schlüssel direkt als Base64 oder PEM. Bevorzugen Sie nach Möglichkeit einen Dateipfad: ein hier gesetzter Schlüssel wird als Einstellungswert gespeichert. |
    | `REVERSE_PROXY_SSL_CRL` | | multisite | nein | **CRL-Pfad:** Pfad zu einer PEM-Zertifikatssperrliste, die vom Worker lesbar ist. Hat Vorrang vor `REVERSE_PROXY_SSL_CRL_DATA`; ein gesetzter, aber fehlender Pfad ist ein Fehler, die Daten werden nicht als Fallback verwendet; wird nur angewendet, wenn die Upstream-Zertifikatsüberprüfung aktiviert ist. |
    | `REVERSE_PROXY_SSL_CRL_DATA` | | multisite | nein | **CRL-Daten:** Zertifikatssperrliste als Base64 oder Klartext-PEM. Wird nur verwendet, wenn `REVERSE_PROXY_SSL_CRL` leer ist. |
    | `REVERSE_PROXY_SSL_PROTOCOLS` | | multisite | nein | **Upstream-TLS-Protokolle:** Durch Leerzeichen getrennte TLS-Versionen, die dem Upstream angeboten werden, z. B. `TLSv1.2 TLSv1.3`. Leer belässt den NGINX-Standard. |
    | `REVERSE_PROXY_SSL_CIPHERS` | | multisite | nein | **Upstream-TLS-Ciphers:** OpenSSL-Cipher-String, der dem Upstream angeboten wird, z. B. `HIGH:!MD5`. Leer belässt den NGINX-Standard. |

    !!! info "Zertifikatsüberprüfung"
        Wenn `REVERSE_PROXY_SSL_VERIFY` auf `yes` gesetzt ist, überprüft NGINX sowohl die Zertifikatskette des Upstreams als auch dessen Namen:

        - **Vertrauenswürdige CA:** entweder als Dateipfad (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE`, für den Scheduler lesbar) oder als base64/PEM-Daten (`REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA`) bereitstellen, ausgewählt über `REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY`. Der Scheduler validiert sie, speichert sie im Cache und verteilt sie an jede Instanz, sodass Sie sie nur einmal konfigurieren, ohne Einbindung pro Instanz.
        - **Erforderlich:** ein vertrauenswürdiges Zertifikat ist Pflicht; NGINX hat keinen impliziten System-Speicher für die Upstream-Überprüfung. Um einen öffentlichen Upstream zu überprüfen, verweisen Sie den Pfad auf das System-CA-Bundle (z. B. `/etc/ssl/certs/ca-certificates.crt`).
        - **Name:** wird standardmäßig gegen den Host aus `REVERSE_PROXY_HOST` geprüft. Wenn der CN/SAN des Backend-Zertifikats abweicht, setzen Sie `REVERSE_PROXY_SSL_SNI` auf `yes` und `REVERSE_PROXY_SSL_SNI_NAME` auf den erwarteten Namen.
        - **Ausfallsicher:** Wenn kein gültiges vertrauenswürdiges Zertifikat verfügbar ist, wird die Überprüfung für diesen Server deaktiviert, anstatt jede Upstream-Verbindung zu unterbrechen.
        - **Sperrung:** Setzen Sie `REVERSE_PROXY_SSL_CRL` auf einen PEM-Sperrlisten-Pfad, oder liefern Sie base64/Klartext-PEM über `REVERSE_PROXY_SSL_CRL_DATA`. Der Pfad gewinnt, wenn beide gesetzt sind; es gibt keine eigene CRL-Prioritätseinstellung. Der Worker validiert und verteilt die CRL. NGINX wendet sie nur an, wenn `REVERSE_PROXY_SSL_VERIFY=yes` ist und eine gültige zwischengespeicherte vertrauenswürdige CA verfügbar ist.

        Diese Einstellungen gelten pro Dienst: Alle Upstream-Einträge (`REVERSE_PROXY_HOST`, `REVERSE_PROXY_HOST_1`, ...) teilen sich dieselbe Überprüfungskonfiguration.

        TLS-Protokolle, Ciphers und Sperrungseinstellungen gelten ebenfalls pro Dienst, über alle seine Reverse-Proxy-Locations und angehängten Upstream-Pools hinweg. Sie können keine unterschiedlichen TLS-Richtlinien für einzelne Pools auswählen.

    !!! info "SNI erklärt"
        Server Name Indication (SNI) ist eine TLS-Erweiterung, die es einem Client ermöglicht, den Hostnamen anzugeben, mit dem er während des Handshake-Prozesses eine Verbindung herstellen möchte. Dies ermöglicht es Servern, mehrere Zertifikate auf derselben IP-Adresse und demselben Port zu präsentieren, sodass mehrere sichere (HTTPS-)Websites von einer einzigen IP-Adresse aus bedient werden können, ohne dass alle diese Websites dasselbe Zertifikat verwenden müssen.

=== "Protokollunterstützung"

    **Protokollspezifische Konfiguration**

    Konfigurieren Sie die Behandlung spezieller Protokolle, insbesondere für WebSockets und andere Nicht-HTTP-Protokolle.

    !!! success "Vorteile"
        - **Protokollflexibilität:** Die Unterstützung für WebSockets ermöglicht Echtzeitanwendungen
        - **Moderne Webanwendungen:** Aktivieren Sie interaktive Funktionen, die eine bidirektionale Kommunikation erfordern

    | Einstellung        | Standard | Kontext   | Mehrfach | Beschreibung                                                                      |
    | ------------------ | -------- | --------- | -------- | --------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_WS` | `no`     | multisite | ja       | **WebSocket-Unterstützung:** Aktiviert das WebSocket-Protokoll für die Ressource. |

    !!! tip "WebSocket-Konfiguration"
        - Bei der Aktivierung von WebSockets mit `REVERSE_PROXY_WS: "yes"` sollten Sie die Zeitüberschreitungswerte erhöhen
        - WebSocket-Verbindungen bleiben länger offen als typische HTTP-Verbindungen
        - Für WebSocket-Anwendungen wird folgende Konfiguration empfohlen:
          ```yaml
          REVERSE_PROXY_WS: "yes"
          REVERSE_PROXY_READ_TIMEOUT: "300s"
          REVERSE_PROXY_SEND_TIMEOUT: "300s"
          ```
        - Ein Reload schließt die Sitzungen, die nach `WORKER_SHUTDOWN_TIMEOUT` (Standard `30s`) noch offen sind. Ein Reload erfolgt immer dann, wenn eine Änderung [nicht ohne ihn übernommen werden kann](concepts.md#applying-a-change), ob Sie sie gespeichert haben oder ein geplanter Job sie vorgenommen hat. Müssen lange Sitzungen sie überstehen, erhöhen Sie den Wert (zum Beispiel auf `4h`): Jeder alte Worker behält dann seinen Speicher, bis seine letzte Verbindung endet oder die Frist abläuft, und häufige Reloads stapeln mehrere davon.
        - NGINX protokolliert die Zeitüberschreitung einer Upgrade-Verbindung nur auf Stufe `info`: Ergänzen Sie `ERROR_LOG_1=/var/log/bunkerweb/error-info.log` mit `LOG_LEVEL_1=info`, um sie zu sehen. Ein durch `WORKER_SHUTDOWN_TIMEOUT` verursachtes Schließen wird nur auf Stufe `debug` protokolliert, vergleichen Sie daher den Zeitpunkt des Abbruchs mit den Reload-Zeilen.

=== "Header-Verwaltung"

    **HTTP-Header-Konfiguration**

    Kontrollieren Sie, welche Header an Backend-Server und Clients gesendet werden, und ermöglichen Sie das Hinzufügen, Ändern oder Beibehalten von HTTP-Headern.

    !!! success "Vorteile"
        - **Informationskontrolle:** Verwalten Sie genau, welche Informationen zwischen Clients und Backends ausgetauscht werden
        - **Sicherheitsverbesserung:** Fügen Sie sicherheitsrelevante Header hinzu oder entfernen Sie Header, die sensible Informationen preisgeben könnten
        - **Integrationsunterstützung:** Stellen Sie die für die Authentifizierung und den ordnungsgemäßen Backend-Betrieb erforderlichen Header bereit

    | Einstellung                            | Standard  | Kontext   | Mehrfach | Beschreibung                                                                                                        |
    | -------------------------------------- | --------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_HEADERS`                |           | multisite | ja       | **Benutzerdefinierte Header:** HTTP-Header, die durch Semikolons getrennt an das Backend gesendet werden; passende generierte Header (Host, weitergegebene Client-Informationen, weitergegebene mTLS-Header, Upgrade/Connection, ...) werden dabei ohne Berücksichtigung der Groß-/Kleinschreibung ersetzt statt dupliziert. Ein explizit leerer Wert unterdrückt diesen Header. |
    | `REVERSE_PROXY_HIDE_HEADERS`           | `Upgrade` | multisite | ja       | **Header ausblenden:** HTTP-Header, die vor Clients verborgen werden sollen, wenn sie vom Backend empfangen werden. |
    | `REVERSE_PROXY_HEADERS_CLIENT`         |           | multisite | ja       | **Client-Header:** HTTP-Header, die durch Semikolons getrennt an den Client gesendet werden.                        |
    | `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` | `no`      | multisite | nein     | **Unterstriche in Headern:** Aktiviert oder deaktiviert die `underscores_in_headers`-Direktive. Serverweit mit den Plugins gRPC und misc geteilt: aktiviert ein Dienst sie für eine Location, gilt sie für den gesamten Dienst. |

    !!! warning "Sicherheitsüberlegungen"
        Seien Sie bei der Verwendung der Reverse-Proxy-Funktion vorsichtig, welche Header Sie an Ihre Backend-Anwendungen weiterleiten. Bestimmte Header können sensible Informationen über Ihre Infrastruktur preisgeben oder Sicherheitskontrollen umgehen.

    !!! example "Beispiele für Header-Formate"
        Benutzerdefinierte Header an Backend-Server:
        ```
        REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"
        ```

        Benutzerdefinierte Header an Clients:
        ```
        REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
        ```

=== "Authentifizierung"

    **Konfiguration der externen Authentifizierung**

    Integrieren Sie externe Authentifizierungssysteme, um die Autorisierungslogik für Ihre Anwendungen zu zentralisieren.

    !!! success "Vorteile"
        - **Zentralisierte Authentifizierung:** Implementieren Sie einen einzigen Authentifizierungspunkt für mehrere Anwendungen
        - **Konsistente Sicherheit:** Wenden Sie einheitliche Authentifizierungsrichtlinien für verschiedene Dienste an
        - **Verbesserte Kontrolle:** Leiten Sie Authentifizierungsdetails über Header oder Variablen an Backend-Anwendungen weiter

    | Einstellung                             | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                    |
    | --------------------------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_AUTH_REQUEST`            |          | multisite | ja       | **Authentifizierungsanforderung:** Aktiviert die Authentifizierung über einen externen Anbieter.                |
    | `REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL` |          | multisite | ja       | **Anmelde-URL:** Leitet Clients bei fehlgeschlagener Authentifizierung zur Anmelde-URL weiter.                  |
    | `REVERSE_PROXY_AUTH_REQUEST_SET`        |          | multisite | ja       | **Authentifizierungsanforderungssatz:** Variablen, die vom Authentifizierungsanbieter festgelegt werden sollen. |

    !!! tip "Authentifizierungsintegration"
        - Die Authentifizierungsanforderungsfunktion ermöglicht die Implementierung zentralisierter Authentifizierungsmikrodienste
        - Ihr Authentifizierungsdienst sollte bei erfolgreicher Authentifizierung einen 200-Statuscode oder bei einem Fehler 401/403 zurückgeben
        - Verwenden Sie die auth_request_set-Direktive, um Informationen vom Authentifizierungsdienst zu extrahieren und weiterzuleiten

=== "Erweiterte Konfiguration"

    **Zusätzliche Konfigurationsoptionen**

    Diese Einstellungen bieten eine weitere Anpassung des Reverse-Proxy-Verhaltens für spezielle Szenarien.

    !!! success "Vorteile"
        - **Anpassung:** Fügen Sie zusätzliche Konfigurationsausschnitte für komplexe Anforderungen hinzu
        - **Leistungsoptimierung:** Optimieren Sie die Anforderungsbehandlung für bestimmte Anwendungsfälle
        - **Flexibilität:** Passen Sie sich mit speziellen Konfigurationen an einzigartige Anwendungsanforderungen an

    | Einstellung                       | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                       |
    | --------------------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `REVERSE_PROXY_INCLUDES`          |          | multisite | ja       | **Zusätzliche Konfigurationen:** Fügen Sie zusätzliche Konfigurationen in den Standortblock ein.                                                                                                   |
    | `REVERSE_PROXY_PASS_REQUEST_BODY` | `yes`    | multisite | ja       | **Anforderungskörper weiterleiten:** Aktiviert oder deaktiviert das Weiterleiten des Anforderungskörpers.                                                                                          |
    | `REVERSE_PROXY_MODSECURITY`       | `yes`    | multisite | ja       | **ModSecurity (pro Location):** Auf `no` setzen, um `modsecurity off;` in dieser Location auszugeben; umgeht die WAF auf Endpunkten für große Uploads, um OOM zu vermeiden (siehe Hinweis unten). |
    | `REVERSE_PROXY_MAX_CLIENT_SIZE`   |          | multisite | ja       | **Maximale Körpergröße (pro Location):** Maximale Körpergröße für diese Location (`0` für unbegrenzt). Wenn leer, gilt das `MAX_CLIENT_SIZE` des Dienstes.                                        |
    | `REVERSE_PROXY_SEND_PROXY_PROTOCOL` | `auto` | multisite | nein | **PROXY-Protokoll senden:** Sendet den PROXY-Protokoll-Header an den Stream-Upstream. `auto` folgt der globalen Einstellung `USE_PROXY_PROTOCOL`, also dem Verhalten vor Einführung dieser Einstellung; `yes` und `no` entscheiden unabhängig vom eingehenden Listener. Nur für Stream-Dienste (TCP/UDP). |

    !!! warning "Sicherheitsüberlegungen"
        Seien Sie vorsichtig, wenn Sie benutzerdefinierte Konfigurationsausschnitte einfügen, da diese die Sicherheitseinstellungen von BunkerWeb überschreiben oder bei unsachgemäßer Konfiguration Schwachstellen einführen können.

    !!! warning "Sicherheitsempfehlung für große Uploads"
        ModSecurity puffert den vollständigen Anforderungskörper im Arbeitsspeicher und kann ihn bei Uploads mit mehreren GB nicht begrenzen, was zu einem OOM des Workers führen kann. Wenn, **und nur wenn**, eine Reverse-Proxy-URL *ausschließlich* für Datei-Uploads verwendet wird (z. B. ein dedizierter `/upload`-Endpunkt), setzen Sie `REVERSE_PROXY_MODSECURITY_N: "no"` für diese URL. Deaktivieren Sie dies nicht für gemischt genutzte URLs: Sie würden die WAF-Abdeckung für alles verlieren, was von dieser Location bereitgestellt wird.

        Um Uploads nach dem Umgehen von ModSecurity weiterhin zu schützen, kombinieren Sie dies mit einem Datei-Scan-Plugin wie [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) oder [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal); sie prüfen die hochgeladene Datei selbst statt des rohen Anforderungskörpers.

    !!! tip "Körpergröße pro URL"
        `REVERSE_PROXY_MAX_CLIENT_SIZE_N` begrenzt den Körper nur für eine URL, sodass ein dedizierter Upload-Endpunkt große Dateien annehmen kann, während der Rest des Dienstes beim strengeren `MAX_CLIENT_SIZE` bleibt. Es setzt außerdem das ModSecurity-Limit für den Anforderungskörper in dieser Location und überschreibt dabei sowohl den Dienstwert als auch ein ausdrückliches `MODSECURITY_SEC_REQUEST_BODY_LIMIT`, sodass der Upload nicht von der WAF abgelehnt wird und jede andere URL ihr eigenes Limit behält. Zwei Limits bleiben unberührt: JSON, XML und formularkodierte Körper werden weiterhin durch `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` begrenzt (standardmäßig `131072`, darüber `400`), und `0` deaktiviert das ModSecurity-Limit in dieser Location, die dann einen Körper beliebiger Größe puffert. ModSecurity liest den gesamten Körper, bevor die Anfrage weitergeleitet wird, setzen Sie den Wert also auf das, was der Endpunkt wirklich benötigt.

=== "Caching-Konfiguration"

    **Einstellungen für das Caching von Antworten**

    Verbessern Sie die Leistung durch das Caching von Antworten von Backend-Servern, wodurch die Last reduziert und die Antwortzeiten verbessert werden.

    !!! success "Vorteile"
        - **Leistung:** Reduzieren Sie die Last auf Backend-Servern, indem Sie zwischengespeicherte Inhalte bereitstellen
        - **Reduzierte Latenz:** Schnellere Antwortzeiten für häufig angeforderte Inhalte
        - **Bandbreiteneinsparungen:** Minimieren Sie den internen Netzwerkverkehr durch das Caching von Antworten
        - **Anpassung:** Konfigurieren Sie genau, was, wann und wie Inhalte zwischengespeichert werden

    | Einstellung                  | Standard                           | Kontext   | Mehrfach | Beschreibung                                                                                                                                         |
    | ---------------------------- | ---------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_PROXY_CACHE`            | `no`                               | multisite | nein     | **Caching aktivieren:** Auf `yes` setzen, um das Caching von Backend-Antworten zu aktivieren.                                                        |
    | `PROXY_CACHE_PATH_LEVELS`    | `1:2`                              | global    | nein     | **Cache-Pfad-Ebenen:** Wie die Hierarchie des Cache-Verzeichnisses strukturiert werden soll.                                                         |
    | `PROXY_CACHE_PATH_ZONE_SIZE` | `10m`                              | global    | nein     | **Cache-Zonengröße:** Größe des gemeinsam genutzten Speicherbereichs, der für Cache-Metadaten verwendet wird.                                        |
    | `PROXY_CACHE_PATH_PARAMS`    | `max_size=100m`                    | global    | nein     | **Cache-Pfad-Parameter:** Zusätzliche Parameter für den Cache-Pfad.                                                                                  |
    | `PROXY_CACHE_METHODS`        | `GET HEAD`                         | multisite | nein     | **Cache-Methoden:** HTTP-Methoden, die zwischengespeichert werden können.                                                                            |
    | `PROXY_CACHE_MIN_USES`       | `2`                                | multisite | nein     | **Mindestverwendungen für Cache:** Mindestanzahl von Anfragen, bevor eine Antwort zwischengespeichert wird.                                          |
    | `PROXY_CACHE_KEY`            | `$scheme$host$request_uri`         | multisite | nein     | **Cache-Schlüssel:** Der Schlüssel, der zur eindeutigen Identifizierung einer zwischengespeicherten Antwort verwendet wird.                          |
    | `PROXY_CACHE_VALID`          | `200=24h 301=1h 302=24h`           | multisite | nein     | **Cache-Gültigkeit:** Wie lange bestimmte Antwortcodes zwischengespeichert werden sollen.                                                            |
    | `PROXY_NO_CACHE`             | `$http_pragma $http_authorization` | multisite | nein     | **Kein Cache:** Bedingungen, unter denen Antworten nicht zwischengespeichert werden, auch wenn sie normalerweise zwischengespeichert werden könnten. |
    | `PROXY_CACHE_BYPASS`         | `0`                                | multisite | nein     | **Cache-Umgehung:** Bedingungen, unter denen der Cache umgangen werden soll.                                                                         |

    !!! tip "Bewährte Praktiken für das Caching"
        - Speichern Sie nur Inhalte zwischen, die sich nicht häufig ändern oder nicht personalisiert sind
        - Verwenden Sie je nach Inhaltstyp geeignete Cache-Dauern (statische Assets können länger zwischengespeichert werden)
        - Konfigurieren Sie `PROXY_NO_CACHE`, um das Zwischenspeichern sensibler oder personalisierter Inhalte zu vermeiden
        - Überwachen Sie die Cache-Trefferquoten und passen Sie die Einstellungen entsprechend an

    !!! warning "Caching setzt Antwort-Pufferung voraus"
        Das Proxy-Caching funktioniert nur an Standorten, an denen die Antwort-Pufferung aktiv ist. Setzen Sie bei `USE_PROXY_CACHE=yes` für jeden Standort, der zwischengespeichert werden soll, `REVERSE_PROXY_BUFFERING=yes`, auch bei nummerierten Einstellungen wie `REVERSE_PROXY_BUFFERING_1`. Solange die Antwort-Pufferung deaktiviert ist, werden neue Antworten nicht zwischengespeichert, es sei denn, der Upstream aktiviert sie über `X-Accel-Buffering`. Bereits zwischengespeicherte Antworten können weiterhin ausgeliefert werden. `REVERSE_PROXY_REQUEST_BUFFERING` steuert die Anfragekörper und aktiviert kein Caching von Antworten. BunkerWeb protokolliert eine Warnung, wenn es eine Konfiguration erzeugt, in der Proxy-Caching an einem Standort mit deaktivierter Antwort-Pufferung aktiviert ist.

!!! danger "Docker Compose-Benutzer - NGINX-Variablen"
    Wenn Sie Docker Compose mit NGINX-Variablen in Ihren Konfigurationen verwenden, müssen Sie das Dollarzeichen (`$`) durch doppelte Dollarzeichen (`$$`) maskieren. Dies gilt für alle Einstellungen, die NGINX-Variablen wie `$remote_addr`, `$proxy_add_x_forwarded_for` usw. enthalten.

    Ohne diese Maskierung versucht Docker Compose, diese Variablen durch Umgebungsvariablen zu ersetzen, die normalerweise nicht existieren, was zu leeren Werten in Ihrer NGINX-Konfiguration führt.

### Beispielkonfigurationen

=== "Grundlegender HTTP-Proxy"

    Eine einfache Konfiguration zum Weiterleiten von HTTP-Anfragen an einen Backend-Anwendungsserver:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "60s"
    REVERSE_PROXY_READ_TIMEOUT: "60s"
    ```

=== "WebSocket-Anwendung"

    Konfiguration, die für eine WebSocket-Anwendung mit längeren Zeitüberschreitungen optimiert ist:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://websocket-app:8080"
    REVERSE_PROXY_URL: "/"
    REVERSE_PROXY_WS: "yes"
    REVERSE_PROXY_CONNECT_TIMEOUT: "10s"
    REVERSE_PROXY_SEND_TIMEOUT: "300s"
    REVERSE_PROXY_READ_TIMEOUT: "300s"
    ```

=== "Mehrere Standorte"

    Konfiguration zum Weiterleiten verschiedener Pfade an verschiedene Backend-Dienste:

    ```yaml
    USE_REVERSE_PROXY: "yes"

    # API-Backend
    REVERSE_PROXY_HOST: "http://api-server:8080"
    REVERSE_PROXY_URL: "/api/"

    # Admin-Backend
    REVERSE_PROXY_HOST_2: "http://admin-server:8080"
    REVERSE_PROXY_URL_2: "/admin/"

    # Frontend-App
    REVERSE_PROXY_HOST_3: "http://frontend:3000"
    REVERSE_PROXY_URL_3: "/"
    ```

=== "Caching-Konfiguration"

    Konfiguration mit aktiviertem Proxy-Caching für eine bessere Leistung:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"
    USE_PROXY_CACHE: "yes"
    PROXY_CACHE_VALID: "200=24h 301=1h 302=24h"
    PROXY_CACHE_METHODS: "GET HEAD"
    PROXY_NO_CACHE: "$http_authorization"
    ```

=== "Erweiterte Header-Verwaltung"

    Konfiguration mit benutzerdefinierter Header-Manipulation:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # Benutzerdefinierte Header an das Backend
    REVERSE_PROXY_HEADERS: "X-Real-IP $remote_addr;X-Forwarded-For $proxy_add_x_forwarded_for;X-Forwarded-Proto $scheme"

    # Benutzerdefinierte Header an den Client
    REVERSE_PROXY_HEADERS_CLIENT: "X-Powered-By BunkerWeb;X-Frame-Options SAMEORIGIN"
    ```

=== "Authentifizierungsintegration"

    Konfiguration mit externer Authentifizierung:

    ```yaml
    USE_REVERSE_PROXY: "yes"
    REVERSE_PROXY_HOST: "http://application:8080"
    REVERSE_PROXY_URL: "/"

    # Authentifizierungskonfiguration
    REVERSE_PROXY_AUTH_REQUEST: "/auth"
    REVERSE_PROXY_AUTH_REQUEST_SIGNIN_URL: "https://login.example.com"
    REVERSE_PROXY_AUTH_REQUEST_SET: "$auth_user $upstream_http_x_user;$auth_role $upstream_http_x_role"

    # Backend des Authentifizierungsdienstes
    REVERSE_PROXY_HOST_2: "http://auth-service:8080"
    REVERSE_PROXY_URL_2: "/auth"
    ```
