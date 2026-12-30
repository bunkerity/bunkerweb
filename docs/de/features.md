# Funktionen

Dieser Abschnitt enthält die vollständige Liste der von BunkerWeb unterstützten Einstellungen. Wenn Sie mit BunkerWeb noch nicht vertraut sind, lesen Sie zuerst den Abschnitt [Konzepte](concepts.md) der Dokumentation. Befolgen Sie anschließend die Anweisungen für Ihre [Integration](integrations.md), um die Einstellungen anzuwenden.

## Globale Einstellungen


STREAM-Unterstützung :warning:

Das Allgemein-Plugin stellt das zentrale Konfigurations-Framework für BunkerWeb bereit und ermöglicht es Ihnen, wesentliche Einstellungen zu definieren, die steuern, wie Ihre Webdienste geschützt und bereitgestellt werden. Dieses grundlegende Plugin verwaltet fundamentale Aspekte wie Sicherheitsmodi, Server-Standardeinstellungen, Protokollierungsverhalten und kritische Betriebsparameter für das gesamte BunkerWeb-Ökosystem.

**So funktioniert es:**

1.  Beim Start von BunkerWeb lädt und wendet das Allgemein-Plugin Ihre zentralen Konfigurationseinstellungen an.
2.  Sicherheitsmodi werden entweder global oder pro Website festgelegt und bestimmen das angewendete Schutzniveau.
3.  Standard-Servereinstellungen legen Fallback-Werte für alle nicht spezifizierten Multisite-Konfigurationen fest.
4.  Protokollierungsparameter steuern, welche Informationen aufgezeichnet und wie sie formatiert werden.
5.  Diese Einstellungen bilden die Grundlage, auf der alle anderen BunkerWeb-Plugins und -Funktionen aufbauen.

### Multisite-Modus {#multisite-mode}

Wenn `MULTISITE` auf `yes` gesetzt ist, kann BunkerWeb mehrere Websites hosten und schützen, jede mit ihrer eigenen einzigartigen Konfiguration. Diese Funktion ist besonders nützlich für Szenarien wie:

- Hosten mehrerer Domains mit unterschiedlichen Konfigurationen
- Betreiben mehrerer Anwendungen mit unterschiedlichen Sicherheitsanforderungen
- Anwenden maßgeschneiderter Sicherheitsrichtlinien auf verschiedene Dienste

Im Multisite-Modus wird jede Website durch einen eindeutigen `SERVER_NAME` identifiziert. Um Einstellungen spezifisch auf eine Website anzuwenden, stellen Sie den primären `SERVER_NAME` dem Einstellungsnamen voran. Zum Beispiel:

- `www.example.com_USE_ANTIBOT=captcha` aktiviert CAPTCHA für `www.example.com`.
- `myapp.example.com_USE_GZIP=yes` aktiviert die GZIP-Komprimierung für `myapp.example.com`.

Dieser Ansatz stellt sicher, dass die Einstellungen in einer Multisite-Umgebung der richtigen Website zugeordnet werden.

### Mehrfacheinstellungen {#multiple-settings}

Einige Einstellungen in BunkerWeb unterstützen mehrere Konfigurationen für dieselbe Funktion. Um mehrere Einstellungsgruppen zu definieren, hängen Sie ein numerisches Suffix an den Einstellungsnamen an. Zum Beispiel:

- `REVERSE_PROXY_URL_1=/subdir` und `REVERSE_PROXY_HOST_1=http://myhost1` konfigurieren den ersten Reverse-Proxy.
- `REVERSE_PROXY_URL_2=/anotherdir` und `REVERSE_PROXY_HOST_2=http://myhost2` konfigurieren den zweiten Reverse-Proxy.

Dieses Muster ermöglicht es Ihnen, mehrere Konfigurationen für Funktionen wie Reverse-Proxys, Ports oder andere Einstellungen zu verwalten, die für unterschiedliche Anwendungsfälle unterschiedliche Werte erfordern.

### Ausführungsreihenfolge der Plugins {#plugin-order}

Sie können die Reihenfolge mit durch Leerzeichen getrennten Listen steuern:

- Globale Phasen: `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Seitenspezifische Phasen: `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Semantik: aufgelistete Plugins laufen zuerst in der Phase; alle übrigen laufen danach in ihrer normalen Reihenfolge. IDs nur mit Leerzeichen trennen.

### Sicherheitsmodi {#security-modes}

Die Einstellung `SECURITY_MODE` bestimmt, wie BunkerWeb erkannte Bedrohungen behandelt. Diese flexible Funktion ermöglicht es Ihnen, je nach Ihren spezifischen Bedürfnissen zwischen der Überwachung oder dem aktiven Blockieren verdächtiger Aktivitäten zu wählen:

- **`detect`**: Protokolliert potenzielle Bedrohungen, ohne den Zugriff zu blockieren. Dieser Modus ist nützlich, um Falsch-Positive auf sichere und unterbrechungsfreie Weise zu identifizieren und zu analysieren.
- **`block`** (Standard): Blockiert aktiv erkannte Bedrohungen und protokolliert Vorfälle, um unbefugten Zugriff zu verhindern und Ihre Anwendung zu schützen.

Das Umschalten in den `detect`-Modus kann Ihnen helfen, potenzielle Falsch-Positive zu identifizieren und zu beheben, ohne legitime Clients zu stören. Sobald diese Probleme behoben sind, können Sie für vollen Schutz getrost in den `block`-Modus zurückwechseln.

### Gesperrte Clients beim TLS-Handshake abweisen {#bans-tls-drop}

Ein gesperrter Client schließt den TLS-Handshake normalerweise ab und erhält dann die Sperrseite (403). `BANS_TLS_DROP_REASONS` listet die Sperrgründe auf, für die BunkerWeb stattdessen gleich zu Beginn des Handshakes die Verbindung schließt, noch vor jeder Zertifikats- oder Schlüsselaustauscharbeit. Der Client sieht einen TLS-Fehler, keine Seite. Das spart CPU, wenn gesperrte Adressen sich ständig neu verbinden.

Der Wert ist eine Liste von Gründen, durch Leerzeichen getrennt, aus `crowdsec`, `bad_behavior`, `manual`, `ui` und `api`. Der Standardwert ist leer, was für jede Sperre die 403-Seite beibehält. Wir empfehlen `crowdsec`.

- Es zählt nur der Grund der Sperre, die gilt. Für eine IP mit einer `manual`-Sperre und einer CrowdSec-Sperre wird eine explizite Sperre vor einer CrowdSec-Sperre beurteilt; wenn nur `crowdsec` gelistet ist, wird also nichts abgewiesen, und der Client erhält die 403-Seite.
- Das Abweisen entfällt, und die 403-Seite bleibt, wenn `USE_REAL_IP` auf `yes` steht mit einer headerbasierten Quelle, oder wenn `USE_PROXY_PROTOCOL` auf `yes` steht, ohne dass `USE_REAL_IP` auf `yes` und `REAL_IP_HEADER` auf `proxy_protocol` stehen, weil die Client-Adresse zu diesem Zeitpunkt nicht bekannt ist. Sind alle drei gesetzt, verwendet das Abweisen die PROXY-Protokoll-Adresse, wenn der verbindende Peer in `REAL_IP_FROM` steht, und sonst die Adresse des Peers.
- IPs, die durch eine Whitelist aus IP-Adressen oder Netzwerken erlaubt sind, werden nicht abgewiesen. Die anderen Whitelist-Typen (Reverse-DNS, ASN, User-Agent) lassen sich zu diesem Zeitpunkt nicht auswerten und werden ignoriert.
- Mit aktiviertem Redis wird ein Handshake nur abgewiesen, solange die Instanz eine lokale Kopie der Sperre hält. Eine Instanz hält eine Redis-Sperre bis zu 30 Sekunden nach einer Anfrage der IP im Cache, sodass die erste Anfrage noch die 403-Seite erhält und die Handshakes danach höchstens 30 Sekunden lang abgewiesen werden.
- Steht `SECURITY_MODE` auf `detect`, läuft der Handshake weiter und eine Warnung wird protokolliert.
- HTTP/3-Verbindungen (QUIC) werden nie abgewiesen. Sie erhalten die 403-Seite.

Zu beachtende Grenzen:

- Der Standardserver liest nur das globale `BANS_TLS_DROP_REASONS` und die globale Sperre.
- TCP- und UDP-Dienste (Stream) haben keinen Hook für den TLS-Handshake: Die Einstellung gilt für sie nicht.
- Die Warnung wird höchstens einmal pro Minute für jede IP und jeden Worker-Prozess protokolliert, nicht einmal pro Minute für die gesamte Flotte.

### Konfigurationseinstellungen

=== "Kerneinstellungen"

    | Einstellung           | Standard          | Kontext   | Mehrfach | Beschreibung                                                                                                                  |
    | --------------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | Nein     | **Primäre Domain:** Der Hauptdomainname (oder die IP-Adresse) für diese Website. Im Multisite-Modus erforderlich.             |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | Nein     | **BunkerWeb-Instanzen:** Liste der BunkerWeb-Instanzen, durch Leerzeichen getrennt.                                           |
    | `MULTISITE`           | `no`              | global    | Nein     | **Mehrere Websites:** Auf `yes` setzen, um das Hosten mehrerer Websites mit unterschiedlichen Konfigurationen zu ermöglichen. |
    | `SECURITY_MODE`       | `block`           | multisite | Nein     | **Sicherheitsstufe:** Steuert die Stufe der Sicherheitsdurchsetzung. Optionen: `detect` oder `block`.                         |
    | `BANS_TLS_DROP_REASONS` |  | multisite | Nein | **Sperren beim TLS-Handshake verwerfen:** Sperrgründe (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, durch Leerzeichen getrennt), deren gesperrte IPs beim TLS-Handshake verworfen werden, statt die 403-Seite zu erhalten. Wird bei headerbasierter Real-IP übersprungen und beim PROXY-Protokoll, außer die Real-IP verwendet `proxy_protocol`. Wird nie auf HTTP/3 angewendet. |
    | `SERVER_TYPE`         | `http`            | multisite | Nein     | **Servertyp:** Definiert, ob der Server vom Typ `http` oder `stream` ist.                                                     |

=== "API-Einstellungen"

    | Einstellung        | Standard      | Kontext | Mehrfach | Beschreibung                                                                                                        |
    | ------------------ | ------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
    | `USE_API`          | `yes`         | global  | Nein     | **API aktivieren:** Aktivieren Sie die API, um BunkerWeb zu steuern.                                                |
    | `API_HTTP_PORT`    | `5000`        | global  | Nein     | **API-Port:** Lauschportnummer für die API.                                                                         |
    | `API_HTTPS_PORT`   | `5443`        | global  | Nein     | **API-HTTPS-Port:** Lauschportnummer (TLS) für die API.                                                             |
    | `API_LISTEN_HTTP`  | `yes`         | global  | Nein     | **API-HTTP-Lauschen:** HTTP-Listener für die API aktivieren.                                                        |
    | `API_LISTEN_HTTPS` | `no`          | global  | Nein     | **API-HTTPS-Lauschen:** HTTPS (TLS)-Listener für die API aktivieren.                                                |
    | `API_LISTEN_IP`    | `0.0.0.0`     | global  | Nein     | **API-Lausch-IP:** Lausch-IP-Adresse für die API.                                                                   |
    | `API_SERVER_NAME`  | `bwapi`       | global  | Nein     | **API-Servername:** Servername (virtueller Host) für die API.                                                       |
    | `API_WHITELIST_IP` | `127.0.0.0/8` | global  | Nein     | **API-Whitelist-IP:** Liste der IP/Netzwerke, die die API kontaktieren dürfen.                                      |
    | `API_TOKEN`        |               | global  | Nein     | **API-Zugriffstoken (optional):** Wenn gesetzt, müssen alle API-Anfragen `Authorization: Bearer <token>` enthalten. |

    Hinweis: Aus Bootstrap-Gründen müssen Sie, wenn Sie `API_TOKEN` aktivieren, es in der Umgebung SOWOHL der BunkerWeb-Instanz als auch des Schedulers setzen. Der Scheduler fügt den `Authorization`-Header automatisch hinzu, wenn `API_TOKEN` in seiner Umgebung vorhanden ist. Wenn es nicht gesetzt ist, wird kein Header gesendet und BunkerWeb erzwingt keine Token-Authentifizierung. Sie können die API über HTTPS bereitstellen, indem Sie `API_LISTEN_HTTPS=yes` setzen (Port: `API_HTTPS_PORT`, Standard `5443`).

    Bei `API_LISTEN_HTTPS=yes` erstellt BunkerWeb vor dem ersten Rendern der Konfiguration ein dauerhaftes, instanzspezifisches selbstsigniertes Zertifikat unter `/var/lib/bunkerweb`. Die privaten Schlüssel interner Zertifikate verbleiben auf der Instanz und werden weder über einen Worker noch über die Datenbank oder API übertragen. Der Start wird ohne Rückfall auf Klartext abgebrochen, wenn das erforderliche Zertifikat nicht erstellt werden kann. Ein gültiges Paar wird bei Neustarts wiederverwendet; ein fehlendes, beschädigtes oder innerhalb von 30 Tagen ablaufendes Paar wird ersetzt, wodurch sich sein Fingerabdruck ändert. Clients mit Zertifikat-Pinning müssen den Pin anschließend manuell aktualisieren.

    Beispieltest mit curl (Token und Host ersetzen):

    ```bash
    curl -H "Host: bwapi" \
     -H "Authorization: Bearer $API_TOKEN" \
     http://<bunkerweb-host>:5000/ping

    curl -H "Host: bwapi" \
     -H "Authorization: Bearer $API_TOKEN" \
     --insecure \
     https://<bunkerweb-host>:5443/ping
    ```

=== "Netzwerk- & Port-Einstellungen"

    | Einstellung             | Standard     | Kontext   | Mehrfach | Beschreibung                                                                                   |
    | ----------------------- | ------------ | --------- | -------- | ---------------------------------------------------------------------------------------------- |
    | `HTTP_PORT`             | `8080`       | multisite | Ja       | **HTTP-Port:** Portnummer für HTTP-Verkehr. Leer lassen, um HTTP-Listening zu deaktivieren.    |
    | `HTTPS_PORT`            | `8443`       | multisite | Ja       | **HTTPS-Port:** Portnummer für HTTPS-Verkehr. Leer lassen, um HTTPS-Listening zu deaktivieren. |
    | `USE_IPV6`              | `no`         | global    | Nein     | **IPv6-Unterstützung:** IPv6-Konnektivität aktivieren.                                         |
    | `DNS_RESOLVERS`         | `127.0.0.11` | global    | Nein     | **DNS-Resolver:** DNS-Adressen der zu verwendenden Resolver.                                   |
    | `DNS_FAILURE_CACHE_TIME` | `60` | global    | Nein     | **DNS-Fehler-Cachezeit:** Sekunden, für die eine fehlgeschlagene DNS-Abfrage gemerkt wird, bevor sie erneut gesendet wird (1 bis 3600). |
    | `CLIENT_BODY_TIMEOUT`   | `10s`        | multisite | Nein     | **Client-Body-Timeout:** Timeout zum Lesen des Request-Bodys vom Client.                       |
    | `CLIENT_HEADER_TIMEOUT` | `10s`        | multisite | Nein     | **Client-Header-Timeout:** Timeout zum Lesen der Request-Header vom Client.                    |
    | `KEEPALIVE_TIMEOUT`     | `15s`        | global    | Nein     | **Keepalive-Timeout:** Timeout für Keepalive-Clientverbindungen.                               |
    | `SEND_TIMEOUT`          | `10s`        | global    | Nein     | **Sende-Timeout:** Timeout für das Übertragen einer Antwort an den Client.                     |

    Eine fehlgeschlagene DNS-Abfrage (Timeout, SERVFAIL, REFUSED) wird `DNS_FAILURE_CACHE_TIME` Sekunden lang gemerkt, sodass ein Resolver-Ausfall nicht mehr bei jeder Anfrage Reverse-DNS- und DNSBL-Abfragen auslöst. Ein gemerkter Fehler gilt nie als fehlender Eintrag.

    Setzen Sie `CLIENT_HEADER_TIMEOUT` und `CLIENT_BODY_TIMEOUT` pro Service für lang laufende gRPC-Streams (zum Beispiel `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Halten Sie das globale `CLIENT_HEADER_TIMEOUT` kurz: Es begrenzt auch TLS-Handshakes auf dem Default-Server und wie lange unvollständige Handshakes alte Worker nach einem Reload am Leben halten können. Vorhandene `client_header_timeout`- oder `client_body_timeout`-Direktiven in benutzerdefinierten `server-http`-Konfigurationen funktionieren weiter, solange der Service den globalen Wert erbt. Entfernen Sie die entsprechende benutzerdefinierte Direktive, wenn Sie einen abweichenden Timeout pro Service setzen, um doppelte Direktiven zu vermeiden.

=== "Stream-Server-Einstellungen"

    | Einstellung              | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                       |
    | ------------------------ | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
    | `LISTEN_STREAM`          | `yes`    | multisite | Nein     | **Stream lauschen:** Lauschen für Nicht-SSL (Passthrough) aktivieren.                                              |
    | `LISTEN_STREAM_PORT`     | `1337`   | multisite | Ja       | **Stream-Port:** Lauschport für Nicht-SSL (Passthrough). Leer lassen, um non-SSL Stream-Listening zu deaktivieren. |
    | `LISTEN_STREAM_PORT_SSL` | `4242`   | multisite | Ja       | **Stream-SSL-Port:** Lauschport für SSL (Passthrough). Leer lassen, um SSL Stream-Listening zu deaktivieren.       |
    | `USE_TCP`                | `yes`    | multisite | Nein     | **TCP lauschen:** TCP-Lauschen (Stream) aktivieren.                                                                |
    | `USE_UDP`                | `no`     | multisite | Nein     | **UDP lauschen:** UDP-Lauschen (Stream) aktivieren.                                                                |

=== "Worker-Einstellungen"

    | Einstellung               | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                                                                   |
    | ------------------------- | -------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `WORKER_PROCESSES`        | `auto`   | global  | Nein     | **Worker-Prozesse:** Anzahl der Worker-Prozesse. Auf `auto` setzen, um verfügbare Kerne zu verwenden.                                                                          |
    | `WORKER_CONNECTIONS`      | `1024`   | global  | Nein     | **Worker-Verbindungen:** Maximale Anzahl von Verbindungen pro Worker.                                                                                                          |
    | `WORKER_RLIMIT_NOFILE`    | `2048`   | global  | Nein     | **Dateideskriptor-Limit:** Maximale Anzahl offener Dateien pro Worker.                                                                                                         |
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`    | global  | Nein     | **Worker-Shutdown-Timeout:** Nach einem Reload haben die alten Worker-Prozesse `WORKER_SHUTDOWN_TIMEOUT` Zeit; die dann noch offenen Verbindungen werden geschlossen, WebSocket-Sitzungen eingeschlossen. |

=== "Speichereinstellungen"

    | Einstellung                    | Standard | Kontext | Mehrfach | Beschreibung                                                                         |
    | ------------------------------ | -------- | ------- | -------- | ------------------------------------------------------------------------------------ |
    | `WORKERLOCK_MEMORY_SIZE`       | `48k`    | global  | Nein     | **Workerlock-Speichergröße:** Größe des lua_shared_dict für Initialisierungs-Worker. |
    | `DATASTORE_MEMORY_SIZE`        | `64m`    | global  | Nein     | **Datastore-Speichergröße:** Größe des internen Datastores.                          |
    | `DATASTORE_LRU_SIZE`           | `10k`    | global  | Nein     | **Datastore-LRU-Größe:** Anzahl der Slots im geteilten per-Worker-Datastore-LRU. Akzeptiert eine Ganzzahl oder `k`/`m`-Kurzform (z. B. `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`       | `64m`    | global  | Nein     | **Cachestore-Speichergröße:** Größe des internen Cachestores.                        |
    | `CACHESTORE_IPC_MEMORY_SIZE`   | `16m`    | global  | Nein     | **Cachestore-IPC-Speichergröße:** Größe des internen Cachestores (ipc).              |
    | `CACHESTORE_MISS_MEMORY_SIZE`  | `16m`    | global  | Nein     | **Cachestore-Miss-Speichergröße:** Größe des internen Cachestores (miss).            |
    | `CACHESTORE_LOCKS_MEMORY_SIZE` | `16m`    | global  | Nein     | **Cachestore-Locks-Speichergröße:** Größe des internen Cachestores (locks).          |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m` | global  | Nein     | **Sitzungswiderruf-Speichergröße:** Größe des Speichers für widerrufene Cookie-Sitzungskennungen. |

=== "Protokollierungseinstellungen"

    | Einstellung        | Standard                                                                                                                                   | Kontext | Mehrfach | Beschreibung                                                                                                                                                              |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] \"$request\" $status $body_bytes_sent \"$http_referer\" \"$http_user_agent\"` | global  | Nein     | **Protokollformat:** Das Format, das für Zugriffsprotokolle verwendet werden soll.                                                                                        |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                            | global  | Ja       | **Pfad Zugriff-Log:** Datei, `syslog:server=Adresse[:Port][,Parameter=Wert]` oder Shared-Memory `memory:Name:Größe`; setze `off`, um die Protokollierung zu deaktivieren. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                             | global  | Ja       | **Pfad Fehler-Log:** Datei, `stderr`, `syslog:server=Adresse[:Port][,Parameter=Wert]` oder `memory:Größe`.                                                                |
    | `LOG_LEVEL`        | `notice`                                                                                                                                   | global  | Ja       | **Protokollstufe:** Ausführlichkeitsstufe für Fehlerprotokolle. Optionen: `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                           |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                                    | global  | Nein     | **Timer-Protokollstufe:** Protokollstufe für Timer. Optionen: `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.                                         |

    !!! tip "Bewährte Praktiken bei der Protokollierung"

    - Verwenden Sie für Produktionsumgebungen die Protokollstufen `notice`, `warn` oder `error`, um das Protokollvolumen zu minimieren.
    - Setzen Sie zur Fehlersuche vorübergehend die Protokollstufe auf `debug`, um detailliertere Informationen zu erhalten.

    !!! info "Variablen des angereicherten Kontexts"
        Zusätzlich zu den nativen NGINX-Variablen akzeptiert `LOG_FORMAT` die folgenden Variablen. Sie werden **einmal pro Anfrage** (bzw. pro Stream-Sitzung) aufgelöst und mit den Plugins geteilt — sie in das Log-Format aufzunehmen kostet also keine zusätzliche Abfrage.

        | Variable           | Wert                                                                              |
        | ------------------ | --------------------------------------------------------------------------------- |
        | `$bw_kind`         | `http` oder `stream`                                                              |
        | `$bw_protocol`     | `http`, `https`, `tcp` oder `udp`                                                 |
        | `$bw_ip_is_global` | `yes` oder `no`                                                                   |
        | `$bw_ip_version`   | `4` oder `6`                                                                      |
        | `$bw_country`      | ISO-3166-1-Alpha-2-Code, `local` (private IP) oder `unknown` (kein GeoIP-Treffer) |
        | `$bw_city`         | Name der Stadt, oder leer (erfordert `GEOIP_CITY=yes`)                            |
        | `$bw_asn_number`   | AS-Nummer, oder leer                                                              |
        | `$bw_asn_org`      | AS-Organisation, oder leer                                                        |

        Beispiel eines JSON-Zugriffsprotokolls, das sie verwendet:

        ```
        LOG_FORMAT={"request_id":"$request_id","ip":"$remote_addr","country":"$bw_country","asn":"$bw_asn_number","asn_org":"$bw_asn_org","method":"$request_method","uri":"$request_uri","status":$status}
        ```

        Eine Anfrage, die von einem Serverblock bedient wird, der sie nicht füllt (Standardserver, interne API), protokolliert `-`. Die GeoIP-Daten stammen aus den Datenbanken, die das [GeoIP](#geoip)-Plugin verwaltet: fehlt eine davon, ist `$bw_country` gleich `unknown`, `$bw_city` bleibt leer, und der Verkehr wird normal bedient.

=== "Integrationseinstellungen"

    | Einstellung              | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                          |
    | ------------------------ | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`     | global    | Nein     | **Autoconf-Modus:** Autoconf-Docker-Integration aktivieren.                                                                                                           |
    | `SWARM_MODE`             | `no`     | global    | Nein     | **Swarm-Modus:** Docker-Swarm-Integration aktivieren.                                                                                                                 |
    | `KUBERNETES_MODE`        | `no`     | global    | Nein     | **Kubernetes-Modus:** Kubernetes-Integration aktivieren.                                                                                                              |
    | `KEEP_CONFIG_ON_RESTART` | `yes`    | global    | Nein     | **Konfiguration bei Neustart behalten:** Die aktuelle Konfiguration beibehalten, wenn die Instanz neu startet, statt auf die temporäre Startkonfiguration zurückzufallen, bis der Scheduler eine neue sendet. Die Instanz setzt den Schutz währenddessen weiter durch. Auf `no` setzen, um die temporäre Konfiguration bei jedem Neustart neu zu erzeugen. |
    | `USE_TEMPLATE`           |          | multisite | Nein     | **Vorlage verwenden:** Konfigurationsvorlage, die die Standardwerte bestimmter Einstellungen überschreibt.                                                            |

=== "Nginx-Einstellungen"

    | Einstellung                     | Standard      | Kontext | Mehrfach | Beschreibung                                                                                |
    | ------------------------------- | ------------- | ------- | -------- | ------------------------------------------------------------------------------------------- |
    | `NGINX_PREFIX`                  | `/etc/nginx/` | global  | Nein     | **Nginx-Präfix:** Wo Nginx nach Konfigurationen suchen wird.                                |
    | `SERVER_NAMES_HASH_BUCKET_SIZE` |               | global  | Nein     | **Server-Namen-Hash-Bucket-Größe:** Wert für die `server_names_hash_bucket_size`-Direktive. |

### Beispielkonfigurationen

=== "Grundlegendes Produktions-Setup"

    Eine Standardkonfiguration für eine Produktionswebsite mit strenger Sicherheit:

    ```yaml
    SECURITY_MODE: "block"
    SERVER_NAME: "example.com"
    LOG_LEVEL: "notice"
    ```

=== "Entwicklungsmodus"

    Konfiguration für eine Entwicklungsumgebung mit zusätzlicher Protokollierung:

    ```yaml
    SECURITY_MODE: "detect"
    SERVER_NAME: "dev.example.com"
    LOG_LEVEL: "debug"
    ```

=== "Multisite-Konfiguration"

    Konfiguration zum Hosten mehrerer Websites:

    ```yaml
    MULTISITE: "yes"

    # Erste Website
    site1.example.com_SERVER_NAME: "site1.example.com"
    site1.example.com_SECURITY_MODE: "block"

    # Zweite Website
    site2.example.com_SERVER_NAME: "site2.example.com"
    site2.example.com_SECURITY_MODE: "detect"
    ```

=== "Stream-Server-Konfiguration"

    Konfiguration für einen TCP/UDP-Server:

    ```yaml
    SERVER_TYPE: "stream"
    SERVER_NAME: "stream.example.com"
    LISTEN_STREAM: "yes"
    LISTEN_STREAM_PORT: "1337"
    USE_TCP: "yes"
    USE_UDP: "no"
    ```

=== "Listening-Modi deaktivieren"

    Sie können bestimmte Listening-Modi deaktivieren, indem Sie die Porteinstellungen leer lassen:

    ```yaml
    # HTTP-Listening deaktivieren (nur HTTPS)
    HTTP_PORT: ""
    HTTPS_PORT: "8443"

    # HTTPS-Listening deaktivieren (nur HTTP)
    HTTP_PORT: "8080"
    HTTPS_PORT: ""

    # Stream: Nicht-SSL-Listening deaktivieren (nur SSL)
    LISTEN_STREAM_PORT: ""
    LISTEN_STREAM_PORT_SSL: "4242"

    # Stream: SSL-Listening deaktivieren (nur Nicht-SSL)
    LISTEN_STREAM_PORT: "1337"
    LISTEN_STREAM_PORT_SSL: ""
    ```

## ACME <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#acme).

STREAM-Unterstützung :white_check_mark:

Advanced ACME certificate management with custom CA support, certificate monitoring dashboard, expiry alerting, CT log monitoring, and enhanced OCSP stapling. Complements the built-in Let's Encrypt plugin.

| Einstellung                         | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| ----------------------------------- | ------------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_ACME`                          | `no`         | multisite | nein     | Enable ACME certificate management for this service using a custom ACME-compatible Certificate Authority.                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_PASSTHROUGH`                  | `no`         | multisite | nein     | Pass through ACME HTTP-01 challenge requests to the upstream server.                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_DIRECTORY_URL`                |              | multisite | nein     | ACME directory URL of the Certificate Authority (e.g. https://ca.example.com/acme/directory for Step CA, https://vault.example.com/v1/pki/acme/directory for Vault PKI).                                                                                                                                                                                                                                                                                                                         |
| `ACME_EMAIL`                        |              | multisite | nein     | Email address for ACME account registration and notifications.                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `ACME_EAB_KID`                      |              | multisite | nein     | External Account Binding Key ID (required by some CAs like Sectigo, Google Trust Services).                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_EAB_HMAC_KEY`                 |              | multisite | nein     | External Account Binding HMAC key (base64-encoded, required when EAB Key ID is set).                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_CA_CERT_PATH`                 |              | multisite | nein     | File path to the root CA certificate for private ACME servers (Step CA, Vault PKI). Required when the CA root is not in the system trust store.                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_CHALLENGE`                    | `http`       | multisite | nein     | ACME challenge type. HTTP-01 is simplest; DNS-01 is required for wildcard certificates; TLS-ALPN-01 works when port 80 is unavailable.                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_DNS_PROVIDER`                 |              | multisite | nein     | DNS provider for DNS-01 challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `ACME_DNS_CREDENTIAL_ITEM`          |              | multisite | ja       | Configuration item for the DNS provider credentials (e.g. 'cloudflare_api_token 123456'). Values can be base64 encoded.                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_DNS_CREDENTIAL_DECODE_BASE64` | `yes`        | multisite | ja       | Automatically decode base64 encoded DNS provider credentials.                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ACME_DNS_PROPAGATION`              | `default`    | multisite | nein     | Time to wait for DNS propagation in seconds for DNS challenges.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_DNS_ALIAS`                    |              | multisite | nein     | Target zone for DNS-01 CNAME delegation. ACME PRO writes a per-cert domain alias JSON map and passes it to certbot with --dns-<provider>-domain-aliases-file, so DNS credentials only need to control the alias zone. Prerequisite: each cert domain must already have a CNAME `_acme-challenge.<domain>` -> `_acme-challenge.<target>` (and the target zone must resolve). Example: 'alias.acmeplay.org'. Silently ignored on older runtimes or with incompatible DNS providers (e.g. route53). |
| `ACME_KEY_TYPE`                     | `ecdsa`      | multisite | nein     | Key type for the certificate. ECDSA is smaller and faster; RSA has broader compatibility.                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_KEY_SIZE`                     | `256`        | multisite | nein     | Key size in bits. For ECDSA: 256 or 384. For RSA: 2048 or 4096.                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ACME_PREFERRED_CHAIN`              |              | multisite | nein     | Preferred certificate chain issuer CN. Selects the preferred chain when the CA provides multiple.                                                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_RENEWAL_DAYS`                 | `30`         | multisite | nein     | Renew the certificate when it has fewer than this many days until expiry.                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `ACME_SSL_VERIFY`                   | `yes`        | multisite | nein     | Verify SSL certificates when communicating with the ACME server. Disable only for testing with self-signed CA certs.                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_WILDCARD`                     | `no`         | multisite | nein     | Request wildcard certificate (requires DNS-01 challenge). The base domain is the parent of each server name, so www.example.com yields example.com and *.example.com.                                                                                                                                                                                                                                                                                                                            |
| `ACME_DISABLE_PUBLIC_SUFFIXES`      | `yes`        | multisite | nein     | Refuse certificate requests for domains matching the Public Suffix List (recommended, default: yes).                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_MUST_STAPLE`                  | `no`         | multisite | nein     | Request the OCSP Must-Staple extension in the certificate.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_MAX_RETRIES`                  | `3`          | multisite | nein     | Number of times to retry certificate generation on failure (0 disables retries).                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `USE_ACME_MONITORING`               | `yes`        | global    | nein     | Enable certificate expiry monitoring and status tracking for all managed certificates (including OSS Let's Encrypt certificates).                                                                                                                                                                                                                                                                                                                                                                |
| `ACME_ALERT_DAYS`                   | `30 14 7 1`  | global    | nein     | Space-separated list of day thresholds that trigger expiry alerts.                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `USE_ACME_ALERT_WEBHOOK`            | `no`         | global    | nein     | Send certificate alerts via webhook.                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ACME_ALERT_WEBHOOK_URLS`           |              | global    | nein     | Space-separated list of webhook URLs for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `USE_ACME_ALERT_EMAIL`              | `no`         | global    | nein     | Send certificate alerts via email.                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ACME_ALERT_SMTP_EMAILS`            |              | global    | nein     | Space-separated list of email recipients for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `ACME_ALERT_SMTP_HOST`              |              | global    | nein     | SMTP host for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ACME_ALERT_SMTP_PORT`              | `465`        | global    | nein     | SMTP port for certificate alert emails (SSL=465, TLS=587).                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_FROM_EMAIL`        |              | global    | nein     | Sender email address for certificate alerts.                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_ALERT_SMTP_FROM_USER`         |              | global    | nein     | SMTP authentication user for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ACME_ALERT_SMTP_FROM_PASSWORD`     |              | global    | nein     | SMTP authentication password for certificate alert emails.                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `ACME_ALERT_SMTP_SSL`               | `SSL`        | global    | nein     | Connection type for certificate alert SMTP.                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_CT_MONITORING`            | `no`         | global    | nein     | Enable Certificate Transparency log monitoring. Queries crt.sh to detect unauthorized certificate issuance for your domains.                                                                                                                                                                                                                                                                                                                                                                     |
| `ACME_CT_MONITORED_DOMAINS`         |              | global    | nein     | Space-separated list of domains to monitor in CT logs. Leave empty to auto-detect from configured services.                                                                                                                                                                                                                                                                                                                                                                                      |
| `USE_ACME_OCSP_STAPLING`            | `no`         | multisite | nein     | Enable enhanced OCSP stapling with proactive response fetching and caching.                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `ACME_OCSP_CACHE_SIZE`              | `1m`         | global    | nein     | Size of the shared dictionary for OCSP response caching.                                                                                                                                                                                                                                                                                                                                                                                                                                         |

## Anti DDoS <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#anti-ddos-pro).

STREAM-Unterstützung :x:

Provides enhanced protection against DDoS attacks by analyzing and filtering suspicious traffic.

| Einstellung                  | Standardwert  | Kontext | Mehrfach | Beschreibung                                                            |
| ---------------------------- | ------------- | ------- | -------- | ----------------------------------------------------------------------- |
| `USE_ANTIDDOS`               | `no`          | global  | nein     | Enable or disable anti DDoS protection to mitigate high traffic spikes. |
| `ANTIDDOS_METRICS_DICT_SIZE` | `10M`         | global  | nein     | Size of in-memory storage for DDoS metrics (e.g., 10M, 500k).           |
| `ANTIDDOS_THRESHOLD`         | `100`         | global  | nein     | Maximum suspicious requests allowed from a single IP before blocking.   |
| `ANTIDDOS_WINDOW_TIME`       | `10`          | global  | nein     | Time window (seconds) to detect abnormal request patterns.              |
| `ANTIDDOS_STATUS_CODES`      | `429 403 444` | global  | nein     | HTTP status codes treated as suspicious for DDoS analysis.              |
| `ANTIDDOS_DISTINCT_IP`       | `5`           | global  | nein     | Minimum distinct IP count before enabling anti DDoS measures.           |

## Antibot

STREAM-Unterstützung :x:

Angreifer nutzen oft automatisierte Tools (Bots), um zu versuchen, Ihre Website auszunutzen. Zum Schutz davor enthält BunkerWeb eine „Antibot“-Funktion, die Benutzer auffordert, zu beweisen, dass sie menschlich sind. Wenn ein Benutzer die Herausforderung besteht, erhält er Zugriff auf Ihre Website. Diese Funktion ist standardmäßig deaktiviert.

So funktioniert es:

1. Wenn ein Benutzer Ihre Website besucht, prüft BunkerWeb, ob er bereits eine Antibot-Herausforderung bestanden hat.
2. Andernfalls wird der Benutzer auf eine Herausforderungsseite umgeleitet.
3. Der Benutzer muss die Herausforderung abschließen (z. B. ein CAPTCHA lösen, JavaScript ausführen).
4. Wenn die Herausforderung erfolgreich ist, wird der Benutzer auf die ursprünglich angeforderte Seite umgeleitet und kann normal navigieren.

### So verwenden Sie es

Befolgen Sie diese Schritte, um Antibot zu aktivieren und zu konfigurieren:

1. Wählen Sie einen Herausforderungstyp: Entscheiden Sie sich für den zu verwendenden Mechanismus (z. B. [captcha](#__tabbed_3_3), [hcaptcha](#__tabbed_3_5), [capjs](#__tabbed_3_8), [javascript](#__tabbed_3_2)).
2. Aktivieren Sie die Funktion: Setzen Sie den Parameter `USE_ANTIBOT` in Ihrer BunkerWeb-Konfiguration auf den gewählten Typ.
3. Konfigurieren Sie die Einstellungen: Passen Sie bei Bedarf andere `ANTIBOT_*`-Parameter an. Für reCAPTCHA, hCaptcha und Turnstile erstellen Sie ein Konto beim gewählten Dienst und erhalten Sie API-Schlüssel. Für mCaptcha und Cap.js können Sie den Anbieter selbst hosten oder einen gehosteten Dienst nutzen und anschließend den erforderlichen Site-Schlüssel und Geheimschlüssel konfigurieren.
4. Wichtig: Stellen Sie sicher, dass `ANTIBOT_URI` eine eindeutige URL Ihrer Website ist und nirgendwo anders verwendet wird.

!!! important "Über den Parameter `ANTIBOT_URI`"
    Stellen Sie sicher, dass `ANTIBOT_URI` eine eindeutige URL Ihrer Website ist und nirgendwo anders verwendet wird.

!!! info "Eine gelöste Herausforderung ist an ihren Aussteller gebunden"
    Eine gelöste Herausforderung wird nur für den Dienst, den Provider und die Verifier-Einstellungen akzeptiert, die sie ausgestellt haben: die JavaScript-Schwierigkeit oder die Zugangsdaten und URLs des Providers. Wird eine davon geändert oder die Sitzung bei einem anderen Dienst vorgelegt, ist eine neue Lösung nötig. Eine vor einem Upgrade gelöste Sitzung trägt keine davon, sodass jeder Besucher die Herausforderung nach dem Upgrade noch einmal löst.

!!! warning "Sitzungen in Cluster-Umgebungen"
    Die Antibot-Funktion verwendet Cookies, um zu verfolgen, ob ein Benutzer die Herausforderung abgeschlossen hat. Wenn Sie BunkerWeb in einem Cluster (mehrere Instanzen) betreiben, müssen Sie die Sitzungsverwaltung korrekt konfigurieren: Setzen Sie `SESSIONS_SECRET` und `SESSIONS_NAME` auf allen BunkerWeb-Instanzen auf dieselben Werte. Andernfalls könnten Benutzer aufgefordert werden, die Herausforderung zu wiederholen. Weitere Informationen zur Sitzungskonfiguration finden Sie [hier](#sessions).

### Allgemeine Parameter

Die folgenden Parameter werden von allen Herausforderungsmechanismen gemeinsam genutzt:

| Parameter              | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                       |
| :--------------------- | :----------- | :-------- | :------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_URI`          | `/challenge` | Multisite | nein     | Herausforderungs-URL: Die URL, zu der Benutzer umgeleitet werden, um die Herausforderung abzuschließen. Stellen Sie sicher, dass diese URL nicht für andere Zwecke verwendet wird. |
| `ANTIBOT_TIME_RESOLVE` | `1m`         | Multisite | nein     | Herausforderungs-Timeout: Maximale Zeit (in Sekunden) zum Abschließen der Herausforderung. Danach wird eine neue Herausforderung generiert. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `ANTIBOT_TIME_VALID`   | `1d`         | Multisite | nein     | Herausforderungs-Gültigkeit: Dauer (in Sekunden), für die eine erfolgreiche Herausforderung gültig bleibt. Nach dieser Zeit wird eine neue Herausforderung erforderlich sein. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `ANTIBOT_SUCCESS_URI`  |              | Multisite | nein     | Erfolgs-Weiterleitungs-URL: Eine feste URL, zu der Benutzer nach erfolgreichem Lösen der Herausforderung weitergeleitet werden, anstatt zur ursprünglich angeforderten Seite. Leer lassen, um Benutzer zu ihrem ursprünglichen Ziel zurückzuleiten.      |

### Ausschließen von Traffic von Herausforderungen

BunkerWeb ermöglicht es, bestimmte Benutzer, IPs oder Anfragen anzugeben, die die Antibot-Herausforderung vollständig umgehen sollen. Nützlich für vertrauenswürdige Dienste, interne Netzwerke oder Seiten, die immer zugänglich sein sollen:

| Parameter                     | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                               |
| ----------------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |          | Multisite | nein     | Ausgeschlossene URLs: Eine durch Leerzeichen getrennte Liste von URI-Regulären Ausdrücken, die die Herausforderung umgehen sollen. Muster werden gegen den normalisierten Pfad geprüft, allein oder gefolgt von `?` und dem Query-String. |
| `ANTIBOT_INCLUDE_URI`          |          | Multisite | nein     | Eingeschlossene URLs: Durch Leerzeichen getrennte PCRE-Muster für die einzigen URIs mit Herausforderung. Leer bedeutet alle URIs. Geprüft wird der normalisierte Pfad, allein oder mit `?` und Query-String. `ANTIBOT_IGNORE_URI` hat Vorrang. |
| `ANTIBOT_IGNORE_IP`           |          | Multisite | nein     | Ausgeschlossene IPs: Eine durch Leerzeichen getrennte Liste von IP-Adressen oder CIDR-Bereichen, die die Herausforderung umgehen sollen.                                                                                   |
| `ANTIBOT_IGNORE_RDNS`         |          | Multisite | nein     | Ausgeschlossene rDNS: Eine durch Leerzeichen getrennte Liste von Reverse-DNS-Suffixen, die die Herausforderung umgehen sollen.                                                                                             |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`    | Multisite | nein     | Nur öffentliche IPs: Wenn `yes`, werden rDNS-Prüfungen nur für öffentliche IPs durchgeführt.                                                                                                                               |
| `ANTIBOT_IGNORE_ASN`          |          | Multisite | nein     | Ausgeschlossene ASNs: Eine durch Leerzeichen getrennte Liste von ASN-Nummern, die die Herausforderung umgehen sollen.                                                                                                      |
| `ANTIBOT_IGNORE_USER_AGENT`   |          | Multisite | nein     | Ausgeschlossene User-Agents: Eine durch Leerzeichen getrennte Liste von User-Agent-Regex-Mustern, die die Herausforderung umgehen sollen.                                                                                  |
| `ANTIBOT_IGNORE_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, die Antibot-Challenge zu umgehen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`.                                                              |
| `ANTIBOT_IGNORE_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                                                                                        |
| `ANTIBOT_IGNORE_COUNTRY`      |          | Multisite | nein     | Ausgeschlossene Länder: Eine durch Leerzeichen getrennte Liste von ISO-3166-1-Alpha-2-Ländercodes, die die Herausforderung umgehen sollen.                                                                                 |
| `ANTIBOT_ONLY_COUNTRY`        |          | Multisite | nein     | Nur Herausforderungs-Länder: Eine durch Leerzeichen getrennte Liste von ISO-3166-1-Alpha-2-Ländercodes, die die Herausforderung erhalten müssen. Alle anderen Länder werden übersprungen.                                  |

!!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
    Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

!!! note "Verhalten der länderspezifischen Einstellungen"
      - Wenn sowohl `ANTIBOT_IGNORE_COUNTRY` als auch `ANTIBOT_ONLY_COUNTRY` gesetzt sind, hat die Ignore-Liste Vorrang – Länder, die in beiden Listen stehen, umgehen die Herausforderung.
      - Private oder unbekannte IP-Adressen umgehen die Herausforderung, wenn `ANTIBOT_ONLY_COUNTRY` gesetzt ist, da kein Ländercode ermittelt werden kann.

!!! tip "Challenge-Zustand über Subdomains hinweg teilen"
    Der Antibot-Zustand (einschließlich `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` und `cookie`) wird im BunkerWeb-[Sitzungs-Cookie](#sessions) gespeichert. Standardmäßig ist dieses Cookie auf genau den Host beschränkt, der es gesetzt hat. Das bedeutet: Wenn ein Benutzer die Herausforderung auf `a.example.com` löst, muss er sie auf `b.example.com` erneut lösen. Damit die Herausforderung einmal für alle gleichrangigen Subdomains derselben registrierbaren Domain gelöst werden kann, setzen Sie [`SESSIONS_DOMAIN`](#sessions) **für jeden relevanten Server** auf die Parent-Domain (zum Beispiel `example.com`). `SESSIONS_DOMAIN` ist eine Multisite-Einstellung – konfigurieren Sie sie pro Server, damit nicht verwandte Mandanten auf derselben BunkerWeb-Instanz niemals ein mandantenübergreifendes `Domain`-Attribut erhalten.

!!! warning "Ignore-Muster am Pfadanfang verankern"
    `ANTIBOT_IGNORE_URI` wird zweimal abgeglichen: gegen den normalisierten Pfad, dann gegen diesen Pfad, verbunden mit `?` und dem vom Client gesendeten Query-String. Ein Muster, das nicht am Anfang verankert ist, etwa `\.css$` oder `/static/`, kann daher innerhalb einer präparierten Query passen (`/login?a=x.css`, `/login?next=/static/`) und die Herausforderung umgehen. Beginnen Sie das Muster mit `^` und verhindern Sie mit `[^?]*`, dass es über den Pfad hinausreicht: `^/static/` oder `^[^?]*\.css$`.

Beispiele:

- `ANTIBOT_INCLUDE_URI=^/search(/|$) ^/login(/|$)`
  Fordert nur für `/search`, `/login` und ihre Unterpfade eine Lösung; eine leere Liste gilt für alle URIs. Muster sind nicht verankert, daher passt `^/search` allein auch auf `/searchengine`.

- `ANTIBOT_IGNORE_URI: "^/api/ ^/webhook/ ^/assets/"`
  Schließt alle URIs aus, die mit `/api/`, `/webhook/` oder `/assets/` beginnen.

- `ANTIBOT_IGNORE_URI: "^/index[.]php[?]a=b&c=d$"`
  Schließt exakt die Anfrage `/index.php?a=b&c=d` von der Antibot-Herausforderung aus.

- `ANTIBOT_IGNORE_IP: "192.168.1.0/24 10.0.0.1"`
  Schließt das interne Netzwerk `192.168.1.0/24` und die spezifische IP `10.0.0.1` aus.

- `ANTIBOT_IGNORE_RDNS: ".googlebot.com .bingbot.com"`
  Schließt Anfragen von Hosts aus, deren Reverse-DNS auf `googlebot.com` oder `bingbot.com` endet.

!!! info "Vorwärts-bestätigtes Reverse-DNS (FCrDNS)"
    `ANTIBOT_IGNORE_RDNS`-Suffixe werden vorwärts bestätigt: Der passende PTR-Hostname wird zurück zu einer IP-Adresse aufgelöst, und die Herausforderung wird nur dann übersprungen, wenn diese mit der Client-IP übereinstimmt. Ein PTR-Eintrag, der nicht vorwärts bestätigt werden kann, wird als möglicher Spoofing-Versuch behandelt, und die Herausforderung wird weiterhin erzwungen. Dies verhindert, dass ein Angreifer, der seinen eigenen PTR-Eintrag kontrolliert, diesen auf ein ignoriertes Suffix (zum Beispiel `.googlebot.com`) setzt, um die Herausforderung zu umgehen.

- `ANTIBOT_IGNORE_ASN: "15169 8075"`
  Schließt Anfragen von den ASNs 15169 (Google) und 8075 (Microsoft) aus.

- `ANTIBOT_IGNORE_USER_AGENT: "^Mozilla.+Chrome.+Safari"`
  Schließt Anfragen aus, deren User-Agent dem angegebenen Regex-Muster entspricht.

- `ANTIBOT_IGNORE_COUNTRY: "US CA"`
  Umgeht die Antibot-Herausforderung für Besucher aus den USA oder Kanada.

- `ANTIBOT_ONLY_COUNTRY: "CN RU"`
  Stellt nur Besucher aus China oder Russland vor die Herausforderung. Anfragen aus anderen Ländern (oder privaten IP-Bereichen) überspringen die Herausforderung.

### Herausforderungsmechanismen

=== "Cookie"

    Die Cookie-Herausforderung ist ein leichter Mechanismus, der auf der Installation eines Cookies im Browser des Benutzers basiert. Wenn ein Benutzer auf die Website zugreift, sendet der Server ein Cookie an den Client. Bei nachfolgenden Anfragen überprüft der Server das Vorhandensein dieses Cookies, um zu bestätigen, dass der Benutzer legitim ist. Diese Methode ist einfach und effektiv für einen grundlegenden Schutz vor Bots, ohne zusätzliche Benutzerinteraktion zu erfordern.

    **So funktioniert es:**

    1. Der Server generiert ein eindeutiges Cookie und sendet es an den Client.
    2. Der Client muss das Cookie bei nachfolgenden Anfragen zurücksenden.
    3. Wenn das Cookie fehlt oder ungültig ist, wird der Benutzer auf die Herausforderungsseite umgeleitet.

    **Parameter:**

    | Parameter     | Standard | Kontext   | Mehrfach | Beschreibung                                                                  |
    | :------------ | :------- | :-------- | :------- | :---------------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`     | Multisite | nein     | Antibot aktivieren: Auf `cookie` setzen, um diesen Mechanismus zu aktivieren. |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "JavaScript"

    Die JavaScript-Herausforderung fordert den Client auf, eine Rechenaufgabe mithilfe von JavaScript zu lösen. Dieser Mechanismus stellt sicher, dass der Client JavaScript aktiviert hat und den erforderlichen Code ausführen kann, was für die meisten Bots in der Regel nicht möglich ist.

    **So funktioniert es:**

    1. Der Server sendet ein JavaScript-Skript an den Client.
    2. Das Skript führt eine Rechenaufgabe aus (z. B. einen Hash) und übermittelt das Ergebnis an den Server.
    3. Der Server überprüft das Ergebnis, um die Legitimität des Clients zu bestätigen.

    **Hauptmerkmale:**

    - Die Herausforderung generiert dynamisch eine einzigartige Aufgabe für jeden Client.
    - Die Rechenaufgabe beinhaltet ein Hashing mit spezifischen Bedingungen (z. B. das Finden eines Hashes mit einem bestimmten Präfix).

    Die Kosten der Herausforderung werden über `ANTIBOT_JAVASCRIPT_DIFFICULTY` festgelegt, in führenden Null-Bits (16 bis 28, Standard 16); jedes zusätzliche Bit verdoppelt die durchschnittliche Lösungszeit. Wenn Sie PRO-eigene JavaScript-Herausforderungsseiten verwenden, regenerieren Sie diese, bevor Sie diese Einstellung über den Standardwert hinaus erhöhen, sonst belegen sie weiterhin die alte, niedrigere Schwierigkeit und werden abgelehnt.

    **Parameter:**

    | Parameter     | Standard | Kontext   | Mehrfach | Beschreibung                                                                      |
    | :------------ | :------- | :-------- | :------- | :-------------------------------------------------------------------------------- |
    | `USE_ANTIBOT` | `no`     | Multisite | nein     | Antibot aktivieren: Auf `javascript` setzen, um diesen Mechanismus zu aktivieren. |
    | `ANTIBOT_JAVASCRIPT_DIFFICULTY`   | `16`     | Multisite | nein     | JavaScript-Schwierigkeit: Proof-of-Work-Schwierigkeit in führenden Null-Bits (16 bis 28). |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "Captcha"

    Die Captcha-Herausforderung ist ein hauseigener Mechanismus, der bildbasierte Herausforderungen generiert, die vollständig in Ihrer BunkerWeb-Umgebung gehostet werden. Er testet die Fähigkeit der Benutzer, zufällige Zeichen zu erkennen und zu interpretieren, wodurch sichergestellt wird, dass automatisierte Bots effektiv blockiert werden, ohne auf externe Dienste angewiesen zu sein.

    **So funktioniert es:**

    1. Der Server generiert ein CAPTCHA-Bild mit zufälligen Zeichen.
    2. Der Benutzer muss die im Bild angezeigten Zeichen in ein Textfeld eingeben.
    3. Der Server validiert die Benutzereingabe anhand des generierten CAPTCHAs.

    **Hauptmerkmale:**

    - Vollständig selbst gehostet, wodurch die Notwendigkeit von Drittanbieter-APIs entfällt.
    - Dynamisch generierte Herausforderungen gewährleisten die Einzigartigkeit für jede Benutzersitzung.
    - Verwendet einen anpassbaren Zeichensatz für die CAPTCHA-Generierung.

    **Unterstützte Zeichen:**

    Das CAPTCHA-System unterstützt die folgenden Zeichentypen:

    - **Buchstaben:** Alle Kleinbuchstaben (a-z) und Großbuchstaben (A-Z)
    - **Ziffern:** 2, 3, 4, 5, 6, 7, 8, 9 (schließt 0 und 1 aus, um Verwechslungen zu vermeiden)
    - **Sonderzeichen:** ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„```

    Eine vollständige Liste der unterstützten Zeichen finden Sie in der [Zeichentabelle der für das CAPTCHA verwendeten Schriftart](https://www.dafont.com/moms-typewriter.charmap?back=theme).

    **Parameter:**

    | Parameter                  | Standard                                               | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                              |
    | :------------------------- | :----------------------------------------------------- | :-------- | :------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`              | `no`                                                   | Multisite | nein     | **Antibot aktivieren:** Auf `captcha` setzen, um diesen Mechanismus zu aktivieren.                                                                                                                                                                        |
    | `ANTIBOT_CAPTCHA_ALPHABET` | `abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ` | Multisite | nein     | **Captcha-Alphabet:** Eine Zeichenkette, die zur Generierung des CAPTCHAs verwendet werden soll. Unterstützte Zeichen: alle Buchstaben (a-z, A-Z), die Ziffern 2-9 (schließt 0 und 1 aus) und die Sonderzeichen: ```+-/=%"'&_(),.;:?!§`^ÄÖÜßäöüé''‚""„``` |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "reCAPTCHA"

    Googles reCAPTCHA bietet eine Benutzervalidierung, die im Hintergrund (v3) ausgeführt wird, um eine Verhaltensbewertung zuzuweisen. Eine Bewertung unterhalb des konfigurierten Schwellenwerts löst eine zusätzliche Überprüfung aus oder blockiert die Anfrage. Bei sichtbaren Herausforderungen (v2) müssen Benutzer mit dem reCAPTCHA-Widget interagieren, bevor sie fortfahren können.

    Es gibt jetzt zwei Möglichkeiten, reCAPTCHA zu integrieren:
    - Die klassische Version (Site-/Geheimschlüssel, v2/v3-Verifizierungsendpunkt)
    - Die neue Version mit Google Cloud (Projekt-ID + API-Schlüssel). Die klassische Version bleibt verfügbar und kann mit `ANTIBOT_RECAPTCHA_CLASSIC` aktiviert werden.

    Für die klassische Version erhalten Sie Ihre Site- und Geheimschlüssel über die [Google reCAPTCHA Admin-Konsole](https://www.google.com/recaptcha/admin).
    Für die neue Version erstellen Sie einen reCAPTCHA-Schlüssel in Ihrem Google Cloud-Projekt und verwenden Sie die Projekt-ID sowie einen API-Schlüssel (siehe [Google Cloud reCAPTCHA-Konsole](https://console.cloud.google.com/security/recaptcha)). Ein Site-Schlüssel ist immer erforderlich.

    **Parameter:**

    | Parameter                      | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                     |
    | :----------------------------- | :------- | :-------- | :------- | :------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                  | `no`     | Multisite | nein     | Antibot aktivieren: Auf `recaptcha` setzen, um diesen Mechanismus zu aktivieren.                                                 |
    | `ANTIBOT_RECAPTCHA_CLASSIC`    | `yes`    | Multisite | nein     | Klassisches reCAPTCHA verwenden. Auf `no` setzen, um die neue Google Cloud-basierte Version zu verwenden.                        |
    | `ANTIBOT_RECAPTCHA_SITEKEY`    |          | Multisite | nein     | reCAPTCHA Site-Schlüssel. Für beide Versionen erforderlich.                                                                      |
    | `ANTIBOT_RECAPTCHA_SECRET`     |          | Multisite | nein     | reCAPTCHA Geheimschlüssel. Nur für die klassische Version erforderlich.                                                          |
    | `ANTIBOT_RECAPTCHA_PROJECT_ID` |          | Multisite | nein     | Google Cloud Projekt-ID. Nur für die neue Version erforderlich.                                                                  |
    | `ANTIBOT_RECAPTCHA_API_KEY`    |          | Multisite | nein     | Google Cloud API-Schlüssel, der zum Aufrufen der reCAPTCHA Enterprise API verwendet wird. Nur für die neue Version erforderlich. |
    | `ANTIBOT_RECAPTCHA_JA3`        |          | Multisite | nein     | Optionaler JA3 TLS-Fingerabdruck, der in Enterprise-Bewertungen enthalten sein soll.                                             |
    | `ANTIBOT_RECAPTCHA_JA4`        |          | Multisite | nein     | Optionaler JA4 TLS-Fingerabdruck, der in Enterprise-Bewertungen enthalten sein soll.                                             |
    | `ANTIBOT_RECAPTCHA_SCORE`      | `0.7`    | Multisite | nein     | Mindestpunktzahl, die zum Bestehen erforderlich ist (gilt für klassische v3 und die neue Version).                               |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "hCaptcha"

    Wenn aktiviert, bietet hCaptcha eine effektive Alternative zu reCAPTCHA, indem es Benutzerinteraktionen überprüft, ohne auf einen Bewertungsmechanismus angewiesen zu sein. Es fordert Benutzer mit einem einfachen, interaktiven Test heraus, um ihre Legitimität zu bestätigen.

    Um hCaptcha mit BunkerWeb zu integrieren, müssen Sie die erforderlichen Anmeldeinformationen vom hCaptcha-Dashboard unter [hCaptcha](https://www.hcaptcha.com) abrufen. Diese Informationen umfassen einen Site-Schlüssel und einen Geheimschlüssel.

    **Parameter:**

    | Parameter                  | Standard | Kontext   | Mehrfach | Beschreibung                                                                    |
    | :------------------------- | :------- | :-------- | :------- | :------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`              | `no`     | Multisite | nein     | Antibot aktivieren: Auf `hcaptcha` setzen, um diesen Mechanismus zu aktivieren. |
    | `ANTIBOT_HCAPTCHA_SITEKEY` |          | Multisite | nein     | hCaptcha Site-Schlüssel.                                                        |
    | `ANTIBOT_HCAPTCHA_SECRET`  |          | Multisite | nein     | hCaptcha Geheimschlüssel.                                                       |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "Turnstile"

    Turnstile ist ein moderner, datenschutzfreundlicher Herausforderungsmechanismus, der auf der Technologie von Cloudflare basiert, um automatisierten Traffic zu erkennen und zu blockieren. Er validiert Benutzerinteraktionen transparent und im Hintergrund, wodurch die Reibung für legitime Benutzer reduziert und Bots effektiv abgeschreckt werden.

    Um Turnstile mit BunkerWeb zu integrieren, stellen Sie sicher, dass Sie die erforderlichen Anmeldeinformationen von [Cloudflare Turnstile](https://www.cloudflare.com/turnstile) erhalten.

    **Parameter:**

    | Parameter                   | Standard | Kontext   | Mehrfach | Beschreibung                                                                     |
    | :-------------------------- | :------- | :-------- | :------- | :------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`               | `no`     | Multisite | nein     | Antibot aktivieren: Auf `turnstile` setzen, um diesen Mechanismus zu aktivieren. |
    | `ANTIBOT_TURNSTILE_SITEKEY` |          | Multisite | nein     | Turnstile Site-Schlüssel (Cloudflare).                                           |
    | `ANTIBOT_TURNSTILE_SECRET`  |          | Multisite | nein     | Turnstile Geheimschlüssel (Cloudflare).                                          |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "mCaptcha"

    mCaptcha ist ein alternativer CAPTCHA-Herausforderungsmechanismus, der die Legitimität von Benutzern überprüft, indem er einen interaktiven Test präsentiert, ähnlich wie andere Antibot-Lösungen. Wenn aktiviert, fordert es Benutzer mit einem von mCaptcha bereitgestellten CAPTCHA heraus, um sicherzustellen, dass nur authentische Benutzer die automatisierten Sicherheitskontrollen umgehen.

    mCaptcha ist datenschutzfreundlich konzipiert. Es ist vollständig DSGVO-konform und stellt sicher, dass alle am Herausforderungsprozess beteiligten Benutzerdaten strenge Datenschutzstandards erfüllen. Darüber hinaus bietet mCaptcha die Flexibilität, selbst gehostet zu werden, sodass Organisationen die volle Kontrolle über ihre Daten und Infrastruktur behalten. Diese Selbsthosting-Fähigkeit verbessert nicht nur den Datenschutz, sondern optimiert auch die Leistung und Anpassung an spezifische Bereitstellungsanforderungen.

    Um mCaptcha mit BunkerWeb zu integrieren, müssen Sie die erforderlichen Anmeldeinformationen von der [mCaptcha-Plattform](https://mcaptcha.org/) oder Ihrem eigenen Anbieter abrufen. Diese Informationen umfassen einen Site-Schlüssel und einen Geheimschlüssel zur Überprüfung.

    **Parameter:**

    | Parameter                  | Standard                    | Kontext   | Mehrfach | Beschreibung                                                                    |
    | :------------------------- | :-------------------------- | :-------- | :------- | :------------------------------------------------------------------------------ |
    | `USE_ANTIBOT`              | `no`                        | Multisite | nein     | Antibot aktivieren: Auf `mcaptcha` setzen, um diesen Mechanismus zu aktivieren. |
    | `ANTIBOT_MCAPTCHA_SITEKEY` |                             | Multisite | nein     | mCaptcha Site-Schlüssel.                                                        |
    | `ANTIBOT_MCAPTCHA_SECRET`  |                             | Multisite | nein     | mCaptcha Geheimschlüssel.                                                       |
    | `ANTIBOT_MCAPTCHA_URL`     | `https://demo.mcaptcha.org` | Multisite | nein     | Zu verwendende Domain für mCaptcha.                                             |

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "Cap.js"

    [Cap.js](https://capjs.js.org/) ist ein selbst gehostetes, quelloffenes, datenschutzfreundliches Proof-of-Work-CAPTCHA. Statt die Überprüfung an einen Drittanbieter auszulagern, betreiben Sie den Cap.js-Server selbst; BunkerWeb prüft die Tokens gegen diesen Server.

    Verwenden Sie die Frontend-URL für den browserseitig erreichbaren Endpunkt, der das Widget ausliefert. Wenn BunkerWeb den Cap.js-Server über eine interne Adresse erreicht, setzen Sie die Backend-URL auf diesen internen Endpunkt; andernfalls lassen Sie sie leer, und BunkerWeb nutzt die Frontend-URL für `/siteverify`.

    **Parameter:**

    | Parameter                    | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                         |
    | :--------------------------- | :------- | :-------- | :------- | :------------------------------------------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                | `no`     | Multisite | nein     | Antibot aktivieren: Auf `capjs` setzen, um diesen Mechanismus zu aktivieren.                                         |
    | `ANTIBOT_CAPJS_FRONTEND_URL` |          | Multisite | nein     | Browserseitig erreichbare URL des Cap.js-Servers, der das Widget ausliefert.                                         |
    | `ANTIBOT_CAPJS_BACKEND_URL`  |          | Multisite | nein     | Optionale interne URL, die BunkerWeb für `/siteverify` nutzt; fällt auf die Frontend-URL zurück, wenn sie leer ist.  |
    | `ANTIBOT_CAPJS_SITEKEY`      |          | Multisite | nein     | Cap.js Site-Schlüssel.                                                                                               |
    | `ANTIBOT_CAPJS_SECRET`       |          | Multisite | nein     | Cap.js Geheimschlüssel, mit dem BunkerWeb Tokens überprüft.                                                          |

    !!! note "Anforderungen an den Betrieb"
        - Verwenden Sie in Produktion HTTPS für `ANTIBOT_CAPJS_FRONTEND_URL`. Der Browser-Worker benötigt `crypto.subtle` in einem sicheren Kontext, und HTTPS verhindert MITM-Manipulationen am Widget.
        - Konfigurieren Sie CORS für den Cap.js-Site-Schlüssel, damit der geschützte Origin erlaubt ist.
        - Setzen Sie `ANTIBOT_CAPJS_FRONTEND_URL` und `ANTIBOT_CAPJS_BACKEND_URL` nur auf den Origin: Schema, Host und optionaler Port, ohne Pfad.
        - Verwenden Sie das Cap.js-Widget **0.1.48 oder neuer**. BunkerWeb liefert eine strikte, nonce-basierte CSP aus; ältere Widgets brechen Instrumentierungs-Challenges, weil das eingebettete `<script>` im isolierten `srcdoc`-iframe den Nonce nicht weitergibt. Wenn Sie `tiago2/cap` selbst hosten, pinnen Sie ein aktuelles Tag (z. B. `tiago2/cap:3.1.2` oder neuer) oder setzen Sie `WIDGET_VERSION` auf `0.1.48` oder neuer.
        - Das Selbsthosten von `hashwx.wasm` unter einer strikten CSP erfordert das Cap.js-Widget **0.1.58 oder neuer**.
        - Cap.js-**Instrumentierungs-Challenges** (standardmäßig aktiv) führen vom Server geliefertes JavaScript über `eval` aus, das ein Nonce nicht autorisieren kann. BunkerWeb führt das Widget in einem isolierten, gleichdomänigen iframe aus, das das nötige `'unsafe-eval'` trägt, sodass die Haupt-Challenge-Seite eine strikte, eval-freie CSP behält — keine Konfiguration erforderlich.

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

### Herausforderungen auf der Berichtsseite

Jede von Antibot ausgelieferte Herausforderungsseite wird als Bericht erfasst und erscheint in der Spalte **Grund** der Berichtsseite als *Antibot challenge (captcha) served*, samt verwendetem Anbieter. BunkerWeb beantwortet eine Herausforderung selbst mit einem 200, statt die Anfrage an Ihre Anwendung weiterzureichen; der Bericht wird deshalb anhand seines Grundes und nicht anhand seines Status behalten — der Berichtsfilter behält sonst nur Blockierungen (4xx), Erkennungen und blockierte Stream-Sitzungen.

Antibot fordert jeden nicht identifizierten Besucher eines geschützten Dienstes heraus, nicht nur verdächtige, also entsteht ein Bericht pro ausgelieferter Herausforderung — deutlich mehr als bei einem Blacklist-Treffer oder einer CrowdSec-Entscheidung. Zuerst füllt sich `METRICS_MAX_BLOCKED_REQUESTS` — der In-Memory-Puffer pro Worker, standardmäßig `1k` (bzw. `METRICS_MAX_BLOCKED_REQUESTS_REDIS`, `10k`, bei Verwendung von Redis). Ist er voll, wird das Älteste zuerst verworfen, also echte blockierte Anfragen zugunsten von Herausforderungen; erhöhen Sie ihn daher zuerst. Passen Sie danach `METRICS_RETENTION_DAYS` und `METRICS_RETENTION_MAX_ROWS` für den gespeicherten Verlauf an, oder setzen Sie `METRICS_PERSIST_TO_DB=no`, wenn Sie diesen Verlauf gar nicht speichern möchten. Die Analyse-Tabs der Berichtsseite sind nicht betroffen: eine ausgelieferte Herausforderung erscheint im Ereignisprotokoll, zählt aber nie als Blockierung und taucht daher weder unter **Top-Angreifer** noch auf der Bedrohungskarte auf.

### Konfigurationsbeispiele

=== "Cookie-Herausforderung"

    ```yaml
    USE_ANTIBOT: "cookie"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "JavaScript-Herausforderung"

    ```yaml
    USE_ANTIBOT: "javascript"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Captcha-Herausforderung"

    ```yaml
    USE_ANTIBOT: "captcha"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ANTIBOT_CAPTCHA_ALPHABET: "23456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ```

    Hinweis: Das obige Beispiel verwendet die Ziffern 2-9 und alle Buchstaben, die häufig für CAPTCHAs verwendet werden. Sie können das Alphabet bei Bedarf anpassen, um Sonderzeichen einzuschließen.

=== "Klassische reCAPTCHA-Herausforderung"

    Beispielkonfiguration für das klassische reCAPTCHA (Site-/Geheimschlüssel):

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

=== "reCAPTCHA-Herausforderung (neu)"

    Beispielkonfiguration für das neue Google Cloud-basierte reCAPTCHA (Projekt-ID + API-Schlüssel):

    ```yaml
    USE_ANTIBOT: "recaptcha"
    ANTIBOT_RECAPTCHA_CLASSIC: "no"
    ANTIBOT_RECAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_RECAPTCHA_PROJECT_ID: "your-gcp-project-id"
    ANTIBOT_RECAPTCHA_API_KEY: "your-gcp-api-key"
    # Optionale Fingerabdrücke zur Verbesserung der Enterprise-Bewertungen
    # ANTIBOT_RECAPTCHA_JA3: "<ja3-fingerprint>"
    # ANTIBOT_RECAPTCHA_JA4: "<ja4-fingerprint>"
    ANTIBOT_RECAPTCHA_SCORE: "0.7"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "hCaptcha-Herausforderung"

    ```yaml
    USE_ANTIBOT: "hcaptcha"
    ANTIBOT_HCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_HCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Turnstile-Herausforderung"

    ```yaml
    USE_ANTIBOT: "turnstile"
    ANTIBOT_TURNSTILE_SITEKEY: "your-site-key"
    ANTIBOT_TURNSTILE_SECRET: "your-secret-key"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "mCaptcha-Herausforderung"

    ```yaml
    USE_ANTIBOT: "mcaptcha"
    ANTIBOT_MCAPTCHA_SITEKEY: "your-site-key"
    ANTIBOT_MCAPTCHA_SECRET: "your-secret-key"
    ANTIBOT_MCAPTCHA_URL: "https://demo.mcaptcha.org"
    ANTIBOT_URI: "/challenge"
    ANTIBOT_TIME_RESOLVE: "60"
    ANTIBOT_TIME_VALID: "86400"
    ```

=== "Cap.js-Herausforderung"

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

## Auth basic

STREAM-Unterstützung :x:

Das Auth Basic-Plugin bietet eine HTTP-Basisauthentifizierung zum Schutz Ihrer Website oder bestimmter Ressourcen. Diese Funktion fügt eine zusätzliche Sicherheitsebene hinzu, indem sie von den Benutzern die Eingabe eines Benutzernamens und eines Passworts verlangt, bevor sie auf geschützte Inhalte zugreifen können. Diese Art der Authentifizierung ist einfach zu implementieren und wird von den Browsern weitgehend unterstützt.

**So funktioniert es:**

1.  Wenn ein Benutzer versucht, auf einen geschützten Bereich Ihrer Website zuzugreifen, sendet der Server eine Authentifizierungsaufforderung.
2.  Der Browser zeigt ein Anmeldedialogfeld an, in dem der Benutzer zur Eingabe von Benutzername und Passwort aufgefordert wird.
3.  Der Benutzer gibt seine Anmeldedaten ein, die an den Server gesendet werden.
4.  Wenn die Anmeldeinformationen gültig sind, erhält der Benutzer Zugriff auf den angeforderten Inhalt.
5.  Wenn die Anmeldeinformationen ungültig sind, wird dem Benutzer eine Fehlermeldung mit dem Statuscode 401 Unauthorized angezeigt.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Auth Basic-Authentifizierung zu aktivieren und zu konfigurieren:

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `USE_AUTH_BASIC` in Ihrer BunkerWeb-Konfiguration auf `yes`.
2.  **Wählen Sie den Schutzumfang:** Entscheiden Sie, ob Sie Ihre gesamte Website oder nur bestimmte URLs schützen möchten, indem Sie die Einstellung `AUTH_BASIC_LOCATION` konfigurieren.
3.  **Anmeldeinformationen definieren:** Richten Sie mindestens ein Paar aus Benutzername und Passwort mit den Einstellungen `AUTH_BASIC_USER` und `AUTH_BASIC_PASSWORD` ein.
4.  **Passen Sie die Nachricht an:** Ändern Sie optional den `AUTH_BASIC_TEXT`, um eine benutzerdefinierte Nachricht in der Anmeldeaufforderung anzuzeigen.

### Konfigurationseinstellungen

| Einstellung           | Standard          | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                |
| --------------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_AUTH_BASIC`      | `no`              | multisite | nein     | **Auth Basic aktivieren:** Auf `yes` setzen, um die Basisauthentifizierung zu aktivieren.                                                                                                                                                   |
| `AUTH_BASIC_LOCATION` | `sitewide`        | multisite | nein     | **Schutzumfang:** Auf `sitewide` setzen, um die gesamte Website zu schützen, oder einen URL-Pfad angeben (z.B. `/admin`), um nur bestimmte Bereiche zu schützen. Sie können auch Nginx-Stil Modifikatoren verwenden (`=`, `~`, `~*`, `^~`). |
| `AUTH_BASIC_USER`     | `changeme`        | multisite | ja       | **Benutzername:** Der für die Authentifizierung erforderliche Benutzername. Sie können mehrere Paare aus Benutzername und Passwort definieren. Doppelpunkte und Zeilenumbrüche sind in Benutzernamen nicht erlaubt. |
| `AUTH_BASIC_PASSWORD` | `changeme`        | multisite | ja       | **Passwort:** Das für die Authentifizierung erforderliche Passwort. Passwörter werden mit scrypt für maximale Sicherheit gehasht.                                                                                                           |
| `AUTH_BASIC_TEXT`     | `Restricted area` | multisite | nein     | **Aufforderungstext:** Die Nachricht, die in der dem Benutzer angezeigten Authentifizierungsaufforderung erscheint.                                                                                                                         |

!!! warning "Sicherheitshinweise"
    Die HTTP-Basisauthentifizierung überträgt Anmeldeinformationen, die in Base64 kodiert (nicht verschlüsselt) sind. Obwohl dies bei Verwendung über HTTPS akzeptabel ist, sollte es über reines HTTP nicht als sicher angesehen werden. Aktivieren Sie immer SSL/TLS, wenn Sie die Basisauthentifizierung verwenden.

!!! tip "Verwendung mehrerer Anmeldeinformationen"
    Sie können mehrere Paare aus Benutzername/Passwort für den Zugriff konfigurieren. Jede `AUTH_BASIC_USER`-Einstellung sollte eine entsprechende `AUTH_BASIC_PASSWORD`-Einstellung haben. Das Standardpaar `changeme` / `changeme` wird ignoriert, sobald ein weiteres Paar konfiguriert ist; setzen Sie `AUTH_BASIC_USER` und `AUTH_BASIC_PASSWORD` ohne Suffix auf eigene Werte, um es zu behalten.

### Beispielkonfigurationen

=== "Schutz der gesamten Website"

    So schützen Sie Ihre gesamte Website mit einem einzigen Satz von Anmeldeinformationen:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Schutz bestimmter Bereiche"

    Um nur einen bestimmten Pfad zu schützen, wie z.B. ein Admin-Panel:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "/admin"
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "secure_password"
    AUTH_BASIC_TEXT: "Admin Access Only"
    ```

=== "Mehrere Benutzer"

    So richten Sie mehrere Benutzer mit unterschiedlichen Anmeldeinformationen ein:

    ```yaml
    USE_AUTH_BASIC: "yes"
    AUTH_BASIC_LOCATION: "sitewide"
    AUTH_BASIC_TEXT: "Staff Area"

    # Erster Benutzer
    AUTH_BASIC_USER: "admin"
    AUTH_BASIC_PASSWORD: "admin_password"

    # Zweiter Benutzer
    AUTH_BASIC_USER_2: "editor"
    AUTH_BASIC_PASSWORD_2: "editor_password"

    # Dritter Benutzer
    AUTH_BASIC_USER_3: "viewer"
    AUTH_BASIC_PASSWORD_3: "viewer_password"
    ```

## Backup

STREAM-Unterstützung :white_check_mark:

Das Backup-Plugin bietet eine automatisierte Backup-Lösung zum Schutz Ihrer BunkerWeb-Daten. Diese Funktion gewährleistet die Sicherheit und Verfügbarkeit Ihrer wichtigen Datenbank, indem sie regelmäßige Backups nach Ihrem bevorzugten Zeitplan erstellt. Backups werden an einem bestimmten Ort gespeichert und können sowohl durch automatisierte Prozesse als auch durch manuelle Befehle einfach verwaltet werden.

**So funktioniert es:**

1.  Ihre Datenbank wird automatisch gemäß dem von Ihnen festgelegten Zeitplan (täglich, wöchentlich oder monatlich) gesichert.
2.  Backups werden in einem angegebenen Verzeichnis auf Ihrem System gespeichert.
3.  Alte Backups werden automatisch basierend auf Ihren Aufbewahrungseinstellungen rotiert.
4.  Sie können jederzeit manuell Backups erstellen, vorhandene Backups auflisten oder eine Wiederherstellung aus einem Backup durchführen.
5.  Vor jeder Wiederherstellung wird der aktuelle Zustand als Sicherheitsmaßnahme automatisch gesichert.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Backup-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Backup-Funktion ist standardmäßig aktiviert. Bei Bedarf können Sie dies mit der Einstellung `USE_BACKUP` steuern.
2.  **Backup-Zeitplan konfigurieren:** Wählen Sie mit dem Parameter `BACKUP_SCHEDULE`, wie oft Backups durchgeführt werden sollen.
3.  **Aufbewahrungsrichtlinie festlegen:** Geben Sie mit der Einstellung `BACKUP_ROTATION` an, wie viele Backups aufbewahrt werden sollen. Welche davon aufbewahrt werden, entscheidet `BACKUP_ROTATION_STRATEGY`, standardmäßig `hanoi`.
4.  **Speicherort festlegen:** Wählen Sie mit der Einstellung `BACKUP_DIRECTORY`, wo die Backups gespeichert werden sollen.
5.  **CLI-Befehle verwenden:** Verwalten Sie Backups bei Bedarf manuell mit den `bwcli plugin backup`-Befehlen.

### Konfigurationseinstellungen

| Einstellung        | Standard                     | Kontext | Mehrfach | Beschreibung                                                                                                         |
| ------------------ | ---------------------------- | ------- | -------- | -------------------------------------------------------------------------------------------------------------------- |
| `USE_BACKUP`       | `yes`                        | global  | nein     | **Backup aktivieren:** Auf `yes` setzen, um automatische Backups zu aktivieren.                                      |
| `BACKUP_SCHEDULE`  | `daily`                      | global  | nein     | **Backup-Frequenz:** Wie oft Backups durchgeführt werden sollen. Optionen: `daily`, `weekly` oder `monthly`.         |
| `BACKUP_ROTATION`  | `7`                          | global  | nein     | **Backup-Aufbewahrung:** Die Anzahl der aufzubewahrenden Backup-Dateien. Backups über diese Anzahl hinaus werden automatisch gelöscht. |
| `BACKUP_ROTATION_STRATEGY` | `hanoi`              | global  | nein     | **Rotationsstrategie:** Wie Backups zum Löschen ausgewählt werden, sobald das Limit erreicht ist. `hanoi` behält eine Türme-von-Hanoi-Leiter — fein nahe der Gegenwart, exponentiell gröber weiter zurück; `fifo` behält die neuesten. Beide behalten dieselbe Anzahl an Dateien. |
| `BACKUP_DIRECTORY` | `/var/lib/bunkerweb/backups` | global  | nein     | **Backup-Speicherort:** Das Verzeichnis, in dem die Backup-Dateien gespeichert werden.                               |

### Befehlszeilenschnittstelle

Das Backup-Plugin bietet mehrere CLI-Befehle zur Verwaltung Ihrer Backups:

```bash
# Alle verfügbaren Backups auflisten
bwcli plugin backup list

# Ein manuelles Backup erstellen
bwcli plugin backup save

# Ein Backup an einem benutzerdefinierten Ort erstellen
bwcli plugin backup save --directory /pfad/zum/benutzerdefinierten/ort

# Aus dem neuesten Backup wiederherstellen
bwcli plugin backup restore

# Aus einer bestimmten Backup-Datei wiederherstellen
bwcli plugin backup restore /pfad/zum/backup/backup-sqlite-2023-08-15_12-34-56.zip
```

!!! tip "Sicherheit geht vor"
    Vor jeder Wiederherstellung erstellt das Backup-Plugin automatisch ein Backup des aktuellen Zustands Ihrer Datenbank an einem temporären Ort. Dies bietet eine zusätzliche Absicherung für den Fall, dass Sie die Wiederherstellung rückgängig machen müssen. Der Pfad dieses Sicherheits-Dumps wird protokolliert. Eine fehlgeschlagene Wiederherstellung lässt SQLite und PostgreSQL unverändert: Bei SQLite wird der Dump zuerst in eine private Kopie importiert und ersetzt die Datenbank nur, wenn der Import gelingt, und bei PostgreSQL werden die Tabellen innerhalb der Wiederherstellungstransaktion gelöscht, die bei einem Fehler zurückgerollt wird. MariaDB und MySQL können ein Löschen nicht zurückrollen: Die Datenbank wird geleert, danach wird der Sicherheits-Dump wieder eingespielt, und dieses Wiedereinspielen kann ebenfalls fehlschlagen, sodass die Datenbank unvollständig bleibt. Ein Lauf des Backup-Jobs, der nur Archive löscht, die älter als `BACKUP_ROTATION` sind, aktualisiert die Backup-Liste und behält das Datum des letzten Backups.

!!! warning "Datenbankkompatibilität"
    Das Backup-Plugin unterstützt SQLite, MySQL/MariaDB und PostgreSQL-Datenbanken. Oracle-Datenbanken werden derzeit für Backup- und Wiederherstellungsvorgänge nicht unterstützt.

    Ein Backup kann nur in die Datenbank-Engine zurückgespielt werden, aus der es stammt — die Engine ist Teil des Dateinamens (`backup-mariadb-…`), und eine Wiederherstellung in eine andere wird abgelehnt, bevor irgendetwas angefasst wird. Wenn Sie zwischen Engines migriert sind, bleiben beide Backup-Sätze im Verzeichnis: `restore` ohne Argument nimmt die neueste Datei jeder beliebigen Engine, geben Sie den Pfad also ausdrücklich an, um ein älteres Backup Ihrer aktuellen Engine wiederherzustellen.

    Vor dem Löschen einer Tabelle prüft die Wiederherstellung die Engine im Dateinamen (MariaDB und MySQL gelten als verschieden), die erwartete SQL-Datei und die Integrität aller Archivdateien. Fehlende, umbenannte oder beschädigte Archive sowie eine SQL-Datei ohne eine Anweisung, die die Engine ausführen würde (nur Kommentare), werden ohne Datenbankänderung abgelehnt.

### Kontrolliertes Downgrade

Auf eine ältere BunkerWeb-Version zurückzugehen ist **nicht** die Umkehrung eines Upgrades. Manche
1.7-Tabellen haben in 1.6.x keinen Platz, und auf einigen Datenbank-Engines lässt sich die Migration
überhaupt nicht rückwärts abspielen. Drei Befehle machen die Entscheidung überprüfbar, und nur der
letzte verändert etwas:

```bash
# 1. Kann diese Installation zurück? Nur lesend: kein Schema, keine Daten, keine Datenbank wird
#    angelegt.
bwcli plugin backup preflight 1.6.14

# 2. Die Schreibzugriffe stilllegen. Im Vordergrund: hält, bis Sie mit Strg-C abbrechen.
bwcli plugin backup quiesce 1.6.14

# 3. In einer zweiten Shell, während Schritt 2 hält: erst der Bericht, dann die Ausführung.
bwcli plugin backup downgrade 1.6.14
bwcli plugin backup downgrade 1.6.14 --execute
```

Ob ein Versionspaar an Ort und Stelle heruntergestuft werden kann, wird aus einem mit der Version
ausgelieferten **Kompatibilitätsmanifest** gelesen (`downgrade-manifest.json`, überschreibbar mit
`DOWNGRADE_MANIFEST`); es wird nie aus der Versionsnummer erraten. Für 1.7.0 zurück auf 1.6.14
verzeichnet das Manifest, aus gemessenen Migrationsläufen auf echten Datenbanken:

| Engine | Downgrade an Ort und Stelle | Warum |
| ------ | --------------------------- | ----- |
| SQLite | ✅ getestet | Das Schema kommt exakt so zurück, wie 1.6.14 es deklariert, ohne eine einzige Basiszeile zu verlieren. |
| PostgreSQL | ✅ getestet | Ebenso, plus zwei ungenutzte Enum-Typen, die zurückbleiben und die 1.6.14 nie ansieht. |
| MariaDB | ❌ aus Backup wiederherstellen | Die Migration bricht mittendrin ab (Fehler 1553, an einem Index, den ein Fremdschlüssel braucht) und hinterlässt ein hybrides Schema. |
| MySQL | ❌ aus Backup wiederherstellen | Derselbe Abbruch, Fehler 1553, auch auf MySQL 8 gemessen. |

Eine frisch installierte 1.7 hat keine gestempelte Alembic-Revision — nur ein Upgrade setzt einen Stempel —,
und der Preflight meldet dort deshalb ⚠️ *No Alembic revision is stamped*. Das ist eine Warnung, keine
Ablehnung: Das Downgrade an Ort und Stelle braucht den Stempel, um zu wissen, welche Migrationen gelaufen
sind, die Wiederherstellung aus einem Backup nicht — und sie bleibt verfügbar.

!!! danger "Ein Downgrade an Ort und Stelle vernichtet 1.7-eigene Daten"
    Alle zentral gespeicherten Zertifikate, alle anhängbaren Ressourcen (Weiterleitungen,
    Upstream-Pools, Workflows, Ressourcengruppen), sämtliche Request-Metriken und die Threat Map,
    alle registrierten Passkeys sowie alle gespeicherten Instanz-Zugangsdaten — eingeschriebene
    Instanzen müssen danach neu registriert werden. Bans sind die einzige Ausnahme: der Job
    `sync-bans` lernt sie neu, verloren geht nur ihre Restlaufzeit. Der Preflight zählt die
    Tabellen, die er zählen kann — einschließlich der Ressourcengruppen, die Sie selbst angelegt
    haben, aber nicht der von BunkerWeb mitgelieferten — und verweigert, solange eine davon noch
    etwas enthält. Was er nicht zählen kann, liest er unmittelbar vor der Bestätigung vor: die
    Spalten, die aus überlebenden Tabellen entfernt werden, und die Daten, die ausgenommen sind,
    weil sie nie leer sind (Request-Metriken, UI-Einstellungen). Lesen Sie diese Liste; dafür
    verweigert nichts an Ihrer Stelle.

    Einzelne Einstellungsentwürfe (im RAW-Editor als Entwurf gespeicherte Werte) werden verweigert statt
    verloren: 1.6.14 kennt kein Entwurfs-Flag und würde sie anwenden, daher verweigert seine Migration,
    solange einer existiert, und der Preflight verweigert schon vorher. Aktivieren oder löschen Sie sie
    vor dem Downgrade, oder wählen Sie 1.6.15 als Ziel, das sie behält.

    Zwei weitere Fälle werden mit *Wiederherstellung aus einem Backup* statt mit einem Downgrade an Ort und
    Stelle beantwortet, weil keine frühere Version sie lesen kann: Plugins, die aus `EXTERNAL_PLUGIN_URLS`
    installiert wurden (sie tragen die Methode `download`, ein Wert, den 1.6.x nicht kennt), sowie
    Plugin-Archive, Plugin-Seiten oder Job-Caches, die in Stücken gespeichert sind (Tabelle
    `bw_blob_chunks`: bei MySQL und MariaDB, wenn sie größer sind, als eine Anweisung tragen kann, und bei
    jeder Engine im seltenen Fall, dass ihr Inhalt mit den Bytes beginnt, mit denen BunkerWeb einen in
    Teile zerlegten Wert kennzeichnet). Der Preflight verweigert, solange eines von beiden existiert, und
    bietet keine Umwandlung an.

!!! tip "Jeder Fehlschlag hinterlässt einen startfähigen Zustand"
    `downgrade --execute` verweigert den Dienst, solange nicht für dasselbe Ziel eine Stilllegung aktiv
    ist, der selbst erneut ausgeführte Preflight sauber zurückkommt und das Manifest das Paar als
    getestet markiert. Dieser erneut ausgeführte Preflight liest die primäre Datenbank — die, die er
    gleich migriert — auch wenn `DATABASE_URI_READONLY` auf ein Read-only-Replikat zeigt; ein
    hinterherhinkendes Replikat kann also nicht für Zeilen antworten, die das Downgrade zerstören würde.
    Danach legt es unmittelbar vor der Migration sein eigenes Backup an und spielt es zurück, falls
    etwas schiefgeht — ein fehlgeschlagenes Downgrade bringt Sie also an den Ausgangspunkt zurück statt
    auf ein halb migriertes Schema. Im seltenen Fall, dass die Wiederherstellung selbst nicht
    durchkommt, hält es an und meldet `manual_recovery_required` — mit dem Namen der Sicherungsdatei und
    dem genauen `bwcli plugin backup restore`-Befehl für die Handarbeit.

### Beispielkonfigurationen

=== "Tägliche Backups mit Aufbewahrung von 7 Dateien"

    Standardkonfiguration: tägliche Backups, 7 aufbewahrte Dateien, verteilt durch die Türme-von-Hanoi-Leiter.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Tägliche Backups, letzte 7 Tage (FIFO)"

    Der bisherige Standard: die 7 neuesten Dateien und nichts Älteres.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_ROTATION_STRATEGY: "fifo"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Wöchentliche Backups mit erweiterter Aufbewahrung"

    Konfiguration für seltenere Backups mit längerer Aufbewahrung:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "weekly"
    BACKUP_ROTATION: "12"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Tägliche Backups mit größerer Tiefe"

    24 Dateien, durch die Standard-Leiter verteilt, statt nur die letzten 24 Tage abzudecken. Die
    neuesten Backups werden in voller Granularität aufbewahrt, ältere exponentiell ausgedünnt, so
    dass der älteste Wiederherstellungspunkt bei jeder Verdopplung des Alters der Installation
    weiter zurückrückt — ein spät bemerktes Problem bleibt wiederherstellbar:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Monatliche Backups an einem benutzerdefinierten Speicherort"

    Konfiguration für monatliche Backups, die an einem benutzerdefinierten Ort gespeichert werden:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "monthly"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/mnt/backup-drive/bunkerweb-backups"
    ```

!!! info "Welche Backups aufbewahrt werden"
    `hanoi` ist der Standard. Beide Strategien löschen dieselbe **Anzahl** an Dateien — `hanoi`
    entfernt nie mehr Backups als `fifo` es täte — aber sie löschen nicht dieselben, und der
    Unterschied liegt nicht nur am alten Ende. Die Leiter erkauft ihre Tiefe damit, dass sie auch
    das jüngste Fenster ausdünnt: bei täglichem Zeitplan und dem Standard `BACKUP_ROTATION: "7"`
    behält ein eingelaufenes Archiv je ein Backup aus den Fenstern der letzten etwa 1, 2, 4, 8, 16
    und 32 Tage — Alter von rund 0, 1, 2–3, 4–7, 8–15, 16–31 und 32–63 Tagen, wobei das genaue
    Alter davon abhängt, wo der aktuelle Tag auf dem festen Raster der Leiter liegt — während
    `fifo` die letzten 7 Tage behält. **Drei oder vier der letzten sieben Tage werden aufgegeben**,
    im Tausch gegen diese älteren Wiederherstellungspunkte.
    Das neueste Backup wird immer behalten; bei einem Backup pro Tag und einem `BACKUP_ROTATION`
    von mindestens 2 auch die beiden neuesten Tage. Der Tausch fällt milder aus, je größer
    `BACKUP_ROTATION` ist — bei `"24"` bleiben etwa die letzten drei Wochen zusammenhängend, eine
    Spanne, die mit dem Alter des Archivs langsam schrumpft.

    **Mehrere Backups desselben Tages zählen als ein Wiederherstellungspunkt, und die
    überzähligen sind die ersten Dateien, die eine Rotation aufgibt** — noch vor allem Älteren. Nur
    das neueste Backup jedes Tages überlebt, sobald das Dateibudget aufgebraucht ist. Ein manuelles
    Backup vor einer riskanten Änderung ist also nur bis zum nächsten Backup desselben Tages
    sicher, und indem es zum neuesten dieses Tages wird, verdrängt es das geplante Backup des
    Tages, das dann gelöscht wird. Mit `fifo` hätten Sie beide behalten.

    Nichts, was bereits auf der Platte liegt, wird durch das Upgrade selbst gelöscht — die
    Änderung greift bei der nächsten Rotation. Setzen Sie `BACKUP_ROTATION_STRATEGY: "fifo"` für
    das bisherige Verhalten. Jede Löschung wird mit dem Grund protokolliert, aus dem die Datei
    ausgewählt wurde.

!!! info "Wie die Leiter aufgebaut ist"
    Die Leiter zählt in **Perioden**, und eine Periode ist ein `BACKUP_SCHEDULE`: ein Tag bei
    `daily`, sieben bei `weekly`, achtundzwanzig (vier Wochen, kein Kalendermonat) bei `monthly`.
    Alle Backups innerhalb einer Periode sind derselbe Wiederherstellungspunkt, und das neueste
    davon vertritt ihn.

    `BACKUP_ROTATION` ist zugleich das Dateibudget und die Tiefe der Leiter: sie baut
    `BACKUP_ROTATION - 1` Ebenen, wobei Ebene `k` die Zeitachse in feste Blöcke von `2^k` Perioden
    schneidet und das älteste Backup ihrer beiden jüngsten nicht leeren Blöcke behält, mit dem
    neuesten Backup stets obenauf angeheftet. Jede Ebene kostet höchstens eine Datei mehr als die
    darunter, so dass die ganze Leiter ins Budget passt — während ihre Reichweite sich mit jeder
    Ebene verdoppelt. Ihre tiefsten Blöcke sind `2^(BACKUP_ROTATION - 2)` Perioden breit, so dass
    der älteste Wiederherstellungspunkt bei täglichem Zeitplan zwischen **32 und 63 Tagen** zurück
    liegt (Standard `BACKUP_ROTATION: "7"`) und zwischen **1024 und 2047 Tagen** bei `"12"` — die
    Zahl der Dateien wächst linear, die Tiefe exponentiell. `fifo` reicht bei gleichem Budget nie
    weiter zurück als `BACKUP_ROTATION` Perioden.

    Die Blöcke liegen auf einem absoluten Raster statt auf Fenstern, die von heute zurück gemessen
    werden, und genau das macht eine Löschung sicher: ein Backup, das die Leiter fahren lässt, kann
    nie wieder gebraucht werden, weshalb die tiefen Ebenen sich mit der Zeit nicht leeren. Es heißt
    aber auch, dass die Leiter sich **mit dem Alter des Archivs füllt** — Ebene `k` zu erreichen
    dauert `2^k` Perioden, eine junge Installation behält also alles, was sie hat, und die tiefen
    Wiederherstellungspunkte entstehen erst mit der Zeit. Bis dahin geht das nicht ausgeschöpfte
    Budget an die neuesten Backups, in voller Granularität.

!!! info "Wie Backups datiert werden"
    Die Rotation liest den Zeitstempel im Namen jedes Archivs. Ein Archiv, dessen Name keinen
    brauchbaren trägt — eine von Hand hineinkopierte oder umbenannte Datei — wird stattdessen über
    seine Änderungszeit datiert, unter beiden Strategien.

## Backup S3 <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM-Unterstützung :white_check_mark:

Automatically backup your data to an S3 bucket

| Einstellung                   | Standardwert | Kontext | Mehrfach | Beschreibung                                 |
| ----------------------------- | ------------ | ------- | -------- | -------------------------------------------- |
| `USE_BACKUP_S3`               | `no`         | global  | nein     | Enable or disable the S3 backup feature      |
| `BACKUP_S3_SCHEDULE`          | `daily`      | global  | nein     | The frequency of the backup                  |
| `BACKUP_S3_ROTATION`          | `7`          | global  | nein     | The number of backups to keep                |
| `BACKUP_S3_ENDPOINT`          |              | global  | nein     | The S3 endpoint                              |
| `BACKUP_S3_BUCKET`            |              | global  | nein     | The S3 bucket                                |
| `BACKUP_S3_DIR`               |              | global  | nein     | The S3 directory                             |
| `BACKUP_S3_REGION`            |              | global  | nein     | The S3 region                                |
| `BACKUP_S3_ACCESS_KEY_ID`     |              | global  | nein     | The S3 access key ID                         |
| `BACKUP_S3_ACCESS_KEY_SECRET` |              | global  | nein     | The S3 access key secret                     |
| `BACKUP_S3_COMP_LEVEL`        | `6`          | global  | nein     | The compression level of the backup zip file |

## Bad behavior

STREAM-Unterstützung :white_check_mark:

Das Bad Behavior-Plugin schützt Ihre Website, indem es IP-Adressen, die innerhalb eines bestimmten Zeitraums zu viele Fehler oder „schlechte“ HTTP-Statuscodes erzeugen, automatisch erkennt und sperrt. Dies hilft bei der Abwehr von Brute-Force-Angriffen, Web-Scrapern, Schwachstellen-Scannern und anderen böswilligen Aktivitäten, die zahlreiche Fehlerantworten erzeugen könnten.

Angreifer erzeugen oft „verdächtige“ HTTP-Statuscodes, wenn sie nach Schwachstellen suchen oder diese ausnutzen – Codes, die ein typischer Benutzer innerhalb eines bestimmten Zeitrahmens wahrscheinlich nicht auslösen würde. Durch die Erkennung dieses Verhaltens kann BunkerWeb die betreffende IP-Adresse automatisch sperren und den Angreifer zwingen, eine neue IP-Adresse zu verwenden, um seine Versuche fortzusetzen.

**So funktioniert es:**

1.  Das Plugin überwacht die HTTP-Antworten Ihrer Website.
2.  Wenn ein Besucher einen „schlechten“ HTTP-Statuscode (wie 400, 401, 403, 404 usw.) erhält, wird der Zähler für diese IP-Adresse erhöht.
3.  Wenn eine IP-Adresse den konfigurierten Schwellenwert für schlechte Statuscodes innerhalb des angegebenen Zeitraums überschreitet, wird die IP automatisch gesperrt.
4.  Gesperrte IPs können je nach Konfiguration entweder auf Dienstebene (nur für die spezifische Website) oder global (über alle Websites hinweg) blockiert werden.
5.  Sperren laufen automatisch nach der konfigurierten Sperrdauer ab oder bleiben dauerhaft, wenn sie mit `0` konfiguriert sind.

!!! success "Wichtige Vorteile"

      1. **Automatischer Schutz:** Erkennt und blockiert potenziell bösartige Clients ohne manuellen Eingriff.
      2. **Anpassbare Regeln:** Passen Sie genau an, was als „schlechtes Verhalten“ gilt, basierend auf Ihren spezifischen Anforderungen.
      3. **Ressourcenschonung:** Verhindert, dass böswillige Akteure Serverressourcen durch wiederholte ungültige Anfragen verbrauchen.
      4. **Flexibler Geltungsbereich:** Wählen Sie, ob Sperren nur für den aktuellen Dienst oder global für alle Dienste gelten sollen.
      5. **Kontrolle der Sperrdauer:** Legen Sie temporäre Sperren fest, die automatisch nach der konfigurierten Dauer ablaufen, oder permanente Sperren, die bis zur manuellen Aufhebung bestehen bleiben.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Bad Behavior-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Bad Behavior-Funktion ist standardmäßig aktiviert. Bei Bedarf können Sie dies mit der Einstellung `USE_BAD_BEHAVIOR` steuern.
2.  **Statuscodes konfigurieren:** Definieren Sie mit der Einstellung `BAD_BEHAVIOR_STATUS_CODES`, welche HTTP-Statuscodes als „schlecht“ gelten sollen.
3.  **Schwellenwerte festlegen:** Bestimmen Sie mit der Einstellung `BAD_BEHAVIOR_THRESHOLD`, wie viele „schlechte“ Antworten eine Sperre auslösen sollen.
4.  **Zeiträume konfigurieren:** Geben Sie die Dauer für die Zählung schlechter Antworten und die Sperrdauer mit den Einstellungen `BAD_BEHAVIOR_COUNT_TIME` und `BAD_BEHAVIOR_BAN_TIME` an.
5.  **Sperrbereich wählen:** Entscheiden Sie mit der Einstellung `BAD_BEHAVIOR_BAN_SCOPE`, ob die Sperren nur für den aktuellen Dienst oder global für alle Dienste gelten sollen. Trifft der Traffic auf den Standardserver (Servername `_`), werden Sperren immer global gesetzt, damit die IP überall blockiert wird.

!!! tip "Stream-Modus"
    Im **Stream-Modus** wird nur der Statuscode `444` als „schlecht“ angesehen und löst dieses Verhalten aus.

### Konfigurationseinstellungen

| Einstellung                 | Standard                      | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                 |
| --------------------------- | ----------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BAD_BEHAVIOR`          | `yes`                         | multisite | nein     | **Bad Behavior aktivieren:** Auf `yes` setzen, um die Funktion zur Erkennung und Sperrung von schlechtem Verhalten zu aktivieren.                                            |
| `BAD_BEHAVIOR_STATUS_CODES` | `400 401 403 404 405 429 444` | multisite | nein     | **Schlechte Statuscodes:** Liste der HTTP-Statuscodes, die als „schlechtes“ Verhalten gezählt werden, wenn sie an einen Client zurückgegeben werden.                         |
| `BAD_BEHAVIOR_THRESHOLD`    | `10`                          | multisite | nein     | **Schwellenwert:** Die Anzahl der „schlechten“ Statuscodes, die eine IP innerhalb des Zählzeitraums erzeugen kann, bevor sie gesperrt wird.                                  |
| `BAD_BEHAVIOR_COUNT_TIME`   | `1m`                          | multisite | nein     | **Zählzeitraum:** Das Zeitfenster (in Sekunden), in dem schlechte Statuscodes auf den Schwellenwert angerechnet werden. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `BAD_BEHAVIOR_BAN_TIME`     | `1d`                          | multisite | nein     | **Sperrdauer:** Wie lange (in Sekunden) eine IP nach Überschreiten des Schwellenwerts gesperrt bleibt. Standard ist 24 Stunden (86400 Sekunden). `0` für permanente Sperren. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `BAD_BEHAVIOR_BAN_SCOPE`    | `service`                     | global    | nein     | **Sperrbereich:** Legt fest, ob Sperren nur für den aktuellen Dienst (`service`) oder für alle Dienste (`global`) gelten. Auf dem Standardserver (`_`) sind Sperren immer global. |
| `BAD_BEHAVIOR_REPORT_MAX_EVENTS` | `100` | multisite | nein | Maximale Anzahl neuer Ereignisse als Sperrnachweis in Berichten, zusätzlich durch `BAD_BEHAVIOR_THRESHOLD` begrenzt. Bereich: `1` bis `10000`. |
| `BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE` | `512` | multisite | nein | Maximale Bytezahl je URL oder Methode im Bericht, einschließlich der Markierung `...`. Bereich: `4` bis `65536`. |

Der Sperrnachweis enthält die neuesten passenden Ereignisse. Diese Grenzen betreffen nur die gespeicherten Nachweise, nicht die Sperrlogik oder `MAX_LRU_HISTORY`. UTF-8-Zeichen werden beim Kürzen nicht geteilt. Höhere Grenzen erhöhen den Speicherbedarf der Berichte. Die Gesamtzahl der Anfragen bleibt der tatsächliche Sperrzähler, auch wenn weniger Ereignisse gespeichert werden.

Für im HTTP-Subsystem erstellte Sperren werden die aktuellen Nachweise einmal gespeichert und bei Bedarf geladen. Im Stream-Subsystem erstellte Sperren behalten begrenzte Nachweise direkt in jedem Bericht. Dauerhaft gespeicherte Berichte behalten begrenzte Momentaufnahmen. Gehen die Nachweise vor der Erfassung verloren, zeigen die Berichtsdetails ausdrücklich ihre Nichtverfügbarkeit an.


!!! warning "Falsch-Positive"
    Seien Sie vorsichtig bei der Einstellung des Schwellenwerts und der Zählzeit. Zu niedrige Werte können versehentlich legitime Benutzer sperren, die beim Surfen auf Ihrer Website auf Fehler stoßen.

!!! tip "Anpassen Ihrer Konfiguration"
    Beginnen Sie mit konservativen Einstellungen (höherer Schwellenwert, kürzere Sperrzeit) und passen Sie diese je nach Ihren spezifischen Bedürfnissen und Verkehrsmustern an. Überwachen Sie Ihre Protokolle, um sicherzustellen, dass legitime Benutzer nicht fälschlicherweise gesperrt werden.

### Beispielkonfigurationen

=== "Standardkonfiguration"

    Die Standardkonfiguration bietet einen ausgewogenen Ansatz, der für die meisten Websites geeignet ist:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "86400"
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Strikte Konfiguration"

    Für Hochsicherheitsanwendungen, bei denen Sie potenzielle Bedrohungen aggressiver sperren möchten:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444 500 502 503"
    BAD_BEHAVIOR_THRESHOLD: "5"
    BAD_BEHAVIOR_COUNT_TIME: "120"
    BAD_BEHAVIOR_BAN_TIME: "604800"  # 7 Tage
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Sperre über alle Dienste hinweg
    ```

=== "Nachsichtige Konfiguration"

    Für Websites mit hohem legitimen Datenverkehr, bei denen Sie Falsch-Positive vermeiden möchten:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "401 403 429"  # Nur unautorisierte, verbotene und ratenlimitierte zählen
    BAD_BEHAVIOR_THRESHOLD: "20"
    BAD_BEHAVIOR_COUNT_TIME: "30"
    BAD_BEHAVIOR_BAN_TIME: "3600"  # 1 Stunde
    BAD_BEHAVIOR_BAN_SCOPE: "service"
    ```

=== "Konfiguration für permanente Sperren"

    Für Szenarien, in denen erkannte Angreifer dauerhaft gesperrt werden sollen, bis sie manuell entsperrt werden:

    ```yaml
    USE_BAD_BEHAVIOR: "yes"
    BAD_BEHAVIOR_STATUS_CODES: "400 401 403 404 405 429 444"
    BAD_BEHAVIOR_THRESHOLD: "10"
    BAD_BEHAVIOR_COUNT_TIME: "60"
    BAD_BEHAVIOR_BAN_TIME: "0"  # Permanente Sperre (läuft nie ab)
    BAD_BEHAVIOR_BAN_SCOPE: "global" # Sperre über alle Dienste hinweg
    ```

## Blacklist

STREAM-Unterstützung :warning:

Das Blacklist-Plugin schützt Ihre Website, indem es den Zugriff basierend auf verschiedenen Client-Attributen blockiert. Diese Funktion wehrt bekannte bösartige Entitäten, Scanner und verdächtige Besucher ab, indem sie den Zugriff basierend auf IP-Adressen, Netzwerken, Reverse-DNS-Einträgen (rDNS), ASNs, User-Agents und spezifischen URI-Mustern verweigert.

**So funktioniert's:**

1.  Das Plugin überprüft eingehende Anfragen anhand mehrerer Blacklist-Kriterien (IP-Adressen, Netzwerke, rDNS, ASN, User-Agent oder URI-Muster).
2.  Blacklists können direkt in Ihrer Konfiguration angegeben oder von externen URLs geladen werden.
3.  Wenn ein Besucher einer Blacklist-Regel entspricht (und keiner Ignorier-Regel), wird der Zugriff verweigert.
4.  Blacklists werden automatisch in regelmäßigen Abständen von den konfigurierten URLs aktualisiert.
5.  Sie können genau anpassen, welche Kriterien überprüft und ignoriert werden, basierend auf Ihren spezifischen Sicherheitsanforderungen.

### So verwenden Sie es

Befolgen Sie diese Schritte, um die Blacklist-Funktion einzurichten und zu verwenden:

1.  **Funktion aktivieren:** Die Blacklist-Funktion ist standardmäßig aktiviert. Bei Bedarf können Sie sie mit dem Parameter `USE_BLACKLIST` steuern.
2.  **Blockierregeln konfigurieren:** Definieren Sie, welche IPs, Netzwerke, rDNS-Muster, ASNs, User-Agents oder URIs blockiert werden sollen.
3.  **Ignorierregeln einrichten:** Geben Sie Ausnahmen an, die die Blacklist-Überprüfungen umgehen sollen.
4.  **Externe Quellen hinzufügen:** Konfigurieren Sie URLs, um Blacklist-Daten automatisch herunterzuladen und zu aktualisieren.
5.  **Effektivität überwachen:** Konsultieren Sie die [Web-Oberfläche](web-ui.md), um Statistiken über blockierte Anfragen anzuzeigen.

!!! info "Stream-Modus"
    Im Stream-Modus werden nur Überprüfungen nach IP, rDNS und ASN durchgeführt.

### Konfigurationsparameter

**Allgemein**

| Parameter                   | Standard                                                | Kontext   | Mehrfach | Beschreibung                                                                                                                                           |
| :-------------------------- | :------------------------------------------------------ | :-------- | :------- | :----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BLACKLIST`             | `yes`                                                   | Multisite | Nein     | **Blacklist aktivieren:** Setzen Sie auf `yes`, um die Blacklist-Funktion zu aktivieren.                                                               |
| `BLACKLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | nein | **URL-Aktualisierungsintervall:** Mindestalter des Caches vor einem erneuten Download. Akzeptiert Sekunden ohne Einheit oder Zeitsuffixe (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |
| `BLACKLIST_COMMUNITY_LISTS` | `ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents` | Multisite | Nein     | **Community-Blacklists:** Wählen Sie vorkonfigurierte und von der Community gepflegte Blacklists aus, die in die Blockierung einbezogen werden sollen. |

=== "Community-Blacklists"
    **Was es bewirkt:** Ermöglicht Ihnen, schnell gut gepflegte und von der Community stammende Blacklists hinzuzufügen, ohne die URLs manuell konfigurieren zu müssen.

    Der Parameter `BLACKLIST_COMMUNITY_LISTS` ermöglicht Ihnen die Auswahl aus ausgewählten Blacklist-Quellen. Die verfügbaren Optionen umfassen:

    | ID                                        | Beschreibung                                                                                                                                                                                                              | Quelle                                                                                                                                |
    | :---------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------------ |
    | `ip:danmeuk-tor-exit`                     | IP-Adressen von Tor-Exit-Nodes (dan.me.uk)                                                                                                                                                                                | `https://www.dan.me.uk/torlist/?exit`                                                                                                 |
    | `ua:mitchellkrogza-bad-user-agents`       | Nginx Block Bad Bots, Spam Referrer Blocker, Vulnerability Scanners, User-Agents, Malware, Adware, Ransomware, Malicious Sites, mit Anti-DDOS, Wordpress Theme Detector Blocking und Fail2Ban Jail für Wiederholungstäter | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list`        |
    | `ip:laurent-minne-data-shield-aggressive` | Data-Shield IPv4 Blocklist (Community Standard) - Laurent M.                                                                                                                                                              | `https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt`          |

    !!! info "Data-Shield Pro"
        [Data-Shield Pro](https://data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs) ist ein kostenpflichtiges Abonnement mit dem Critical-Profil: die Standard-Liste plus zusätzliche blockierte Quellen, für strengeres Filtern des eingehenden Datenverkehrs, mit höherem Risiko, legitimen Datenverkehr zu blockieren. Das frühere Preset `ip:laurent-minne-data-shield-critical` ist eingestellt und lädt jetzt die kostenlose Community-Standard-Liste herunter.

        Der Pro-Feed erfordert eine Authentifizierung, und BunkerWeb hat keine eigene Einstellung für Feed-Zugangsdaten. In eine URL-Einstellung eingebettete Zugangsdaten (`http://user:pass@url`) werden in dieser Einstellung gespeichert und in der Web-Oberfläche und in den Logs angezeigt. Befolgen Sie daher die [Hinweise des Anbieters](https://data-shield.eu/docs/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs): Halten Sie das Geräte-Token aus URLs heraus und nutzen Sie ein Relay in Ihrem eigenen Netzwerk, also einen Dienst, der sich beim Anbieter authentifiziert und die Datei nur Ihren BunkerWeb-Instanzen bereitstellt. Tragen Sie dann die Relay-URL in `BLACKLIST_IP_URLS` ein. Die Option HTTP Basic nimmt die Geräte-ID als Benutzer und das Token als Passwort, legt das Token aber in der Einstellung ab. Abonnenten verwalten ihre Geräte im [Abonnentenportal](https://feeds.data-shield.eu/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunkerweb-docs).

    **Konfiguration:** Geben Sie mehrere Listen durch Leerzeichen getrennt an. Zum Beispiel:
    ```yaml
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    !!! tip "Community-Listen vs. manuelle Konfiguration"
        Community-Blacklists bieten eine bequeme Möglichkeit, mit bewährten Blacklist-Quellen zu beginnen. Sie können diese parallel zu manuellen URL-Konfigurationen für maximale Flexibilität verwenden.

=== "IP-Adresse"
    **Was es bewirkt:** Blockiert Besucher basierend auf ihrer IP-Adresse oder ihrem Netzwerk.

    | Parameter                  | Standard                              | Kontext   | Mehrfach | Beschreibung                                                                                                                 |
    | :------------------------- | :------------------------------------ | :-------- | :------- | :--------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_IP`             |                                       | Multisite | Nein     | **IP-Blacklist:** Liste von IP-Adressen oder Netzwerken (CIDR-Notation) zum Blockieren, durch Leerzeichen getrennt.          |
    | `BLACKLIST_IGNORE_IP`      |                                       | Multisite | Nein     | **IP-Ignorierliste:** Liste von IP-Adressen oder Netzwerken, die IP-Blacklist-Überprüfungen umgehen sollen.                  |
    | `BLACKLIST_IP_URLS`        | `https://www.dan.me.uk/torlist/?exit` | Multisite | Nein     | **IP-Blacklist-URLs:** Liste von URLs, die zu blockierende IP-Adressen oder Netzwerke enthalten, durch Leerzeichen getrennt. |
    | `BLACKLIST_IGNORE_IP_URLS` |                                       | Multisite | Nein     | **IP-Ignorierlisten-URLs:** Liste von URLs, die zu ignorierende IP-Adressen oder Netzwerke enthalten.                        |
    !!! info "Listenformate"
        URL-Listen können einen Eintrag pro Zeile enthalten (Zeilen, die mit `#` oder `;` beginnen, sind Kommentare; von jeder Zeile wird nur das erste Wort gelesen), CSV, ein JSON-Dokument oder JSON Lines. In IP-Listen trennen Kommas ebenfalls Felder, und JSON-Listen behalten jede Zeichenfolge bei, die eine IP-Adresse oder ein Netzwerk darstellt. Fügen Sie ein Fragment hinzu, um nur einen Teil einer JSON-Liste zu behalten: `#key` behält die Werte unter `key`, `#key=value` behält Objekte, bei denen `key` gleich `value` ist oder `value` enthält, und `&` verbindet die Bedingungen. Beispiel: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Eine URL mit Fragment behält nur die ausgewählten Einträge; ist die Liste kein JSON, bleibt sie leer.


    Der Standardparameter `BLACKLIST_IP_URLS` enthält eine URL, die eine **Liste bekannter Tor-Exit-Nodes** bereitstellt. Dies ist eine häufige Quelle für bösartigen Datenverkehr und ein guter Ausgangspunkt für viele Websites.

=== "Reverse DNS"
    **Was es bewirkt:** Blockiert Besucher basierend auf ihrem Reverse-Domain-Namen. Dies ist nützlich, um bekannte Scanner und Crawler basierend auf ihren Organisationsdomänen zu blockieren.

    | Parameter                    | Standard                | Kontext   | Mehrfach | Beschreibung                                                                                               |
    | :--------------------------- | :---------------------- | :-------- | :------- | :--------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_RDNS`             | `.shodan.io .censys.io` | Multisite | Nein     | **rDNS-Blacklist:** Liste von Reverse-DNS-Suffixen zum Blockieren, durch Leerzeichen getrennt.             |
    | `BLACKLIST_RDNS_GLOBAL`      | `yes`                   | Multisite | Nein     | **Nur globales rDNS:** Führt rDNS-Überprüfungen nur für globale IP-Adressen durch, wenn auf `yes` gesetzt. |
    | `BLACKLIST_IGNORE_RDNS`      |                         | Multisite | Nein     | **rDNS-Ignorierliste:** Liste von Reverse-DNS-Suffixen, die rDNS-Blacklist-Überprüfungen umgehen sollen.   |
    | `BLACKLIST_RDNS_URLS`        |                         | Multisite | Nein     | **rDNS-Blacklist-URLs:** Liste von URLs, die zu blockierende Reverse-DNS-Suffixe enthalten.                |
    | `BLACKLIST_IGNORE_RDNS_URLS` |                         | Multisite | Nein     | **rDNS-Ignorierlisten-URLs:** Liste von URLs, die zu ignorierende Reverse-DNS-Suffixe enthalten.           |

    Der Standardparameter `BLACKLIST_RDNS` enthält Domänen gängiger Scanner wie **Shodan** und **Censys**. Diese werden oft von Sicherheitsforschern und Scannern verwendet, um anfällige Websites zu identifizieren.

    !!! info "Forward-bestätigtes Reverse DNS (FCrDNS)"
        Die `BLACKLIST_IGNORE_RDNS`-Suffixe werden vorwärts bestätigt: Der übereinstimmende PTR-Hostname wird zurück zu einer IP-Adresse aufgelöst, und die Umgehung wird nur angewendet, wenn diese mit der Client-IP übereinstimmt. Ein PTR-Eintrag, der nicht vorwärts bestätigt werden kann, wird als möglicher Spoofing-Versuch behandelt, und die Umgehung wird nicht gewährt. Dies verhindert, dass ein Angreifer, der seinen eigenen PTR-Eintrag kontrolliert, diesen auf ein ignoriertes Suffix (zum Beispiel `.googlebot.com`) setzt, um die rDNS-Blacklist-Überprüfungen zu umgehen.

=== "ASN"
    **Was es bewirkt:** Blockiert Besucher von bestimmten Netzwerkanbietern. ASNs sind wie Postleitzahlen für das Internet – sie identifizieren, zu welchem Anbieter oder welcher Organisation eine IP gehört.

    | Parameter                   | Standard | Kontext   | Mehrfach | Beschreibung                                                                                     |
    | :-------------------------- | :------- | :-------- | :------- | :----------------------------------------------------------------------------------------------- |
    | `BLACKLIST_ASN`             |          | Multisite | Nein     | **ASN-Blacklist:** Liste von autonomen Systemnummern zum Blockieren, durch Leerzeichen getrennt. |
    | `BLACKLIST_IGNORE_ASN`      |          | Multisite | Nein     | **ASN-Ignorierliste:** Liste von ASNs, die ASN-Blacklist-Überprüfungen umgehen sollen.           |
    | `BLACKLIST_ASN_URLS`        |          | Multisite | Nein     | **ASN-Blacklist-URLs:** Liste von URLs, die zu blockierende ASNs enthalten.                      |
    | `BLACKLIST_IGNORE_ASN_URLS` |          | Multisite | Nein     | **ASN-Ignorierlisten-URLs:** Liste von URLs, die zu ignorierende ASNs enthalten.                 |

=== "User-Agent"
    **Was es bewirkt:** Blockiert Besucher basierend auf dem Browser oder Tool, das sie angeblich verwenden. Dies ist effektiv gegen Bots, die sich ehrlich identifizieren (wie "ScannerBot" oder "WebHarvestTool").

    | Parameter                          | Standard                                                                                                                       | Kontext   | Mehrfach | Beschreibung                                                                                                       |
    | :--------------------------------- | :----------------------------------------------------------------------------------------------------------------------------- | :-------- | :------- | :----------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_USER_AGENT`             |                                                                                                                                | Multisite | Nein     | **User-Agent-Blacklist:** Liste von User-Agent-Mustern (PCRE-Regex) zum Blockieren, durch Leerzeichen getrennt.    |
    | `BLACKLIST_IGNORE_USER_AGENT`      |                                                                                                                                | Multisite | Nein     | **User-Agent-Ignorierliste:** Liste von User-Agent-Mustern, die User-Agent-Blacklist-Überprüfungen umgehen sollen. |
    | `BLACKLIST_USER_AGENT_URLS`        | `https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list` | Multisite | Nein     | **User-Agent-Blacklist-URLs:** Liste von URLs, die zu blockierende User-Agent-Muster enthalten.                    |
    | `BLACKLIST_IGNORE_USER_AGENT_URLS` |                                                                                                                                | Multisite | Nein     | **User-Agent-Ignorierlisten-URLs:** Liste von URLs, die zu ignorierende User-Agent-Muster enthalten.               |

    Der Standardparameter `BLACKLIST_USER_AGENT_URLS` enthält eine URL, die eine **Liste bekannter bösartiger User-Agents** bereitstellt. Diese werden oft von bösartigen Bots und Scannern verwendet, um anfällige Websites zu identifizieren.

=== "URI"
    **Was es bewirkt:** Blockiert Anfragen an spezifische URLs auf Ihrer Website. Dies ist nützlich, um Zugriffsversuche auf Admin-Seiten, Anmeldeformulare oder andere sensible Bereiche zu blockieren, die angegriffen werden könnten.

    | Parameter                   | Standard | Kontext   | Mehrfach | Beschreibung                                                                                      |
    | :-------------------------- | :------- | :-------- | :------- | :------------------------------------------------------------------------------------------------ |
    | `BLACKLIST_URI`             |          | Multisite | Nein     | **URI-Blacklist:** Liste von URI-Mustern (PCRE-Regex) zum Blockieren, durch Leerzeichen getrennt. |
    | `BLACKLIST_IGNORE_URI`      |          | Multisite | Nein     | **URI-Ignorierliste:** Liste von URI-Mustern, die URI-Blacklist-Überprüfungen umgehen sollen.     |
    | `BLACKLIST_URI_URLS`        |          | Multisite | Nein     | **URI-Blacklist-URLs:** Liste von URLs, die zu blockierende URI-Muster enthalten.                 |
    | `BLACKLIST_IGNORE_URI_URLS` |          | Multisite | Nein     | **URI-Ignorierlisten-URLs:** Liste von URLs, die zu ignorierende URI-Muster enthalten.            |

=== "Zusammengesetzte Regeln (AND)"
    **Funktion:** Mehrere Kriterien müssen *gleichzeitig* zutreffen. Die flachen Listen sind mit
    OR verknüpft: Schon ein Treffer genügt. Eine Regel ist ein AND: Nur Besucher, auf die alle
    Terme zutreffen, werden blockiert. So blockieren Sie ein Muster, ohne ein ganzes Netzwerk zu sperren.

    | Einstellung | Standard | Kontext | Mehrfach | Beschreibung |
    | ----------- | -------- | ------- | -------- | ------------ |
    | `BLACKLIST_RULE` | | multisite | ja | **Blacklist-Regel:** Mit ` AND ` verknüpfte Terme; alle müssen zutreffen. |

    Eine Regel besteht aus Termen, getrennt durch das wörtliche ` AND `: Großbuchstaben mit
    genau einem Leerzeichen auf jeder Seite. Jeder Term muss zutreffen:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` ist ein Alias für `ua`. `<value>` kann ein Ressourcengruppen-Token wie `@office`
    sein, das anhand des Termtyps aufgelöst wird. Verwenden Sie die üblichen numerischen Suffixe:
    `BLACKLIST_RULE_1`, `BLACKLIST_RULE_2` und so weiter.

    ```yaml
    USE_BLACKLIST: "yes"
    # Scraper nur beim Zugriff auf den aufwendigen Endpunkt
    BLACKLIST_RULE_1: "ua:^ScrapyBot AND uri:^/search"
    # ASN eines Hosters, außer dessen eigenem Monitoring-Netz
    BLACKLIST_RULE_2: "asn:64500 AND NOT ip:198.51.100.0/24"
    ```

    !!! warning "OR zwischen Regeln, AND innerhalb einer Regel"
        **Regeln sind mit OR verknüpft**, untereinander und mit den flachen Listen: Ein Besucher,
        auf den `BLACKLIST_IP` oder eine einzelne Regel zutrifft, wird blockiert.
        **Terme innerhalb einer Regel sind mit AND verknüpft**: Die Regel trifft nur zu, wenn
        alle ihre Terme zutreffen. Zwei Kriterien als zwei Regeln ergeben OR; dieselben Kriterien
        als zwei Terme einer Regel ergeben AND.

    !!! info "Grenzen"
        * Kann die Anfrage die benötigte Information nicht liefern, ist ein Term **unbekannt**.
          Eine Regel mit unbekanntem Term trifft nie zu, auch nicht durch `NOT`. Im Stream-Modus
          sind `ua:` und `uri:` immer unbekannt, `ua:` auch bei fehlendem `User-Agent`-Header.
          Fehlgeschlagene Abfragen (fehlende GeoIP-Datenbank, Resolver-Fehler) sind ebenfalls
          unbekannt. Eine private Client-IP ist dagegen **nicht** unbekannt: Sie hat definitiv
          keine ASN und gehört zum Land `local`; `NOT asn:…` kann daher berechtigt zutreffen.
        * Eine Regel mit `ua:` oder `uri:` kann im Stream-Dienst folglich nie treffen. Sie wird
          nicht abgelehnt, weil dieselbe Dienstkonfiguration auch HTTP bedienen kann; beim Laden
          erscheint jedoch eine Warnung mit ihrem Namen. Sie bleibt nicht unbemerkt wirkungslos.
        * Regeln ausschließlich aus `NOT`-Termen sind gültig, treffen jedoch auf fast jede Anfrage
          zu. Auch dafür wird eine Warnung ausgegeben.
        * Es gibt keine Escape-Syntax. Wegen des Trenners ` AND ` darf ein `ua:`- oder `uri:`-Regex
          kein „ and “ in beliebiger Groß-/Kleinschreibung enthalten. Solche Regeln werden beim
          Speichern abgelehnt.
        * Ein `rdns:`-Term prüft den PTR-Eintrag **ohne** Vorwärtsbestätigung, wie die flache
          Liste `BLACKLIST_RDNS`. Einen PTR in eine Sperrliste zu fälschen ist kein Angriff;
          eine zwingende Vorwärtsauflösung würde Clients ohne A-Eintrag der Regel entziehen.
          Greylist- und Whitelist-Regeln bestätigen dagegen vorwärts, wie ihre flachen Listen.

    !!! info "Ignorierlisten gelten auch für Regeln — je Typ"
        `BLACKLIST_IGNORE_*` hebt ein Regelurteil im selben Umfang auf wie ein Listenurteil:
        **je Typ**. `BLACKLIST_IGNORE_IP` schützt die IP-Prüfung der flachen Liste und hebt
        eine Regel nur auf, wenn sie einen `ip:`-Term enthält. Ein nicht geprüfter Typ hat
        keinen Einfluss auf die Regel.

        Bei `BLACKLIST_RULE_1: "ip:203.0.113.0/24 AND country:CN"` und
        `BLACKLIST_IGNORE_URI: "^/static"` würde eine globale Ausnahme jede Anfrage an
        `/static` durchlassen. Da der Client die URI wählt, wäre die Regel mit einem Pfadwechsel
        ausgeschaltet.

        Die Zuordnung lautet: `ip:` ↔ `BLACKLIST_IGNORE_IP`, `rdns:` ↔ `BLACKLIST_IGNORE_RDNS`,
        `asn:` ↔ `BLACKLIST_IGNORE_ASN`, `ua:` ↔ `BLACKLIST_IGNORE_USER_AGENT`,
        `uri:` ↔ `BLACKLIST_IGNORE_URI`. Für `country:` gibt es keine Ignorierliste. Eine
        ausschließlich aus `country:`-Termen bestehende Regel lässt sich daher nicht ausnehmen;
        ergänzen Sie bei Bedarf einen `ip:`- oder `asn:`-Term.

=== "Header"
    **Was dies bewirkt:** Blockiert Anfragen mit einem bestimmten Request-Header — oder nimmt sie umgekehrt aus —, geprüft über den Namen und optional über eine PCRE-Regex auf den Wert. Eine Ignore-Regel schlägt jeden Blacklist-Treffer, auch zwischengespeicherte.

    | Einstellung                     | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                             |
    | ------------------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `BLACKLIST_HEADER_NAME`         |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, auf die Blacklist zu setzen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`. |
    | `BLACKLIST_HEADER_VALUE`        |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                      |
    | `BLACKLIST_IGNORE_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, die Blacklist zu umgehen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`.    |
    | `BLACKLIST_IGNORE_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                      |

    !!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
        Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

!!! info "Unterstützung von URL-Formaten"
    Alle `*_URLS`-Parameter unterstützen HTTP/HTTPS-URLs sowie lokale Dateipfade unter Verwendung des Präfixes `file:///`. Die Basisauthentifizierung wird im Format `http://user:pass@url` unterstützt.

!!! tip "Regelmäßige Updates"
    Der Job läuft stündlich. `BLACKLIST_URLS_REFRESH_INTERVAL` legt das Mindestalter einer zwischengespeicherten URL vor einem erneuten Download fest (Standard: `1h`). Verwenden Sie `24h` für Anbieter, die höchstens einen Download pro Tag erlauben, oder `0` für einen Download bei jedem Joblauf. Bei frischen Caches oder fehlgeschlagenen Downloads bleiben die letzten gültigen Einträge erhalten. Innerhalb dieses Plugins teilen sich Dienste die URL-Caches: Das kürzeste Intervall kann einen Download auslösen. Verwenden Sie daher für eine URL mit Anbieterlimit bei allen Diensten dasselbe Intervall.

### Konfigurationsbeispiele

=== "Grundlegender Schutz durch IP und User-Agent"

    Eine einfache Konfiguration, die bekannte Tor-Exit-Nodes und gängige bösartige User-Agents mithilfe der Community-Blacklists blockiert:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_COMMUNITY_LISTS: "ip:danmeuk-tor-exit ua:mitchellkrogza-bad-user-agents"
    ```

    Alternativ können Sie eine manuelle Konfiguration per URL verwenden:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Erweiterter Schutz mit benutzerdefinierten Regeln"

    Eine umfassendere Konfiguration mit benutzerdefinierten Blacklist-Einträgen und Ausnahmen:

    ```yaml
    USE_BLACKLIST: "yes"

    # Benutzerdefinierte Blacklist-Einträge
    BLACKLIST_IP: "192.168.1.100 203.0.113.0/24"
    BLACKLIST_RDNS: ".shodan.io .censys.io .scanner.com"
    BLACKLIST_ASN: "16509 14618"  # ASN von AWS und Amazon
    BLACKLIST_USER_AGENT: "(?:\b)SemrushBot(?:\b) (?:\b)AhrefsBot(?:\b)"
    BLACKLIST_URI: "^/wp-login\.php$ ^/administrator/"

    # Benutzerdefinierte Ignorierregeln
    BLACKLIST_IGNORE_IP: "192.168.1.200 203.0.113.42"

    # Externe Blacklist-Quellen
    BLACKLIST_IP_URLS: "https://www.dan.me.uk/torlist/?exit https://www.spamhaus.org/drop/drop.txt"
    BLACKLIST_USER_AGENT_URLS: "https://raw.githubusercontent.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/master/_generator_lists/bad-user-agents.list"
    ```

=== "Verwendung lokaler Dateien"

    Konfiguration mit lokalen Dateien für Blacklists:

    ```yaml
    USE_BLACKLIST: "yes"
    BLACKLIST_IP_URLS: "file:///chemin/vers/ip-blacklist.txt"
    BLACKLIST_RDNS_URLS: "file:///chemin/vers/rdns-blacklist.txt"
    BLACKLIST_ASN_URLS: "file:///chemin/vers/asn-blacklist.txt"
    BLACKLIST_USER_AGENT_URLS: "file:///chemin/vers/user-agent-blacklist.txt"
    BLACKLIST_URI_URLS: "file:///chemin/vers/uri-blacklist.txt"
    ```

### Arbeiten mit lokalen Listendateien

Die `*_URLS`-Einstellungen der Whitelist-, Greylist- und Blacklist-Plugins verwenden denselben Downloader. Wenn Sie eine `file:///`-URL angeben:

- Der Pfad wird innerhalb des **Scheduler**-Containers aufgelöst (bei Docker-Bereitstellungen in der Regel `bunkerweb-scheduler`). Binden Sie die Dateien dort ein und stellen Sie sicher, dass der Scheduler-Benutzer Lesezugriff hat.
- Jede Datei ist eine UTF-8-codierte Textdatei mit einem Eintrag pro Zeile. Leere Zeilen werden ignoriert und Kommentarzeilen müssen mit `#` oder `;` beginnen. `//`-Kommentare werden nicht unterstützt.
- Erwartete Werte je Listentyp:
  - **IP-Listen** akzeptieren IPv4/IPv6-Adressen oder CIDR-Netzwerke (z. B. `192.0.2.10` oder `2001:db8::/48`).
  - **rDNS-Listen** erwarten ein Suffix ohne Leerzeichen (z. B. `.search.msn.com`). Werte werden automatisch in Kleinbuchstaben umgewandelt.
  - **ASN-Listen** können nur die Nummer (`32934`) oder die mit `AS` vorangestellte Nummer (`AS15169`) enthalten.
  - **User-Agent-Listen** werden als PCRE-Muster behandelt und die vollständige Zeile bleibt erhalten (einschließlich Leerzeichen). Schreiben Sie Kommentare in eine eigene Zeile, damit sie nicht als Muster interpretiert werden.
  - **URI-Listen** müssen mit `/` beginnen und dürfen PCRE-Tokens wie `^` oder `$` verwenden.

Beispieldateien im erwarteten Format:

```text
# /etc/bunkerweb/lists/ip-blacklist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-blacklist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Brotli

STREAM-Unterstützung :x:

Das Brotli-Plugin aktiviert die Komprimierung von HTTP-Antworten mit dem Brotli-Algorithmus. Es reduziert die Bandbreitennutzung und beschleunigt das Laden, indem es Inhalte vor dem Senden an den Browser komprimiert.

Im Vergleich zu Gzip erreicht Brotli in der Regel bessere Kompressionsraten, was zu kleineren Dateien und einer schnelleren Bereitstellung führt.

So funktioniert's:

1. Auf Anfrage eines Clients prüft BunkerWeb, ob der Browser Brotli unterstützt.
2. Wenn ja, wird die Antwort auf dem konfigurierten Niveau komprimiert.
3. Die entsprechenden Header zeigen die Brotli-Komprimierung an.
4. Der Browser dekomprimiert vor der Anzeige.
5. Bandbreite und Ladezeiten nehmen ab.

### So wird's verwendet

1. Aktivieren: Setzen Sie den Parameter `USE_BROTLI` auf `yes` (standardmäßig deaktiviert).
2. MIME-Typen: Definieren Sie die zu komprimierenden Inhalte über `BROTLI_TYPES`.
3. Mindestgröße: `BROTLI_MIN_LENGTH`, um die Komprimierung kleiner Antworten zu vermeiden.
4. Komprimierungsstufe: `BROTLI_COMP_LEVEL` für das Gleichgewicht zwischen Geschwindigkeit und Verhältnis.
5. BunkerWeb den Rest erledigen lassen: Nach der Konfiguration wird die Komprimierung automatisch auf geeignete Antworten angewendet.

### Parameter

| Parameter           | Standard                                                                                                                                                                                                                                                                                                                                                                                                                         | Kontext   | Mehrfach | Beschreibung                                              |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | --------------------------------------------------------- |
| `USE_BROTLI`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | Multisite | nein     | Brotli-Komprimierung aktivieren.                          |
| `BROTLI_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | Multisite | nein     | Komprimierte MIME-Typen.                                  |
| `BROTLI_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | Multisite | nein     | Mindestgröße (Bytes) für die Anwendung der Komprimierung. |
| `BROTLI_COMP_LEVEL` | `6`                                                                                                                                                                                                                                                                                                                                                                                                                              | Multisite | nein     | Stufe 0–11: höher = bessere Komprimierung, aber mehr CPU. |

!!! tip "Komprimierungsstufe"
    `6` bietet einen guten Kompromiss. Für statische Inhalte und verfügbare CPU: 9–11. Für dynamische Inhalte oder bei CPU-Einschränkungen: 4–5.

!!! info "Browser-Unterstützung"
    Brotli wird von allen modernen Browsern unterstützt. Clients ohne Brotli-Unterstützung erhalten unkomprimierte Antworten oder eine andere verfügbare Codierung.

### Beispiele

=== "Basis"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json application/xml application/xhtml+xml text/css text/html text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "6"
    ```

=== "Maximale Komprimierung"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    BROTLI_MIN_LENGTH: "500"
    BROTLI_COMP_LEVEL: "11"
    ```

=== "Ausgewogene Leistung"

    ```yaml
    USE_BROTLI: "yes"
    BROTLI_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    BROTLI_MIN_LENGTH: "1000"
    BROTLI_COMP_LEVEL: "4"
    ```

## BunkerNet

STREAM-Unterstützung :white_check_mark:

Das BunkerNet-Plugin ermöglicht den kollektiven Austausch von Bedrohungsdaten zwischen BunkerWeb-Instanzen und schafft so ein leistungsstarkes Schutznetzwerk gegen böswillige Akteure. Durch die Teilnahme an BunkerNet profitiert Ihre Instanz von einer globalen Datenbank bekannter Bedrohungen und trägt gleichzeitig dazu bei, die Sicherheit der gesamten BunkerWeb-Community zu verbessern.

**So funktioniert es:**

1.  Ihre BunkerWeb-Instanz registriert sich automatisch bei der BunkerNet-API, um eine eindeutige Kennung zu erhalten.
2.  Wenn Ihre Instanz eine bösartige IP-Adresse oder ein bösartiges Verhalten erkennt und blockiert, meldet sie die Bedrohung an BunkerNet. Die Felder einer Meldung sind im Hinweis „Inhalt einer Meldung“ weiter unten aufgeführt.
3.  BunkerNet sammelt Bedrohungsdaten von allen teilnehmenden Instanzen und verteilt die konsolidierte Datenbank.
4.  Ihre Instanz lädt regelmäßig eine aktualisierte Datenbank bekannter Bedrohungen von BunkerNet herunter.
5.  Diese kollektive Intelligenz ermöglicht es Ihrer Instanz, proaktiv IP-Adressen zu blockieren, die auf anderen BunkerWeb-Instanzen bösartiges Verhalten gezeigt haben.

!!! success "Wichtige Vorteile"

      1. **Kollektive Verteidigung:** Nutzen Sie die Sicherheitserkenntnisse von Tausenden anderer BunkerWeb-Instanzen weltweit.
      2. **Proaktiver Schutz:** Blockieren Sie böswillige Akteure, bevor sie Ihre Website angreifen können, basierend auf ihrem Verhalten an anderer Stelle.
      3. **Beitrag zur Gemeinschaft:** Helfen Sie, andere BunkerWeb-Benutzer zu schützen, indem Sie Bedrohungsdaten über Angreifer teilen.
      4. **Keine Konfiguration erforderlich:** Funktioniert standardmäßig mit sinnvollen Voreinstellungen und erfordert nur minimale Einrichtung.
      5. **Kontrollierte Weitergabe:** Eine Meldung enthält eine feste Auswahl an Feldern, und `BUNKERNET_FILTER_HEADERS` kann ihre Request-Header auf eine kurze Positivliste beschränken (siehe unten).

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die BunkerNet-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die BunkerNet-Funktion ist standardmäßig aktiviert. Bei Bedarf können Sie dies mit der Einstellung `USE_BUNKERNET` steuern.
2.  **Erstregistrierung:** Beim ersten Start registriert sich Ihre Instanz automatisch bei der BunkerNet-API und erhält eine eindeutige Kennung.
3.  **Automatische Updates:** Ihre Instanz lädt automatisch in regelmäßigen Abständen die neueste Bedrohungsdatenbank herunter.
4.  **Automatisches Melden:** Wenn Ihre Instanz eine bösartige IP-Adresse blockiert, trägt sie diese Daten automatisch zur Gemeinschaft bei.
5.  **Schutz überwachen:** Überprüfen Sie die [Web-Benutzeroberfläche](web-ui.md), um Statistiken zu den von BunkerNet-Informationen blockierten Bedrohungen anzuzeigen.

### Konfigurationseinstellungen

| Einstellung                | Standard                   | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                                        |
| -------------------------- | -------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_BUNKERNET`            | `yes`                      | multisite | nein     | **BunkerNet aktivieren:** Auf `yes` setzen, um den Austausch von Bedrohungsdaten zu aktivieren.                                                                                                                                                                     |
| `BUNKERNET_FILTER_HEADERS` | `no`                       | multisite | nein     | **Gemeldete Header filtern:** Auf `yes` setzen, um nur eine kurze Positivliste von Request-Headern zu senden und die von ModSecurity in Headern und Cookies gefundenen Werte zu leeren. Bei `no` enthält eine Meldung alle Request-Header außer `Cookie`, `Authorization` und `Proxy-Authorization` sowie die gefundenen Werte außer denen aus diesen Headern und aus Cookies. |
| `BUNKERNET_SERVER`         | `https://api.bunkerweb.io` | global    | nein     | **BunkerNet-Server:** Die Adresse des BunkerNet-API-Servers für den Austausch von Bedrohungsdaten.                                                                                                                                                                  |
| `USE_BUNKERNET_STATS` | `yes` | global | nein | **BunkerNet-Wirksamkeitsstatistiken:** Statistiken zu Beitrag, Sperrlistengröße und Verbindung in der Datenbank speichern. |
| `BUNKERNET_STATS_RETENTION_DAYS` | `30` | global | nein | **Statistikaufbewahrung:** Höchstalter gespeicherter BunkerNet-Wirksamkeitsstatistiken in Tagen. |

!!! tip "Netzwerkschutz"
    Wenn BunkerNet feststellt, dass eine IP-Adresse an bösartigen Aktivitäten auf mehreren BunkerWeb-Instanzen beteiligt war, wird diese IP zu einer kollektiven schwarzen Liste hinzugefügt. Dies bietet eine proaktive Verteidigungsebene, die Ihre Website vor Bedrohungen schützt, bevor sie Sie direkt angreifen können.

!!! info "Inhalt einer Meldung"
    Jede an BunkerNet gesendete Meldung enthält diese Felder und nichts anderes:

    - die mit jeder Anfrage gesendeten Instanzmetadaten: die BunkerNet-Instanz-ID, die BunkerWeb-Version, die Integration sowie Name, Version, Versions-ID, Codename, ID und Architektur des Betriebssystems;
    - die IP-Adresse des Clients, den Grund für die Sperrung und das Datum;
    - die HTTP-Methode, die URL **einschließlich Query-String** und den Namen des Dienstes (`server_name`);
    - die Request-Header mit ihren Werten: alle empfangenen Header (bis zu `MAX_HEADERS`) außer `Cookie`, `Authorization` und `Proxy-Authorization` oder, wenn `BUNKERNET_FILTER_HEADERS` auf `yes` steht, nur `User-Agent`, `Accept`, `Accept-Encoding`, `Accept-Language`, `Content-Type` und `Content-Length`;
    - die Details zum Sperrgrund. Je nach Plugin, das den Client blockiert hat, enthalten sie die IDs und Meldungen der zutreffenden ModSecurity-Regeln samt den Request-Werten, die zugetroffen haben (Teile von Argumenten, Body, Headern oder Cookies, jeweils auf 512 Bytes gekürzt; in Cookies und in den Headern `Cookie`, `Authorization` und `Proxy-Authorization` gefundene Werte werden immer geleert, mit `BUNKERNET_FILTER_HEADERS` auf `yes` auch die in jedem anderen Header gefundenen; nur der Variablenname wird gesendet), oder bei Bad Behavior die Methode und die URL der letzten Requests, die zur Sperrung geführt haben.

    Standardmäßig (`BUNKERNET_FILTER_HEADERS` auf `no`) enthält eine Meldung jeden empfangenen Request-Header (bis zu `MAX_HEADERS`) außer `Cookie`, `Authorization` und `Proxy-Authorization`, die nie gesendet werden, sowie die von ModSecurity gefundenen Werte außer denen aus Cookies und aus diesen Headern. Setzen Sie `BUNKERNET_FILTER_HEADERS` auf `yes`, um nur die oben genannten sechs Header zu senden und die in Headern und Cookies gefundenen Werte zu leeren. Noch nicht gesendete Meldungen werden vor dem Senden ebenso bereinigt (Zugangsdaten immer, die Positivliste bei `yes`).

    Die URL und die zugetroffenen Werte stammen aus dem Request und enthalten daher alles, was der Client gesendet hat. Setzen Sie `USE_BUNKERNET` auf `no` für Dienste, deren URLs sensible Werte enthalten.

!!! info "Wirksamkeitsstatistiken"
    Mit `USE_BUNKERNET_STATS` speichert der Job `bunkernet-stats` pro Lauf Metriken der
    Bereitstellung zu Beitrag und Zustand (Sperrlistengröße, ausstehende Berichte, Registrierungsstatus).
    `bunkernet-cleanup-stats` entfernt Zeilen älter als `BUNKERNET_STATS_RETENTION_DAYS`.
    Bei `USE_BUNKERNET_STATS=no` überspringen beide Jobs ihre Arbeit und protokollieren den Grund.

### Beispielkonfigurationen

=== "Standardkonfiguration (empfohlen)"

    Die Standardkonfiguration aktiviert BunkerNet mit dem offiziellen BunkerWeb-API-Server:

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://api.bunkerweb.io"
    ```

=== "Deaktivierte Konfiguration"

    Wenn Sie nicht am BunkerNet-Bedrohungsdatennetzwerk teilnehmen möchten:

    ```yaml
    USE_BUNKERNET: "no"
    ```

=== "Benutzerdefinierte Serverkonfiguration"

    Für Organisationen, die ihren eigenen BunkerNet-Server betreiben (ungewöhnlich):

    ```yaml
    USE_BUNKERNET: "yes"
    BUNKERNET_SERVER: "https://bunkernet.example.com"
    ```

### Integration der CrowdSec-Konsole

Falls Sie noch nicht mit der CrowdSec-Konsolenintegration vertraut sind: [CrowdSec](https://www.crowdsec.net/?utm_campaign=bunkerweb&utm_source=doc) nutzt crowdsourced Intelligence zur Bekämpfung von Cyber-Bedrohungen. Stellen Sie es sich als das „Waze der Cybersicherheit“ vor – wenn ein Server angegriffen wird, werden andere Systeme weltweit alarmiert und vor denselben Angreifern geschützt. Mehr darüber erfahren Sie [hier](https://www.crowdsec.net/about?utm_campaign=bunkerweb&utm_source=blog).

Durch unsere Partnerschaft mit CrowdSec können Sie Ihre BunkerWeb-Instanzen in Ihre [CrowdSec-Konsole](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration) eintragen. Das bedeutet, dass von BunkerWeb blockierte Angriffe in Ihrer CrowdSec-Konsole neben den von CrowdSec Security Engines blockierten Angriffen sichtbar sind, was Ihnen einen einheitlichen Überblick über Bedrohungen gibt.

Wichtig ist, dass CrowdSec für diese Integration nicht installiert sein muss (obwohl wir dringend empfehlen, es mit dem [CrowdSec-Plugin für BunkerWeb](https://docs.bunkerweb.io/latest/features/#crowdsec) auszuprobieren, um die Sicherheit Ihrer Webdienste weiter zu erhöhen). Zusätzlich können Sie Ihre CrowdSec Security Engines in dasselbe Konsolenkonto eintragen, um eine noch größere Synergie zu erzielen.

**Schritt 1: Erstellen Sie Ihr CrowdSec-Konsolenkonto**

Gehen Sie zur [CrowdSec-Konsole](https://app.crowdsec.net/signup?utm_source=external-blog&utm_medium=cta&utm_campaign=bunker-web-integration) und registrieren Sie sich, falls Sie noch kein Konto haben. Notieren Sie sich anschließend den Anmeldeschlüssel, den Sie unter „Security Engines“ finden, nachdem Sie auf „Add Security Engine“ geklickt haben:

<figure markdown>
  ![Overview](assets/img/crowdity1.png){ align=center }
  <figcaption>Holen Sie sich Ihren CrowdSec-Konsolen-Anmeldeschlüssel</figcaption>
</figure>

**Schritt 2: Holen Sie sich Ihre BunkerNet-ID**

Die Aktivierung der BunkerNet-Funktion (standardmäßig aktiviert) ist obligatorisch, wenn Sie Ihre BunkerWeb-Instanz(en) in Ihrer CrowdSec-Konsole registrieren möchten. Aktivieren Sie sie, indem Sie `USE_BUNKERNET` auf `yes` setzen.

Für Docker erhalten Sie Ihre BunkerNet-ID mit:

```shell
docker exec my-bw-scheduler cat /var/cache/bunkerweb/bunkernet/instance.id
```

Für Linux verwenden Sie:

```shell
cat /var/cache/bunkerweb/bunkernet/instance.id
```

**Schritt 3: Registrieren Sie Ihre Instanz über das Panel**

Sobald Sie Ihre BunkerNet-ID und den CrowdSec-Konsolen-Anmeldeschlüssel haben, [bestellen Sie das kostenlose Produkt „BunkerNet / CrowdSec“ im Panel](https://panel.bunkerweb.io/store/bunkernet?utm_campaign=self&utm_source=doc). Möglicherweise werden Sie aufgefordert, ein Konto zu erstellen, falls Sie noch keines haben.

Sie können nun den Dienst „BunkerNet / CrowdSec“ auswählen und das Formular ausfüllen, indem Sie Ihre BunkerNet-ID und den CrowdSec-Konsolen-Anmeldeschlüssel einfügen:

<figure markdown>
  ![Overview](assets/img/crowdity2.png){ align=center }
  <figcaption>Registrieren Sie Ihre BunkerWeb-Instanz in der CrowdSec-Konsole</figcaption>
</figure>

**Schritt 4: Akzeptieren Sie die neue Security Engine in der Konsole**

Gehen Sie dann zurück zu Ihrer CrowdSec-Konsole und akzeptieren Sie die neue Security Engine:

<figure markdown>
  ![Overview](assets/img/crowdity3.png){ align=center }
  <figcaption>Akzeptieren Sie die Registrierung in der CrowdSec-Konsole</figcaption>
</figure>

**Herzlichen Glückwunsch, Ihre BunkerWeb-Instanz ist jetzt in Ihrer CrowdSec-Konsole registriert!**

Profi-Tipp: Wenn Sie Ihre Warnungen anzeigen, klicken Sie auf die Option „Spalten“ und aktivieren Sie das Kontrollkästchen „Kontext“, um auf BunkerWeb-spezifische Daten zuzugreifen.

<figure markdown>
  ![Overview](assets/img/crowdity4.png){ align=center }
  <figcaption>BunkerWeb-Daten werden in der Kontextspalte angezeigt</figcaption>
</figure>

## Cache <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#cache-pro).

STREAM-Unterstützung :x:

Provides caching functionality at the reverse proxy level.

| Einstellung                 | Standardwert                      | Kontext   | Mehrfach | Beschreibung                                                                   |
| --------------------------- | --------------------------------- | --------- | -------- | ------------------------------------------------------------------------------ |
| `CACHE_PATH`                |                                   | global    | ja       | Path and parameters for a cache.                                               |
| `CACHE_ZONE`                |                                   | multisite | nein     | Name of cache zone to use (specified in a CACHE_PATH setting).                 |
| `CACHE_HEADER`              | `X-Cache`                         | multisite | nein     | Add header about cache status.                                                 |
| `CACHE_BACKGROUND_UPDATE`   | `no`                              | multisite | nein     | Enable or disable background update of the cache.                              |
| `CACHE_BYPASS`              |                                   | multisite | nein     | List of variables to determine if the cache should be bypassed or not.         |
| `CACHE_NO_CACHE`            | `$http_pragma$http_authorization` | multisite | nein     | Disable caching if variables are set.                                          |
| `CACHE_KEY`                 | `$scheme$proxy_host$request_uri`  | multisite | nein     | Key used to identify cached elements.                                          |
| `CACHE_CONVERT_HEAD_TO_GET` | `yes`                             | multisite | nein     | Convert HEAD requests to GET when caching.                                     |
| `CACHE_LOCK`                | `no`                              | multisite | nein     | Lock concurrent requests when populating the cache.                            |
| `CACHE_LOCK_AGE`            | `5s`                              | multisite | nein     | Pass request to upstream if cache is locked for that time (possible cache).    |
| `CACHE_LOCK_TIMEOUT`        | `5s`                              | multisite | nein     | Pass request to upstream if cache is locked for that time (no cache).          |
| `CACHE_METHODS`             | `GET HEAD`                        | multisite | nein     | Only cache response if corresponding method is present.                        |
| `CACHE_MIN_USES`            | `1`                               | multisite | nein     | Number of requests before we put the corresponding response in cache.          |
| `CACHE_REVALIDATE`          | `no`                              | multisite | nein     | Revalidate expired items using conditional requests to upstream.               |
| `CACHE_USE_STALE`           | `off`                             | multisite | nein     | Determines the use of staled cache response (proxy_cache_use_stale directive). |
| `CACHE_VALID`               | `10m`                             | multisite | ja       | Defines default caching with optional status code.                             |

## Client cache

STREAM-Unterstützung :x:

Das Client-Cache-Plugin optimiert die Leistung von Websites, indem es steuert, wie Browser statische Inhalte zwischenspeichern. Es reduziert die Bandbreitennutzung, senkt die Serverlast und verbessert die Ladezeiten von Seiten, indem es Browser anweist, statische Assets wie Bilder, CSS- und JavaScript-Dateien lokal zu speichern und wiederzuverwenden, anstatt sie bei jedem Seitenbesuch erneut anzufordern.

**So funktioniert es:**

1.  Wenn aktiviert, fügt BunkerWeb den Antworten für statische Dateien Cache-Control-Header hinzu.
2.  Diese Header teilen den Browsern mit, wie lange sie den Inhalt lokal zwischenspeichern sollen.
3.  Für Dateien mit bestimmten Erweiterungen (wie Bilder, CSS, JavaScript) wendet BunkerWeb die konfigurierte Caching-Richtlinie an.
4.  Die optionale ETag-Unterstützung bietet einen zusätzlichen Validierungsmechanismus, um festzustellen, ob der zwischengespeicherte Inhalt noch aktuell ist.
5.  Wenn Besucher auf Ihre Website zurückkehren, können ihre Browser lokal zwischengespeicherte Dateien verwenden, anstatt sie erneut herunterzuladen, was zu schnelleren Ladezeiten der Seite führt.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Client-Cache-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Client-Cache-Funktion ist standardmäßig deaktiviert. Setzen Sie die Einstellung `USE_CLIENT_CACHE` auf `yes`, um sie zu aktivieren.
2.  **Dateierweiterungen konfigurieren:** Geben Sie mit der Einstellung `CLIENT_CACHE_EXTENSIONS` an, welche Dateitypen zwischengespeichert werden sollen.
3.  **Cache-Control-Anweisungen festlegen:** Passen Sie mit der Einstellung `CLIENT_CACHE_CONTROL` an, wie Clients Inhalte zwischenspeichern sollen.
4.  **ETag-Unterstützung konfigurieren:** Entscheiden Sie mit der Einstellung `CLIENT_CACHE_ETAG`, ob ETags zur Validierung der Cache-Frische aktiviert werden sollen.
5.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration werden Caching-Header automatisch auf berechtigte Antworten angewendet.

### Konfigurationseinstellungen

| Einstellung               | Standard                                                                  | Kontext   | Mehrfach | Beschreibung                                                                                                      |
| ------------------------- | ------------------------------------------------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| `USE_CLIENT_CACHE`        | `no`                                                                      | multisite | nein     | **Client-Cache aktivieren:** Auf `yes` setzen, um das clientseitige Caching von statischen Dateien zu aktivieren. |
| `CLIENT_CACHE_EXTENSIONS` | `jpg\|jpeg\|png\|bmp\|ico\|svg\|tif\|css\|js\|otf\|ttf\|eot\|woff\|woff2` | global    | nein     | **Cache-fähige Erweiterungen:** Liste der Dateierweiterungen (getrennt durch `                                    | `), die vom Client zwischengespeichert werden sollen. |
| `CLIENT_CACHE_CONTROL`    | `public, max-age=15552000`                                                | multisite | nein     | **Cache-Control-Header:** Wert für den Cache-Control-HTTP-Header zur Steuerung des Caching-Verhaltens.            |
| `CLIENT_CACHE_ETAG`       | `yes`                                                                     | multisite | nein     | **ETags aktivieren:** Auf `yes` setzen, um den HTTP-ETag-Header für statische Ressourcen zu senden.               |

!!! tip "Optimierung der Cache-Einstellungen"
    Für häufig aktualisierte Inhalte sollten Sie kürzere `max-age`-Werte verwenden. Für Inhalte, die sich selten ändern (wie versionierte JavaScript-Bibliotheken oder Logos), verwenden Sie längere Cache-Zeiten. Der Standardwert von 15552000 Sekunden (180 Tage) ist für die meisten statischen Assets angemessen.

!!! info "Browser-Verhalten"
    Unterschiedliche Browser implementieren Caching geringfügig anders, aber alle modernen Browser respektieren die Standard-Cache-Control-Anweisungen. ETags bieten einen zusätzlichen Validierungsmechanismus, der Browsern hilft festzustellen, ob zwischengespeicherte Inhalte noch gültig sind.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration, die das Caching für gängige statische Assets aktiviert:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|gif|css|js|svg|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=86400"  # 1 Tag
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Aggressives Caching"

    Eine für maximales Caching optimierte Konfiguration, geeignet für Websites mit selten aktualisierten statischen Inhalten:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2|pdf|xml|txt"
    CLIENT_CACHE_CONTROL: "public, max-age=31536000, immutable"  # 1 Jahr
    CLIENT_CACHE_ETAG: "yes"
    ```

=== "Strategie für gemischte Inhalte"

    Für Websites mit einer Mischung aus häufig und selten aktualisierten Inhalten sollten Sie die Dateiversionierung in Ihrer Anwendung und eine Konfiguration wie diese in Betracht ziehen:

    ```yaml
    USE_CLIENT_CACHE: "yes"
    CLIENT_CACHE_EXTENSIONS: "jpg|jpeg|png|bmp|ico|svg|tif|gif|css|js|otf|ttf|eot|woff|woff2"
    CLIENT_CACHE_CONTROL: "public, max-age=604800"  # 1 Woche
    CLIENT_CACHE_ETAG: "yes"
    ```

## CORS

STREAM-Unterstützung :x:

Das CORS-Plugin ermöglicht Cross-Origin Resource Sharing (Ressourcenfreigabe zwischen verschiedenen Ursprüngen) für Ihre Website und erlaubt so den kontrollierten Zugriff auf Ihre Ressourcen von verschiedenen Domains aus. Diese Funktion hilft Ihnen, Ihre Inhalte sicher mit vertrauenswürdigen Drittanbieter-Websites zu teilen, während die Sicherheit durch die explizite Definition der erlaubten Ursprünge, Methoden und Header gewährleistet wird.

**So funktioniert es:**

1.  Wenn ein Browser eine Cross-Origin-Anfrage an Ihre Website stellt, sendet er zuerst eine Preflight-Anfrage mit der `OPTIONS`-Methode.
2.  BunkerWeb prüft, ob der anfragende Ursprung basierend auf Ihrer Konfiguration zulässig ist.
3.  Wenn dies der Fall ist, antwortet BunkerWeb mit den entsprechenden CORS-Headern, die definieren, was die anfragende Website tun darf.
4.  Bei nicht zulässigen Ursprüngen kann die Anfrage entweder komplett verweigert oder ohne CORS-Header ausgeliefert werden.
5.  Zusätzliche Cross-Origin-Richtlinien wie [COEP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Embedder-Policy), [COOP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Opener-Policy) und [CORP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Cross-Origin-Resource-Policy) können konfiguriert werden, um die Sicherheit weiter zu erhöhen.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die CORS-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die CORS-Funktion ist standardmäßig deaktiviert. Setzen Sie die Einstellung `USE_CORS` auf `yes`, um sie zu aktivieren.
2.  **Erlaubte Ursprünge konfigurieren:** Geben Sie mit der Einstellung `CORS_ALLOW_ORIGIN` an, welche Domains auf Ihre Ressourcen zugreifen dürfen.
3.  **Zulässige Methoden festlegen:** Definieren Sie mit `CORS_ALLOW_METHODS`, welche HTTP-Methoden für Cross-Origin-Anfragen erlaubt sind.
4.  **Erlaubte Header konfigurieren:** Geben Sie mit `CORS_ALLOW_HEADERS` an, welche Header in Anfragen verwendet werden dürfen.
5.  **Anmeldeinformationen steuern:** Entscheiden Sie mit `CORS_ALLOW_CREDENTIALS`, ob Cross-Origin-Anfragen Anmeldeinformationen enthalten dürfen.

### Konfigurationseinstellungen

| Einstellung                    | Standard                                                                             | Kontext   | Mehrfach | Beschreibung                                                                                                                              |
| ------------------------------ | ------------------------------------------------------------------------------------ | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CORS`                     | `no`                                                                                 | multisite | nein     | **CORS aktivieren:** Auf `yes` setzen, um Cross-Origin Resource Sharing zu aktivieren.                                                    |
| `CORS_ALLOW_ORIGIN`            | `self`                                                                               | multisite | nein     | **Erlaubte Ursprünge:** PCRE-regulärer Ausdruck für erlaubte Ursprünge; `*` für jeden Ursprung, `self` nur für denselben Ursprung.        |
| `CORS_ALLOW_METHODS`           | `GET, POST, OPTIONS`                                                                 | multisite | nein     | **Erlaubte Methoden:** HTTP-Methoden, die bei Cross-Origin-Anfragen verwendet werden können.                                              |
| `CORS_ALLOW_HEADERS`           | `DNT,User-Agent,X-Requested-With,If-Modified-Since,Cache-Control,Content-Type,Range` | multisite | nein     | **Erlaubte Header:** HTTP-Header, die bei Cross-Origin-Anfragen verwendet werden können.                                                  |
| `CORS_ALLOW_CREDENTIALS`       | `no`                                                                                 | multisite | nein     | **Anmeldeinformationen erlauben:** Auf `yes` setzen, um Anmeldeinformationen (Cookies, HTTP-Auth) in CORS-Anfragen zu erlauben. Der Header wird bei Preflight- und regulären Antworten gesendet, nur an einen erlaubten Ursprung und nie mit `CORS_ALLOW_ORIGIN` auf `*`.           |
| `CORS_EXPOSE_HEADERS`          | `Content-Length,Content-Range`                                                       | multisite | nein     | **Verfügbar gemachte Header:** HTTP-Header, auf die Browser von Cross-Origin-Antworten zugreifen dürfen.                                  |
| `CROSS_ORIGIN_OPENER_POLICY`   | `same-origin`                                                                        | multisite | nein     | **Cross-Origin-Opener-Policy:** Steuert die Kommunikation zwischen Browser-Kontexten.                                                     |
| `CROSS_ORIGIN_EMBEDDER_POLICY` | `require-corp`                                                                       | multisite | nein     | **Cross-Origin-Embedder-Policy:** Steuert, ob ein Dokument Ressourcen von anderen Ursprüngen laden kann.                                  |
| `CROSS_ORIGIN_RESOURCE_POLICY` | `same-site`                                                                          | multisite | nein     | **Cross-Origin-Resource-Policy:** Steuert, welche Websites Ihre Ressourcen einbetten dürfen.                                              |
| `CORS_MAX_AGE`                 | `1d`                                                                                 | multisite | nein     | **Cache-Dauer für Preflight:** Wie lange (in Sekunden) Browser die Preflight-Antwort zwischenspeichern sollen. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `CORS_DENY_REQUEST`            | `yes`                                                                                | multisite | nein     | **Nicht autorisierte Ursprünge ablehnen:** Wenn `yes`, werden Anfragen von nicht autorisierten Ursprüngen mit einem Fehlercode abgelehnt. |

!!! tip "Optimierung von Preflight-Anfragen"
    Die Einstellung `CORS_MAX_AGE` bestimmt, wie lange Browser die Ergebnisse einer Preflight-Anfrage zwischenspeichern. Ein höherer Wert (wie der Standardwert von 86400 Sekunden/24 Stunden) reduziert die Anzahl der Preflight-Anfragen und verbessert die Leistung für häufig aufgerufene Ressourcen.

!!! warning "Sicherheitshinweise"
    Seien Sie vorsichtig, wenn Sie `CORS_ALLOW_ORIGIN` auf `*` (alle Ursprünge) oder `CORS_ALLOW_CREDENTIALS` auf `yes` setzen, da diese Konfigurationen bei unsachgemäßer Verwaltung Sicherheitsrisiken mit sich bringen können. Es ist im Allgemeinen sicherer, vertrauenswürdige Ursprünge explizit aufzulisten und die erlaubten Methoden und Header zu beschränken.

### Beispielkonfigurationen

Hier sind Beispiele für mögliche Werte der Einstellung `CORS_ALLOW_ORIGIN` und deren Verhalten:

- **`*`**: Erlaubt Anfragen von allen Ursprüngen.
- **`self`**: Erlaubt automatisch Anfragen vom selben Ursprung wie der konfigurierte `server_name`.
- **`^https://www\.example\.com$`**: Erlaubt Anfragen nur von `https://www.example.com`.
- **`^https://.+\.example\.com$`**: Erlaubt Anfragen von jeder Subdomain, die auf `.example.com` endet.
- **`^https://(www\.example1\.com|www\.example2\.com)$`**: Erlaubt Anfragen entweder von `https://www.example1.com` oder `https://www.example2.com`.
- **`^https?://www\.example\.com$`**: Erlaubt Anfragen sowohl von `https://www.example.com` als auch von `http://www.example.com`.

Verankern Sie im Regex-Modus das Muster mit `^` und `$`, damit es den gesamten Ursprung abgleicht; die Antwort gibt den `Origin` der Anfrage nur dann in `Access-Control-Allow-Origin` zurück, wenn er passt, und ein nicht passender Ursprung erhält keinen `Access-Control-Allow-Origin`-Header. Bei `self` muss der `Origin` exakt dem eigenen Ursprung des Dienstes entsprechen; er wird nicht als Muster behandelt.

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration, die Cross-Origin-Anfragen von derselben Domain erlaubt:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "self"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Konfiguration für öffentliche API"

    Konfiguration für eine öffentliche API, die von jedem Ursprung aus zugänglich sein muss:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "*"
    CORS_ALLOW_METHODS: "GET, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, X-API-Key"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "3600"
    CORS_DENY_REQUEST: "no"
    ```

=== "Mehrere vertrauenswürdige Domains"

    Konfiguration, die mehrere spezifische Domains mit einem einzigen PCRE-regulären Ausdrucksmuster erlaubt:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(app|api|dashboard)\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, DELETE, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Requested-With"
    CORS_ALLOW_CREDENTIALS: "yes"
    CORS_EXPOSE_HEADERS: "Content-Length, Content-Range, X-RateLimit-Remaining"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Subdomain-Platzhalter"

    Konfiguration, die alle Subdomains einer Hauptdomain mithilfe eines PCRE-regulären Ausdrucksmusters erlaubt:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://.*\\.example\\.com$"
    CORS_ALLOW_METHODS: "GET, POST, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

=== "Mehrere Domain-Muster"

    Konfiguration, die Anfragen von mehreren Domain-Mustern mit Alternation erlaubt:

    ```yaml
    USE_CORS: "yes"
    CORS_ALLOW_ORIGIN: "^https://(.*\\.example\\.com|.*\\.trusted-partner\\.org|api\\.third-party\\.net)$"
    CORS_ALLOW_METHODS: "GET, POST, PUT, OPTIONS"
    CORS_ALLOW_HEADERS: "Content-Type, Authorization, X-Custom-Header"
    CORS_ALLOW_CREDENTIALS: "no"
    CORS_MAX_AGE: "86400"
    CORS_DENY_REQUEST: "yes"
    ```

## Country

STREAM-Unterstützung :white_check_mark:

Das Länder-Plugin aktiviert Geoblocking und ermöglicht die Einschränkung des Zugriffs basierend auf dem geografischen Standort der Besucher. Dies ist nützlich für die Einhaltung regionaler Vorschriften, zur Begrenzung von Betrug in Risikogebieten und zur Anwendung von Inhaltsbeschränkungen über Ländergrenzen hinweg.

So funktioniert's:

1. Bei jedem Besuch ermittelt BunkerWeb das Herkunftsland über die IP-Adresse.
2. Ihre Konfiguration definiert eine Whitelist (erlaubt) oder Blacklist (blockiert).
3. Bei einer Whitelist: Nur die gelisteten Länder sind zugelassen.
4. Bei einer Blacklist: Die gelisteten Länder werden abgelehnt.
5. Das Ergebnis wird für wiederholte Besuche zwischengespeichert.

### Anwendung

1. Strategie: Wählen Sie eine Whitelist (wenige zugelassene Länder) oder eine Blacklist (bestimmte Länder blockieren).
2. Länder oder Gruppen: Fügen Sie ISO 3166-1 Alpha-2 Codes (US, GB, FR) und/oder unterstützte Gruppentokens (wie `@EU`, `@SCHENGEN`) zu `WHITELIST_COUNTRY` oder `BLACKLIST_COUNTRY` hinzu.
3. Anwendung: Nach der Konfiguration gilt die Beschränkung für alle Besucher.
4. Überwachung: Konsultieren Sie die [Web-UI](web-ui.md) für Statistiken nach Ländern.

### Parameter

| Parameter                     | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                             |
| ----------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `WHITELIST_COUNTRY`           |          | Multisite | Nein     | Whitelist: Ländercodes und/oder Gruppentokens, durch Leerzeichen getrennt. Nur diese Länder sind zugelassen.                                                                                                             |
| `BLACKLIST_COUNTRY`           |          | Multisite | Nein     | Blacklist: Ländercodes und/oder Gruppentokens, durch Leerzeichen getrennt. Diese Länder sind blockiert.                                                                                                                  |
| `COUNTRY_IGNORE_URI`          |          | Multisite | Nein     | Ignorierte URI: durch Leerzeichen getrennte PCRE-Regex-Muster für URIs, die von der Länderprüfung ausgenommen werden sollen. Die Muster werden gegen den normalisierten Pfad geprüft, allein oder gefolgt von `?` und dem Query-String. |
| `COUNTRY_IGNORE_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, die Länderprüfung zu umgehen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`.                                                                |
| `COUNTRY_IGNORE_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                                                                                      |

!!! warning "Ignore-Muster am Pfadanfang verankern"
    `COUNTRY_IGNORE_URI` wird zweimal abgeglichen: gegen den normalisierten Pfad, dann gegen diesen Pfad, verbunden mit `?` und dem vom Client gesendeten Query-String. Ein Muster, das nicht am Anfang verankert ist, etwa `\.css$` oder `/static/`, kann daher innerhalb einer präparierten Query passen (`/login?a=x.css`, `/login?next=/static/`) und die Länderprüfung umgehen. Beginnen Sie das Muster mit `^` und verhindern Sie mit `[^?]*`, dass es über den Pfad hinausreicht: `^/static/` oder `^[^?]*\.css$`.

!!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
    Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

### Unterstützte Ländergruppen

Sie können Gruppentokens mit `@` verwenden. Diese werden serverseitig in Mitgliedsländer aufgelöst:

- `@EU`: Mitgliedstaaten der Europäischen Union.
- `@SCHENGEN`: Länder des Schengen-Raums.
- `@EEA`: Europäischer Wirtschaftsraum (`@EU` + Island, Liechtenstein, Norwegen).
- `@BENELUX`: Belgien, Niederlande, Luxemburg.
- `@DACH`: deutschsprachiger Kernraum (Deutschland, Österreich, Schweiz).
- `@NORDICS`: nordische Länder (Dänemark, Finnland, Island, Norwegen, Schweden).
- `@USMCA`: USMCA-Wirtschaftsraum (USA, Kanada, Mexiko).
- `@FIVE_EYES`: Länder der Five-Eyes-Geheimdienstallianz.
- `@ASEAN`: ASEAN-Mitgliedstaaten in Südostasien.
- `@GCC`: Mitgliedstaaten des Golf-Kooperationsrats.
- `@G7`: Staaten der Gruppe der Sieben.
- `@LATAM`: in diesem Plugin verwendete Lateinamerika-Gruppe.

!!! tip "Whitelist vs. Blacklist"
    Wählen Sie den Ansatz, der zu Ihren Anforderungen passt:

    - Verwenden Sie die Whitelist, wenn Sie den Zugriff auf wenige Länder beschränken möchten.
    - Verwenden Sie die Blacklist, wenn Sie bestimmte problematische Regionen blockieren und alle anderen zulassen möchten.

!!! warning "Priorität"
    Wenn eine Whitelist und eine Blacklist definiert sind, hat die Whitelist Vorrang: Wenn das Land nicht auf der Whitelist steht, wird der Zugriff verweigert.

!!! warning "Eine Allowlist verweigert, wenn die Abfrage fehlschlägt"
    Ist `WHITELIST_COUNTRY` gesetzt, wird eine Anfrage, deren Land sich nicht ermitteln lässt (unlesbare GeoIP-Datenbank, Adresse nicht in der Datenbank), verweigert, weil eine Allowlist nur ein aufgeführtes Land zulässt. Die Verweigerung wird nicht zwischengespeichert, sodass die nächste Anfrage die Adresse erneut abfragt. Ein Dienst, der nur `BLACKLIST_COUNTRY` verwendet, lässt eine solche Anfrage durch.

!!! info "Ländererkennung"
    Das Herkunftsland stammt aus der Datenbank, die das [GeoIP](#geoip)-Plugin verwaltet. Standardmäßig ist das die kostenlose, täglich aktualisierte Datenbank [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite); Sie können stattdessen MaxMind oder eine eigene Datenbank verwenden, ohne dieses Plugin anzupassen.

### Beispiele

=== "Nur Whitelist"

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "Nur Blacklist"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "Nur EU"

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "Gruppe + explizite Länder"

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "Blockierung von Risikoländern"

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```

## CrowdSec

STREAM-Unterstützung :x:

<figure markdown>
  ![Overview](assets/img/crowdsec.svg){ align=center, width="600" }
</figure>

Das CrowdSec-Plugin integriert BunkerWeb mit der CrowdSec-Sicherheits-Engine und bietet eine zusätzliche Schutzschicht gegen verschiedene Cyberbedrohungen. Dieses Plugin fungiert als [CrowdSec-Bouncer](https://crowdsec.net/?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs) und lehnt Anfragen basierend auf den Entscheidungen der CrowdSec-API ab.

CrowdSec ist eine moderne Open-Source-Sicherheits-Engine, die bösartige IP-Adressen basierend auf Verhaltensanalyse und der kollektiven Intelligenz ihrer Community erkennt und blockiert. Sie können auch [Szenarien](https://docs.crowdsec.net/docs/concepts?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios) konfigurieren, um IP-Adressen basierend auf verdächtigem Verhalten automatisch zu sperren und so von einer partizipativen Blacklist zu profitieren.

**So funktioniert's:**

1.  Die CrowdSec-Engine analysiert Protokolle und erkennt verdächtige Aktivitäten in Ihrer Infrastruktur.
2.  Wenn eine bösartige Aktivität erkannt wird, erstellt CrowdSec eine Entscheidung, die betreffende IP-Adresse zu blockieren.
3.  BunkerWeb, das als Bouncer fungiert, fragt die lokale CrowdSec-API nach Entscheidungen bezüglich eingehender Anfragen ab.
4.  Wenn die IP-Adresse eines Clients einer aktiven Blockierungsentscheidung unterliegt, verweigert BunkerWeb den Zugriff auf die geschützten Dienste.
5.  Optional kann die Anwendungssicherheitskomponente (Application Security Component) eine eingehende Überprüfung der Anfragen für erhöhte Sicherheit durchführen.

!!! success "Hauptvorteile"

      1.  **Community-Sicherheit:** Profitieren Sie von Bedrohungsinformationen, die von der CrowdSec-Benutzergemeinschaft geteilt werden.
      2.  **Verhaltensanalyse:** Erkennen Sie ausgeklügelte Angriffe basierend auf Verhaltensmustern, nicht nur auf Signaturen.
      3.  **Leichte Integration:** Minimaler Einfluss auf die Leistung Ihrer BunkerWeb-Instanz.
      4.  **Mehrstufiger Schutz:** Kombinieren Sie Perimeterverteidigung (IP-Blockierung) mit Anwendungssicherheit für einen umfassenden Schutz.

### Voraussetzungen

- Eine CrowdSec Local API, die von BunkerWeb erreicht werden kann (typischerweise der Agent auf demselben Host oder im selben Docker-Netzwerk).
- Zugriff auf die BunkerWeb-Zugriffsprotokolle (`/var/log/bunkerweb/access.log` standardmäßig), damit der CrowdSec-Agent Anfragen analysieren kann.
- Zugriff auf `cscli` auf dem CrowdSec-Host, um den BunkerWeb-Bouncer-Schlüssel zu registrieren.

### Integrationsablauf

1. CrowdSec so vorbereiten, dass der Agent die BunkerWeb-Protokolle einliest.
2. BunkerWeb konfigurieren, damit die CrowdSec Local API abgefragt wird.
3. Den Link über die API `/crowdsec/ping` oder die CrowdSec-Kachel im Admin-UI validieren.

Die folgenden Abschnitte führen diese Schritte im Detail durch.

### Untersuchung und Entfernen von Entscheidungen

Öffnen Sie **Zusätzliche Seiten → CrowdSec** in der Weboberfläche, um jede konfigurierte Verbindung, den betroffenen Dienst, die Erreichbarkeit der Local API und die Entscheidungssynchronisierung zu prüfen. Die Statuskarte des CrowdSec-Plugins und die Aktionen **IP untersuchen** unter Berichte und Sperren öffnen dieselbe Seite. Untersuchungslinks füllen die Adresse vorab aus. Wählen Sie die Verbindung aus, wenn mehrere Dienste oder Instanzen CrowdSec verwenden.

Eine Untersuchung führt aktuelle CrowdSec-Entscheidungen, verfügbare CrowdSec-Alarme, aufbewahrte BunkerWeb-Berichte und lokale BunkerWeb-Sperren zusammen. Aktuelle Entscheidungen und die in Berichten erfassten Informationen werden getrennt angezeigt. Neue CrowdSec-Berichte bewahren verfügbare Entscheidungs-IDs, Ursprünge, Szenarien, Ziele, Gegenmaßnahmen und Ablaufzeiten auch nach Ablauf oder Entfernung der Entscheidungen auf. AppSec-Ablehnungen und Sperren aufgrund einer AppSec-Fehlerrichtlinie haben unterschiedliche Quellen. Historische Informationen unterliegen den bestehenden Einstellungen zur Berichtsaufbewahrung; ältere Berichte und aus dem Cache verdrängte optionale Metadaten enthalten möglicherweise keine weiteren Details. Die Alarmansicht zeigt begrenzte Ereignismetadaten, keine rohen Anfrageinhalte, Cookies oder Authentifizierungsheader.

Lokale Berichte und dienstspezifische Sperren sind auf den Dienstbereich der ausgewählten Verbindung beschränkt; globale BunkerWeb-Sperren werden ebenfalls einbezogen. Lässt sich dieser Bereich nicht mehr aus der geladenen Instanzkonfiguration bestimmen, wird die Untersuchung abgebrochen, damit keine Daten anderer Dienste zurückgegeben werden. Aufbewahrte Berichte bleiben bei Ausfall der Local API zugänglich, solange die Verbindungskonfiguration noch geladen ist.

Der Abschnitt **CrowdSec-Zulassungslisten** zeigt die nativen Listen der Engine, ihre Einträge, Kommentare, Ablaufzeiten und ob sie lokal oder über die CrowdSec Console verwaltet werden. IP-Untersuchungen prüfen den aktuellen Zulassungslistenstatus der Engine und zeigen den Grund einer Übereinstimmung an. Zum Lesen und Prüfen sind die unten beschriebenen Verwaltungszugangsdaten erforderlich. Eine nicht verfügbare Prüfung wird von einer IP unterschieden, die auf keiner Zulassungsliste steht. Ausnahmen gelten für die gesamte CrowdSec-Engine; lokale BunkerWeb-Sperren werden dadurch nicht entfernt. CrowdSec 1.8.0 stellt Lese- und Prüfoperationen über die LAPI bereit. Native Änderungen an Zulassungslisten erfordern dagegen `cscli` auf dem Host oder einen separaten Verwaltungszugang zur Console.

Der bestehende Wert `CROWDSEC_API_KEY` ist ein **Bouncer-Schlüssel**: Er erlaubt das Lesen von Entscheidungen, jedoch weder deren Entfernung noch die Einsicht in Alarme. Registrieren Sie zum Aktivieren dieser Funktionen eine dedizierte Maschine bei der jeweiligen CrowdSec-Engine und konfigurieren Sie beide optionalen Multisite-Einstellungen:

- `CROWDSEC_MANAGEMENT_LOGIN`: die Anmeldekennung der dedizierten Maschine.
- `CROWDSEC_MANAGEMENT_PASSWORD`: das Passwort dieser Maschine.

Registrieren Sie die Maschine gemäß dem [Authentifizierungsverfahren der Local API](https://doc.crowdsec.net/docs/local_api/authentication/) von CrowdSec. Bewahren Sie die Zugangsdaten vertraulich auf. Bleibt eine der Einstellungen leer, sind die Verwaltungsfunktionen nicht verfügbar. Für integrierte und externe Engines gilt dieselbe Konfiguration: Anfragen werden über die ausgewählte BunkerWeb-Instanz gesendet, sodass eine integrierte Local API weiterhin auf localhost lauschen kann. HTTPS-Verwaltungsanfragen prüfen das Serverzertifikat anhand der TLS-Vertrauenskonfiguration von BunkerWeb, unabhängig von der AppSec-Verifizierungseinstellung; nur `CROWDSEC_API_SSL_VERIFY=no` schaltet diese Prüfung ab.

**CrowdSec-Entscheidung entfernen** ist eine andere Aktion als das Aufheben einer BunkerWeb-Sperre. Die Entfernung in der Weboberfläche erfordert einen Administrator mit Schreibzugriff, konfigurierte Verwaltungszugangsdaten und die Bestätigung der ausgewählten Entscheidung; die API darf sich nicht im schreibgeschützten Modus befinden. Das Entfernen einer Entscheidung für einen Adressbereich betrifft den gesamten Bereich. Auf einer gemeinsam genutzten Engine wirkt sich die Entfernung auch auf andere Bouncer aus, die diese Entscheidung beziehen. Ausgewählte ID, Geltungsbereich, Ziel und Gegenmaßnahme werden vor der Entfernung erneut geprüft; andere Entscheidungen und lokale Sperren bleiben erhalten.

Eine erfolgreiche Antwort bestätigt die Entfernung in der Local API und zeigt verbleibende passende Entscheidungen an. Bouncer übernehmen die Änderung bei ihrer konfigurierten Stream-Aktualisierung oder nach Ablauf des Live-Caches. Die Oberfläche zeigt die Weitergabe als ausstehend an, ohne zu behaupten, dass bereits alle Clients zugelassen sind. Eine andere Entscheidung, eine lokale Sperre, eine neue Erkennung oder eine AppSec-Regel kann eine Anfrage weiterhin blockieren. Das Ergebnis der Entfernung wird mit dem authentifizierten Akteur sowie der ausgewählten Verbindung und Entscheidung protokolliert.

Die öffentliche API bietet dieselben Operationen:

- `GET /crowdsec`: Verbindungen, Synchronisierungsstatus und Fehler pro Instanz.
- `GET /crowdsec/{connection_id}/decisions`: nach `ip`, `origin` oder `scenario` filtern; mit `offset` und `limit` paginieren (höchstens 200).
- `GET /crowdsec/{connection_id}/ips/{ip}`: Untersuchung mit bis zu 200 Entscheidungen, 50 Alarmen und 50 Berichten, einschließlich Gesamtzahlen oder Grenzen und ausdrücklich als nicht verfügbar gekennzeichneten Abschnitten.
- `GET /crowdsec/{connection_id}/alerts/{alert_id}`: um sensible Daten bereinigte Alarmdetails.
- `GET /crowdsec/{connection_id}/allowlists`: native Zulassungslisten mit Paginierung über `offset` und `limit`; bis zu 200 Einträge je Liste, mit Anzeige der vollständigen Eintragszahl.
- `GET /crowdsec/{connection_id}/allowlists/check?ip={ip}`: aktuelle Zugehörigkeit zu einer nativen Zulassungsliste und Grund der Übereinstimmung.
- `DELETE /crowdsec/{connection_id}/decisions/{decision_id}`: die ausgewählten Werte für `scope`, `value` und `decision_type` im JSON-Anfragetext angeben.

Verwenden Sie die zurückgegebene Verbindungs-ID unverändert. Sie enthält die Identität der Instanz, damit identische localhost-URLs auf verschiedenen Instanzen getrennt bleiben. API-Administratoren können diese Operationen nutzen. Delegierte API-Benutzer benötigen die unabhängige Berechtigung `crowdsec_read` oder `crowdsec_delete` unter der bestehenden Ressource `bans`, entweder für eine zurückgegebene Verbindungs-ID oder für `*`. Zum Auflisten der Verbindungen mit `GET /crowdsec` ist die Berechtigung für `*` erforderlich. Eine gewöhnliche `ban_delete`-Berechtigung erlaubt keine CrowdSec-Entfernung. Eine Datenbankmigration ist nicht erforderlich.

Die Laufzeit speichert einzelne Entscheidungen je Ziel, sodass das Entfernen einer Entscheidung keine andere Sperre für dieselbe IP oder denselben Bereich löschen kann. Optionale Berichtsmetadaten verwenden einen separaten Cache mit 24 MiB (`CROWDSEC_METADATA_CACHE_SIZE=24m`) und können keine Einträge für die Durchsetzung von Sperren verdrängen. Stream-Aktualisierungen verwenden eine nicht blockierende Prozesssperre in `/var/run/bunkerweb`, die bis zur Veröffentlichung der Aktualisierung gehalten und beim Beenden des Workers automatisch freigegeben wird.

Der Stream-Modus hält höchstens zwei Snapshot-Slots und schaltet erst um, wenn ein vollständiger Snapshot gespeichert wurde. Ein unverändertes nginx-Neuladen behält den Snapshot und fordert Deltas an. Ein fehlender Snapshot, geänderte Entscheidungseinstellungen, ein unvollständiger Start oder eine letzte erfolgreiche Synchronisierung vor mehr als dem Maximum aus 300 Sekunden und dem 30-Fachen von `CROWDSEC_UPDATE_FREQUENCY` erzwingt einen vollständigen Snapshot. Synchronisierungsfehler erzeugen höchstens einen Fehlerlogeintrag pro Minute und Cache-Präfix, gefolgt von einer Wiederherstellungsmeldung. Bei vollem Entscheidungscache erhöhen Sie `CROWDSEC_CACHE_SIZE` für zwei Snapshots und laden BunkerWeb neu. Eine Größenänderung der Entscheidungszone beim Neuladen erzeugt eine leere Zone und startet eine vollständige Synchronisierung; wird nur die Metadatenzone verändert, gehen optionale Metadaten verloren.

Bei einem direkten Upgrade von einer früheren Version behalten aktive Altbestände ihre ursprüngliche TTL, damit auslaufende alte Worker sie auch bei verkürztem neuem Shutdown-Timeout weiter anwenden. Veraltete Generationen werden vor der Snapshot-Zuweisung freigegeben. Planen Sie neben den zwei Snapshot-Slots zusätzlichen Cache-Platz für aktive Altbestände ein. Scheitert die Zuweisung, bleibt die bisherige Durchsetzung aktiv und die Synchronisierung meldet einen Fehler. Dimensionieren Sie den Entscheidungscache anhand dieser Werte, gemessen mit synthetischen, unterschiedlichen IPv4-Zielen und einstündiger TTL: Planen Sie im Dauerbetrieb (zwei Snapshot-Slots) etwa 1,1 KiB pro Entscheidung ein und während eines Upgrades mit aktiven Altbeständen etwa 1,4 KiB pro Entscheidung, jeweils mit Reserve aufgerundet. 100.000 Entscheidungen benötigen beispielsweise etwa `120m` im Dauerbetrieb und `150m` während eines Upgrades. Bei diesen Werten fasst der Standardwert `100m` etwa 90.000 Entscheidungen im Dauerbetrieb und etwa 70.000 während eines Upgrades. Andere Zieltypen wie IPv6 oder Bereiche können mehr belegen; legen Sie `CROWDSEC_CACHE_SIZE` daher passend zur Listengröße fest, am besten vor dem Upgrade.

Eine unterbrochene oder fehlgeschlagene Stream-Anfrage erzwingt beim nächsten Abruf einen vollständigen Snapshot. Ein vollständiger Abgleich erfolgt außerdem nach 3600 Sekunden seit der letzten erfolgreichen vollständigen Synchronisierung. Beim Start verwenden direkte Antworten der lokalen API einen getrennten Cache je wirksamen Zugangsdaten und Richtlinie. Bei einem Fehler pausieren nur die Abfragen dieser Richtlinie für `CROWDSEC_UPDATE_FREQUENCY`; unbekannte IPs werden während des Ausfalls zugelassen. Bekannte Sperren und Captchas bleiben bis zu ihrem jeweiligen Ablauf wirksam. Weder Startantworten noch wiederhergestellte Entscheidungen überschreiben einen neueren veröffentlichten Snapshot.

Der Stream-Modus speichert jeden vollständigen Snapshot und jedes geänderte Delta unter `/var/lib/bunkerweb/crowdsec-state-*.json`, mit absoluten Ablaufzeiten und Dienstzuordnungen in `crowdsec-binding-*.json`. Diese Dateien überstehen Cache-Übertragungen des Schedulers, Größenänderungen, Richtlinienänderungen (einschließlich API-URL- und Schlüsselwechsel), nginx-Neuladen und Neustarts desselben Containers bei erhaltenem Dateisystem. Bis ein neuer Snapshot veröffentlicht ist, bleiben der bisherige veröffentlichte Snapshot oder die wiederhergestellten Daten wirksam. Die Wiederherstellung erfolgt bei der Initialisierung. Worker teilen eine Sicherungsrevision; ein veralteter Worker liest die Sicherung in einem Timer erneut, bevor er sie bei einem Ausfall verwendet. Auch Schreibzugriffe erfolgen nur in Timern. Kann eine Sicherung nicht gelesen werden oder ist sie beschädigt, auch beim Start eines Workers oder nach einer unterbrochenen Aktualisierung, verweigert die Rückfallprüfung Anfragen, bis sie wieder lesbar ist oder eine erfolgreiche Synchronisierung sie neu schreibt. Die Speicherung erfolgt sofort, aber ein Absturz während eines Schreibvorgangs kann zum Verlust der Sicherung führen, auch bei einem Stromausfall. Eine Sicherung, die zu einer anderen Konfiguration gehört, wird ignoriert; beide Fälle werden mit begrenzten Fehlermeldungen gemeldet. Ein neu erstellter Container mit frischem Dateisystem startet ohne Entscheidungen; unbekannte IPs bleiben bei nicht erreichbarer LAPI zugelassen.

### CrowdSec-Sperren

Standardmäßig fragt BunkerWeb CrowdSec bei jeder Anfrage. Setzen Sie `CROWDSEC_BAN_REFRESH` auf eine Dauer, zum Beispiel `5m`, um eine CrowdSec-Blockierung in eine **CrowdSec-Sperre** umzuwandeln: eine kurze BunkerWeb-Sperre, Lease genannt, die erneuert wird, solange die CrowdSec-Entscheidung gilt. Weitere Anfragen der IP werden bei der Sperrprüfung gestoppt, vor den übrigen Plugins und vor der CrowdSec-Abfrage. Die Sperre erscheint auf der Seite Sperren mit dem Badge **CrowdSec-Lease** und der Aktion **Untersuchen**. Der Standardwert `0` behält das bisherige Verhalten bei und erzeugt keine Sperre.

Ein Lease ist eine gewöhnliche BunkerWeb-Sperre: Sie hat den Grund `crowdsec`, wird in derselben Datenbanktabelle gespeichert wie jede andere Sperre und von der API als `kind: "crowdsec_lease"` gemeldet. Es gibt keinen separaten Speicher zu dimensionieren und keine Schemaänderung. Die Instanz, die die Anfrage blockiert hat, erzeugt den Lease, und der Job `sync-bans`, der jede Minute läuft, lernt ihn in die Datenbank ein. Ein Lease wird nach einem Neustart nie auf einer Instanz wiederhergestellt: Die nächste blockierte Anfrage erzeugt ihn erneut.

- **Wann ein Lease erzeugt wird:** nur wenn BunkerWeb selbst die Anfrage wegen einer `ban`-Entscheidung der Local API blockiert hat, mit `SECURITY_MODE` auf `block` und einer Entscheidung, die noch nicht abgelaufen ist. AppSec-Ablehnungen, Failure-Policies und andere Maßnahmen wie ein Captcha oder eine Challenge erzeugen nie einen Lease.
- **Wie lange er gilt:** der kürzere Wert aus `CROWDSEC_BAN_REFRESH` und der Restlaufzeit der am längsten gültigen Sperrentscheidung, mindestens eine Sekunde. Endet der Lease, wird die nächste Anfrage erneut bei CrowdSec geprüft, und ein neuer Lease entsteht, wenn weiterhin eine Entscheidung gilt.
- **Explizite Sperren haben Vorrang:** Ein Lease ersetzt nie eine aktive Sperre, die von Hand, über die Web-Oberfläche, über die API, durch Bad behavior oder durch ein anderes Plugin hinzugefügt wurde, und eine Sperre dieser Arten wird vor einem Lease für dieselbe IP gemeldet.
- **Aktualität:** Wird eine Entscheidung direkt in CrowdSec entfernt (mit `cscli`, in der Console, durch eine Listenaktualisierung oder durch eine Allowlist), wird die IP spätestens nach der Summe aus `CROWDSEC_BAN_REFRESH`, der Cache-Verzögerung von CrowdSec (`CROWDSEC_UPDATE_FREQUENCY` im Stream-Modus, `CROWDSEC_CACHE_EXPIRATION` im Live-Modus) und, wenn Redis aktiviert ist, bis zu 30 Sekunden für die lokalen Kopien auf den anderen Instanzen durchgelassen. Im Stream-Modus wird kein neuer Lease erzeugt, solange die letzte erfolgreiche Synchronisierung älter als das Doppelte von `CROWDSEC_UPDATE_FREQUENCY` ist.
- **Ausgeschlossene Pfade:** Jedes `CROWDSEC_EXCLUDE_LOCATION` an einem Dienst schaltet die CrowdSec-Sperren für diesen Dienst ab, weil eine Sperre auch die ausgeschlossenen Pfade blockieren würde. CrowdSec prüft dort weiterhin jede Anfrage. Dasselbe gilt, wenn das Plugin seinen eigenen Challenge-Pfad ausschließt.
- **Geltungsbereich:** Im Multisite-Modus gilt ein Lease nur für den Dienst, dessen Anfrage blockiert wurde; im Einzelseitenmodus gilt er global. Der Standardserver fragt CrowdSec nie, er erzeugt daher nie einen Lease.
- **TLS-Handshake:** Tragen Sie `crowdsec` in `BANS_TLS_DROP_REASONS` ein, um die Verbindung einer IP mit einem Lease zu Beginn des TLS-Handshakes zu schließen, statt die 403-Seite auszuliefern (siehe [Gesperrte Clients beim TLS-Handshake abweisen](#bans-tls-drop)).

**Aufheben und CrowdSec.** Das Entfernen einer CrowdSec-Sperre entfernt auch die CrowdSec-Entscheidungen dahinter, weil die IP sonst bei der nächsten Prüfung erneut gesperrt würde. Die Web-Oberfläche, die API und `bwcli unban` folgen demselben Ablauf:

- Er benötigt die Verwaltungs-Zugangsdaten (`CROWDSEC_MANAGEMENT_LOGIN` und `CROWDSEC_MANAGEMENT_PASSWORD`) für jede Verbindung, auf der eine ausgewählte Entscheidung liegt. Mit der API braucht er zusätzlich zu `ban_delete` die Berechtigung `crowdsec_delete` auf jeder beteiligten Verbindung.
- Sie müssen die Liste der Entscheidungen (IP oder Bereich, Typ, Herkunft und Szenario) bestätigen, bevor eine CrowdSec-Entscheidung entfernt wird. `bwcli unban` nimmt dafür `-confirm`: Ohne diese Option gibt der Befehl nur die Liste aus und ändert nichts, weder in CrowdSec noch in BunkerWeb. Der Befehl funktioniert nur auf einem Host mit Zugriff auf die Datenbank, meist dem Scheduler-Host. Nutzen Sie anderswo die Web-Oberfläche oder die API.
- Ist die Verbindung, die die Blockierung gesehen hat, ausgefallen oder verschwunden, wird das Aufheben abgelehnt. Der Lease läuft von selbst innerhalb von `CROWDSEC_BAN_REFRESH` ab.
- Die Entscheidungen werden zuerst gelöscht. Danach fordert BunkerWeb jede Verbindung, die die IP bedient, auf, sie zu aktualisieren, entfernt den Lease von jeder Instanz und aus Redis und widerruft den Datenbankeintrag zuletzt. Lässt sich eine Entscheidung nicht entfernen, werden die übrigen ausgewählten Entscheidungen trotzdem gelöscht, die restlichen Schritte entfallen jedoch und der Lease bleibt bestehen. Das Ergebnis wird als teilweise gemeldet und listet die gelöschten und die fehlgeschlagenen Entscheidungen auf. Die IP bleibt blockiert, bis die fehlgeschlagenen Entscheidungen entfernt sind. Ein erneuter Versuch ist unbedenklich: Eine bereits verschwundene Entscheidung gilt als entfernt.
- Ist eine Instanz beim Entfernen des Leases ausgefallen, wird das Ergebnis als teilweise gemeldet, der Datenbankeintrag wird aber widerrufen, und das Entfernen wird auf dieser Instanz anhand der Lease-Kennung wiederholt, sobald sie zurückkehrt.
- Wird der Lease während des Aufhebens erneuert oder durch eine explizite Sperre ersetzt, wird nichts entfernt und das Ergebnis als geändert gemeldet. Versuchen Sie es erneut.
- Entscheidungen aus der Central API oder aus Listen (die Herkünfte `CAPI` und `lists`) können bei der nächsten Aktualisierung zurückkehren. Legen Sie für eine dauerhafte Ausnahme eine CrowdSec-Allowlist an.
- Das Entfernen einer Bereichsentscheidung betrifft den ganzen Bereich. Bereits für andere IPs dieses Bereichs erzeugte Leases bleiben bis zum Ende ihrer Dauer bestehen, höchstens `CROWDSEC_BAN_REFRESH`.
- Nur der Lease wird entfernt. Eine explizite Sperre auf derselben IP ist in jedem Geltungsbereich eine eigene Zeile: Sie bleibt bestehen und wird getrennt aufgehoben.

**Akzeptierte Grenzen.**

- Ein Lease wird aus der Entscheidung gebildet, wie sie war, als die Anfrage blockiert wurde; eine in derselben Sekunde entfernte Entscheidung kann daher noch einen Lease erzeugen. Er gilt höchstens `CROWDSEC_BAN_REFRESH` und nie länger, als die Entscheidung in diesem Moment noch hatte.
- Sind die Identifikationsdaten eines Leases (Instanz, Verbindung, Dienst-Geltungsbereich) gespeichert länger als 1024 Zeichen, wird kein Lease erzeugt und die Anfrage wie bisher abgelehnt. Die mit einem Lease gespeicherten Details sind auf die ersten zehn Entscheidungen und 4096 gespeicherte Zeichen begrenzt; die optionalen Details entfallen zuerst, nie die Identifikationsdaten.
- Ohne Redis erzeugt und behält jede Instanz ihren eigenen Lease. Die Seite Sperren zeigt einen von mehreren Instanzen durchgesetzten Lease einmal an, und das Aufheben entfernt ihn von jeder von ihnen.
- Die Statistikkacheln der Seite Sperren zählen die in der Datenbank gespeicherten Sperren. Ein Lease, der jünger als eine Minute ist, erscheint in der Tabelle von den Instanzen, bevor er dort mitgezählt wird.

### Schritt&nbsp;1 – CrowdSec auf das Einlesen von BunkerWeb-Protokollen vorbereiten

=== "Docker"
    **Akquisitionsdatei**

    Sie müssen eine CrowdSec-Instanz ausführen und diese so konfigurieren, dass sie die BunkerWeb-Protokolle analysiert. Verwenden Sie den dedizierten Wert `bunkerweb` für den Parameter `type` in Ihrer Akquisitionsdatei (vorausgesetzt, die BunkerWeb-Protokolle werden unverändert ohne zusätzliche Daten gespeichert):

    ```yaml
    filenames:
      - /var/log/bunkerweb.log
    labels:
      type: bunkerweb
    ```

    Wenn die Sammlung im CrowdSec-Container nicht angezeigt wird, führen Sie `docker exec -it <crowdsec-container> cscli hub update` aus und starten Sie anschließend diesen Container neu (`docker restart <crowdsec-container>`), damit die neuen Assets verfügbar werden. Ersetzen Sie `<crowdsec-container>` durch den Namen Ihres CrowdSec-Containers.

    **Anwendungssicherheitskomponente (*optional*)**

    CrowdSec bietet auch eine [Anwendungssicherheitskomponente](https://docs.crowdsec.net/docs/appsec/intro?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs), die zum Schutz Ihrer Anwendung vor Angriffen verwendet werden kann. Wenn Sie diese verwenden möchten, müssen Sie eine weitere Akquisitionsdatei für die AppSec-Komponente erstellen:

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
      type: appsec
    listen_addr: 0.0.0.0:7422
    source: appsec
    ```

    `appsec_configs` (Plural) ist eine Liste und ergänzt: Weitere AppSec-Konfigurationen erweitern `appsec-default`, statt es zu ersetzen. Das einzelne `appsec_config` nimmt nur einen Namen entgegen und lässt sich nicht mit dem Plural-Schlüssel kombinieren — verwenden Sie die Plural-Form, wenn Sie die Bot-Erkennung aktivieren möchten.

    **Syslog**

    Für containerbasierte Integrationen empfehlen wir, die Protokolle des BunkerWeb-Containers an einen Syslog-Dienst umzuleiten, damit CrowdSec leicht darauf zugreifen kann. Hier ist ein Beispiel für eine syslog-ng-Konfiguration, die die Rohprotokolle von BunkerWeb in einer lokalen Datei `/var/log/bunkerweb.log` speichert:

    ```syslog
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

    destination d_file {
        file("/var/log/bunkerweb.log" template(t_imp) logrotate(enable(yes), size(100MB), rotations(7)));
    };

    log {
        source(s_net);
        destination(d_file);
    };
    ```

    **Docker Compose**

    Hier ist die Docker-Compose-Vorlage, die Sie verwenden können (vergessen Sie nicht, den Bouncer-Schlüssel zu aktualisieren):

    ```yaml
    x-bw-env: &bw-env
      # Wir verwenden einen Anker, um die Wiederholung derselben Parameter für beide Dienste zu vermeiden
      API_WHITELIST_IP: "127.0.0.0/8 10.20.30.0/24" # Stellen Sie sicher, dass Sie den richtigen IP-Bereich festlegen, damit der Scheduler die Konfiguration an die Instanz senden kann
      API_TOKEN: "${BW_API_TOKEN:?set BW_API_TOKEN to your own secret}" # Ihr eigenes Geheimnis, niemals ein gemeinsamer Wert: vor dem Start des Stacks export BW_API_TOKEN="$(openssl rand -hex 32)" ausführen
      API_URL: "http://bw-api:8888"
      CELERY_BROKER_URL: "redis://bw-jobs-broker:6379/0"
      DATABASE_URI: "mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db" # Vergessen Sie nicht, ein stärkeres Datenbankpasswort festzulegen

    services:
      bunkerweb:
        # Dies ist der Name, der zur Identifizierung der Instanz im Scheduler verwendet wird
        image: bunkerity/bunkerweb:1.7.0-alpha
        ports:
          - "80:8080/tcp"
          - "443:8443/tcp"
          - "443:8443/udp" # Für QUIC / HTTP3 Unterstützung
        environment:
          <<: *bw-env # Wir verwenden den Anker, um die Wiederholung derselben Parameter für alle Dienste zu vermeiden
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-services
        logging:
          driver: syslog # Protokolle an syslog senden
          options:
            syslog-address: "udp://10.20.30.254:514" # Die IP-Adresse des syslog-Dienstes

      bw-scheduler:
        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
        environment:
          <<: *bw-env
          BUNKERWEB_INSTANCES: "bunkerweb" # Stellen Sie sicher, dass Sie den richtigen Instanznamen festlegen
          SERVER_NAME: ""
          MULTISITE: "yes"
          USE_CROWDSEC: "yes"
          CROWDSEC_API: "http://crowdsec:8080" # Dies ist die Adresse der CrowdSec-Container-API im selben Netzwerk
          CROWDSEC_APPSEC_URL: "http://crowdsec:7422" # Auskommentieren, wenn Sie die AppSec-Komponente nicht verwenden möchten
          CROWDSEC_API_KEY: "s3cr3tb0unc3rk3y" # Vergessen Sie nicht, einen stärkeren Schlüssel für den Bouncer festzulegen
        volumes:
          - bw-storage:/data # Dies wird verwendet, um den Cache und andere Daten wie Backups zu persistieren
        restart: "unless-stopped"
        networks:
          - bw-universe
          - bw-db

      bw-api:
        image: bunkerity/bunkerweb-api:1.7.0-alpha
        environment:
          <<: *bw-env
        restart: "unless-stopped"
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
        # Wir legen die maximal zulässige Paketgröße fest, um Probleme mit großen Anfragen zu vermeiden
        command: --max-allowed-packet=67108864
        environment:
          MYSQL_RANDOM_ROOT_PASSWORD: "yes"
          MYSQL_DATABASE: "db"
          MYSQL_USER: "bunkerweb"
          MYSQL_PASSWORD: "changeme" # Vergessen Sie nicht, ein stärkeres Datenbankpasswort festzulegen
        volumes:
          - bw-data:/var/lib/mysql
        restart: "unless-stopped"
        networks:
          - bw-db

      crowdsec:
        image: crowdsecurity/crowdsec:v1.8.0 # Verwenden Sie die neueste Version, aber pinnen Sie immer die Version für bessere Stabilität/Sicherheit
        volumes:
          - cs-data:/var/lib/crowdsec/data # Zum Persistieren der CrowdSec-Daten
          - bw-logs:/var/log:ro # Die BunkerWeb-Protokolle, die von CrowdSec analysiert werden sollen
          - ./acquis.yaml:/etc/crowdsec/acquis.yaml # Die Akquisitionsdatei für die BunkerWeb-Protokolle
          - ./appsec.yaml:/etc/crowdsec/acquis.d/appsec.yaml # Auskommentieren, wenn Sie die AppSec-Komponente nicht verwenden möchten
        environment:
          BOUNCER_KEY_bunkerweb: "s3cr3tb0unc3rk3y" # Vergessen Sie nicht, einen stärkeren Schlüssel für den Bouncer festzulegen
          COLLECTIONS: "bunkerity/bunkerweb crowdsecurity/appsec-virtual-patching crowdsecurity/appsec-generic-rules"
          #   COLLECTIONS: "bunkerity/bunkerweb" # Wenn Sie die AppSec-Komponente nicht verwenden möchten, verwenden Sie stattdessen diese Zeile
        networks:
          - bw-universe

      syslog:
        image: balabit/syslog-ng:4.10.2
        cap_add:
          - NET_BIND_SERVICE  # An niedrige Ports binden
          - NET_BROADCAST  # Broadcasts senden
          - NET_RAW  # Raw-Sockets verwenden
          - DAC_READ_SEARCH  # Dateien lesen, Berechtigungen umgehen
          - DAC_OVERRIDE  # Dateiberechtigungen überschreiben
          - CHOWN  # Besitzer ändern
          - SYSLOG  # In Systemprotokolle schreiben
        volumes:
          - bw-logs:/var/log/bunkerweb # Dies ist das Volume, das zum Speichern der Protokolle verwendet wird
          - ./syslog-ng.conf:/etc/syslog-ng/syslog-ng.conf # Dies ist die Konfigurationsdatei von syslog-ng
        networks:
            bw-universe:
              ipv4_address: 10.20.30.254

    volumes:
      bw-data:
      bw-worker-storage:
      bw-jobs-broker-data:
      bw-storage:
      bw-logs:
      cs-data:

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

=== "Linux"
    Sie müssen CrowdSec installieren und so konfigurieren, dass es die BunkerWeb-Protokolle analysiert. Befolgen Sie die [offizielle Dokumentation](https://doc.crowdsec.net/docs/getting_started/install_crowdsec?utm_source=external-docs&utm_medium=cta&utm_campaign=bunker-web-docs#scenarios).

    Damit CrowdSec die BunkerWeb-Protokolle analysieren kann, fügen Sie die folgenden Zeilen zu Ihrer Akquisitionsdatei unter `/etc/crowdsec/acquis.yaml` hinzu:

    ```yaml
    filenames:
      - /var/log/bunkerweb/access.log
      - /var/log/bunkerweb/error.log
      - /var/log/bunkerweb/modsec_audit.log
    labels:
        type: bunkerweb
    ```

    Aktualisieren Sie den CrowdSec-Hub und installieren Sie die BunkerWeb-Sammlung:

    ```shell
    sudo cscli hub update
    sudo cscli collections install bunkerity/bunkerweb
    ```

    Fügen Sie nun Ihren benutzerdefinierten Bouncer zur CrowdSec-API hinzu, indem Sie das Tool `cscli` verwenden:

    ```shell
    sudo cscli bouncers add crowdsec-bunkerweb-bouncer/v1.6
    ```

    !!! warning "API-Schlüssel"
        Bewahren Sie den von dem `cscli`-Befehl generierten Schlüssel auf; Sie werden ihn später benötigen.

    Starten Sie anschließend den CrowdSec-Dienst neu:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Anwendungssicherheitskomponente (*optional*)**

    Wenn Sie die AppSec-Komponente verwenden möchten, müssen Sie eine weitere Akquisitionsdatei dafür erstellen, die sich unter `/etc/crowdsec/acquis.d/appsec.yaml` befindet:

    ```yaml
    appsec_configs:
      - crowdsecurity/appsec-default
    labels:
        type: appsec
    listen_addr: 127.0.0.1:7422
    source: appsec
    ```

    Sie müssen auch die Sammlungen der AppSec-Komponente installieren:

    ```shell
    sudo cscli collections install crowdsecurity/appsec-virtual-patching
    sudo cscli collections install crowdsecurity/appsec-generic-rules
    ```

    Starten Sie schließlich den CrowdSec-Dienst neu:

    ```shell
    sudo systemctl restart crowdsec
    ```

    **Parameter**

    Konfigurieren Sie das Plugin, indem Sie die folgenden Parameter zu Ihrer BunkerWeb-Konfigurationsdatei hinzufügen:

    ```env
    USE_CROWDSEC=yes
    CROWDSEC_API=http://127.0.0.1:8080
    CROWDSEC_API_KEY=<Der von cscli bereitgestellte Schlüssel>
    # Auskommentieren, wenn Sie die AppSec-Komponente nicht verwenden möchten
    CROWDSEC_APPSEC_URL=http://127.0.0.1:7422
    ```

    Laden Sie schließlich den BunkerWeb-Dienst neu:

    ```shell
    sudo systemctl reload bunkerweb
    ```

=== "All-in-one"
    Das Docker-Image BunkerWeb All-In-One (AIO) wird mit vollständig integriertem CrowdSec geliefert. Sie müssen keine separate CrowdSec-Instanz einrichten oder die Akquisitionsdateien für die BunkerWeb-Protokolle manuell konfigurieren, wenn Sie den internen CrowdSec-Agenten verwenden.

    Beachten Sie die [Integrationsdokumentation des All-In-One (AIO)-Images](integrations.md#crowdsec-integration).

### Schritt&nbsp;2 – BunkerWeb-Einstellungen konfigurieren

Wenden Sie die folgenden Umgebungsvariablen (oder Scheduler-Werte) an, damit die BunkerWeb-Instanz mit der CrowdSec Local API kommunizieren kann. Mindestens `USE_CROWDSEC`, `CROWDSEC_API` und `CROWDSEC_API_KEY` mit einem gültigen per `cscli bouncers add` erzeugten Schlüssel werden benötigt.

Verbindungseinstellungen sind `multisite`: Ein Wert ohne Präfix gilt für alle Dienste, ein Servernamenpräfix überschreibt ihn für diesen Dienst. `CROWDSEC_CACHE_SIZE` und `CROWDSEC_METADATA_CACHE_SIZE` sind `global`; setzen Sie sie ohne Servernamenpräfix.

| Parameter                   | Standardwert           | Kontext   | Mehrfach | Beschreibung                                                                                                                             |
| --------------------------- | ---------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_CROWDSEC`              | `no`                   | multisite | no       | **CrowdSec aktivieren:** Auf `yes` setzen, um den CrowdSec-Bouncer zu aktivieren.                                                        |
| `CROWDSEC_API`              | `http://crowdsec:8080` | multisite    | no       | **CrowdSec API URL:** Die Adresse des lokalen CrowdSec API-Dienstes.                                                                     |
| `CROWDSEC_API_KEY`          |                        | multisite    | no       | **CrowdSec API-Schlüssel:** Der API-Schlüssel zur Authentifizierung bei der CrowdSec-API, erhalten mit `cscli bouncers add`.             |
| `CROWDSEC_API_SSL_VERIFY`           |                        | multisite | no       | **SSL-Prüfung der CrowdSec-API:** Prüft das TLS-Zertifikat der lokalen CrowdSec-API, wenn `CROWDSEC_API` eine `https`-URL ist (`yes` oder `no`). Leer lassen, um `CROWDSEC_APPSEC_SSL_VERIFY` zu folgen. Verwaltungsanfragen (`CROWDSEC_MANAGEMENT_LOGIN`) prüfen es, sofern hier nicht `no` steht. Das Zertifikat muss zu einer CA führen, der BunkerWeb vertraut.                                                                                                                                                |
| `CROWDSEC_API_TLS_AUTH`             | `no`                   | multisite | no       | **TLS-Client-Authentifizierung:** Authentifiziert sich bei der lokalen API mit einem TLS-Clientzertifikat (gegenseitiges TLS) statt mit dem API-Schlüssel. Erfordert eine `https`-`CROWDSEC_API` sowie Zertifikat und Schlüssel unten. AppSec verwendet weiterhin den API-Schlüssel.                                                                                                                                    |
| `CROWDSEC_API_TLS_CERT_PRIORITY`    | `file`                 | multisite | no       | **Priorität des Clientzertifikats:** Quelle von Clientzertifikat und Schlüssel: `file` (Pfade) oder `data` (Base64/PEM).                                                                                                                                                                                                                                                                                                |
| `CROWDSEC_API_TLS_CERT`             |                        | multisite | no       | **Pfad des Clientzertifikats:** PEM-Clientzertifikat, das der lokalen API vorgelegt wird (Priorität `file`, vom Scheduler lesbar, der es zwischenspeichert und verteilt).                                                                                                                                                                                                                                               |
| `CROWDSEC_API_TLS_CERT_DATA`        |                        | multisite | no       | **Daten des Clientzertifikats:** Clientzertifikat als Base64 oder PEM-Klartext (Priorität `data`).                                                                                                                                                                                                                                                                                                                      |
| `CROWDSEC_API_TLS_KEY`              |                        | multisite | no       | **Pfad des Clientschlüssels:** PEM-Privatschlüssel passend zum Zertifikat (Priorität `file`, vom Scheduler lesbar). Der Schlüssel darf nicht verschlüsselt sein.                                                                                                                                                                                                                                                        |
| `CROWDSEC_API_TLS_KEY_DATA`         |                        | multisite | no       | **Daten des Clientschlüssels:** Privater Clientschlüssel als Base64 oder PEM-Klartext (Priorität `data`).                                                                                                                                                                                                                                                                                                               |
| `CROWDSEC_MODE`             | `live`                 | multisite    | no       | **Betriebsmodus:** Entweder `live` (fragt die API für jede Anfrage ab) oder `stream` (cacht alle Entscheidungen periodisch).             |
| `CROWDSEC_ENABLE_INTERNAL`  | `no`                   | multisite    | no       | **Interner Traffic:** Auf `yes` setzen, um den internen Traffic anhand der CrowdSec-Entscheidungen zu überprüfen.                        |
| `CROWDSEC_REQUEST_TIMEOUT`  | `1s`                   | multisite | no       | **Anfrage-Timeout:** Timeout in Millisekunden für HTTP-Anfragen an die lokale CrowdSec-API im Live-Modus. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `CROWDSEC_STREAM_REQUEST_TIMEOUT`   | `15s`                  | multisite | no       | **Timeout der Stream-Anfragen:** Timeout für die Anfragen, die im Stream-Modus Entscheidungen von der lokalen API abrufen. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine reine Zahl bedeutet Millisekunden.                                                                                                                                                                                                 |
| `CROWDSEC_EXCLUDE_LOCATION` |                        | multisite    | no       | **Ausgeschlossene Orte:** Kommagetrennte Liste von Orten (URIs), die von CrowdSec-Prüfungen ausgeschlossen werden sollen.                |
| `CROWDSEC_SCENARIOS_CONTAINING`     |                        | multisite | no       | **Szenarien enthaltend:** Setzt nur Entscheidungen durch, deren Szenario eine dieser kommagetrennten Teilzeichenfolgen enthält (z. B. `http-,wordpress`). Der Abgleich erfolgt in der lokalen API. Leer: alle Entscheidungen werden durchgesetzt.                                                                                                                                                                       |
| `CROWDSEC_SCENARIOS_NOT_CONTAINING` |                        | multisite | no       | **Szenarien nicht enthaltend:** Ignoriert Entscheidungen, deren Szenario eine dieser kommagetrennten Teilzeichenfolgen enthält (z. B. `ssh-bf`). Leer: keine wird ignoriert.                                                                                                                                                                                                                                            |
| `CROWDSEC_CACHE_SIZE`          | `100m`                 | global    | no       | **Größe des Entscheidungscaches:** Gemeinsamer Speicher aller Dienste; zwei Snapshots im Stream-Modus. Positive ganze Megabyte (`m`/`M`), mindestens `1m`. Größenänderungen leeren die Zone; bekannte Entscheidungen werden bis zum Abgleich wiederhergestellt. Unbekannte IPs fragen LAPI ab und werden bei Ausfall zugelassen.                                                                                        |
| `CROWDSEC_METADATA_CACHE_SIZE` | `24m`                  | global    | no       | **Größe des Metadatencaches:** Separater gemeinsamer Speicher für optionale Berichtsmetadaten aller Dienste. Positive ganze Anzahl Megabyte (`m`/`M`), mindestens `1m`. Eine Größenänderung beim Neuladen löscht diese Metadaten.                                                                                                                                                                                       |
| `CROWDSEC_CACHE_EXPIRATION` | `1s`                   | multisite | no       | **Cache-Ablauf:** Die Cache-Ablaufzeit in Sekunden für IP-Entscheidungen im Live-Modus. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `CROWDSEC_UPDATE_FREQUENCY` | `10s`                  | multisite | no       | **Update-Frequenz:** Wie oft (in Sekunden) neue/abgelaufene Entscheidungen von der CrowdSec-API im Stream-Modus abgerufen werden sollen. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `CROWDSEC_BAN_REFRESH` | `0`                    | multisite | no       | **CrowdSec-Sperren erneuern:** Wandelt CrowdSec-Blockierungen in kurze BunkerWeb-Sperren um, die erneuert werden, solange die CrowdSec-Entscheidung gilt. Der Wert ist die längste Dauer einer Sperre, bevor CrowdSec erneut gefragt wird. 0 deaktiviert die Funktion. Ein Dienst mit `CROWDSEC_EXCLUDE_LOCATION` erhält nie CrowdSec-Sperren. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `CROWDSEC_USAGE_METRICS`            | `yes`                  | multisite | no       | **Nutzungsmetriken:** Sendet Nutzungsmetriken (geprüfte und blockierte Anfragen, aktive Entscheidungen, Bouncer-Version und Betriebssystem) alle 15 Minuten an die CrowdSec-API, damit sie in `cscli metrics` erscheinen. Auf `no` setzen, um nichts zu senden.                                                                                                                                                         |

!!! info "Wie `CROWDSEC_EXCLUDE_LOCATION` vergleicht"
    Jeder durch Komma getrennte Eintrag schließt die URI selbst **und alles darunter** aus: `/health` überspringt `/health` und `/health/live`, aber nicht `/healthcheck` — vor dem restlichen Pfad ist immer ein Trennzeichen erforderlich. Der Ausschluss ist vollständig: Eine ausgeschlossene Anfrage erreicht weder die Local API noch die AppSec-Komponente. Schließen Sie deshalb keinen Pfad aus, den Sie weiterhin prüfen lassen wollen. Schließen Sie insbesondere niemals `/crowdsec-internal` aus: Die Bot-Erkennung liefert ihre Challenge-Ressourcen von dort aus, und ein Ausschluss deaktiviert die Challenge stillschweigend.

#### Parameter der Anwendungssicherheitskomponente

| Parameter                         | Standardwert  | Kontext | Mehrfach | Beschreibung                                                                                                                         |
| --------------------------------- | ------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `CROWDSEC_APPSEC_URL`             |               | multisite  | no       | **AppSec URL:** Die URL der CrowdSec-Anwendungssicherheitskomponente. Leer lassen, um AppSec zu deaktivieren.                        |
| `CROWDSEC_APPSEC_FAILURE_ACTION`  | `passthrough` | multisite  | no       | **Aktion bei Fehler:** Aktion, die ausgeführt werden soll, wenn AppSec einen Fehler zurückgibt. Kann `passthrough` oder `deny` sein. |
| `CROWDSEC_APPSEC_CONNECT_TIMEOUT` | `100ms`       | multisite | no       | **Verbindungs-Timeout:** Das Timeout in Millisekunden für die Verbindung zur AppSec-Komponente. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `CROWDSEC_APPSEC_SEND_TIMEOUT`    | `100ms`       | multisite | no       | **Sende-Timeout:** Das Timeout in Millisekunden für das Senden von Daten an die AppSec-Komponente. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `CROWDSEC_APPSEC_PROCESS_TIMEOUT` | `500ms`       | multisite | no       | **Verarbeitungs-Timeout:** Das Timeout in Millisekunden für die Verarbeitung der Anfrage in der AppSec-Komponente. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `CROWDSEC_ALWAYS_SEND_TO_APPSEC`  | `no`          | multisite  | no       | **Immer senden:** Auf `yes` setzen, um Anfragen immer an AppSec zu senden, auch wenn eine Entscheidung auf IP-Ebene vorliegt.        |
| `CROWDSEC_APPSEC_DROP_UNREADABLE_BODY` | `no`          | multisite | no       | **Nicht lesbaren Body verwerfen:** Auf `yes` setzen, um eine Anfrage abzulehnen, deren Body nicht gelesen werden kann (gRPC oder HTTP/2+ ohne `Content-Length` mit lua-nginx-module 0.10.26), statt sie ohne Body an AppSec zu senden. |
| `CROWDSEC_APPSEC_SSL_VERIFY`      | `no`          | multisite  | no       | **SSL-Verifizierung:** Auf `yes` setzen, um das SSL-Zertifikat der AppSec-Komponente zu überprüfen.                                  |

!!! info "Über die Betriebsmodi"
    - Der **Live-Modus** fragt die CrowdSec-API für jede eingehende Anfrage ab und bietet Echtzeitschutz auf Kosten einer höheren Latenz.
    - Der **Stream-Modus** lädt einen anfänglichen Snapshot und fragt danach neue und gelöschte Entscheidungen ab, um den lokalen Cache aktuell zu halten, wodurch die Latenz mit einer leichten Verzögerung bei der Anwendung neuer Entscheidungen reduziert wird.

#### Gegenseitiges TLS und Entscheidungsfilter

- **TLS zur lokalen API:** `CROWDSEC_API_SSL_VERIFY` prüft das Zertifikat einer `https`-`CROWDSEC_API` gegen die CAs, denen BunkerWeb vertraut. Standardmäßig leer: Es folgt `CROWDSEC_APPSEC_SSL_VERIFY` (Standard `no`). Verwaltungsanfragen (`CROWDSEC_MANAGEMENT_LOGIN`) prüfen es, sofern hier nicht `no` steht. Mit `yes` oder `no` gilt die Einstellung nur für die lokale API; `no` ist für eine lokale API mit selbstsigniertem Zertifikat gedacht.
- **Clientzertifikat:** Mit `CROWDSEC_API_TLS_AUTH=yes` legt der Bouncer der lokalen API ein Clientzertifikat statt des API-Schlüssels vor. Zertifikat und unverschlüsselten Schlüssel als vom Scheduler lesbare Dateien (`CROWDSEC_API_TLS_CERT`, `CROWDSEC_API_TLS_KEY`) oder als Base64/PEM-Daten (`CROWDSEC_API_TLS_CERT_DATA`, `CROWDSEC_API_TLS_KEY_DATA`) angeben; `CROWDSEC_API_TLS_CERT_PRIORITY` wählt das verwendete Paar. Der Scheduler prüft, dass beide zusammengehören, und speichert sie für die Instanzen zwischen. Fehlt das Paar oder ist es ungültig, wird der Fehler protokolliert und die Anfragen dieses Dienstes an die lokale API schlagen fehl wie bei einer nicht erreichbaren lokalen API, während AppSec weiter prüft: Es wird nie auf den API-Schlüssel zurückgegriffen. Eine Änderung einer CrowdSec-Einstellung erzeugt die zwischengespeicherte Kopie neu. Die AppSec-Komponente verwendet weiterhin den API-Schlüssel.
- **Szenariofilter:** `CROWDSEC_SCENARIOS_CONTAINING` und `CROWDSEC_SCENARIOS_NOT_CONTAINING` beschränken die vom Bouncer abgerufenen (Stream-Modus) oder angefragten (Live-Modus) Entscheidungen auf solche, deren Szenario eine der kommagetrennten Teilzeichenfolgen enthält bzw. nicht enthält. Beide sind standardmäßig leer: Alle Entscheidungen werden durchgesetzt. Die Local API führt eine Stream-Position je Schlüssel und Adresse: Dienste, die sich einen Schlüssel teilen, aber unterschiedliche Filter verwenden, laden bei jeder Synchronisierung alle Entscheidungen herunter. Geben Sie jedem Filtersatz einen eigenen `CROWDSEC_API_KEY`, um inkrementelle Synchronisierungen zu behalten.

#### Per-Service-Endpunkte

Da die Endpunkte `multisite` sind, können Dienste auf derselben Instanz unterschiedliche CrowdSec-Komponenten verwenden, oder nur einen Teil davon. Die beiden Funktionen sind unabhängig voneinander:

- **Entscheidungsabfragen** sind aktiv, wenn `CROWDSEC_API` gesetzt ist. Setzen Sie es für einen Dienst auf einen leeren String, um die Local API vollständig zu überspringen.
- **AppSec-Inspektion** ist aktiv, wenn `CROWDSEC_APPSEC_URL` gesetzt ist. Setzen Sie es für einen Dienst auf einen leeren String, um die tiefgehende Anfrageprüfung zu überspringen.

Ein Dienst mit `USE_CROWDSEC` auf `yes` und beiden URLs leer prüft nichts, und die Instanz protokolliert, dass kein Endpunkt definiert ist.

!!! warning "Ein Entscheidungscache pro Instanz"
    Zwischengespeicherte Entscheidungen leben in einer einzigen gemeinsamen Speicherzone für die gesamte Instanz, indiziert nach der Local API, von der sie stammen. Dienste, die auf dieselbe `CROWDSEC_API` zeigen, nutzen gegenseitig ihre zwischengespeicherten Entscheidungen, was die Abfrage günstig hält. Dienste, die auf unterschiedliche Local APIs zeigen, sehen die Entscheidungen der jeweils anderen nie. Die Größe dieser Zone gilt instanzweit, sodass sich eine Flotte mit vielen unterschiedlichen Local APIs und großen Entscheidungslisten ein Budget teilt.

!!! info "Bouncer-Schlüssel pro Local API"
    `CROWDSEC_API_KEY` wird pro Dienst wie jede andere Einstellung aufgelöst. Wenn Dienste auf unterschiedliche Local APIs zielen, geben Sie jedem den mit `cscli bouncers add` auf seinem eigenen CrowdSec-Host registrierten Schlüssel, sonst werden die Abfragen als nicht authentifiziert abgelehnt.

### Bot-Erkennung (CrowdSec 1.8+)

CrowdSec 1.8 ergänzt die AppSec-Komponente um eine Bot-Erkennung. Statt einen verdächtigen Client sofort zu sperren, kann die AppSec-Komponente mit einer **Challenge** antworten: einer eigenständigen Seite, die den Browser mit einem Fingerabdruck versieht und ihn einen Proof of Work lösen lässt; das Ergebnis wird anschließend auf CrowdSec-Seite bewertet. BunkerWeb liefert diese Seite exakt so aus, wie CrowdSec sie erzeugt hat — gleicher Status, gleiche Header, gleiches Cookie, auf der ursprünglichen URI — und leitet die Anfrage niemals an Ihre Anwendung weiter. Ein Client, der scheitert, wird weiterhin über die eigene Sperrseite von BunkerWeb abgewiesen; am Sperr-Erlebnis ändert sich also nichts.

Die Bot-Erkennung ist **standardmäßig nicht aktiviert**: Der Bouncer leitet eine Challenge weiter, sobald die Engine eine ausstellt, aber die Engine stellt erst dann eine aus, wenn Sie die Sammlung installieren und ihre Konfiguration laden.

**Aktivierung auf einer eigenständigen CrowdSec-Engine**

```shell
cscli collections install crowdsecurity/appsec-bot-challenge
```

Fügen Sie anschließend die installierten Konfigurationen neben `appsec-default` in die AppSec-Akquisitionsdatei ein:

```yaml
appsec_configs:
  - crowdsecurity/appsec-default
  - crowdsecurity/appsec-bot-*
labels:
  type: appsec
listen_addr: 0.0.0.0:7422
source: appsec
```

Starten Sie CrowdSec neu und prüfen Sie die Ablehnungen anschließend mit `cscli alerts list --kind bot-detection`.

Drei fertige Bundles legen die Ablehnungsschwelle fest: `crowdsecurity/appsec-bot-challenge` lehnt ab einem Score von 75 ab, `crowdsecurity/appsec-bot-challenge-strict` ab 45 und `crowdsecurity/appsec-bot-challenge-permissive` ab 100. Installieren Sie genau das gewünschte — sie sind Alternativen, keine Ebenen.

**Aktivierung im All-In-One-Image**

Setzen Sie `CROWDSEC_EXTRA_COLLECTIONS` am Container und starten Sie ihn neu; das Entrypoint-Skript installiert die Sammlung und trägt ihre Konfigurationen in die AppSec-Akquisitionsdatei ein:

```shell
docker run -d --name bunkerweb-aio \
  -e USE_CROWDSEC=yes \
  -e CROWDSEC_APPSEC_URL=http://127.0.0.1:7422 \
  -e CROWDSEC_EXTRA_COLLECTIONS="crowdsecurity/appsec-bot-challenge" \
  bunkerity/bunkerweb-all-in-one:1.7.0-alpha
```

Beim ersten Aktivieren der Bot-Erkennung leitet der Entrypoint außerdem ein stabiles `master_secret`
für die Challenge-Laufzeit ab und speichert es unter `/var/lib/bunkerweb` im gemeinsamen AIO-Volume.
Ohne diesen Wert erzeugt CrowdSec ihn bei jedem Neustart neu und macht sämtliche noch gültigen
Challenge-Cookies ungültig. Geben Sie dem Container ein persistentes `/data`-Volume, damit das
Secret und die übrige Instanzidentität ein Neuerstellen überstehen.

!!! warning "Herausgeforderte Clients brauchen JavaScript und Cookies"
    Die Challenge-Seite führt ein Skript aus und legt das Ergebnis in einem Cookie ab. Jeder legitime Client ohne beides — API-Konsumenten, Monitoring-Sonden, Feed-Reader, die meisten Kommandozeilenwerkzeuge — kann sie nicht lösen und wird immer wieder herausgefordert. Schließen Sie diese **auf CrowdSec-Seite** aus oder setzen Sie sie dort auf die Zulassungsliste (das Bundle liefert Ausnahmen für Suchmaschinen, Monitoring, Feeds, statische Dateien und API-Pfade mit) — nicht über `CROWDSEC_EXCLUDE_LOCATION`, das für diesen Pfad jede CrowdSec-Prüfung abschaltet und nicht nur die Challenge.

!!! warning "Der CrowdSec-Host braucht ausführbaren Speicher"
    Die Challenge wird serverseitig von einer WebAssembly-Laufzeit verschleiert, die CrowdSec ausschließlich im Compiler-Modus betreibt — einen Interpreter-Fallback gibt es nicht. Der **Host, auf dem CrowdSec läuft**, benötigt deshalb SSE4.1 auf amd64 (arm64 hat diese Anforderung nicht) und einen Kernel, der eine beschreibbare Speicherzuordnung ausführbar machen darf. Auf einem mit W^X gehärteten Host oder unter einer restriktiven seccomp- oder SELinux-Richtlinie protokolliert CrowdSec beim Start `failed to create wasm runtime in compiler mode` oder `the kernel likely denied an executable memory mapping`, und die Bot-Erkennung bleibt aus. Das ist eine Anforderung an den Host der Engine, nicht an die Browser Ihrer Besucher.

!!! tip "Content-Security-Policy der Challenge-Seite beibehalten"
    CrowdSec hängt der Challenge-Seite immer eine Content-Security-Policy an, und die Seite benötigt sie zur Ausführung. BunkerWeb behält sie bei, weil `Content-Security-Policy` in der Vorgabe von `KEEP_UPSTREAM_HEADERS` enthalten ist. Zwei Einstellungen umgehen diese Liste und würden die Challenge zerstören: ein `CUSTOM_HEADER`, der `Content-Security-Policy` selbst setzt, und die Aufnahme in `REMOVE_HEADERS`. Verwenden Sie eine davon, protokolliert die Instanz beim Start eine Warnung mit dem Namen der Einstellung.

**Das CrowdSec-Urteil auf der Berichtsseite lesen**

Jede CrowdSec-Gegenmaßnahme wird als Bericht erfasst, und der Bericht benennt jetzt das Urteil, statt nur `crowdsec` anzugeben. Die Seite **Berichte** liest es als Satz — *CrowdSec AppSec: bot-detection challenge*, *CrowdSec LAPI: request blocked (scenario: crowdsecurity/http-probing)* — und die Berichtsdetails behalten darunter die Rohfelder: `source` (`appsec` oder `lapi`), `action` (`ban`, `captcha` oder `challenge`), `http_status` (der Status, den die Gegenmaßnahme *deklariert* hat — nicht immer der ausgelieferte: ein LAPI-Ban trägt keinen, und ein AppSec-Ban deklariert 403, während BunkerWeb mit `DENY_HTTP_STATUS` antwortet) sowie `scenario`, `origin` und `duration`, wenn die Entscheidung von der lokalen API stammt.

Eine ausgelieferte Challenge antwortet mit einer 200 statt mit einem Blockier-Code, und der Berichtsfilter behält 4xx-, `detect`- und Stream-Zeilen — allein anhand ihres Status würde die Challenge also verworfen. Der Filter behält eine CrowdSec-Gegenmaßnahme jetzt stattdessen anhand ihres **Grundes**, gleich mit welchem Status sie endete, sodass die Challenge angezeigt wird. Mit `SECURITY_MODE=detect` wird nichts ausgeliefert, und das Urteil benennt die Gegenmaßnahme, die angewendet *worden wäre* — sonst ist sie unsichtbar, denn die Alarmzeilen des Bouncers werden nur auf den Pfaden ausgelöst, die eine Antwort erzeugen.

!!! info "Das Szenario steht nur bei einer frischen Entscheidung dabei"
    Eine Entscheidung der lokalen API führt ihr Szenario nur bei einer Live-Abfrage mit. Sobald die Gegenmaßnahme zwischengespeichert ist, speichert der Cache nur noch die Gegenmaßnahme, sodass die folgenden Anfragen desselben Clients die Aktion ohne Szenario melden. AppSec-Urteile führen nie eines mit: Sie stammen überhaupt nicht aus einer Entscheidung.

### Captcha-Remediation (vom BunkerWeb-Antibot dargestellt)

Eine CrowdSec-Entscheidung vom Typ `captcha` bedeutet *beweise, dass du ein Mensch bist*, nicht *verschwinde*. BunkerWeb beantwortet sie mit seiner **eigenen Antibot-Challenge** statt mit der Captcha-Seite von CrowdSec: ein einheitliches Erscheinungsbild für jede Challenge Ihrer Website, kein zweiter Satz Captcha-Schlüssel und die Anbieter, die CrowdSec nicht kennt — `javascript`, `cookie`, `mcaptcha`, `capjs` — stehen auch für eine CrowdSec-Entscheidung zur Verfügung.

| Einstellung                 | Standard  | Kontext   | Mehrfach | Beschreibung                                                                                                                                  |
| --------------------------- | --------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_CAPTCHA_PROVIDER` | `captcha` | multisite | nein     | **Captcha-Challenge:** Welche Antibot-Challenge angezeigt wird, wenn CrowdSec ein Captcha verlangt. Auf `no` setzen, um Captcha-Entscheidungen zu ignorieren. |

Sie nimmt dieselben Werte an wie `USE_ANTIBOT`: `cookie`, `javascript`, `captcha`, `recaptcha`, `hcaptcha`, `turnstile`, `mcaptcha`, `capjs`. Die Drittanbieter lesen ihre Schlüssel aus den `ANTIBOT_*`-Einstellungen des Antibots, es ist also nichts doppelt zu konfigurieren.

!!! warning "Der Antibot muss auf dem Dienst aktiviert sein"
    Die Challenge-Seite existiert nur auf einem Dienst, dessen `USE_ANTIBOT` auf etwas anderes als `no` gesetzt ist (oder der eine Workflow-Challenge-Regel hat). Auf einem Dienst ohne dies wird eine `captcha`-Entscheidung **gebannt** statt gefordert, und die Instanz protokolliert eine Zeile, die beide Einstellungen nennt. `USE_ANTIBOT: "cookie"` ist der günstigste Weg, es einzuschalten: ein gewöhnlicher Besucher wird in einem Roundtrip durchgelassen, während einem von CrowdSec markierten Client stattdessen die `CROWDSEC_CAPTCHA_PROVIDER`-Challenge gezeigt wird.

!!! warning "Dies ändert das Verhalten beim Upgrade"
    Bisher hat BunkerWeb nur auf `ban`-Entscheidungen reagiert, eine `captcha`-Entscheidung Ihrer Local API wurde also nie abgerufen und hatte keinerlei Wirkung. Sie wird jetzt abgerufen, zwischengespeichert und berücksichtigt und stellt die oben beschriebene Challenge dar. Um das vorherige Verhalten beizubehalten, setzen Sie `CROWDSEC_CAPTCHA_PROVIDER: "no"`: Captcha-Entscheidungen werden dann genau wie zuvor ignoriert. Beachten Sie, dass der erweiterte Filter `BOUNCING_ON_TYPE=all` lautet und kein `ban`+`captcha`-Paar ist — der Bouncer akzeptiert nur einen Wert —, sodass eine Entscheidung **jedes anderen** Typs, den Ihre CrowdSec-Profile ausgeben, jetzt ebenfalls berücksichtigt und, da dem Bouncer unbekannt, als Bann angewendet wird. Und der Opt-out stellt das vorherige Verhalten **nur dann vollständig her, wenn jeder Dienst, der dieselbe CrowdSec Local API teilt, ihn setzt**: der Entscheidungs-Cache ist pro Local API partitioniert, nicht pro Dienst (`cache_partition.lua`), sodass ein Nachbardienst mit dem Standardwert die Captcha-Entscheidung zwischenspeichert und der aussteigende Dienst sie zurückliest und darauf bannt.

!!! tip "`cookie` beweist hier nichts"
    Der `cookie`-Anbieter löst sich selbst auf, ohne den Besucher irgendetwas zu fragen. Als `USE_ANTIBOT`-Wert ist er günstig und sinnvoll, als `CROWDSEC_CAPTCHA_PROVIDER` kostet er zwei Weiterleitungen und gewährt einen sitzungslangen Freifahrtschein für eine Entscheidung, die *beweise, dass du ein Mensch bist* bedeutet. Bevorzugen Sie `captcha`, `javascript` oder `capjs`.

!!! info "CrowdSec erfährt nie, dass das Captcha gelöst wurde"
    Die Challenge wird gegen BunkerWeb gelöst, nicht gegen die Engine. Daher zählt `cscli metrics` kein Captcha, `CAPTCHA_EXPIRATION` gilt nicht, und ein anderer Bouncer an derselben Local API fordert denselben Client weiterhin. Die Antwort hält die BunkerWeb-Sitzung des Besuchers: einmal gelöst, wird dieser Browser für die Lebensdauer seiner Sitzung nicht erneut gefordert — auch dann nicht, wenn zwischenzeitlich eine **neue** Captcha-Entscheidung für dieselbe Adresse eintrifft. Jeder Client ohne diese Sitzung (ein anderer Browser, ein anderes Gerät, ein geleerter Cookie-Speicher) wird normal gefordert.

### Das Urteil an einen Security-Workflow übergeben

Ein CrowdSec-Urteil kann von Ihren eigenen **Security-Workflows** beantwortet werden statt von CrowdSecs eigener Remediation: Eine Regel mit einer *CrowdSec-Urteil*-Bedingung kann eine markierte Anfrage nach Ihren Vorgaben herausfordern, umleiten oder blockieren.

| Einstellung                   | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                          |
| ----------------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `CROWDSEC_DEFER_TO_WORKFLOWS` | `no`     | multisite | nein     | **Security-Workflows entscheiden lassen:** das Urteil an die Workflows dieses Dienstes übergeben, statt es hier anzuwenden.            |

Die Bedingung liest zwei Fakten: die **Quelle** des Urteils (`appsec` oder `lapi`) und die von CrowdSec verlangte **Remediation** (`ban` oder `captcha`; ein `challenge` wird von CrowdSec selbst ausgeliefert, bevor die Workflows laufen, und wird daher nicht angeboten). Eine Anfrage, die CrowdSec nicht beurteilt hat, lässt die Bedingung unentschieden, was nie zutrifft; eine Anfrage, die CrowdSec beurteilt hat und gegen die nichts vorlag, macht sie falsch.

!!! warning "Standardmäßig wird nichts geöffnet"
    Mit `no` — dem Standard — wendet CrowdSec sein Urteil wie bisher selbst an. Mit `yes` wird das Urteil unverändert angewendet, sobald keine Workflow-Regel zutrifft, und die Instanz protokolliert eine Zeile mit beiden Einstellungen, wenn dem Dienst überhaupt kein Workflow zugeordnet ist.

!!! info "Drei Antworten kommen weiterhin von BunkerWeb, während das Urteil wartet"
    Der CORS-Preflight (`204`), `/robots.txt` und `/security.txt` werden von BunkerWeb vor den Workflows erzeugt, ein markierter Client kann diese drei also weiterhin erhalten. Keine davon erreicht Ihre Anwendung, und jede Anfrage, die das täte, durchläuft zuerst die Workflow-Kette.

### Konfigurationsbeispiele

=== "Basiskonfiguration"

    Dies ist eine einfache Konfiguration, wenn CrowdSec auf demselben Host ausgeführt wird:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "live"
    ```

=== "Erweiterte Konfiguration mit AppSec"

    Eine umfassendere Konfiguration, einschließlich der Anwendungssicherheitskomponente:

    ```yaml
    USE_CROWDSEC: "yes"
    CROWDSEC_API: "http://crowdsec:8080"
    CROWDSEC_API_KEY: "your-api-key-here"
    CROWDSEC_MODE: "stream"
    CROWDSEC_UPDATE_FREQUENCY: "30"
    CROWDSEC_EXCLUDE_LOCATION: "/health,/metrics"

    # AppSec-Konfiguration
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_APPSEC_FAILURE_ACTION: "deny"
    CROWDSEC_ALWAYS_SEND_TO_APPSEC: "yes"
    CROWDSEC_APPSEC_SSL_VERIFY: "yes"
    ```

=== "Konfiguration pro Dienst"

    AppSec auf jedem öffentlichen Dienst, Entscheidungsabfragen nur bei einer Teilmenge und ein Dienst komplett ausgenommen. Die unpräfigierten Werte sind die flottenweite Baseline, und jeder Dienst überschreibt nur das, was abweicht:

    ```yaml
    MULTISITE: "yes"
    SERVER_NAME: "app1.example.com app2.example.com intranet.example.com"

    # Baseline für jeden Dienst
    USE_CROWDSEC: "yes"
    CROWDSEC_APPSEC_URL: "http://crowdsec:7422"
    CROWDSEC_API: "" # Keine Entscheidungsabfrage, außer ein Dienst fordert sie an
    CROWDSEC_API_KEY: ""

    # app1 ergänzt die Local-API-Entscheidungsabfrage zusätzlich zu AppSec
    app1.example.com_CROWDSEC_API: "http://crowdsec:8080"
    app1.example.com_CROWDSEC_API_KEY: "your-api-key-here"

    # app2 behält nur AppSec und erbt die leere CROWDSEC_API-Baseline

    # intranet wird überhaupt nicht geprüft
    intranet.example.com_USE_CROWDSEC: "no"
    ```

    Ein Dienst kann auch auf einen ganz anderen CrowdSec-Host zeigen, mit eigenem Bouncer-Schlüssel:

    ```yaml
    app2.example.com_CROWDSEC_API: "http://crowdsec-dmz:8080"
    app2.example.com_CROWDSEC_API_KEY: "dmz-bouncer-key"
    app2.example.com_CROWDSEC_APPSEC_URL: "http://crowdsec-dmz:7422"
    ```

### Schritt&nbsp;3 – Integration validieren

- Suchen Sie in den Scheduler-Protokollen nach den Einträgen `CrowdSec configuration successfully generated` und `CrowdSec bouncer denied request`, um zu überprüfen, dass das Plugin aktiv ist.
- Überwachen Sie auf CrowdSec-Seite `cscli metrics show` oder die CrowdSec-Konsole, um sicherzugehen, dass BunkerWeb-Entscheidungen wie erwartet erscheinen.
- Öffnen Sie in der BunkerWeb-Oberfläche die CrowdSec-Plugin-Seite, um den Status der Integration zu sehen.

## Custom Pages <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#custom-pages-pro).

STREAM-Unterstützung :x:

Tweak BunkerWeb error/antibot/default/maintenance pages with custom HTML.

| Einstellung                      | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                       |
| -------------------------------- | ------------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------ |
| `CUSTOM_MAINTENANCE_PAGE`        |              | multisite | nein     | Full path of the custom Maintenance plugin page (must be readable by the scheduler) (Can be a lua template).       |
| `CUSTOM_ERROR_PAGE`              |              | multisite | nein     | Full path of the custom error page (must be readable by the scheduler) (Can be a lua template).                    |
| `CUSTOM_DEFAULT_SERVER_PAGE`     |              | global    | nein     | Full path of the custom default server page (must be readable by the scheduler) (Can be a lua template).           |
| `CUSTOM_ANTIBOT_CAPTCHA_PAGE`    |              | multisite | nein     | Full path of the custom antibot captcha page (must be readable by the scheduler) (Can be a lua template).          |
| `CUSTOM_ANTIBOT_JAVASCRIPT_PAGE` |              | multisite | nein     | Full path of the custom antibot javascript check page (must be readable by the scheduler) (Can be a lua template). |
| `CUSTOM_ANTIBOT_RECAPTCHA_PAGE`  |              | multisite | nein     | Full path of the custom antibot recaptcha page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_HCAPTCHA_PAGE`   |              | multisite | nein     | Full path of the custom antibot hcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_TURNSTILE_PAGE`  |              | multisite | nein     | Full path of the custom antibot turnstile page (must be readable by the scheduler) (Can be a lua template).        |
| `CUSTOM_ANTIBOT_MCAPTCHA_PAGE`   |              | multisite | nein     | Full path of the custom antibot mcaptcha page (must be readable by the scheduler) (Can be a lua template).         |
| `CUSTOM_ANTIBOT_CAPJS_PAGE`      |              | multisite | nein     | Full path of the custom antibot Cap.js page (must be readable by the scheduler) (Can be a lua template).           |

## Custom SSL certificate

STREAM-Unterstützung :white_check_mark:

Das Plugin für benutzerdefinierte SSL-Zertifikate ermöglicht die Verwendung Ihrer eigenen SSL/TLS-Zertifikate mit BunkerWeb, anstelle der automatisch generierten. Dies ist nützlich, wenn Sie bereits Zertifikate von einer vertrauenswürdigen CA besitzen, spezifische Anforderungen haben oder die Zertifikatsverwaltung zentralisieren.

So funktioniert's:

1.  Sie stellen das Zertifikat und den privaten Schlüssel bereit (Dateipfade oder Daten in base64/PEM).
2.  BunkerWeb validiert das Format und die Verwendbarkeit der Dateien.
3.  Bei einer sicheren Verbindung stellt BunkerWeb Ihr benutzerdefiniertes Zertifikat bereit.
4.  Die Gültigkeit wird überwacht und Warnungen werden vor dem Ablauf ausgegeben.
5.  Sie behalten die volle Kontrolle über den Lebenszyklus der Zertifikate.

!!! info "Automatische Überwachung"
    Wenn Sie den Parameter `USE_CUSTOM_SSL` auf `yes` setzen, überwacht BunkerWeb das Zertifikat `CUSTOM_SSL_CERT`, erkennt Änderungen und sendet sie an Ihre Instanzen, die sie [ohne Neuladen von NGINX übernehmen](concepts.md#applying-a-change).

### Verwendung

1.  Aktivieren: Setzen Sie den Parameter `USE_CUSTOM_SSL` auf `yes`.
2.  Methode: Dateien vs. Daten, Priorität über `CUSTOM_SSL_CERT_PRIORITY`.
3.  Dateien: Geben Sie die Pfade zum Zertifikat und zum privaten Schlüssel an.
4.  Daten: Geben Sie die base64- oder Klartext-PEM-Strings an.
5.  BunkerWeb den Rest erledigen lassen: Nach der Konfiguration werden Ihre benutzerdefinierten Zertifikate automatisch für HTTPS-Verbindungen verwendet.

!!! tip "Stream-Modus"
    Im Stream-Modus konfigurieren Sie `LISTEN_STREAM_PORT_SSL` für den SSL/TLS-Port.

### Parameter

| Parameter                  | Standard | Kontext   | Mehrfach | Beschreibung                                                    |
| :------------------------- | :------- | :-------- | :------- | :-------------------------------------------------------------- |
| `USE_CUSTOM_SSL`           | `no`     | multisite | nein     | Aktiviert die Verwendung eines benutzerdefinierten Zertifikats. |
| `CUSTOM_SSL_CERT_PRIORITY` | `file`   | multisite | nein     | Priorität der Quellen: `file` (Dateien) oder `data` (Daten).    |
| `CUSTOM_SSL_CERT`          |          | multisite | nein     | Vollständiger Pfad zum Zertifikat (oder Bundle).                |
| `CUSTOM_SSL_KEY`           |          | multisite | nein     | Vollständiger Pfad zum privaten Schlüssel.                      |
| `CUSTOM_SSL_CERT_DATA`     |          | multisite | nein     | Zertifikatsdaten (base64 oder Klartext-PEM).                    |
| `CUSTOM_SSL_KEY_DATA`      |          | multisite | nein     | Daten des privaten Schlüssels (base64 oder Klartext-PEM).       |

### Standardserver-Zertifikat

Der **Standardserver** ist der Block, der Anfragen ohne passenden konfigurierten Dienst beantwortet: eine unbekannte SNI, eine Verbindung zu einer rohen IP-Adresse, ein `Host`, den niemand bedient. Das einzige Zertifikat, das er bisher präsentieren konnte, war das interne, beim Start generierte selbstsignierte Zertifikat – weshalb ein Browser, der einen unbekannten Hostnamen auf Ihrer Instanz erreicht, eine Namensabweichungswarnung sieht.

Diese vier globalen Parameter ersetzen es. Leer lassen, um das interne Zertifikat zu behalten. Seine übrigen Einstellungen – TLS, Header, Fehlerseiten – werden am reservierten `default-server`-Dienst bearbeitet, siehe [Konfiguration des Standardservers](#miscellaneous).

| Parameter                      | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                          |
| :------------------------------ | :------- | :------ | :------- | :-------------------------------------------------------------------------------------------------------------------------------------- |
| `DEFAULT_SERVER_SSL_CERT`      |          | global  | nein     | Vollständiger Pfad zum Zertifikat (oder Bundle), das für Anfragen ohne passenden Dienst bereitgestellt wird. Wird nur dort bereitgestellt, wo ein Standardserver-Block existiert: Multisite-Modus (`MULTISITE=yes`) oder `DISABLE_DEFAULT_SERVER=yes` im Single-Site-Modus. |
| `DEFAULT_SERVER_SSL_KEY`       |          | global  | nein     | Vollständiger Pfad zum passenden privaten Schlüssel.                                                                                  |
| `DEFAULT_SERVER_SSL_CERT_DATA` |          | global  | nein     | Dasselbe Zertifikat als base64 oder Klartext-PEM. Wird nur verwendet, wenn der Pfad-Parameter leer ist. Wird nur dort bereitgestellt, wo ein Standardserver-Block existiert: Multisite-Modus (`MULTISITE=yes`) oder `DISABLE_DEFAULT_SERVER=yes` im Single-Site-Modus. |
| `DEFAULT_SERVER_SSL_KEY_DATA`  |          | global  | nein     | Derselbe private Schlüssel als base64 oder Klartext-PEM. Wird nur verwendet, wenn der Pfad-Parameter leer ist.                        |

Die Überschreibung wird **zuletzt** konsultiert, und nur innerhalb des Standardservers: Ein Dienst, der sein eigenes Zertifikat auflöst – über das Zertifikatsinventar, `USE_CUSTOM_SSL`, Let's Encrypt oder den Self-Signed-Provider – behält dieses immer.

!!! warning "Ein Zertifikat, das einen Ihrer Dienste abdeckt, wird abgelehnt"
    Der Standardserver beantwortet *jeden* Hostnamen. Würde sein Zertifikat auch `www.example.com` abdecken, könnte ein Client eine Verbindung mit unbekannter SNI öffnen, dieses Zertifikat erhalten und dieselbe Verbindung dann für `Host: www.example.com` wiederverwenden – ein Zertifikat, das dieser Dienst nie autorisiert hat, nun für ihn nutzbar (HTTP/2-Connection-Coalescing). Der `custom-cert`-Job lehnt daher ein Zertifikat ab, dessen SANs oder Common Name einen Hostnamen eines konfigurierten Dienstes abdecken, Wildcards eingeschlossen, und protokolliert den Hostnamen, für den es abgelehnt wurde. Verwenden Sie ein Zertifikat, das keinen Hostnamen eines konfigurierten Dienstes abdeckt, oder binden Sie es stattdessen über `USE_CUSTOM_SSL` an den Dienst.

!!! info "Eine Ablehnung entfernt nie, was bereits bereitgestellt wird"
    Ungültiges Material, ein nicht zusammenpassendes Paar und ein abgedeckter Hostname lassen den Job jeweils laut fehlschlagen und belassen das zuvor bereitgestellte Zertifikat, statt den Standardserver auf nichts zu setzen. Der Ablauf löst aus demselben Grund nur eine Warnung aus. Das Leeren beider Parameter entfernt die Überschreibung und bringt das interne Zertifikat zurück.

!!! tip "Wirkungslos bei striktem SNI"
    Ist `DISABLE_DEFAULT_SERVER_STRICT_SNI` auf `yes` gesetzt, wird eine unbekannte SNI bereits während des TLS-Handshakes geschlossen, bevor ein Zertifikat gewählt wird – die Überschreibung wird also nie erreicht. Lassen Sie es deaktiviert, wenn unbekannte Hostnamen mit Ihrem eigenen Zertifikat beantwortet werden sollen.

!!! warning "Sicherheit"
    Schützen Sie den privaten Schlüssel (angemessene Berechtigungen, nur vom BunkerWeb-Scheduler lesbar).

!!! tip "Format"
    Zertifikate müssen im PEM-Format vorliegen. Konvertieren Sie bei Bedarf.

!!! info "Zertifikatsketten"
    Wenn eine Zwischenkette erforderlich ist, stellen Sie das vollständige Bundle in der richtigen Reihenfolge bereit (Zertifikat, dann Zwischenzertifikate).

### Beispiele

=== "Dateien"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    ```

=== "Base64-Daten"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR..."
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV..."
    ```

=== "Klartext-PEM"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "data"
    CUSTOM_SSL_CERT_DATA: |
    -----BEGIN CERTIFICATE-----
    MIIDdzCCAl+gAwIBAgIUJH...certificate content...AAAA
    -----END CERTIFICATE-----
    CUSTOM_SSL_KEY_DATA: |
    -----BEGIN PRIVATE KEY-----
    MIIEvQIBADAN...key content...AAAA
    -----END PRIVATE KEY-----
    ```

=== "Fallback"

    ```yaml
    USE_CUSTOM_SSL: "yes"
    CUSTOM_SSL_CERT_PRIORITY: "file"
    CUSTOM_SSL_CERT: "/path/to/your/certificate.pem"
    CUSTOM_SSL_KEY: "/path/to/your/private-key.pem"
    CUSTOM_SSL_CERT_DATA: "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUR..."
    CUSTOM_SSL_KEY_DATA: "LS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tCk1JSEV..."
    ```

## Database

STREAM-Unterstützung :white_check_mark:

Das Datenbank-Plugin bietet eine robuste Datenbankintegration für BunkerWeb, indem es die zentrale Speicherung und Verwaltung von Konfigurationsdaten, Protokollen und anderen wichtigen Informationen ermöglicht.

Diese Kernkomponente unterstützt mehrere Datenbank-Engines, darunter SQLite, PostgreSQL, MySQL/MariaDB und Oracle, sodass Sie die Datenbanklösung wählen können, die am besten zu Ihrer Umgebung und Ihren Anforderungen passt.

**So funktioniert es:**

1.  BunkerWeb verbindet sich mit Ihrer konfigurierten Datenbank über die bereitgestellte URI im SQLAlchemy-Format.
2.  Kritische Konfigurationsdaten, Laufzeitinformationen und Job-Protokolle werden sicher in der Datenbank gespeichert.
3.  Automatische Wartungsprozesse optimieren Ihre Datenbank, indem sie das Datenwachstum verwalten und überschüssige Datensätze bereinigen.
4.  Für Hochverfügbarkeitsszenarien können Sie eine schreibgeschützte Datenbank-URI konfigurieren, die sowohl als Failover als auch zur Entlastung von Leseoperationen dient.
5.  Datenbankoperationen werden entsprechend Ihrer angegebenen Protokollierungsstufe protokolliert, um eine angemessene Transparenz der Datenbankinteraktionen zu gewährleisten.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Datenbankfunktion zu konfigurieren und zu verwenden:

1.  **Wählen Sie eine Datenbank-Engine:** Wählen Sie je nach Ihren Anforderungen zwischen SQLite (Standard), PostgreSQL, MySQL/MariaDB oder Oracle.
2.  **Konfigurieren Sie die Datenbank-URI:** Setzen Sie `DATABASE_URI`, um sich mit Ihrer primären Datenbank im SQLAlchemy-Format zu verbinden.
3.  **Optionale schreibgeschützte Datenbank:** Konfigurieren Sie für Hochverfügbarkeits-Setups eine `DATABASE_URI_READONLY` als Fallback oder für Leseoperationen.

### Konfigurationseinstellungen

| Einstellung                     | Standard                                  | Kontext | Mehrfach | Beschreibung                                                                                                                                |
| ------------------------------- | ----------------------------------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `DATABASE_URI`                    | `sqlite:////var/lib/bunkerweb/db.sqlite3` | global  | nein     | **Datenbank-URI:** Die primäre Datenbankverbindungszeichenfolge im SQLAlchemy-Format.                                                                                                                          |
| `DATABASE_URI_READONLY`           |                                           | global  | nein     | **Schreibgeschützte Datenbank-URI:** Optionale Datenbank für schreibgeschützte Operationen oder als Failover.                                                                                                  |
| `DATABASE_LOG_LEVEL`              | `warning`                                 | global  | nein     | **Protokollierungsstufe:** Die Ausführlichkeitsstufe für Datenbankprotokolle. Optionen: `debug`, `info`, `warn`, `warning` oder `error`.                                                                       |
| `DATABASE_MAX_JOBS_RUNS`          | `10000`                                   | global  | nein     | **Maximale Job-Ausführungen:** Die maximale Anzahl von Job-Ausführungsdatensätzen, die vor der automatischen Bereinigung aufbewahrt werden.                                                                    |
| `DATABASE_MAX_SESSION_AGE_DAYS` | `14d`                                     | global  | nein     | **Sitzungsaufbewahrung:** Das maximale Alter (in Tagen) von UI-Benutzersitzungen, bevor sie automatisch bereinigt werden. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Tagen. |
| `DATABASE_POOL_SIZE`              | `40`                                      | global  | nein     | **Pool-Größe:** Die Anzahl der Verbindungen im Datenbankverbindungspool.                                                                                                                                       |
| `DATABASE_POOL_MAX_OVERFLOW`      | `20`                                      | global  | nein     | **Maximaler Pool-Überlauf:** Die maximale Anzahl zusätzlicher Verbindungen über die Pool-Größe hinaus. `-1` für unbegrenzt.                                                                                    |
| `DATABASE_POOL_TIMEOUT`         | `5s`                                      | global  | nein     | **Pool-Zeitlimit:** Die Anzahl der Sekunden, die auf eine Verbindung aus dem Pool gewartet wird. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `DATABASE_POOL_RECYCLE`         | `30m`                                     | global  | nein     | **Pool-Recycling:** Die Anzahl der Sekunden, nach denen eine Verbindung automatisch recycelt wird. `-1` zum Deaktivieren. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `DATABASE_POOL_PRE_PING`          | `yes`                                     | global  | nein     | **Pool-Pre-Ping:** Ob Verbindungen bei jeder Entnahme aus dem Pool auf Erreichbarkeit getestet werden.                                                                                                         |
| `DATABASE_POOL_RESET_ON_RETURN`   |                                           | global  | nein     | **Pool-Reset bei Rückgabe:** Wie Verbindungen bei der Rückgabe in den Pool zurückgesetzt werden. Leer = automatisch (`none` für MySQL/MariaDB, `rollback` für andere). Optionen: `rollback`, `commit`, `none`.  |
| `DATABASE_RETRY_TIMEOUT`        | `1m`                                      | global  | nein     | **Wiederholungs-Zeitlimit:** Die maximale Wartezeit in Sekunden auf die Verfügbarkeit der Datenbank beim Start. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `DATABASE_CONNECT_TIMEOUT` | `10s` | global  | nein     | **Verbindungs-Zeitlimit:** Die maximale Wartezeit beim Aufbau einer Verbindung zu einem MySQL-, MariaDB- oder PostgreSQL-Server. Er muss größer als `0` sein: Die Treiber kommen nicht ohne aus, und `0` fällt mit einer Warnung auf den Standardwert zurück. Ein in der Query-String von `DATABASE_URI` gesetztes Zeitlimit hat Vorrang. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt als Sekunden. |
| `DATABASE_READ_TIMEOUT` | `5m` | global  | nein     | **Lese-Zeitlimit:** Die maximale Wartezeit auf die Antwort oder Datenannahme eines MySQL- oder MariaDB-Servers, bevor der Aufruf fehlschlägt, damit ein verschwundener Peer nicht endlos blockiert. PostgreSQL nutzt stattdessen TCP-Keepalives. `0` deaktiviert es. Ein in der Query-String von `DATABASE_URI` gesetztes Zeitlimit hat Vorrang. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt als Sekunden. |
| `DATABASE_REQUEST_RETRY_ATTEMPTS` | `2`                                       | global  | nein     | **Wiederholungsversuche:** Die Anzahl der Wiederholungsversuche bei vorübergehenden Datenbankfehlern.                                                                                                          |
| `DATABASE_REQUEST_RETRY_DELAY`  | `250ms`                                   | global  | nein     | **Wiederholungsverzögerung:** Die Verzögerung in Sekunden zwischen Wiederholungsversuchen bei vorübergehenden Datenbankfehlern. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |

!!! tip "Auswahl der Datenbank"
    - **SQLite** (Standard): Ideal für Single-Node-Bereitstellungen oder Testumgebungen aufgrund seiner Einfachheit und dateibasierten Natur.
    - **PostgreSQL**: Empfohlen für Produktionsumgebungen mit mehreren BunkerWeb-Instanzen aufgrund seiner Robustheit und Unterstützung für Gleichzeitigkeit.
    - **MySQL/MariaDB**: Eine gute Alternative zu PostgreSQL mit ähnlichen produktionsreifen Fähigkeiten.
    - **Oracle**: Geeignet für Unternehmensumgebungen, in denen Oracle bereits die Standard-Datenbankplattform ist.

!!! info "SQLAlchemy-URI-Format"
    Die Datenbank-URI folgt dem SQLAlchemy-Format:

    - SQLite: `sqlite:////pfad/zur/datenbank.sqlite3`
    - PostgreSQL: `postgresql://benutzername:passwort@hostname:port/datenbank`
    - MySQL/MariaDB: `mysql://benutzername:passwort@hostname:port/datenbank` oder `mariadb://benutzername:passwort@hostname:port/datenbank`
    - Oracle: `oracle://benutzername:passwort@hostname:port/datenbank`

!!! warning "Datenbankwartung"
    Das Plugin führt automatisch tägliche Wartungsjobs aus:

    - **Bereinigung überschüssiger Job-Ausführungen:** Entfernt Historien, die über dem Wert von `DATABASE_MAX_JOBS_RUNS` liegen.
    - **Bereinigung abgelaufener UI-Sitzungen:** Löscht UI-Benutzersitzungen, die älter sind als `DATABASE_MAX_SESSION_AGE_DAYS`.

    Diese Aufgaben verhindern ein unbegrenztes Datenbankwachstum und bewahren gleichzeitig eine nützliche Betriebshistorie.

!!! info "Worker und Datenbankausfälle"
    Jeder Worker-Prozess verbindet sich mit Schreibzugriff mit der primären Datenbank, bevor er einen Job annimmt. Solange diese Datenbank nicht erreichbar ist oder Schreibzugriffe ablehnt, versuchen es startende Prozesse weiter, und die Jobs bleiben in der Warteschlange, bis sie wieder antwortet. `DATABASE_RETRY_TIMEOUT` begrenzt diese Wartezeit nicht, und ein startender Prozess verwendet `DATABASE_URI_READONLY` nicht. Ein Prozess, der zu Beginn des Ausfalls bereits verbunden war, kann noch einen Job annehmen, der dann möglicherweise bis zur nächsten planmäßigen Ausführung übersprungen wird.

    Der Datenbankbenutzer muss Tabellen erstellen und löschen dürfen. Ohne diese Rechte behandelt ein startender Worker-Prozess die Datenbank als schreibgeschützt und nimmt keinen Job an. Sobald Sie die Rechte erteilen, übernimmt der Worker die wartenden Jobs ohne Neustart.

## DNSBL

STREAM-Unterstützung :white_check_mark:

Das DNSBL (Domain Name System Blacklist) Plugin bietet Schutz vor bekannten bösartigen IP-Adressen, indem es die IP-Adressen von Clients mit externen DNSBL-Servern abgleicht. Diese Funktion schützt Ihre Website vor Spam, Botnetzen und verschiedenen Arten von Cyber-Bedrohungen, indem sie auf von der Community gepflegte Listen problematischer IP-Adressen zurückgreift.

**So funktioniert es:**

1.  Wenn ein Client eine Verbindung zu Ihrer Website herstellt, fragt BunkerWeb die von Ihnen ausgewählten DNSBL-Server über das DNS-Protokoll ab.
2.  Die Überprüfung erfolgt durch Senden einer umgekehrten DNS-Anfrage mit der IP-Adresse des Clients an jeden DNSBL-Server.
3.  Wenn ein DNSBL-Server bestätigt, dass die IP-Adresse des Clients als bösartig aufgeführt ist, wird BunkerWeb den Client automatisch sperren und so verhindern, dass potenzielle Bedrohungen Ihre Anwendung erreichen.
4.  Die Ergebnisse werden zwischengespeichert, um die Leistung bei wiederholten Besuchen von derselben IP-Adresse zu verbessern.
5.  Die Abfragen werden effizient mit asynchronen Abfragen durchgeführt, um die Auswirkungen auf die Ladezeiten der Seite zu minimieren.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die DNSBL-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die DNSBL-Funktion ist standardmäßig deaktiviert. Setzen Sie die Einstellung `USE_DNSBL` auf `yes`, um sie zu aktivieren.
2.  **DNSBL-Server konfigurieren:** Fügen Sie die Domainnamen der DNSBL-Dienste, die Sie verwenden möchten, zur Einstellung `DNSBL_LIST` hinzu.
3.  **Einstellungen anwenden:** Nach der Konfiguration überprüft BunkerWeb eingehende Verbindungen automatisch mit den angegebenen DNSBL-Servern.
4.  **Wirksamkeit überwachen:** Überprüfen Sie die [Web-Benutzeroberfläche](web-ui.md), um Statistiken über Anfragen zu sehen, die durch DNSBL-Prüfungen blockiert wurden.

### Konfigurationseinstellungen

**Allgemein**

| Einstellung  | Standard                                            | Kontext   | Mehrfach | Beschreibung                                                                                      |
| ------------ | --------------------------------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------- |
| `USE_DNSBL`  | `no`                                                | multisite | nein     | DNSBL aktivieren: auf `yes` setzen, um DNSBL-Prüfungen für eingehende Verbindungen zu aktivieren. |
| `DNSBL_LIST` | `bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org` | multisite | nein     | DNSBL-Server: Liste der zu überprüfenden DNSBL-Server-Domains, durch Leerzeichen getrennt.        |

**Ausnahmelisten**

| Einstellung                 | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                |
| --------------------------- | -------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DNSBL_IGNORE_IP`           | ``       | multisite | ja       | Durch Leerzeichen getrennte IPs/CIDRs, für die DNSBL-Prüfungen übersprungen werden sollen (Whitelist).                                                      |
| `DNSBL_IGNORE_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, die DNSBL-Prüfungen zu umgehen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`. |
| `DNSBL_IGNORE_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                         |
| `DNSBL_IGNORE_IP_URLS`      | ``       | multisite | ja       | Durch Leerzeichen getrennte URLs, die IPs/CIDRs zum Überspringen bereitstellen. Unterstützt `http(s)://` und `file://`.                                     |

!!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
    Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

!!! tip "Auswahl von DNSBL-Servern"
    Wählen Sie seriöse DNSBL-Anbieter, um Falschmeldungen zu minimieren. Die Standardliste enthält etablierte Dienste, die für die meisten Websites geeignet sind:

    - **bl.blocklist.de:** Listet IPs, die bei Angriffen auf andere Server erkannt wurden.
    - **sbl.spamhaus.org:** Konzentriert sich auf Spam-Quellen und andere bösartige Aktivitäten.
    - **xbl.spamhaus.org:** Zielt auf infizierte Systeme ab, wie z. B. kompromittierte Maschinen oder offene Proxys.

!!! info "Wie DNSBL funktioniert"
    DNSBL-Server funktionieren, indem sie auf speziell formatierte DNS-Anfragen antworten. Wenn BunkerWeb eine IP-Adresse überprüft, kehrt es die IP um und hängt den DNSBL-Domainnamen an. Wenn die resultierende DNS-Anfrage eine „Erfolgs“-Antwort zurückgibt, wird die IP als auf der schwarzen Liste stehend betrachtet.

!!! warning "Leistungsüberlegungen"
    Obwohl BunkerWeb DNSBL-Abfragen auf Leistung optimiert, könnte das Hinzufügen einer großen Anzahl von DNSBL-Servern potenziell die Antwortzeiten beeinträchtigen. Beginnen Sie mit einigen seriösen DNSBL-Servern und überwachen Sie die Leistung, bevor Sie weitere hinzufügen.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration mit den Standard-DNSBL-Servern:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org"
    ```

=== "Minimale Konfiguration"

    Eine minimale Konfiguration, die sich auf die zuverlässigsten DNSBL-Dienste konzentriert:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    ```

    Diese Konfiguration verwendet nur:

    - **zen.spamhaus.org**: Die kombinierte Liste von Spamhaus wird aufgrund ihrer breiten Abdeckung und ihres Rufs für Genauigkeit oft als eigenständige Lösung als ausreichend angesehen. Sie kombiniert die SBL-, XBL- und PBL-Listen in einer einzigen Abfrage, was sie effizient und umfassend macht.

=== "Ausschluss vertrauenswürdiger IPs"

    Sie können bestimmte Clients von DNSBL-Prüfungen ausschließen, indem Sie statische Werte und/oder entfernte Dateien verwenden:

    - `DNSBL_IGNORE_IP`: Fügen Sie durch Leerzeichen getrennte IPs und CIDR-Bereiche hinzu. Beispiel: `192.0.2.10 203.0.113.0/24 2001:db8::/32`.
    - `DNSBL_IGNORE_IP_URLS`: Geben Sie URLs an, deren Inhalte eine IP/CIDR pro Zeile auflisten. Kommentare, die mit `#` oder `;` beginnen, werden ignoriert. Doppelte Einträge werden entfernt.

    Wenn eine eingehende Client-IP mit der Ausnahmeliste übereinstimmt, überspringt BunkerWeb die DNSBL-Abfragen und speichert das Ergebnis als „ok“ für schnellere nachfolgende Anfragen zwischen.

=== "Verwendung von Remote-URLs"

    Der Job `dnsbl-download` lädt und speichert stündlich zu ignorierende IPs:

    - Protokolle: `https://`, `http://` und lokale `file://`-Pfade.
    - Pro-URL-Cache mit Prüfsumme verhindert redundante Downloads (1 Stunde Toleranz).
    - Pro Dienst zusammengeführte Datei: `/var/cache/bunkerweb/dnsbl/<service>/IGNORE_IP.list`.
    - Wird beim Start geladen und mit `DNSBL_IGNORE_IP` zusammengeführt.

    Beispiel, das statische und URL-Quellen kombiniert:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP: "10.0.0.0/8 192.168.0.0/16 2001:db8::/32"
    DNSBL_IGNORE_IP_URLS: "https://example.com/allow-cidrs.txt file:///etc/bunkerweb/dnsbl/ignore.txt"
    ```

=== "Verwendung lokaler Dateien"

    Laden Sie zu ignorierende IPs aus lokalen Dateien unter Verwendung von `file://`-URLs:

    ```yaml
    USE_DNSBL: "yes"
    DNSBL_LIST: "zen.spamhaus.org"
    DNSBL_IGNORE_IP_URLS: "file:///etc/bunkerweb/dnsbl/ignore.txt file:///opt/data/allow-cidrs.txt"
    ```

## Easy Resolve <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/45vX0WJqjxo' title='Easy Resolve' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#easy-resolve-pro).

STREAM-Unterstützung :x:

Provides a simpler way to fix false positives in reports.

## Errors

STREAM-Unterstützung :x:

Das Errors-Plugin bietet eine anpassbare Verwaltung von HTTP-Fehlern, um das Erscheinungsbild der Fehlerantworten für Ihre Benutzer zu definieren. So können Sie klare und konsistente Fehlerseiten anzeigen, die Ihrer Identität entsprechen, anstatt der technischen Standardseiten des Servers.

**So funktioniert's:**

1.  Wenn ein HTTP-Fehler auftritt (z.B. 400, 404, 500), fängt BunkerWeb die Antwort ab.
2.  Anstelle der Standardseite zeigt BunkerWeb eine angepasste und sorgfältig gestaltete Seite an.
3.  Die Fehlerseiten sind konfigurierbar: Sie können für jeden Fehlercode eine HTML-Datei bereitstellen. Die Dateien müssen in dem durch `ROOT_FOLDER` definierten Verzeichnis abgelegt werden (siehe Misc-Plugin).
    - Standardmäßig ist `ROOT_FOLDER` auf `/var/www/html/{server_name}` gesetzt.
    - Im Multisite-Modus hat jede Site ihren eigenen `ROOT_FOLDER`; platzieren Sie die Fehlerseiten im entsprechenden Ordner für jede Site.
4.  Die Standardseiten erklären das Problem klar und schlagen mögliche Maßnahmen vor.

### Verwendung

1.  **Benutzerdefinierte Seiten definieren:** Verwenden Sie `ERRORS`, um HTTP-Codes mit HTML-Dateien (im `ROOT_FOLDER`) zu verknüpfen.
2.  **Ihre Seiten konfigurieren:** Verwenden Sie die Standardseiten von BunkerWeb oder Ihre eigenen Dateien (im passenden `ROOT_FOLDER`).
3.  **Abgefangene Codes definieren:** Wählen Sie mit `INTERCEPTED_ERROR_CODES` die Codes aus, die immer von BunkerWeb verwaltet werden sollen.
4.  **Lassen Sie BunkerWeb den Rest erledigen:** Die Fehlerverwaltung wird automatisch angewendet.

### Parameter

| Parameter                 | Standard                                          | Kontext   | Mehrfach | Beschreibung                                                                                                                       |
| :------------------------ | :------------------------------------------------ | :-------- | :------- | :--------------------------------------------------------------------------------------------------------------------------------- |
| `ERRORS`                  |                                                   | Multisite | Nein     | Benutzerdefinierte Fehlerseiten: Paare `CODE=/pfad/seite.html`.                                                                    |
| `INTERCEPTED_ERROR_CODES` | `400 401 403 404 405 413 429 500 501 502 503 504` | Multisite | Nein     | Abgefangene Codes: Liste der Codes, die mit der Standardseite verwaltet werden, wenn keine benutzerdefinierte Seite definiert ist. |

!!! tip "Seiten-Design"
    Die Standard-Fehlerseiten von BunkerWeb sind informativ, benutzerfreundlich und professionell gestaltet. Sie enthalten:

    - Klare Fehlerbeschreibungen
    - Informationen zu möglichen Ursachen des Fehlers
    - Vorgeschlagene Maßnahmen zur Behebung des Problems
    - Visuelle Hinweise, die erkennen lassen, ob das Problem client- oder serverseitig ist

!!! info "Fehlertypen"
    Fehlercodes werden nach Typ kategorisiert:

    - **4xx-Fehler (Client-seitig):** Ungültige Anfragen, nicht existierende Ressource, fehlende Authentifizierung…
    - **5xx-Fehler (Server-seitig):** Unmöglichkeit, eine gültige Anfrage zu bearbeiten (interner Fehler, vorübergehende Nichtverfügbarkeit…).

### Beispiele

=== "Standardverwaltung"

    ```yaml
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Benutzerdefinierte Seiten"

    ```yaml
    ERRORS: "404=/custom/404.html 500=/custom/500.html"
    INTERCEPTED_ERROR_CODES: "400 401 403 404 405 413 429 500 501 502 503 504"
    ```

=== "Selektive Verwaltung"

    ```yaml
    INTERCEPTED_ERROR_CODES: "404 500"
    ```

### Fehlerantworten von Upstream-APIs beibehalten

Standardmäßig ersetzt BunkerWeb 400-Antworten des Upstreams durch seine eigene Fehlerseite, was JSON-API- oder OIDC-Clients stören kann. Um Upstream-Fehler für einen Dienst durchzureichen, entfernen Sie entweder den Code aus der Liste dieses Dienstes, zum Beispiel `app.example.com_INTERCEPTED_ERROR_CODES=401 403 404 405 413 429 500 501 502 503 504` (behalten Sie die Codes, die weiterhin abgefangen werden sollen), oder setzen Sie `app.example.com_REVERSE_PROXY_INTERCEPT_ERRORS=no`, um jeden Upstream-Fehler durchzureichen. Fehler, die BunkerWeb selbst erzeugt (zum Beispiel eine WAF-Sperre), werden weiterhin von BunkerWeb behandelt.

Um Upstream-Fehler nur für eine Location beizubehalten, legen Sie eine Datei mit dem Inhalt `proxy_intercept_errors off;` an und tragen Sie sie in der Einstellung `REVERSE_PROXY_INCLUDES` dieser Location ein (zum Beispiel `app.example.com_REVERSE_PROXY_INCLUDES=/opt/keep-errors.conf`, mit demselben numerischen Suffix wie `REVERSE_PROXY_HOST` der Location). Die Datei muss in den BunkerWeb-Containern vorhanden sein. Die übrigen Locations des Dienstes fangen Fehler weiterhin ab.

## GeoIP

STREAM-Unterstützung :white_check_mark:

Das GeoIP-Plugin verwaltet die Datenbanken im MaxMind-Format (`.mmdb`), mit denen BunkerWeb das **Land**, die **ASN** und optional die **Stadt** jeder Client-IP ermittelt. Diese Abfragen versorgen das [Country](#country)-Plugin, ASN-Regeln für Black- und Greylists, die Berichte in der [Web-UI](web-ui.md) sowie die Protokollvariablen `$bw_country`, `$bw_asn_number`, `$bw_asn_org` und `$bw_city`.

Standardmäßig ist keine Konfiguration erforderlich: Die Länder- und ASN-Datenbanken stammen aus den kostenlosen [DB-IP Lite](https://db-ip.com/db/lite.php)-Editionen und werden täglich aktualisiert. Die Einstellungen dieses Plugins benötigen Sie nur, wenn Sie einen **anderen Anbieter** verwenden möchten — ein MaxMind-Abonnement oder eine selbst bereitgestellte Datenbank.

**Funktionsweise:**

1. Drei tägliche Jobs aktualisieren die Länder-, ASN- und Städtedatenbanken.
2. Jeder Job wählt seine Quelle nach einer einfachen Priorität: zuerst Ihre eigene Datei, dann MaxMind, dann DB-IP.
3. Die heruntergeladene Datei wird entpackt, geöffnet und darauf geprüft, ob sie dem angeforderten Datenbanktyp entspricht.
4. Unterscheidet sie sich von der zwischengespeicherten Kopie, wird sie gespeichert und an jede BunkerWeb-Instanz verteilt, die sie nach einem Reload übernimmt.
5. Eine fehlgeschlagene Abfrage blockiert niemals eine Anfrage: Das Land wird zu `unknown` und der Datenverkehr normal bedient.

### Quellenpriorität

Es gibt keine Einstellung zur Auswahl einer „Quelle“. Die Priorität ergibt sich einfach daraus, welche Einstellungen Sie ausgefüllt haben:

| Priorität | Verwendet, wenn                             | Quelle                                                     |
| --------- | ------------------------------------------- | ---------------------------------------------------------- |
| 1         | `GEOIP_<KIND>_MMDB` gesetzt ist             | Ihre eigene Datei oder URL                                 |
| 2         | `MAXMIND_LICENSE_KEY` gesetzt ist            | MaxMind (kostenloses GeoLite2 oder Ihr GeoIP2-Abonnement)  |
| 3         | Nichts gesetzt ist                           | DB-IP Lite (Standard)                                      |

Durch das Setzen von `MAXMIND_LICENSE_KEY` wechseln **alle drei** Datenbanken zu MaxMind. Anbieter können nicht pro Datenbank gemischt werden; verwenden Sie `GEOIP_<KIND>_MMDB`, wenn eine bestimmte Datenbank aus einer anderen Quelle stammen soll.

### Konfigurationseinstellungen

| Einstellung              | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                                                                           |
| ------------------------ | -------- | ------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MAXMIND_LICENSE_KEY`    |          | global  | nein     | **MaxMind-Lizenzschlüssel:** Wenn gesetzt, werden die Länder-, ASN- und Städtedatenbanken von MaxMind statt von DB-IP heruntergeladen.                                                  |
| `MAXMIND_ACCOUNT_ID`     |          | global  | nein     | **MaxMind-Konto-ID:** Optional, aber empfohlen; ohne sie wird der veraltete Endpunkt nur mit Schlüssel verwendet, der den Schlüssel in der URL überträgt.                               |
| `GEOIP_CITY`             | `no`     | global  | nein     | **Städtedatenbank:** Lädt die Städtedatenbank herunter. Sie ist wesentlich größer als die anderen (125 MB entpackt) und nicht in den Images enthalten.                                  |
| `GEOIP_COUNTRY_MMDB`     |          | global  | nein     | **Benutzerdefinierte Länderdatenbank:** Absoluter, für den Worker lesbarer Pfad oder `http(s)`-URL. Hat Vorrang vor MaxMind und DB-IP.                                                   |
| `GEOIP_ASN_MMDB`         |          | global  | nein     | **Benutzerdefinierte ASN-Datenbank:** Absoluter, für den Worker lesbarer Pfad oder `http(s)`-URL. Hat Vorrang vor MaxMind und DB-IP.                                                    |
| `GEOIP_CITY_MMDB`        |          | global  | nein     | **Benutzerdefinierte Städtedatenbank:** Absoluter, für den Worker lesbarer Pfad oder `http(s)`-URL. Hat Vorrang vor MaxMind und DB-IP.                                                 |

!!! warning "Die Städtedatenbank ist groß"
    DB-IP City Lite ist ein **59 MB großer Download, der entpackt 125 MB belegt**, gegenüber 7.8 MB für Länder und 9.2 MB für ASN. Anders als diese beiden ist sie **nicht in den Images enthalten**: Bis zum ersten erfolgreichen Download stehen keine Daten zur Verfügung, und ein fehlgeschlagener Download lässt `$bw_city` einfach leer.

    Da Job-Caches in der Datenbank gespeichert und an jede Instanz verteilt werden, hat die Aktivierung konkrete Auswirkungen:

    - Erhöhen Sie bei MariaDB und MySQL `max_allowed_packet` auf mehr als 125 MB, sonst schlägt der Job fehl (Standardwert: 64 MB). Der Job weist in seinen Protokollen ausdrücklich darauf hin.
    - Der Worker hält die Datenbank beim Speichern im Arbeitsspeicher. Erhöhen Sie deshalb `WORKER_MAX_MEMORY_KB` und das Speicherlimit des Worker-Containers entsprechend.
    - Bei jeder Konfigurationsänderung wird der Cache erneut an jede Instanz übertragen. Planen Sie daher Bandbreite und Speicherplatz ein.

    MaxMinds `GeoLite2-City` ist deutlich kleiner, wenn Sie einen Lizenzschlüssel besitzen.

!!! info "MaxMind-Lizenzschlüssel beziehen"
    Erstellen Sie ein kostenloses Konto auf [maxmind.com](https://www.maxmind.com/en/geolite2/signup), generieren Sie anschließend einen Lizenzschlüssel **und** notieren Sie Ihre Konto-ID. Beides wird im Kontoportal angezeigt. GeoLite2 wird zweimal pro Woche aktualisiert, DB-IP Lite dagegen einmal pro Monat.

    Es kann einen Moment dauern, bis ein neu erstellter Schlüssel aktiv ist; bis dahin schlagen Downloads mit `401` fehl.

!!! warning "Konto-ID angeben, nicht nur den Schlüssel"
    Die Konto-ID ist nur aus Gründen der Abwärtskompatibilität optional. Sie wegzulassen ist aus zwei Gründen schlechter:

    - MaxMinds Endpunkt nur mit Schlüssel ist **veraltet** und kann eingestellt werden.
    - Er überträgt Ihren Lizenzschlüssel **in der URL-Abfragezeichenfolge**, wo er in den Zugriffsprotokollen jedes Forward-Proxys auf dem Weg landet. Mit einer Konto-ID werden die Zugangsdaten stattdessen in einem `Authorization`-Header übertragen.

    BunkerWeb entfernt den Schlüssel in beiden Fällen aus seinen eigenen Protokollen, auch aus Download-Fehlermeldungen. Aus Protokollen Dritter kann BunkerWeb ihn jedoch nicht entfernen.

!!! info "Eigene Datenbank verwenden"
    Jede `.mmdb` im MaxMind-Format funktioniert, einschließlich kommerzieller GeoIP2-Editionen und interner Datenbanken, sofern sie die Standardfeldnamen (`country.iso_code`, `autonomous_system_number`, `autonomous_system_organization`, `city.names.en`) verwendet.

    Ein lokaler Pfad muss für den **Worker** lesbar sein, nicht für die BunkerWeb-Instanzen: Der Worker liest ihn einmal und verteilt ihn anschließend. Reine `.mmdb`-, `.mmdb.gz`- und `.tar.gz`-Dateien werden akzeptiert.

    Die Datei wird geöffnet und ihr Typ geprüft, **bevor** sie gespeichert oder versendet wird. Verweist eine Einstellung auf den falschen Datenbanktyp — oder auf etwas, das gar keine Datenbank ist —, führt dies zu einem eindeutigen Fehler, statt unbemerkt keine Ergebnisse zu liefern.

    Verwenden Sie für URLs vorzugsweise `https`. Geolokalisierung beeinflusst Zulassungs- und Sperrentscheidungen; eine während der Übertragung ausgetauschte Datenbank kann Datenverkehr so erscheinen lassen, als käme er aus einem von Ihnen zugelassenen Land.

### Beispielkonfigurationen

=== "Standard (DB-IP)"

    Keine Konfiguration erforderlich. Länder und ASN werden täglich aus DB-IP Lite aktualisiert:

    ```yaml
    # no settings needed
    ```

=== "MaxMind GeoLite2"

    Stellen Sie alle Datenbanken auf MaxMind um:

    ```yaml
    MAXMIND_ACCOUNT_ID: "123456"
    MAXMIND_LICENSE_KEY: "your-license-key"
    ```

=== "Städtedaten hinzufügen"

    Aktivieren Sie die Städtedatenbank zusätzlich zu den Standardquellen:

    ```yaml
    GEOIP_CITY: "yes"
    ```

=== "Eigene Datenbank"

    Verwenden Sie eine im Worker eingebundene kommerzielle Datenbank und behalten Sie DB-IP für die übrigen Daten bei:

    ```yaml
    GEOIP_COUNTRY_MMDB: "/data/geoip/GeoIP2-Country.mmdb"
    ```

=== "Interner Spiegelserver"

    Rufen Sie alle Datenbanken von einem internen HTTP-Spiegelserver ab:

    ```yaml
    GEOIP_COUNTRY_MMDB: "https://mirror.example.com/geoip/country.mmdb"
    GEOIP_ASN_MMDB: "https://mirror.example.com/geoip/asn.mmdb"
    GEOIP_CITY: "yes"
    GEOIP_CITY_MMDB: "https://mirror.example.com/geoip/city.mmdb.gz"
    ```

### Lizenzierung

- **DB-IP Lite**-Datenbanken werden unter der Lizenz [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) veröffentlicht und erfordern eine Namensnennung von DB-IP.com.
- **GeoLite2**-Datenbanken unterliegen MaxMinds Endbenutzer-Lizenzvereinbarung, der Sie beim Erstellen Ihres Schlüssels zustimmen. BunkerWeb verteilt sie niemals weiter: Sie werden mit Ihren eigenen Zugangsdaten heruntergeladen, weshalb keine MaxMind-Datenbank in den Images enthalten ist.

## Greylist

STREAM-Unterstützung :warning:

Das Greylist-Plugin bietet einen flexiblen Sicherheitsansatz, der Besuchern den Zugriff ermöglicht, während wesentliche Sicherheitsfunktionen weiterhin aktiv bleiben.

Im Gegensatz zu traditionellen [Blacklist](#blacklist)/[Whitelist](#whitelist)-Ansätzen, die den Zugriff vollständig blockieren oder erlauben, schafft die Greylist einen Mittelweg, indem sie bestimmten Besuchern den Zugriff gewährt, sie aber dennoch Sicherheitsprüfungen unterzieht.

**So funktioniert es:**

1.  Sie definieren Kriterien für Besucher, die auf die Greylist gesetzt werden sollen (_IP-Adressen, Netzwerke, rDNS, ASN, User-Agent oder URI-Muster_).
2.  Wenn ein Besucher einem dieser Kriterien entspricht, erhält er Zugriff auf Ihre Website, während die anderen Sicherheitsfunktionen aktiv bleiben.
3.  Wenn ein Besucher keinem Greylist-Kriterium entspricht, wird sein Zugriff verweigert.
4.  Greylist-Daten können in regelmäßigen Abständen automatisch aus externen Quellen aktualisiert werden.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Greylist-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Greylist-Funktion ist standardmäßig deaktiviert. Setzen Sie die Einstellung `USE_GREYLIST` auf `yes`, um sie zu aktivieren.
2.  **Greylist-Regeln konfigurieren:** Definieren Sie, welche IPs, Netzwerke, rDNS-Muster, ASNs, User-Agents oder URIs auf die Greylist gesetzt werden sollen.
3.  **Externe Quellen hinzufügen:** Konfigurieren Sie optional URLs zum automatischen Herunterladen und Aktualisieren von Greylist-Daten.
4.  **Zugriff überwachen:** Überprüfen Sie die [Web-Benutzeroberfläche](web-ui.md), um zu sehen, welchen Besuchern der Zugriff gewährt oder verweigert wird.

!!! tip "Verhalten der Zugriffskontrolle"
    Wenn die Greylist-Funktion aktiviert ist, indem die Einstellung `USE_GREYLIST` auf `yes` gesetzt wird:

    1. **Greylist-Besucher:** Erhalten Zugriff, unterliegen aber weiterhin allen Sicherheitsprüfungen.
    2. **Nicht-Greylist-Besucher:** Wird der Zugriff vollständig verweigert.

!!! info "Stream-Modus"
    Im Stream-Modus werden nur IP-, rDNS- und ASN-Prüfungen durchgeführt.

### Konfigurationseinstellungen

**Allgemein**

| Einstellung    | Standard | Kontext   | Mehrfach | Beschreibung                                                             |
| -------------- | -------- | --------- | -------- | ------------------------------------------------------------------------ |
| `USE_GREYLIST` | `no`     | multisite | nein     | **Greylist aktivieren:** Auf `yes` setzen, um Greylisting zu aktivieren. |
| `GREYLIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | nein | **URL-Aktualisierungsintervall:** Mindestalter des Caches vor einem erneuten Download. Akzeptiert Sekunden ohne Einheit oder Zeitsuffixe (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "IP-Adresse"
    **Was dies bewirkt:** Setzt Besucher basierend auf ihrer IP-Adresse oder ihrem Netzwerk auf die Greylist. Diese Besucher erhalten Zugriff, unterliegen aber weiterhin den Sicherheitsprüfungen.

    | Einstellung        | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                            |
    | ------------------ | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_IP`      |          | multisite | nein     | **IP-Greylist:** Liste von IP-Adressen oder Netzwerken (in CIDR-Notation), die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen.      |
    | `GREYLIST_IP_URLS` |          | multisite | nein     | **IP-Greylist-URLs:** Liste von URLs, die IP-Adressen oder Netzwerke enthalten, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen. |
    !!! info "Listenformate"
        URL-Listen können einen Eintrag pro Zeile enthalten (Zeilen, die mit `#` oder `;` beginnen, sind Kommentare; von jeder Zeile wird nur das erste Wort gelesen), CSV, ein JSON-Dokument oder JSON Lines. In IP-Listen trennen Kommas ebenfalls Felder, und JSON-Listen behalten jede Zeichenfolge bei, die eine IP-Adresse oder ein Netzwerk darstellt. Fügen Sie ein Fragment hinzu, um nur einen Teil einer JSON-Liste zu behalten: `#key` behält die Werte unter `key`, `#key=value` behält Objekte, bei denen `key` gleich `value` ist oder `value` enthält, und `&` verbindet die Bedingungen. Beispiel: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Eine URL mit Fragment behält nur die ausgewählten Einträge; ist die Liste kein JSON, bleibt sie leer.


=== "Reverse DNS"
    **Was dies bewirkt:** Setzt Besucher basierend auf ihrem Domainnamen (in umgekehrter Reihenfolge) auf die Greylist. Nützlich, um Besuchern von bestimmten Organisationen oder Netzwerken bedingten Zugriff zu gewähren.

    | Einstellung            | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                       |
    | ---------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_RDNS`        |          | multisite | nein     | **rDNS-Greylist:** Liste von Reverse-DNS-Suffixen, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen.                         |
    | `GREYLIST_RDNS_GLOBAL` | `yes`    | multisite | nein     | **Nur globales rDNS:** Führt rDNS-Greylist-Prüfungen nur für globale IP-Adressen durch, wenn auf `yes` gesetzt.                                    |
    | `GREYLIST_RDNS_URLS`   |          | multisite | nein     | **rDNS-Greylist-URLs:** Liste von URLs, die Reverse-DNS-Suffixe enthalten, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen. |

    !!! info "Forward-bestätigtes Reverse DNS (FCrDNS)"
        `GREYLIST_RDNS`-Suffixe werden forward-bestätigt: Der übereinstimmende PTR-Hostname wird zu einer IP zurückaufgelöst, und die Greylist-Freigabe gilt nur, wenn dieser mit der Client-IP übereinstimmt. Ein PTR, der nicht forward-bestätigt werden kann, wird als möglicher Spoofing-Versuch behandelt, und der Zugriff wird nicht gewährt. Dies verhindert, dass ein Angreifer, der seinen eigenen PTR-Eintrag kontrolliert, diesen auf ein auf die Greylist gesetztes Suffix setzt, um Zugriff zu erlangen.

=== "ASN"
    **Was dies bewirkt:** Setzt Besucher von bestimmten Netzwerkanbietern mithilfe von Autonomen Systemnummern auf die Greylist. ASNs identifizieren, zu welchem Anbieter oder welcher Organisation eine IP gehört.

    | Einstellung         | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                       |
    | ------------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_ASN`      |          | multisite | nein     | **ASN-Greylist:** Liste von Autonomen Systemnummern, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen.       |
    | `GREYLIST_ASN_URLS` |          | multisite | nein     | **ASN-Greylist-URLs:** Liste von URLs, die ASNs enthalten, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen. |

=== "User-Agent"
    **Was dies bewirkt:** Setzt Besucher basierend auf dem Browser oder Tool, das sie angeben zu verwenden, auf die Greylist. Dies ermöglicht kontrollierten Zugriff für bestimmte Tools, während die Sicherheitsprüfungen aufrechterhalten werden.

    | Einstellung                | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                |
    | -------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_USER_AGENT`      |          | multisite | nein     | **User-Agent-Greylist:** Liste von User-Agent-Mustern (PCRE-Regex), die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen. |
    | `GREYLIST_USER_AGENT_URLS` |          | multisite | nein     | **User-Agent-Greylist-URLs:** Liste von URLs, die User-Agent-Muster enthalten, die auf die Greylist gesetzt werden sollen.                  |

=== "URI"
    **Was dies bewirkt:** Setzt Anfragen an bestimmte URLs auf Ihrer Website auf die Greylist. Dies ermöglicht bedingten Zugriff auf bestimmte Endpunkte, während die Sicherheitsprüfungen aufrechterhalten werden.

    | Einstellung         | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                             |
    | ------------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_URI`      |          | multisite | nein     | **URI-Greylist:** Liste von URI-Mustern (PCRE-Regex), die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen.            |
    | `GREYLIST_URI_URLS` |          | multisite | nein     | **URI-Greylist-URLs:** Liste von URLs, die URI-Muster enthalten, die auf die Greylist gesetzt werden sollen, getrennt durch Leerzeichen. |

=== "Zusammengesetzte Regeln (AND)"
    **Funktion:** Mehrere Kriterien müssen *gleichzeitig* zutreffen. Die flachen Listen sind mit
    OR verknüpft: Schon ein Treffer genügt. Eine Regel ist ein AND: Nur Besucher, auf die alle
    Terme zutreffen, werden auf die Greylist gesetzt.

    | Einstellung | Standard | Kontext | Mehrfach | Beschreibung |
    | ----------- | -------- | ------- | -------- | ------------ |
    | `GREYLIST_RULE` | | multisite | ja | **Greylist-Regel:** Mit ` AND ` verknüpfte Terme; alle müssen zutreffen. |

    Eine Regel besteht aus Termen, getrennt durch das wörtliche ` AND `: Großbuchstaben mit
    genau einem Leerzeichen auf jeder Seite. Jeder Term muss zutreffen:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` ist ein Alias für `ua`. `<value>` kann ein Ressourcengruppen-Token wie `@office`
    sein, das anhand des Termtyps aufgelöst wird. Verwenden Sie die üblichen numerischen Suffixe:
    `GREYLIST_RULE_1`, `GREYLIST_RULE_2` und so weiter.

    ```yaml
    USE_GREYLIST: "yes"
    # Partner-Crawler nur aus dessen eigenem Netz
    GREYLIST_RULE_1: "ip:203.0.113.0/24 AND ua:^PartnerCrawler"
    # Alles aus einer ASN außer deren Scannern
    GREYLIST_RULE_2: "asn:12345 AND NOT ua:(?:nmap|masscan)"
    # Land und Pfad mit einer Ressourcengruppe für die Länder
    GREYLIST_RULE_3: "country:@internal-markets AND uri:^/api/v1/"
    ```

    !!! warning "OR zwischen Regeln, AND innerhalb einer Regel"
        **Regeln sind mit OR verknüpft**, untereinander und mit den flachen Listen: Ein Besucher,
        auf den `GREYLIST_IP` oder eine einzelne Regel zutrifft, wird auf die Greylist gesetzt.
        **Terme innerhalb einer Regel sind mit AND verknüpft**: Die Regel trifft nur zu, wenn
        alle ihre Terme zutreffen. Zwei Kriterien als zwei Regeln ergeben OR; dieselben Kriterien
        als zwei Terme einer Regel ergeben AND.

    !!! info "Grenzen"
        * Kann die Anfrage die benötigte Information nicht liefern, ist ein Term **unbekannt**.
          Eine Regel mit unbekanntem Term trifft nie zu, auch nicht durch `NOT`. Im Stream-Modus
          sind `ua:` und `uri:` immer unbekannt, `ua:` auch bei fehlendem `User-Agent`-Header.
          Fehlgeschlagene Abfragen (fehlende GeoIP-Datenbank, Resolver-Fehler) sind ebenfalls
          unbekannt. Eine private Client-IP ist dagegen **nicht** unbekannt: Sie hat definitiv
          keine ASN und gehört zum Land `local`; `NOT asn:…` kann daher berechtigt zutreffen.
        * Eine Regel mit `ua:` oder `uri:` kann im Stream-Dienst folglich nie treffen. Sie wird
          nicht abgelehnt, weil dieselbe Dienstkonfiguration auch HTTP bedienen kann; beim Laden
          erscheint jedoch eine Warnung mit ihrem Namen. Sie bleibt nicht unbemerkt wirkungslos.
        * Regeln ausschließlich aus `NOT`-Termen sind gültig, treffen jedoch auf fast jede Anfrage
          zu. Auch dafür wird eine Warnung ausgegeben.
        * Es gibt keine Escape-Syntax. Wegen des Trenners ` AND ` darf ein `ua:`- oder `uri:`-Regex
          kein „ and “ in beliebiger Groß-/Kleinschreibung enthalten. Solche Regeln werden beim
          Speichern abgelehnt.
        * Ein `rdns:`-Term wird wie `GREYLIST_RDNS` vorwärtsbestätigt: Der passende PTR-Hostname
          wird zurück aufgelöst; nur wenn er zur Client-IP führt, ist der Term wahr.

=== "Header"
    **Was dies bewirkt:** Setzt Anfragen mit einem bestimmten Request-Header auf die Greylist, geprüft über den Namen und optional über eine PCRE-Regex auf den Wert.

    | Einstellung             | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                            |
    | ----------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `GREYLIST_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, auf die Greylist zu setzen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`. |
    | `GREYLIST_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                     |

    !!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
        Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

!!! info "Unterstützung von URL-Formaten"
    Alle `*_URLS`-Einstellungen unterstützen HTTP/HTTPS-URLs sowie lokale Dateipfade mit dem Präfix `file:///`. Die Basisauthentifizierung wird im Format `http://user:pass@url` unterstützt.

!!! tip "Regelmäßige Aktualisierungen"
    Der Job läuft stündlich. `GREYLIST_URLS_REFRESH_INTERVAL` legt das Mindestalter einer zwischengespeicherten URL vor einem erneuten Download fest (Standard: `1h`). Verwenden Sie `24h` für Anbieter, die höchstens einen Download pro Tag erlauben, oder `0` für einen Download bei jedem Joblauf. Bei frischen Caches oder fehlgeschlagenen Downloads bleiben die letzten gültigen Einträge erhalten. Innerhalb dieses Plugins teilen sich Dienste die URL-Caches: Das kürzeste Intervall kann einen Download auslösen. Verwenden Sie daher für eine URL mit Anbieterlimit bei allen Diensten dasselbe Intervall.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration, die Greylisting auf das interne Netzwerk eines Unternehmens und einen Crawler anwendet:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP: "192.168.1.0/24 10.0.0.0/8"
    GREYLIST_USER_AGENT: "(?:\b)CompanyCrawler(?:\b)"
    ```

=== "Erweiterte Konfiguration"

    Eine umfassendere Konfiguration mit mehreren Greylist-Kriterien:

    ```yaml
    USE_GREYLIST: "yes"

    # Unternehmensressourcen und genehmigte Crawler
    GREYLIST_IP: "192.168.1.0/24 203.0.113.0/24"
    GREYLIST_RDNS: ".company.com .partner-company.org"
    GREYLIST_ASN: "12345 67890"  # ASNs von Unternehmen und Partnern
    GREYLIST_USER_AGENT: "(?:\b)GoodBot(?:\b) (?:\b)PartnerCrawler(?:\b)"
    GREYLIST_URI: "^/api/v1/"

    # Externe vertrauenswürdige Quellen
    GREYLIST_IP_URLS: "https://example.com/trusted-networks.txt"
    GREYLIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Verwendung lokaler Dateien"

    Konfiguration mit lokalen Dateien für Greylists:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_IP_URLS: "file:///path/to/ip-greylist.txt"
    GREYLIST_RDNS_URLS: "file:///path/to/rdns-greylist.txt"
    GREYLIST_ASN_URLS: "file:///path/to/asn-greylist.txt"
    GREYLIST_USER_AGENT_URLS: "file:///path/to/user-agent-greylist.txt"
    GREYLIST_URI_URLS: "file:///path/to/uri-greylist.txt"
    ```

=== "Selektiver API-Zugriff"

    Eine Konfiguration, die den Zugriff auf bestimmte API-Endpunkte erlaubt:

    ```yaml
    USE_GREYLIST: "yes"
    GREYLIST_URI: "^/api/v1/public/ ^/api/v1/status"
    GREYLIST_IP: "203.0.113.0/24"  # Externes Partnernetzwerk
    ```

### Arbeiten mit lokalen Listendateien

Die `*_URLS`-Einstellungen der Whitelist-, Greylist- und Blacklist-Plugins verwenden denselben Downloader. Wenn Sie eine `file:///`-URL angeben:

- Der Pfad wird innerhalb des **Scheduler**-Containers aufgelöst (bei Docker-Bereitstellungen in der Regel `bunkerweb-scheduler`). Binden Sie die Dateien dort ein und stellen Sie sicher, dass der Scheduler-Benutzer Lesezugriff hat.
- Jede Datei ist eine UTF-8-codierte Textdatei mit einem Eintrag pro Zeile. Leere Zeilen werden ignoriert und Kommentarzeilen müssen mit `#` oder `;` beginnen. `//`-Kommentare werden nicht unterstützt.
- Erwartete Werte je Listentyp:
  - **IP-Listen** akzeptieren IPv4/IPv6-Adressen oder CIDR-Netzwerke (z. B. `192.0.2.10` oder `2001:db8::/48`).
  - **rDNS-Listen** erwarten ein Suffix ohne Leerzeichen (z. B. `.search.msn.com`). Werte werden automatisch in Kleinbuchstaben umgewandelt.
  - **ASN-Listen** können nur die Nummer (`32934`) oder die mit `AS` vorangestellte Nummer (`AS15169`) enthalten.
  - **User-Agent-Listen** werden als PCRE-Muster behandelt und die vollständige Zeile bleibt erhalten (einschließlich Leerzeichen). Schreiben Sie Kommentare in eine eigene Zeile, damit sie nicht als Muster interpretiert werden.
  - **URI-Listen** müssen mit `/` beginnen und dürfen PCRE-Tokens wie `^` oder `$` verwenden.

Beispieldateien im erwarteten Format:

```text
# /etc/bunkerweb/lists/ip-greylist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-greylist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## gRPC

STREAM-Unterstützung :x:

Das gRPC-Plugin ermöglicht BunkerWeb, gRPC-Dienste über HTTP/2 mit `grpc_pass` zu proxien. Es ist für Multisite-Setups konzipiert, bei denen jeder virtuelle Host einen oder mehrere gRPC-Backends unter bestimmten Pfaden bereitstellen kann.

!!! example "Experimentelle Funktion"
    Diese Funktion ist noch nicht produktionsreif. Testen Sie sie gerne und melden Sie uns Fehler über [Issues](https://github.com/bunkerity/bunkerweb/issues) im GitHub-Repository.

**Funktionsweise:**

1. Ein Client sendet eine HTTP/2-Anfrage an BunkerWeb.
2. Das gRPC-Plugin gleicht eine konfigurierte `location` (`GRPC_URL`) ab und leitet die Anfrage mit `grpc_pass` an das konfigurierte Upstream (`GRPC_HOST`) weiter.
3. BunkerWeb fügt Forwarding-Header hinzu und wendet Timeout-/Retry-Einstellungen für Upstreams an.
4. Der gRPC-Upstream antwortet und BunkerWeb leitet die Antwort an den Client zurück.

### Verwendung

1. **Funktion aktivieren:** Setzen Sie `USE_GRPC` auf `yes`.
2. **Upstream(s) konfigurieren:** Setzen Sie mindestens `GRPC_HOST` (optional zusätzlich `GRPC_HOST_2`, `GRPC_HOST_3`, ...).
3. **Pfad(e) zuordnen:** Setzen Sie `GRPC_URL` pro Upstream (bei mehreren Einträgen mit passenden Suffixen).
4. **Verhalten abstimmen:** Konfigurieren Sie bei Bedarf Timeouts, Retries, Header und TLS-SNI-Optionen.

!!! info "Eine Backend-Adresse ohne Neuladen ändern"
    Wird nur die Adresse oder der Port in `GRPC_HOST` geändert, kann dies [ohne Neuladen von NGINX wirksam werden](concepts.md#applying-a-change). Das gilt nicht für einen Wert, der eine NGINX-Variable oder einen Backslash enthält. Zwischengespeicherte DNS-Antworten bleiben bis zu ihrem Ablauf gültig. Eine Anfrage, die NGINX während der Änderung intern weiterleitet, kann das neue Backend erreichen. Änderungen an Schema, Pfad, einem Upstream-Pool oder TLS-Einstellungen laden weiterhin neu, wenn sie die erzeugte Konfiguration ändern.

!!! tip "Wiederverwendbare Pools von gRPC-Backends"
    Ein `GRPC_HOST` zeigt auf ein einzelnes Backend. Um über mehrere Backends zu verteilen oder dieselben Backends zwischen Diensten zu teilen, deklarieren Sie einen **gRPC-Upstream-Pool** auf der Seite **Upstreams** (oder über die `/upstreams`-API) und hängen ihn an einen Dienst mit einem Pfad an — BunkerWeb schreibt dann `grpc://<pool>` in den passenden `GRPC_HOST` für Sie. Beachten Sie, dass gRPC- und Reverse-Proxy-`location` sich auf einem Dienst einen Pfad-Namensraum teilen: derselbe Pfad kann nicht zweimal belegt werden, gleich welches Plugin ihn bedient. Siehe den Abschnitt *Wiederverwendbare Upstreams* in der Reverse-Proxy-Dokumentation.

!!! tip "Gegenseitiges TLS mit dem gRPC-Backend"
    gRPC hat eine eigene Upstream-Identität, unabhängig vom Reverse Proxy. Verwenden Sie für TLS-Upstreams `grpcs://` und konfigurieren Sie bei Bedarf `GRPC_SSL_SNI` und `GRPC_SSL_SNI_NAME`. Um das Upstream-Zertifikat zu überprüfen, setzen Sie `GRPC_SSL_VERIFY=yes` und stellen Sie ein PEM-CA-Bundle über `GRPC_SSL_TRUSTED_CERTIFICATE` oder `_DATA` bereit, wobei `_PRIORITY` (`file` oder `data`) die Quelle wählt. `GRPC_SSL_VERIFY_DEPTH` ist standardmäßig `1`. Es wird kein CA-Bundle automatisch ausgewählt: ohne zwischengespeicherte CA deaktiviert die generierte Konfiguration die Überprüfung und enthält einen Kommentar zur Konfiguration. Eine CRL ist optional (`GRPC_SSL_CRL` oder `_DATA`) und wird nur angewendet, wenn Überprüfung und eine zwischengespeicherte CA vorhanden sind. `GRPC_SSL_PROTOCOLS` und `GRPC_SSL_CIPHERS` belassen die NGINX-Standardwerte, wenn sie leer sind.

    Für gegenseitiges TLS setzen Sie `GRPC_SSL_CLIENT_CERT` und `GRPC_SSL_CLIENT_KEY` oder deren `_DATA`-Varianten; `GRPC_SSL_CLIENT_CERT_PRIORITY` wählt Dateipfade oder Daten für das Paar. Beide Hälften müssen gültig sein und zusammenpassen — BunkerWeb prüft, ob das Client-Zertifikat des Upstreams zu seinem Schlüssel passt; vorübergehende Lesefehler bei Dateien behalten das zwischengespeicherte TLS-Material und melden einen Job-Fehler, während gelöschte Einstellungen oder ungültiges Material den betroffenen Cache entfernen. Diese Identität gehört zu gRPC; Reverse Proxy und Stream verwenden unabhängig davon `REVERSE_PROXY_SSL_CLIENT_*`. Der gemeinsame `trusted-cert`-Job speichert die gRPC-CA, CRL und das Client-Paar im Reverseproxy-Cache-Verzeichnis zwischen und löst bei Materialänderungen eine Neugenerierung der Konfiguration aus. Es gibt keinen separaten gRPC-Zertifikatsjob. TLS-Einstellungen gelten für den gesamten Dienst einschließlich angehängter Upstream-Pools; sie sind keine Location-spezifischen Einstellungen. Siehe *Gegenseitiges TLS mit dem Upstream* in der Reverse-Proxy-Dokumentation.

### Konfigurationseinstellungen

| Setting                                 | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                              |
| ---------------------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_GRPC`                              | `no`     | multisite | nein     | **gRPC aktivieren:** Auf `yes` setzen, um gRPC-Proxying zu aktivieren.                                                                     |
| `GRPC_HOST`                             |          | multisite | ja       | **gRPC-Upstream:** Wert für `grpc_pass` (z. B. `grpc://service:50051` oder `grpcs://...`).                                                 |
| `GRPC_URL`                              | `/`      | multisite | ja       | **Location-URL:** Pfad, der an das gRPC-Upstream weitergeleitet wird. Ein Wert, der mit `^` beginnt oder mit `$` endet, wird als Regex-Location behandelt. Optional kann ein Präfix `~`, `~*`, `=` oder `^~` gefolgt von einem Leerzeichen den nginx-Location-Modifikator explizit setzen; an anderer Stelle im Wert sind keine Leerzeichen, `;`, `{` oder `}` erlaubt. |
| `GRPC_CUSTOM_HOST`                      |          | multisite | nein     | **Eigener Host-Header:** Überschreibt den an das Upstream gesendeten `Host`-Header.                                                        |
| `GRPC_HEADERS`                          |          | multisite | ja       | **Upstream-Header:** Semikolon-getrennte `grpc_set_header`-Werte; passende generierte Header werden ohne Berücksichtigung der Groß-/Kleinschreibung ersetzt. |
| `GRPC_HIDE_HEADERS`                     |          | multisite | ja       | **Versteckte Antwort-Header:** Leerzeichen-getrennte Liste von `grpc_hide_header`-Werten.                                                  |
| `GRPC_HEADERS_CLIENT`                   |          | multisite | ja       | **Client-Antwort-Header:** Semikolon-getrennte Liste von `add_header`-Werten, die an den Client gesendet werden.                           |
| `GRPC_PASS_HEADERS`                     |          | multisite | ja       | **Durchgereichte Antwort-Header:** Leerzeichen-getrennte Liste von `grpc_pass_header`-Werten, um standardmäßig versteckte Header weiterzugeben. |
| `GRPC_IGNORE_HEADERS`                   |          | multisite | ja       | **Ignorierte Antwort-Header:** Leerzeichen-getrennte Liste von `grpc_ignore_headers`-Werten, damit NGINX sie nicht verarbeitet.             |
| `GRPC_UNDERSCORES_IN_HEADERS`           | `no`     | multisite | nein     | **Unterstriche in Headern erlauben:** Aktiviert/deaktiviert `underscores_in_headers`. Serverweit mit den Plugins Reverse Proxy und misc geteilt: aktiviert ein Dienst sie für eine Location, gilt sie für den gesamten Dienst. |
| `GRPC_INTERCEPT_ERRORS`                 | `yes`    | multisite | nein     | **Fehler abfangen:** Aktiviert/deaktiviert `grpc_intercept_errors`.                                                                        |
| `GRPC_BUFFER_SIZE`                      |          | multisite | ja       | **Puffergröße:** Wert für `grpc_buffer_size` (Puffer zum Lesen der Upstream-Antwort).                                                      |
| `GRPC_CONNECT_TIMEOUT`                  | `60s`    | multisite | ja       | **Connect-Timeout:** Timeout für den Verbindungsaufbau zum Upstream.                                                                       |
| `GRPC_READ_TIMEOUT`                     | `60s`    | multisite | ja       | **Read-Timeout:** Timeout für das Lesen vom Upstream.                                                                                      |
| `GRPC_SEND_TIMEOUT`                     | `60s`    | multisite | ja       | **Send-Timeout:** Timeout für das Senden an das Upstream.                                                                                  |
| `GRPC_SOCKET_KEEPALIVE`                 | `off`    | multisite | ja       | **Socket Keepalive:** Aktiviert/deaktiviert Keepalive auf Upstream-Sockets.                                                                |
| `GRPC_SSL_SNI`                          | `no`     | multisite | nein     | **SSL SNI:** Aktiviert/deaktiviert SNI für TLS-Upstreams.                                                                                  |
| `GRPC_SSL_SNI_NAME`                     |          | multisite | nein     | **SSL-SNI-Name:** SNI-Name, der gesendet wird, wenn `GRPC_SSL_SNI=yes`.                                                                    |
| `GRPC_SSL_VERIFY`                       | `no`     | multisite | nein     | **SSL-Überprüfung:** Aktiviert/deaktiviert die Überprüfung des gRPC-Upstream-Zertifikats.                                                  |
| `GRPC_SSL_TRUSTED_CERTIFICATE_PRIORITY` | `file`   | multisite | nein     | **Priorität des vertrauenswürdigen Zertifikats:** Quelle des CA-Bundles, `file` oder `data`.                                               |
| `GRPC_SSL_TRUSTED_CERTIFICATE`          |          | multisite | nein     | **Pfad des vertrauenswürdigen Zertifikats:** Pfad zu einem PEM-CA-Bundle, lesbar für den Scheduler (Priorität `file`).                     |
| `GRPC_SSL_TRUSTED_CERTIFICATE_DATA`     |          | multisite | nein     | **Daten des vertrauenswürdigen Zertifikats:** CA-Bundle als Base64 oder Klartext-PEM (Priorität `data`).                                   |
| `GRPC_SSL_VERIFY_DEPTH`                 | `1`      | multisite | nein     | **SSL-Überprüfungstiefe:** Prüftiefe in der Upstream-Zertifikatskette.                                                                     |
| `GRPC_SSL_CLIENT_CERT_PRIORITY`         | `file`   | multisite | nein     | **Priorität des Client-Zertifikats:** Quelle von Client-Zertifikat und -Schlüssel, `file` oder `data`.                                     |
| `GRPC_SSL_CLIENT_CERT`                  |          | multisite | nein     | **Pfad des Client-Zertifikats:** PEM-Client-Zertifikat, das dem Upstream für gegenseitiges TLS präsentiert wird (Priorität `file`).        |
| `GRPC_SSL_CLIENT_CERT_DATA`             |          | multisite | nein     | **Daten des Client-Zertifikats:** Client-Zertifikat als Base64 oder Klartext-PEM (Priorität `data`).                                       |
| `GRPC_SSL_CLIENT_KEY`                   |          | multisite | nein     | **Pfad des Client-Schlüssels:** PEM-Privatschlüssel, der zum Client-Zertifikat passt (Priorität `file`). Er darf nicht verschlüsselt sein. |
| `GRPC_SSL_CLIENT_KEY_DATA`              |          | multisite | nein     | **Daten des Client-Schlüssels:** Privater Client-Schlüssel als Base64 oder Klartext-PEM (Priorität `data`).                                |
| `GRPC_SSL_CRL`                          |          | multisite | nein     | **CRL-Pfad:** PEM-Sperrliste, die bei der Überprüfung des Upstreams angewendet wird; wird nur angewendet, wenn `GRPC_SSL_VERIFY=yes` ist. Hat Vorrang vor der CRL-Daten-Einstellung; ein gesetzter, aber fehlender Pfad ist ein Fehler, die Daten-Einstellung wird nicht als Fallback verwendet. |
| `GRPC_SSL_CRL_DATA`                     |          | multisite | nein     | **CRL-Daten:** Sperrliste als Base64 oder Klartext-PEM. Wird nur verwendet, wenn der CRL-Pfad leer ist.                                    |
| `GRPC_SSL_PROTOCOLS`                    |          | multisite | nein     | **Upstream-SSL-Protokolle:** Dem Upstream angebotene TLS-Versionen. Leer belässt den NGINX-Standard.                                       |
| `GRPC_SSL_CIPHERS`                      |          | multisite | nein     | **Upstream-SSL-Ciphers:** Dem Upstream angebotene Cipher-Suite-Zeichenkette. Leer belässt den NGINX-Standard.                              |
| `GRPC_NEXT_UPSTREAM`                    |          | multisite | ja       | **Next-Upstream-Bedingungen:** Wert für `grpc_next_upstream`.                                                                              |
| `GRPC_NEXT_UPSTREAM_TIMEOUT`            |          | multisite | ja       | **Next-Upstream-Timeout:** Wert für `grpc_next_upstream_timeout`.                                                                          |
| `GRPC_NEXT_UPSTREAM_TRIES`              |          | multisite | ja       | **Next-Upstream-Versuche:** Wert für `grpc_next_upstream_tries`.                                                                           |
| `GRPC_AUTH_REQUEST`                     |          | multisite | ja       | **Auth Request:** Wert für `auth_request`, um über einen externen Provider zu authentifizieren.                                            |
| `GRPC_AUTH_REQUEST_SIGNIN_URL`          |          | multisite | ja       | **Auth-Request-Signin-URL:** Weiterleitungsziel, wenn der Auth Request 401 zurückgibt. Fragmente (`#`) werden unterstützt.                 |
| `GRPC_AUTH_REQUEST_SET`                 |          | multisite | ja       | **Auth Request Set:** Semikolon-getrennte Liste von `auth_request_set`-Werten.                                                             |
| `GRPC_INCLUDES`                         |          | multisite | ja       | **Zusätzliche Includes:** Leerzeichen-getrennte Include-Dateien innerhalb des gRPC-`location`-Blocks.                                      |
| `GRPC_MAX_CLIENT_SIZE`                  |          | multisite | ja       | **Maximale Body-Größe:** Wert für `client_max_body_size` in dieser Location (`0` für unbegrenzt). Fällt auf die dienstweite `MAX_CLIENT_SIZE` zurück. |

`GRPC_HOST`, `GRPC_URL`, `GRPC_HEADERS`, `GRPC_HIDE_HEADERS`, `GRPC_HEADERS_CLIENT`, `GRPC_PASS_HEADERS`, `GRPC_IGNORE_HEADERS`, `GRPC_BUFFER_SIZE`, `GRPC_CONNECT_TIMEOUT`, `GRPC_READ_TIMEOUT`, `GRPC_SEND_TIMEOUT`, `GRPC_SOCKET_KEEPALIVE`, `GRPC_NEXT_UPSTREAM{,_TIMEOUT,_TRIES}`, `GRPC_AUTH_REQUEST{,_SIGNIN_URL,_SET}`, `GRPC_INCLUDES` und `GRPC_MAX_CLIENT_SIZE` unterstützen numerische Suffixe für mehrere Upstreams/Locations (`GRPC_HOST_2`, `GRPC_URL_2`, ...). `GRPC_HEADERS_CLIENT` folgt der NGINX-`add_header`-Semantik (bei Bedarf `always` anhängen). Auth-Signin-URLs unterstützen weiterhin Fragmente (`#`). ModSecurity bleibt in gRPC-Locations deaktiviert.

!!! warning "ModSecurity in gRPC-Location-Blöcken"
    ModSecurity wird aktuell in den von diesem Plugin generierten gRPC-`location`-Blöcken automatisch deaktiviert, da ModSecurity gRPC-Verkehrsmuster nicht zuverlässig unterstützt.

!!! warning "Lang laufende Streams und Core-Timeouts"
    Lang laufende oder Streaming-RPCs benötigen eventuell längere Werte für `CLIENT_BODY_TIMEOUT` und `CLIENT_HEADER_TIMEOUT`. Setzen Sie sie für den gRPC-Service in den Einstellungen des General-Plugins; halten Sie das globale `CLIENT_HEADER_TIMEOUT` kurz, um TLS-Handshakes und die Lebensdauer alter Worker nach einem Reload zu begrenzen.

!!! tip "Mehrere gRPC-Backends"
    Nutzen Sie suffixierte Einstellungen für mehrere Routen:
    - `GRPC_HOST`, `GRPC_URL`
    - `GRPC_HOST_2`, `GRPC_URL_2`
    - `GRPC_HOST_3`, `GRPC_URL_3`

### Beispielkonfigurationen

=== "Grundlegender gRPC-Proxy"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_CONNECT_TIMEOUT: "10s"
    GRPC_READ_TIMEOUT: "300s"
    GRPC_SEND_TIMEOUT: "300s"
    ```

=== "TLS-Upstream (grpcs + SNI)"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpcs://internal-grpc.example.net:443"
    GRPC_URL: "/"
    GRPC_SSL_SNI: "yes"
    GRPC_SSL_SNI_NAME: "internal-grpc.example.net"
    ```

=== "Mehrere Pfade / Backends"

    ```yaml
    USE_GRPC: "yes"

    GRPC_HOST: "grpc://user-service:50051"
    GRPC_URL: "/users.UserService/"

    GRPC_HOST_2: "grpc://billing-service:50052"
    GRPC_URL_2: "/billing.BillingService/"

    GRPC_HOST_3: "grpc://inventory-service:50053"
    GRPC_URL_3: "/inventory.InventoryService/"
    ```

=== "Header und Retry-Richtlinie"

    ```yaml
    USE_GRPC: "yes"
    GRPC_HOST: "grpc://grpcbin:9000"
    GRPC_URL: "/"
    GRPC_HEADERS: "x-request-source bunkerweb;x-env production"
    GRPC_NEXT_UPSTREAM: "error timeout http_502"
    GRPC_NEXT_UPSTREAM_TIMEOUT: "15s"
    GRPC_NEXT_UPSTREAM_TRIES: "3"
    ```

## Gzip

STREAM-Unterstützung :x:

Der GZIP-Plugin komprimiert HTTP-Antworten mit dem GZIP-Algorithmus, um die Bandbreite zu reduzieren und das Laden von Seiten zu beschleunigen.

### Funktionsweise

1. BunkerWeb erkennt, ob der Client GZIP unterstützt.
2. Falls ja, wird die Antwort auf dem konfigurierten Niveau komprimiert.
3. Die Header zeigen die Verwendung von GZIP an.
4. Der Browser dekomprimiert vor der Anzeige.
5. Bandbreite und Ladezeiten werden reduziert, wodurch sich die Gesamtleistung der Website verbessert.

### Verwendung

1. Aktivieren: Setzen Sie den Parameter `USE_GZIP` auf `yes` (standardmäßig deaktiviert).
2. MIME-Typen: `GZIP_TYPES` definieren.
3. Mindestgröße: `GZIP_MIN_LENGTH`, um sehr kleine Dateien zu vermeiden.
4. Kompressionsstufe: `GZIP_COMP_LEVEL` (1–9).
5. Proxied-Inhalt: `GZIP_PROXIED` anpassen.

### Parameter

| Parameter         | Standard                                                                                                                                                                                                                                                                                                                                                                                                                         | Kontext   | Mehrfach | Beschreibung                                                                                 |
| ----------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------- |
| `USE_GZIP`        | `no`                                                                                                                                                                                                                                                                                                                                                                                                                             | Multisite | nein     | Aktiviert die GZIP-Kompression.                                                              |
| `GZIP_TYPES`      | `application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml` | Multisite | nein     | Komprimierte MIME-Typen.                                                                     |
| `GZIP_MIN_LENGTH` | `1000`                                                                                                                                                                                                                                                                                                                                                                                                                           | Multisite | nein     | Mindestgröße (Bytes) für die Anwendung der Kompression.                                      |
| `GZIP_COMP_LEVEL` | `5`                                                                                                                                                                                                                                                                                                                                                                                                                              | Multisite | nein     | Stufe 1–9: höher = bessere Kompression, aber mehr CPU.                                       |
| `GZIP_PROXIED`    | `no-cache no-store private expired auth`                                                                                                                                                                                                                                                                                                                                                                                         | Multisite | nein     | Gibt an, welche proxied-Inhalte basierend auf den Antwort-Headern komprimiert werden sollen. |

!!! tip "Kompressionsstufe"
    `5` ist ein guter Kompromiss. Statisch/CPU verfügbar: 7–9. Dynamisch/CPU begrenzt: 1–3.

!!! info "Browser-Unterstützung"
    GZIP wird von allen modernen Browsern unterstützt und ist seit vielen Jahren die Standardmethode für die Komprimierung von HTTP-Antworten, was eine sehr gute Kompatibilität über Geräte und Browser hinweg sicherstellt.

!!! warning "Komprimierung vs. CPU-Nutzung"
    GZIP-Komprimierung reduziert Bandbreite und Ladezeiten, höhere Komprimierungsstufen verbrauchen jedoch mehr CPU-Ressourcen. Für stark frequentierte Websites sollten Sie das richtige Gleichgewicht zwischen Komprimierungseffizienz und Serverleistung finden.

### Beispiele

=== "Standard"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json application/xml text/css text/html text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "5"
    ```

=== "Maximale Kompression"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/atom+xml application/javascript application/json application/rss+xml application/vnd.ms-fontobject application/x-font-opentype application/x-font-truetype application/x-font-ttf application/x-javascript application/xhtml+xml application/xml font/eot font/opentype font/otf font/truetype image/svg+xml image/vnd.microsoft.icon image/x-icon image/x-win-bitmap text/css text/javascript text/plain text/xml"
    GZIP_MIN_LENGTH: "500"
    GZIP_COMP_LEVEL: "9"
    GZIP_PROXIED: "any"
    ```

=== "Ausgewogene Leistung"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript text/plain"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "3"
    GZIP_PROXIED: "no-cache no-store private expired"
    ```

=== "Proxied-Inhalt"

    ```yaml
    USE_GZIP: "yes"
    GZIP_TYPES: "application/javascript application/json text/css text/html text/javascript"
    GZIP_MIN_LENGTH: "1000"
    GZIP_COMP_LEVEL: "4"
    GZIP_PROXIED: "any"
    ```

## Headers

STREAM-Unterstützung :x:

HTTP-Header spielen eine entscheidende Rolle bei der Sicherheit. Das Headers-Plugin bietet eine robuste Verwaltung von Standard- und benutzerdefinierten HTTP-Headern und verbessert so Sicherheit und Funktionalität. Es wendet dynamisch Sicherheitsmaßnahmen an, wie [HSTS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security), [CSP](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy) (einschließlich eines reinen Berichtsmodus) und die Injektion benutzerdefinierter Header, während es gleichzeitig Informationslecks verhindert.

**Wie es funktioniert**

1.  Wenn ein Client Inhalte von Ihrer Website anfordert, verarbeitet BunkerWeb die Antwort-Header.
2.  Sicherheits-Header werden gemäß Ihrer Konfiguration angewendet.
3.  Benutzerdefinierte Header können hinzugefügt werden, um Clients zusätzliche Informationen oder Funktionen bereitzustellen.
4.  Unerwünschte Header, die Serverinformationen preisgeben könnten, werden automatisch entfernt.
5.  Cookies werden so geändert, dass sie je nach Ihren Einstellungen die entsprechenden Sicherheitsflags enthalten.
6.  Header von Upstream-Servern können bei Bedarf selektiv beibehalten werden.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Headers-Funktion zu konfigurieren und zu verwenden:

1.  **Sicherheits-Header konfigurieren:** Legen Sie Werte für gängige Header fest.
2.  **Benutzerdefinierte Header hinzufügen:** Definieren Sie beliebige benutzerdefinierte Header mit der Einstellung `CUSTOM_HEADER`.
3.  **Unerwünschte Header entfernen:** Verwenden Sie `REMOVE_HEADERS`, um sicherzustellen, dass Header, die Serverdetails preisgeben könnten, entfernt werden.
4.  **Cookie-Sicherheit einstellen:** Aktivieren Sie eine robuste Cookie-Sicherheit, indem Sie `COOKIE_FLAGS` konfigurieren und `COOKIE_AUTO_SECURE_FLAG` auf `yes` setzen, damit das Secure-Flag bei HTTPS-Verbindungen automatisch hinzugefügt wird.
5.  **Upstream-Header beibehalten:** Geben Sie mit `KEEP_UPSTREAM_HEADERS` an, welche Upstream-Header beibehalten werden sollen.
6.  **Bedingte Header-Anwendung nutzen:** Wenn Sie Richtlinien ohne Unterbrechung testen möchten, aktivieren Sie den [CSP Report-Only-Modus](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy-Report-Only) über `CONTENT_SECURITY_POLICY_REPORT_ONLY`.

### Konfigurationsleitfaden

=== "Sicherheits-Header"

    **Überblick**

    Sicherheits-Header erzwingen eine sichere Kommunikation, schränken das Laden von Ressourcen ein und verhindern Angriffe wie Clickjacking und Injection. Richtig konfigurierte Header bilden eine robuste Verteidigungsschicht für Ihre Website.

    !!! success "Vorteile von Sicherheits-Headern"
        - **HSTS:** Stellt sicher, dass alle Verbindungen verschlüsselt sind, und schützt so vor Protokoll-Downgrade-Angriffen.
        - **CSP:** Verhindert die Ausführung bösartiger Skripte und verringert so das Risiko von XSS-Angriffen.
        - **X-Frame-Options:** Blockiert Clickjacking-Versuche durch die Kontrolle der Iframe-Einbettung.
        - **Referrer Policy:** Begrenzt das Durchsickern sensibler Informationen über Referrer-Header.

    | Einstellung                           | Standard                                                                                            | Kontext   | Mehrfach | Beschreibung                                                                                                                                                    |
    | ------------------------------------- | --------------------------------------------------------------------------------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `STRICT_TRANSPORT_SECURITY`           | `max-age=63072000; includeSubDomains; preload`                                                      | multisite | nein     | **HSTS:** Erzwingt sichere HTTPS-Verbindungen und verringert das Risiko von Man-in-the-Middle-Angriffen.                                                        |
    | `CONTENT_SECURITY_POLICY`             | `object-src 'none'; form-action 'self'; frame-ancestors 'self';`                                    | multisite | nein     | **CSP:** Beschränkt das Laden von Ressourcen auf vertrauenswürdige Quellen und mindert Cross-Site-Scripting- und Dateninjektionsangriffe.                       |
    | `CONTENT_SECURITY_POLICY_REPORT_ONLY` | `no`                                                                                                | multisite | nein     | **CSP-Berichtsmodus:** Meldet Verstöße, ohne Inhalte zu blockieren, und hilft beim Testen von Sicherheitsrichtlinien, während Protokolle erfasst werden.        |
    | `X_FRAME_OPTIONS`                     | `SAMEORIGIN`                                                                                        | multisite | nein     | **X-Frame-Options:** Verhindert Clickjacking, indem es steuert, ob Ihre Website in einem Frame dargestellt werden kann.                                         |
    | `X_CONTENT_TYPE_OPTIONS`              | `nosniff`                                                                                           | multisite | nein     | **X-Content-Type-Options:** Verhindert, dass Browser MIME-Sniffing betreiben, und schützt so vor Drive-by-Download-Angriffen.                                   |
    | `X_DNS_PREFETCH_CONTROL`              | `off`                                                                                               | multisite | nein     | **X-DNS-Prefetch-Control:** Reguliert das DNS-Prefetching, um unbeabsichtigte Netzwerkanfragen zu reduzieren und die Privatsphäre zu verbessern.                |
    | `REFERRER_POLICY`                     | `strict-origin-when-cross-origin`                                                                   | multisite | nein     | **Referrer Policy:** Steuert die Menge der gesendeten Referrer-Informationen und schützt die Privatsphäre der Benutzer.                                         |
    | `PERMISSIONS_POLICY`                  | `accelerometer=(), ambient-light-sensor=(), attribution-reporting=(), autoplay=(), bluetooth=(), ...` | multisite | nein     | **Permissions Policy:** Beschränkt den Zugriff auf Browserfunktionen und reduziert potenzielle Angriffsvektoren.                                                |
    | `KEEP_UPSTREAM_HEADERS`               | `Content-Security-Policy Content-Security-Policy-Report-Only Permissions-Policy X-Frame-Options`                                        | multisite | nein     | **Header beibehalten:** Behält ausgewählte Upstream-Header bei, was die Integration von Altsystemen erleichtert und gleichzeitig die Sicherheit aufrechterhält. |

    !!! tip "Bewährte Praktiken"
        - Überprüfen und aktualisieren Sie Ihre Sicherheits-Header regelmäßig, um sie an die sich entwickelnden Sicherheitsstandards anzupassen.
        - Verwenden Sie Tools wie das [Mozilla Observatory](https://observatory.mozilla.org/), um Ihre Header-Konfiguration zu validieren.
        - Testen Sie CSP im `Report-Only`-Modus, bevor Sie es erzwingen, um zu vermeiden, dass die Funktionalität beeinträchtigt wird.
        - Im `Report-Only`-Modus wird ein vom Upstream gesendeter `Content-Security-Policy`- oder `Content-Security-Policy-Report-Only`-Header standardmäßig beibehalten (`KEEP_UPSTREAM_HEADERS`); entfernen Sie den Header-Namen aus dieser Einstellung, damit die eigene Richtlinie von BunkerWeb Vorrang hat.
        - Die standardmäßige `PERMISSIONS_POLICY` blockiert auch Client Hints (`ch-*`-Direktiven); wenn ein Dienst auf `Accept-CH` angewiesen ist (zum Beispiel Client-Hint-basierte responsive Bilder oder die Dunkelmodus-Erkennung über `Sec-CH-Prefers-Color-Scheme`), passen Sie `PERMISSIONS_POLICY` an, um die benötigten `ch-*`-Funktionen wieder zuzulassen (zum Beispiel `ch-dpr=(self)`).
        - Die standardmäßige `PERMISSIONS_POLICY` verbietet `unbounded-element`.

=== "Cookie-Einstellungen"

    **Überblick**

    Richtige Cookie-Einstellungen gewährleisten sichere Benutzersitzungen, indem sie Hijacking, Fixierung und Cross-Site-Scripting verhindern. Sichere Cookies erhalten die Sitzungsintegrität über HTTPS und verbessern den allgemeinen Schutz der Benutzerdaten.

    !!! success "Vorteile sicherer Cookies"
        - **HttpOnly-Flag:** Verhindert, dass clientseitige Skripte auf Cookies zugreifen, und mindert so XSS-Risiken.
        - **SameSite-Flag:** Reduziert CSRF-Angriffe, indem die Verwendung von Cookies über verschiedene Ursprünge hinweg eingeschränkt wird.
        - **Secure-Flag:** Stellt sicher, dass Cookies nur über verschlüsselte HTTPS-Verbindungen übertragen werden.

    | Einstellung               | Standard                  | Kontext   | Mehrfach | Beschreibung                                                                                                                                                              |
    | ------------------------- | ------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `COOKIE_FLAGS`            | `* HttpOnly SameSite=Lax` | multisite | ja       | **Cookie-Flags:** Fügt automatisch Sicherheitsflags wie HttpOnly und SameSite hinzu und schützt Cookies so vor dem Zugriff durch clientseitige Skripte und CSRF-Angriffe. |
    | `COOKIE_AUTO_SECURE_FLAG` | `yes`                     | multisite | nein     | **Automatisches Secure-Flag:** Stellt sicher, dass Cookies nur über sichere HTTPS-Verbindungen gesendet werden, indem das Secure-Flag automatisch angehängt wird. Ein Cookie, das „secure“ nur in Name, Wert, `Path` oder `Domain` erwähnt, erhält das Flag dennoch; eines, das bereits ein `Secure`-Attribut in beliebiger Groß-/Kleinschreibung trägt, erhält kein zweites. |

    !!! tip "Bewährte Praktiken"
        - Verwenden Sie `SameSite=Strict` für sensible Cookies, um den Zugriff über verschiedene Ursprünge hinweg zu verhindern.
        - Verwenden Sie `SameSite=None` nur, wenn Cookies in Cross-Site-Kontexten gesendet werden müssen (z. B. SSO-Callbacks oder eingebettete Inhalte); Browser verlangen dafür zusätzlich das `Secure`-Flag, lassen Sie daher `COOKIE_AUTO_SECURE_FLAG` aktiviert oder fügen Sie `Secure` explizit hinzu.
        - Setzt die Upstream-Antwort bereits einen anderen `SameSite`-Wert, hängt BunkerWeb den konfigurierten Wert an, statt ihn zu ersetzen; Browser verwenden das letzte `SameSite`-Attribut, sodass der Wert aus `COOKIE_FLAGS` greift.
        - Überprüfen Sie Ihre Cookie-Einstellungen regelmäßig, um die Einhaltung der Sicherheits- und Datenschutzbestimmungen sicherzustellen.
        - Vermeiden Sie es, Cookies ohne das Secure-Flag in Produktionsumgebungen zu setzen.

    !!! example "SameSite=None für Cross-Site-Cookies"
        ```yaml
        COOKIE_FLAGS: "* HttpOnly SameSite=None"
        COOKIE_AUTO_SECURE_FLAG: "yes"
        ```

=== "Benutzerdefinierte Header"

    **Überblick**

    Benutzerdefinierte Header ermöglichen es Ihnen, spezifische HTTP-Header hinzuzufügen, um Anwendungs- oder Leistungsanforderungen zu erfüllen. Sie bieten Flexibilität, müssen aber sorgfältig konfiguriert werden, um die Preisgabe sensibler Serverdetails zu vermeiden.

    !!! success "Vorteile von benutzerdefinierten Headern"
        - Verbessern Sie die Sicherheit, indem Sie unnötige Header entfernen, die Serverdetails preisgeben könnten.
        - Fügen Sie anwendungsspezifische Header hinzu, um die Funktionalität oder das Debugging zu verbessern.

    | Einstellung      | Standard                                                                             | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                 |
    | ---------------- | ------------------------------------------------------------------------------------ | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `CUSTOM_HEADER`  |                                                                                      | multisite | ja       | **Benutzerdefinierter Header:** Bietet eine Möglichkeit, benutzerdefinierte Header im Format `HeaderName: HeaderValue` für spezielle Sicherheits- oder Leistungsverbesserungen hinzuzufügen. |
    | `REMOVE_HEADERS` | `Server Expect-CT X-Powered-By X-AspNet-Version X-AspNetMvc-Version Public-Key-Pins` | multisite | nein     | **Header entfernen:** Gibt an, welche Header entfernt werden sollen, um die Wahrscheinlichkeit der Preisgabe interner Serverdetails und bekannter Schwachstellen zu verringern.              |

    !!! warning "Sicherheitsaspekte"
        - Vermeiden Sie die Preisgabe sensibler Informationen durch benutzerdefinierte Header.
        - Überprüfen und aktualisieren Sie benutzerdefinierte Header regelmäßig, um sie an die Anforderungen Ihrer Anwendung anzupassen.

    !!! tip "Bewährte Praktiken"
        - Verwenden Sie `REMOVE_HEADERS`, um Header wie `Server` und `X-Powered-By` zu entfernen und so das Risiko des Fingerprintings zu verringern.
        - Testen Sie benutzerdefinierte Header in einer Staging-Umgebung, bevor Sie sie in der Produktion einsetzen.

### Beispielkonfigurationen

=== "Grundlegende Sicherheits-Header"

    Eine Standardkonfiguration mit wesentlichen Sicherheits-Headern:

    ```yaml
    STRICT_TRANSPORT_SECURITY: "max-age=63072000; includeSubDomains; preload"
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'self'"
    X_FRAME_OPTIONS: "SAMEORIGIN"
    X_CONTENT_TYPE_OPTIONS: "nosniff"
    REFERRER_POLICY: "strict-origin-when-cross-origin"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version"
    ```

=== "Verbesserte Cookie-Sicherheit"

    Konfiguration mit robusten Cookie-Sicherheitseinstellungen:

    ```yaml
    COOKIE_FLAGS: "* HttpOnly SameSite=Strict"
    COOKIE_FLAGS_2: "session_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_FLAGS_3: "auth_cookie Secure HttpOnly SameSite=Strict"
    COOKIE_AUTO_SECURE_FLAG: "yes"
    ```

=== "Benutzerdefinierte Header für API"

    Konfiguration für einen API-Dienst mit benutzerdefinierten Headern:

    ```yaml
    CUSTOM_HEADER: "API-Version: 1.2.3"
    CUSTOM_HEADER_2: "Access-Control-Max-Age: 86400"
    CONTENT_SECURITY_POLICY: "default-src 'none'; frame-ancestors 'none'"
    REMOVE_HEADERS: "Server X-Powered-By X-AspNet-Version X-Runtime"
    ```

=== "Content Security Policy - Berichtsmodus"

    Konfiguration zum Testen von CSP, ohne die Funktionalität zu beeinträchtigen:

    ```yaml
    CONTENT_SECURITY_POLICY: "default-src 'self'; script-src 'self' https://trusted-cdn.example.com; img-src 'self' data: https://*.example.com; style-src 'self' 'unsafe-inline' https://trusted-cdn.example.com; connect-src 'self' https://api.example.com; object-src 'none'; frame-ancestors 'self'; form-action 'self'; base-uri 'self'; report-uri https://example.com/csp-reports"
    CONTENT_SECURITY_POLICY_REPORT_ONLY: "yes"
    ```

## HTML injection

STREAM-Unterstützung :x:

Das HTML-Injection-Plugin ermöglicht es Ihnen, nahtlos benutzerdefinierten HTML-Code zu den Seiten Ihrer Website vor den schließenden `</body>`- oder `</head>`-Tags hinzuzufügen. Diese Funktion ist besonders nützlich, um Analyses-Skripte, Tracking-Pixel, benutzerdefiniertes JavaScript, CSS-Stile oder andere Integrationen von Drittanbietern hinzuzufügen, ohne den Quellcode Ihrer Website ändern zu müssen.

**So funktioniert es:**

1.  Wenn eine Seite von Ihrer Website ausgeliefert wird, untersucht BunkerWeb die HTML-Antwort.
2.  Wenn Sie die Body-Injection konfiguriert haben, fügt BunkerWeb Ihren benutzerdefinierten HTML-Code direkt vor dem schließenden `</body>`-Tag ein.
3.  Wenn Sie die Head-Injection konfiguriert haben, fügt BunkerWeb Ihren benutzerdefinierten HTML-Code direkt vor dem schließenden `</head>`-Tag ein.
4.  Das Einfügen erfolgt automatisch für alle HTML-Seiten, die von Ihrer Website ausgeliefert werden.
5.  Dies ermöglicht es Ihnen, Skripte, Stile oder andere Elemente hinzuzufügen, ohne den Code Ihrer Anwendung ändern zu müssen.
6.  Die Antibot-Challenge-Seite und die Fehlerseiten von BunkerWeb bleiben unverändert: Sie werden von BunkerWeb erzeugt, und ihre Content Security Policy würde den eingefügten Code ohnehin blockieren.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die HTML-Injection-Funktion zu konfigurieren und zu verwenden:

1.  **Bereiten Sie Ihren benutzerdefinierten HTML-Code vor:** Entscheiden Sie, welchen HTML-Code Sie in Ihre Seiten einfügen möchten.
2.  **Wählen Sie die Einfügeorte:** Bestimmen Sie, ob Sie Code im `<head>`-Bereich, im `<body>`-Bereich oder in beiden einfügen müssen.
3.  **Konfigurieren Sie die Einstellungen:** Fügen Sie Ihren benutzerdefinierten HTML-Code zu den entsprechenden Einstellungen (`INJECT_HEAD` und/oder `INJECT_BODY`) hinzu.
4.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration wird der HTML-Code automatisch in alle ausgelieferten HTML-Seiten eingefügt.

### Konfigurationseinstellungen

| Einstellung   | Standard | Kontext   | Mehrfach | Beschreibung                                                                 |
| ------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------- |
| `INJECT_HEAD` |          | multisite | nein     | **Head-HTML-Code:** Der HTML-Code, der vor dem `</head>`-Tag eingefügt wird. |
| `INJECT_BODY` |          | multisite | nein     | **Body-HTML-Code:** Der HTML-Code, der vor dem `</body>`-Tag eingefügt wird. |

Die Werte von `INJECT_HEAD` und `INJECT_BODY` werden als wörtlicher HTML-Code eingefügt: Anführungszeichen und Backslashes benötigen kein zusätzliches NGINX-Escaping. Wenn Sie zuvor `\'` von Hand als Umgehungslösung eingefügt haben, entfernen Sie den Backslash. Behalten Sie das für Ihr Konfigurationsformat (etwa YAML) erforderliche Escaping bei; die Expansion von NGINX-Variablen (`$variable`) bleibt unverändert.

!!! tip "Bewährte Praktiken"
    - Aus Leistungsgründen sollten Sie JavaScript-Dateien am Ende des Body platzieren, um das Rendern nicht zu blockieren.
    - Platzieren Sie CSS und kritisches JavaScript im Head-Bereich, um ein Aufblitzen von ungestyltem Inhalt zu vermeiden.
    - Seien Sie vorsichtig mit eingefügtem Inhalt, der die Funktionalität Ihrer Website beeinträchtigen könnte.

!!! info "Häufige Anwendungsfälle"
    - Hinzufügen von Analyses-Skripten (wie Google Analytics, Matomo)
    - Integration von Chat-Widgets oder Kundensupport-Tools
    - Einbinden von Tracking-Pixeln für Marketingkampagnen
    - Hinzufügen von benutzerdefinierten CSS-Stilen oder JavaScript-Funktionen
    - Einbinden von Bibliotheken von Drittanbietern, ohne den Anwendungscode zu ändern

### Beispielkonfigurationen

=== "Google Analytics"

    Hinzufügen von Google-Analytics-Tracking zu Ihrer Website:

    ```yaml
    INJECT_HEAD: ""
    INJECT_BODY: "<script async src=\"https://www.googletagmanager.com/gtag/js?id=G-XXXXXXXXXX\"></script><script>window.dataLayer = window.dataLayer || [];function gtag(){dataLayer.push(arguments);}gtag('js', new Date());gtag('config', 'G-XXXXXXXXXX');</script>"
    ```

=== "Benutzerdefinierte Stile"

    Hinzufügen von benutzerdefinierten CSS-Stilen zu Ihrer Website:

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .custom-element { color: blue; }</style>"
    INJECT_BODY: ""
    ```

=== "Mehrere Integrationen"

    Hinzufügen von sowohl benutzerdefinierten Stilen als auch JavaScript:

    ```yaml
    INJECT_HEAD: "<style>body { font-family: 'Arial', sans-serif; } .notification-banner { background: #f8f9fa; padding: 10px; text-align: center; }</style>"
    INJECT_BODY: "<script src=\"https://cdn.example.com/js/widget.js\"></script><script>initializeWidget('your-api-key');</script>"
    ```

=== "Cookie-Einwilligungsbanner"

    Hinzufügen eines einfachen Cookie-Einwilligungsbanners:

    ```yaml
    INJECT_HEAD: "<style>.cookie-banner { position: fixed; bottom: 0; left: 0; right: 0; background: #f1f1f1; padding: 20px; text-align: center; z-index: 1000; } .cookie-banner button { background: #4CAF50; border: none; color: white; padding: 10px 20px; cursor: pointer; }</style>"
    INJECT_BODY: "<div id=\"cookie-banner\" class=\"cookie-banner\">Diese Website verwendet Cookies, um sicherzustellen, dass Sie das beste Erlebnis erhalten. <button onclick=\"acceptCookies()\">Akzeptieren</button></div><script>function acceptCookies() { document.getElementById('cookie-banner').style.display = 'none'; localStorage.setItem('cookies-accepted', 'true'); } if(localStorage.getItem('cookies-accepted') === 'true') { document.getElementById('cookie-banner').style.display = 'none'; }</script>"
    ```

## LDAP SSO <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#ldap-sso-pro).

STREAM-Unterstützung :x:

LDAP-based single sign-on plugin with session-backed authentication.

| Einstellung                       | Standardwert                                                                                                            | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                               |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_LDAP`                        | `no`                                                                                                                    | multisite | nein     | Enable or disable LDAP SSO authentication.                                                                                                                                                                 |
| `LDAP_HOST`                       |                                                                                                                         | multisite | nein     | LDAP server hostname or IP address.                                                                                                                                                                        |
| `LDAP_PORT`                       | `389`                                                                                                                   | multisite | nein     | LDAP server port (389 for LDAP/STARTTLS, 636 for LDAPS).                                                                                                                                                   |
| `LDAP_LDAPS`                      | `no`                                                                                                                    | multisite | nein     | Use LDAPS (TLS from connection start).                                                                                                                                                                     |
| `LDAP_STARTTLS`                   | `no`                                                                                                                    | multisite | nein     | Use STARTTLS upgrade on LDAP connection.                                                                                                                                                                   |
| `LDAP_SSL_VERIFY`                 | `yes`                                                                                                                   | multisite | nein     | Verify server TLS certificate.                                                                                                                                                                             |
| `LDAP_TIMEOUT`                    | `10000`                                                                                                                 | multisite | nein     | LDAP socket timeout in milliseconds.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_TIMEOUT`          | `60000`                                                                                                                 | multisite | nein     | LDAP keepalive timeout in milliseconds.                                                                                                                                                                    |
| `LDAP_KEEPALIVE_POOL_SIZE`        | `10`                                                                                                                    | multisite | nein     | LDAP keepalive connection pool size.                                                                                                                                                                       |
| `LDAP_KEEPALIVE_POOL_NAME`        |                                                                                                                         | multisite | nein     | Optional custom LDAP keepalive pool name.                                                                                                                                                                  |
| `LDAP_BIND_DN`                    |                                                                                                                         | multisite | nein     | Optional service account DN used to perform LDAP user searches.                                                                                                                                            |
| `LDAP_BIND_PASSWORD`              |                                                                                                                         | multisite | nein     | Password for LDAP Bind DN service account.                                                                                                                                                                 |
| `LDAP_USER_SEARCH_BASE_DN`        |                                                                                                                         | multisite | nein     | Base DN for user discovery search (enables enterprise search mode when set).                                                                                                                               |
| `LDAP_USER_SEARCH_FILTER`         | `(&(objectClass=person)(\|(uid={username})(mail={username})(sAMAccountName={username})(userPrincipalName={username})))` | multisite | nein     | LDAP user search filter template. Use {username} placeholder.                                                                                                                                              |
| `LDAP_AUTHZ_FILTER`               |                                                                                                                         | multisite | nein     | Optional extra LDAP authorization filter (AND-ed with user search filter).                                                                                                                                 |
| `LDAP_USER_SEARCH_SCOPE`          | `subtree`                                                                                                               | multisite | nein     | LDAP search scope for user lookup.                                                                                                                                                                         |
| `LDAP_USER_SEARCH_DEREF_ALIASES`  | `always`                                                                                                                | multisite | nein     | LDAP alias dereferencing mode during user lookup.                                                                                                                                                          |
| `LDAP_USER_SEARCH_SIZE_LIMIT`     | `10`                                                                                                                    | multisite | nein     | Maximum number of LDAP entries returned by user search.                                                                                                                                                    |
| `LDAP_USER_SEARCH_TIME_LIMIT`     | `10`                                                                                                                    | multisite | nein     | Maximum LDAP user search time in seconds.                                                                                                                                                                  |
| `LDAP_USER_SEARCH_ATTRIBUTES`     | `dn`                                                                                                                    | multisite | nein     | Attributes requested during user search (space separated).                                                                                                                                                 |
| `LDAP_USER_SEARCH_DN_FIELD`       | `object_name`                                                                                                           | multisite | nein     | Preferred field name in search response to extract user DN (e.g. object_name, dn).                                                                                                                         |
| `LDAP_USER_SEARCH_REQUIRE_UNIQUE` | `yes`                                                                                                                   | multisite | nein     | Require exactly one search result before authenticating user.                                                                                                                                              |
| `LDAP_USER_DN_TEMPLATE`           | `uid={username},ou=people,dc=example,dc=com`                                                                            | multisite | nein     | User DN template used for direct bind fallback. Must include {username} when set.                                                                                                                          |
| `LDAP_USERNAME_REGEX`             | `^[A-Za-z0-9@._-]+$`                                                                                                    | multisite | nein     | PCRE regex used to validate submitted usernames.                                                                                                                                                           |
| `LDAP_LOGIN_PATH`                 | `/ldap/login`                                                                                                           | multisite | nein     | Login page path exposed by the LDAP plugin.                                                                                                                                                                |
| `LDAP_LOGOUT_PATH`                | `/ldap/logout`                                                                                                          | multisite | nein     | Logout path exposed by the LDAP plugin.                                                                                                                                                                    |
| `LDAP_SESSION_TTL`                | `3600`                                                                                                                  | multisite | nein     | LDAP session validity duration in seconds.                                                                                                                                                                 |
| `LDAP_REALM`                      | `LDAP SSO`                                                                                                              | multisite | nein     | Authentication realm displayed on LDAP login form.                                                                                                                                                         |
| `LDAP_USER_HEADER`                | `X-User`                                                                                                                | multisite | nein     | Header to pass authenticated username to upstream (empty to disable).                                                                                                                                      |
| `LDAP_EMAIL_HEADER`               | `X-Email`                                                                                                               | multisite | nein     | Header to pass the user email to upstream (empty to disable). Requires search mode and the email attribute returned by the directory.                                                                      |
| `LDAP_EMAIL_ATTRIBUTE`            | `mail`                                                                                                                  | multisite | nein     | LDAP attribute used for the email header (e.g. mail).                                                                                                                                                      |
| `LDAP_GROUPS_HEADER`              | `X-Groups`                                                                                                              | multisite | nein     | Header to pass the user groups to upstream (empty to disable). Requires search mode and the groups attribute returned by the directory.                                                                    |
| `LDAP_GROUPS_ATTRIBUTE`           | `memberOf`                                                                                                              | multisite | nein     | LDAP attribute used for the groups header (e.g. memberOf).                                                                                                                                                 |
| `LDAP_GROUPS_VALUE`               | `cn`                                                                                                                    | multisite | nein     | How to serialize group values: 'cn' forwards only the first RDN value (group name, recommended with a comma separator), 'dn' forwards full group DNs (use a non-comma separator since DNs contain commas). |
| `LDAP_GROUPS_SEPARATOR`           | `,`                                                                                                                     | multisite | nein     | Separator used to join multiple group values in the groups header.                                                                                                                                         |
| `LDAP_NAME_HEADER`                | `X-Name`                                                                                                                | multisite | nein     | Header to pass the user display name to upstream (empty to disable). Requires search mode and the display name attribute returned by the directory.                                                        |
| `LDAP_NAME_ATTRIBUTE`             | `displayName`                                                                                                           | multisite | nein     | LDAP attribute used for the display name header (e.g. displayName, cn).                                                                                                                                    |
| `LDAP_REDIRECT_AFTER_LOGIN`       | `/`                                                                                                                     | multisite | nein     | Fallback relative path after successful login when no redirect target is provided.                                                                                                                         |
| `LDAP_REDIRECT_AFTER_LOGOUT`      | `/`                                                                                                                     | multisite | nein     | Relative path to redirect users to after logout.                                                                                                                                                           |

## Let's Encrypt

STREAM-Unterstützung :white_check_mark:

Das Let's Encrypt-Plugin vereinfacht die Verwaltung von SSL/TLS-Zertifikaten durch die Automatisierung der Erstellung, Erneuerung und Konfiguration von kostenlosen Zertifikaten von Let's Encrypt. Diese Funktion ermöglicht sichere HTTPS-Verbindungen für Ihre Websites ohne die Komplexität der manuellen Zertifikatsverwaltung, was sowohl Kosten als auch administrativen Aufwand reduziert.

**Wie es funktioniert:**

1.  Nach der Aktivierung erkennt BunkerWeb automatisch die für Ihre Website konfigurierten Domains.
2.  BunkerWeb beantragt kostenlose SSL/TLS-Zertifikate bei der Zertifizierungsstelle von Let's Encrypt.
3.  Der Domainbesitz wird entweder durch HTTP-Challenges (Nachweis, dass Sie die Website kontrollieren) oder DNS-Challenges (Nachweis, dass Sie die DNS Ihrer Domain kontrollieren) verifiziert.
4.  Zertifikate werden automatisch für Ihre Domains installiert und konfiguriert.
5.  BunkerWeb kümmert sich im Hintergrund um die Erneuerung der Zertifikate vor deren Ablauf und gewährleistet so eine kontinuierliche HTTPS-Verfügbarkeit.
6.  Der gesamte Prozess ist vollständig automatisiert und erfordert nach der Ersteinrichtung nur minimale Eingriffe.

!!! info "Voraussetzungen"
    Um diese Funktion nutzen zu können, stellen Sie sicher, dass für jede Domain korrekte DNS-**A-Einträge** konfiguriert sind, die auf die öffentliche(n) IP(s) verweisen, unter der/denen BunkerWeb erreichbar ist. Ohne korrekte DNS-Konfiguration schlägt der Domain-Verifizierungsprozess fehl.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Let's Encrypt-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `AUTO_LETS_ENCRYPT` auf `yes`, um die automatische Ausstellung und Erneuerung von Zertifikaten zu aktivieren.
2.  **Kontakt-E-Mail angeben (empfohlen):** Geben Sie Ihre E-Mail-Adresse in der Einstellung `EMAIL_LETS_ENCRYPT` ein, damit Let's Encrypt Sie vor ablaufenden Zertifikaten warnen kann. Wenn Sie das Feld leer lassen, registriert sich BunkerWeb ohne Adresse (Certbot-Option `--register-unsafely-without-email`) – Sie erhalten dann keine Erinnerungen oder Wiederherstellungs-E-Mails.
3.  **Zertifizierungsstelle auswählen:** Setzen Sie `LETS_ENCRYPT_SERVER` auf `letsencrypt` (Standard) oder `zerossl`.
4.  **ZeroSSL-Zugangsdaten angeben (falls erforderlich):** Bei Verwendung von `zerossl` setzen Sie `EMAIL_LETS_ENCRYPT` oder `LETS_ENCRYPT_ZEROSSL_API_KEY`, damit `zerossl-bot` EAB-Zugangsdaten abrufen kann.
5.  **Wählen Sie den Challenge-Typ:** Wählen Sie entweder die `http`- oder `dns`-Verifizierung mit der Einstellung `LETS_ENCRYPT_CHALLENGE`.
6.  **DNS-Anbieter konfigurieren:** Wenn Sie DNS-Challenges verwenden, geben Sie Ihren DNS-Anbieter und Ihre Anmeldeinformationen an.
7.  **Zertifikatsprofil auswählen:** Wählen Sie Ihr bevorzugtes Zertifikatsprofil mit der Einstellung `LETS_ENCRYPT_PROFILE` (classic, tlsserver oder shortlived).
8.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration werden Zertifikate automatisch ausgestellt, installiert und bei Bedarf erneuert.

!!! tip "Zertifikatsprofile"
    Let's Encrypt bietet verschiedene Zertifikatsprofile für unterschiedliche Anwendungsfälle:

    - **classic**: Allzweck-Zertifikate mit 90-tägiger Gültigkeit und bis zu 100 Namen (Standard)
    - **tlsserver**: Optimiert für die TLS-Server-Authentifizierung mit 45-tägiger Gültigkeit, bis zu 25 Namen und kleinerem Payload
    - **shortlived**: Erhöhte Sicherheit mit 160-stündiger Gültigkeit für bis zu 25 Namen in automatisierten Umgebungen
    - **custom**: Wenn Ihr ACME-Server ein anderes Profil unterstützt, legen Sie es mit `LETS_ENCRYPT_CUSTOM_PROFILE` fest.

!!! info "Profilverfügbarkeit"
    Beachten Sie, dass die Profile `tlsserver` und `shortlived` derzeit möglicherweise nicht in allen Umgebungen oder mit allen ACME-Clients verfügbar sind. Das `classic`-Profil hat die breiteste Kompatibilität und wird für die meisten Benutzer empfohlen. Wenn ein ausgewähltes Profil nicht verfügbar ist, greift das System automatisch auf das `classic`-Profil zurück.

### Konfigurationseinstellungen

| Einstellung                                 | Standard      | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                                                                                                                                           |
| ------------------------------------------- | ------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AUTO_LETS_ENCRYPT`                         | `no`          | multisite | nein     | **Let's Encrypt aktivieren:** Auf `yes` setzen, um die automatische Ausstellung und Erneuerung von Zertifikaten zu aktivieren.                                                                                                                                                                                                                                         |
| `LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` | `yes` | multisite | nein | **Öffentliche Suffixe ausschließen:** Zertifikatsanfragen für Domains aus der [Public Suffix List](https://publicsuffix.org/) ablehnen (empfohlen). Nur deaktivieren, wenn Sie bewusst ein Zertifikat für ein reines öffentliches Suffix benötigen. |
| `LETS_ENCRYPT_PASSTHROUGH`                  | `no`          | multisite | nein     | **Let's Encrypt durchleiten:** Auf `yes` setzen, um Let's Encrypt-Anfragen an den Webserver weiterzuleiten. Dies ist nützlich, wenn BunkerWeb vor einem anderen Reverse-Proxy mit SSL-Handling steht.                                                                                                                                                                  |
| `EMAIL_LETS_ENCRYPT`                        | `-`           | multisite | nein     | **Kontakt-E-Mail:** E-Mail-Adresse für Let's-Encrypt-Erinnerungen. Lassen Sie das Feld nur leer, wenn Sie akzeptieren, dass keine Warnungen oder Wiederherstellungs-E-Mails gesendet werden (Certbot registriert mit `--register-unsafely-without-email`).                                                                                                             |
| `LETS_ENCRYPT_SERVER`                       | `letsencrypt` | multisite | nein     | **Zertifizierungsstelle:** Wählen Sie den ACME-Server für die Ausstellung. Optionen: `letsencrypt` oder `zerossl`.                                                                                                                                                                                                                                                     |
| `LETS_ENCRYPT_ZEROSSL_API_KEY`              |               | multisite | nein     | **ZeroSSL-API-Schlüssel:** Optionaler Schlüssel, der von `zerossl-bot` verwendet wird, wenn `LETS_ENCRYPT_SERVER=zerossl` gesetzt ist. Wenn leer, wird `EMAIL_LETS_ENCRYPT` verwendet, um EAB-Zugangsdaten abzurufen.                                                                                                                                                  |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY`            | `3`           | multisite | nein     | **ZeroSSL-API-Wiederholungen:** Anzahl der Wiederholungen für ZeroSSL-API-Anfragen durch `zerossl-bot` (`0` deaktiviert Wiederholungen).                                                                                                                                                                                                                               |
| `LETS_ENCRYPT_ZEROSSL_API_RETRY_DELAY`      | `2s`          | multisite | nein     | **ZeroSSL-API-Wiederholungsverzögerung:** Verzögerung in Sekunden zwischen ZeroSSL-API-Wiederholungen in `zerossl-bot`. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                                                                                                                   |
| `LETS_ENCRYPT_ZEROSSL_API_CONNECT_TIMEOUT`  | `5s`          | multisite | nein     | **ZeroSSL-API-Verbindungs-Timeout:** Verbindungs-Timeout in Sekunden für ZeroSSL-API-Aufrufe in `zerossl-bot`. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                                                                                                                            |
| `LETS_ENCRYPT_ZEROSSL_API_MAX_TIME`         | `20s`         | multisite | nein     | **ZeroSSL-API-Maximalzeit:** Maximale Gesamtzeit in Sekunden für jeden ZeroSSL-API-Aufruf in `zerossl-bot`. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                                                                                                                               |
| `LETS_ENCRYPT_CHALLENGE`                    | `http`        | multisite | nein     | **Challenge-Typ:** Methode zur Überprüfung des Domainbesitzes. Optionen: `http` oder `dns`.                                                                                                                                                                                                                                                                            |
| `LETS_ENCRYPT_DNS_PROVIDER`                 |               | multisite | nein     | **DNS-Anbieter:** Bei Verwendung von DNS-Challenges der zu verwendende DNS-Anbieter (z.B. cloudflare, route53, digitalocean).                                                                                                                                                                                                                                          |
| `LETS_ENCRYPT_DNS_PROPAGATION`              | `default`     | multisite | nein     | **DNS-Propagation:** Die Wartezeit für die DNS-Propagation in Sekunden. Wenn kein Wert angegeben wird, wird die Standard-Propagationszeit des Anbieters verwendet. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                                                                        |
| `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`          |               | multisite | ja       | **Anmeldeinformationselement:** Konfigurationselemente für die Authentifizierung des DNS-Anbieters (z. B. `cloudflare_api_token 123456`). Schreiben Sie den Schlüssel, ein Leerzeichen und dann den Wert, und setzen Sie den Schlüssel nicht in Anführungszeichen. Werte können Rohtext, base64-kodiert oder ein JSON-Objekt sein.                                                                                                                                                              |
| `LETS_ENCRYPT_DNS_CREDENTIAL_DECODE_BASE64` | `yes`         | multisite | nein     | **DNS-Anmeldeinformationen Base64 dekodieren:** Dekodiert automatisch base64-kodierte DNS-Anbieter-Anmeldeinformationen, wenn auf `yes` gesetzt. Wenn aktiviert, werden Werte, die dem Base64-Format entsprechen, vor der Verwendung dekodiert (außer beim `rfc2136`-Anbieter). Deaktivieren Sie dies, wenn Ihre Anmeldeinformationen absichtlich Base64-codiert sind. |
| `USE_LETS_ENCRYPT_WILDCARD`                 | `no`          | multisite | nein     | **Wildcard-Zertifikate:** Wenn auf `yes` gesetzt, werden Wildcard-Zertifikate für alle Domains erstellt. Nur mit DNS-Challenges verfügbar.                                                                                                                                                                                                                             |
| `USE_LETS_ENCRYPT_STAGING`                  | `no`          | multisite | nein     | **Staging verwenden:** Wenn auf `yes` gesetzt, wird die Staging-Umgebung von Let's Encrypt zum Testen verwendet. Staging hat höhere Ratenbegrenzungen, aber die Zertifikate sind nicht vertrauenswürdig.                                                                                                                                                               |
| `LETS_ENCRYPT_CLEAR_OLD_CERTS`              | `no`          | global    | nein     | **Alte Zertifikate löschen:** Wenn auf `yes` gesetzt, werden alte Zertifikate, die bei der Erneuerung nicht mehr benötigt werden, entfernt.                                                                                                                                                                                                                            |
| `LETS_ENCRYPT_CONCURRENT_REQUESTS`          | `no`          | global    | nein     | **Parallele Anfragen:** Wenn auf `yes` gesetzt, stellt certbot-new Zertifikatsanfragen parallel. Vorsicht wegen Rate-Limits.                                                                                                                                                                                                                                           |
| `LETS_ENCRYPT_PROFILE`                      | `classic`     | multisite | nein     | **Zertifikatsprofil:** Wählen Sie das zu verwendende Zertifikatsprofil aus. Optionen: `classic` (Allzweck), `tlsserver` (optimiert für TLS-Server) oder `shortlived` (160-Stunden-Zertifikate).                                                                                                                                                                             |
| `LETS_ENCRYPT_CUSTOM_PROFILE`               |               | multisite | nein     | **Benutzerdefiniertes Zertifikatsprofil:** Geben Sie ein benutzerdefiniertes Zertifikatsprofil ein, wenn Ihr ACME-Server nicht standardmäßige Profile unterstützt. Dies überschreibt `LETS_ENCRYPT_PROFILE`, falls gesetzt.                                                                                                                                            |
| `LETS_ENCRYPT_MAX_RETRIES`                  | `0`           | multisite | nein     | **Maximale Wiederholungen:** Anzahl der Wiederholungsversuche bei der Zertifikatserstellung bei einem Fehler. Auf `0` setzen, um Wiederholungen zu deaktivieren. Nützlich bei temporären Netzwerkproblemen.                                                                                                                                                            |
| `LETS_ENCRYPT_MAX_LOG_BACKUPS`              | `50`          | global    | nein     | **Maximale Certbot-Log-Backups:** Anzahl rotierter `letsencrypt.log`-Backups, die Certbot pro Job behält. Certbots eigener Standardwert von 1000 sammelt sich schnell an; `50` ist ein sinnvoller Grenzwert. Setzen Sie `0`, um nur das aktuelle Log zu behalten.                                                                                                      |

!!! info "Informationen und Verhalten"
    - Die Einstellung `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` ist eine Mehrfacheinstellung und kann verwendet werden, um mehrere Elemente für den DNS-Anbieter festzulegen. Die Elemente werden als Cache-Datei gespeichert, und Certbot liest die Anmeldeinformationen daraus.
    - Wenn keine `LETS_ENCRYPT_DNS_PROPAGATION`-Einstellung angegeben ist, wird die Standard-Propagationszeit des Anbieters verwendet.
    - Die vollständige Let's Encrypt-Automatisierung mit der `http`-Challenge funktioniert im Stream-Modus, solange Sie den Port `80/tcp` von außen öffnen. Verwenden Sie die Einstellung `LISTEN_STREAM_PORT_SSL`, um Ihren SSL/TLS-Listening-Port zu wählen.
    - Wenn `LETS_ENCRYPT_PASSTHROUGH` auf `yes` gesetzt ist, behandelt BunkerWeb die ACME-Challenge-Anfragen nicht selbst, sondern leitet sie an den Backend-Webserver weiter. Dies ist nützlich in Szenarien, in denen BunkerWeb als Reverse-Proxy vor einem anderen Server fungiert, der für die Verarbeitung von Let's Encrypt-Challenges konfiguriert ist. Nur ein exaktes `GET` oder `HEAD` eines einzelnen Tokens unter `/.well-known/acme-challenge/` ohne Query-String wird ausgenommen: Eine Anfrage mit Query-String durchläuft die üblichen Prüfungen. Diese Anfrage wird dann auf die Whitelist gesetzt und erreicht das Backend ohne jede weitere Prüfung: Antibot, Blacklist, Ratenbegrenzung von Anfragen, Basic Auth und die Ban-Prüfung werden für diese Anfrage übersprungen (Verbindungslimits gelten weiterhin, NGINX setzt sie durch), mehr als bei einer lokal bereitgestellten Challenge übersprungen wird. ModSecurity wird ebenfalls übersprungen, aber nur, solange `USE_WHITELIST` auf `yes` steht (Standard), da die Regel, die es für Clients auf der Whitelist abschaltet, nur dann erzeugt wird. Tiefere Pfade, andere Methoden und Namen ohne Token-Form unterliegen den normalen Prüfungen. Das Backend erhält außerdem den angefragten `Host`, auch wenn `REVERSE_PROXY_CUSTOM_HOST` auf einen festen Namen gesetzt ist, da die Challenge gegen diesen Namen validiert wird (ein Wert mit NGINX-Variablen gilt weiterhin).

!!! tip "HTTP- vs. DNS-Challenges"
    **HTTP-Challenges** sind einfacher einzurichten und funktionieren für die meisten Websites gut:

    - Erfordert, dass Ihre Website öffentlich auf Port 80 erreichbar ist
    - Wird automatisch von BunkerWeb konfiguriert
    - Kann nicht für Wildcard-Zertifikate verwendet werden

    **DNS-Challenges** bieten mehr Flexibilität und sind für Wildcard-Zertifikate erforderlich:

    - Funktioniert auch, wenn Ihre Website nicht öffentlich erreichbar ist
    - Erfordert API-Anmeldeinformationen des DNS-Anbieters
    - Erforderlich für Wildcard-Zertifikate (z. B. *.example.com)
    - Nützlich, wenn Port 80 blockiert oder nicht verfügbar ist

!!! warning "Wildcard-Zertifikate"
    Wildcard-Zertifikate sind nur mit DNS-Challenges verfügbar. Wenn Sie sie verwenden möchten, müssen Sie die Einstellung `USE_LETS_ENCRYPT_WILDCARD` auf `yes` setzen und Ihre DNS-Anbieter-Anmeldeinformationen korrekt konfigurieren.

!!! warning "Ratenbegrenzungen"
    Let's Encrypt hat Ratenbegrenzungen für die Ausstellung von Zertifikaten. Verwenden Sie beim Testen von Konfigurationen die Staging-Umgebung, indem Sie `USE_LETS_ENCRYPT_STAGING` auf `yes` setzen, um zu vermeiden, dass Sie die Produktions-Ratenbegrenzungen erreichen. Staging-Zertifikate sind von Browsern nicht vertrauenswürdig, aber nützlich zur Validierung Ihrer Einrichtung.

### Unterstützte DNS-Anbieter

Das Let's-Encrypt-Plugin führt DNS-01-Challenges über [certbot-dns-multi](https://github.com/alexzorin/certbot-dns-multi) aus, das die DNS-Provider von [lego](https://go-acme.github.io/lego/dns/) einbettet. Es unterstützt daher **alle über 200 DNS-Provider von lego**, nicht nur die unten genannten. Setzen Sie `LETS_ENCRYPT_DNS_PROVIDER` auf den Provider-Code und geben Sie Zugangsdaten über `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM` an.

Zugangsdaten können die bisherigen BunkerWeb-Schlüsselnamen aus der Tabelle (weiterhin kompatibel)
oder die nativen lego-Umgebungsvariablen verwenden, etwa `CF_DNS_API_TOKEN` für Cloudflare.
Mit dem Suffix `_FILE` an einer lego-Variablen kann jeder Zugangsdatenwert aus einer Datei gelesen
werden. Die vollständige Liste und die genauen Variablen stehen in der
[lego-DNS-Provider-Dokumentation](https://go-acme.github.io/lego/dns/).

| Anbieter          | Beschreibung     | Obligatorische Einstellungen                                                                                 | Optionale Einstellungen                                                                                                                                                                                                                                                      | Dokumentation                                                                                         |
| ----------------- | ---------------- | ------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `bunny`           | bunny.net        | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/mwt/certbot-dns-bunny/blob/main/README.rst)                        |
| `cloudns`         | ClouDNS          | entweder `auth_id`, `sub_auth_id`, oder `sub_auth_user`<br>und `auth_password`                               |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/certbot/certbot/blob/master/certbot-dns-cloudns/README.rst)        |
| `cloudflare`      | Cloudflare       | entweder `api_token`<br>oder `email` und `api_key`                                                           |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-cloudflare.readthedocs.io/en/stable/)                             |
| `desec`           | deSEC            | `token`                                                                                                      |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/desec-io/certbot-dns-desec/blob/main/README.md)                    |
| `digitalocean`    | DigitalOcean     | `token`                                                                                                      |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-digitalocean.readthedocs.io/en/stable/)                           |
| `domainoffensive` | Domain-Offensive | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/domainoffensive/certbot-dns-domainoffensive/blob/master/README.md) |
| `domeneshop`      | Domeneshop       | `client_token`<br>`client_secret`                                                                            |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/domeneshop/certbot-dns-domeneshop/blob/master/README.rst)          |
| `dnsimple`        | DNSimple         | `token`                                                                                                      |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-dnsimple.readthedocs.io/en/stable/)                               |
| `dnsmadeeasy`     | DNS Made Easy    | `api_key`<br>`secret_key`                                                                                    |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-dnsmadeeasy.readthedocs.io/en/stable/)                            |
| `duckdns`         | DuckDNS          | `duckdns_token`                                                                                              |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/infinityofspace/certbot_dns_duckdns/blob/main/Readme.md)           |
| `dynu`            | Dynu             | `auth_token`                                                                                                 |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/bikram990/certbot-dns-dynu/blob/main/README.md)                    |
| `gandi`           | Gandi            | `token`                                                                                                      | `sharing_id`                                                                                                                                                                                                                                                                 | [Dokumentation](https://github.com/bunkerity/certbot-plugin-gandi)                                    |
| `gehirn`          | Gehirn DNS       | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-gehirn.readthedocs.io/en/stable/)                                 |
| `godaddy`         | GoDaddy          | `key`<br>`secret`                                                                                            | `ttl` (Standard: `600`)                                                                                                                                                                                                                                                      | [Dokumentation](https://github.com/miigotu/certbot-dns-godaddy/blob/main/README.md)                   |
| `google`          | Google Cloud     | `project_id`<br>`private_key_id`<br>`private_key`<br>`client_email`<br>`client_id`<br>`client_x509_cert_url` | `type` (Standard: `service_account`)<br>`auth_uri` (Standard: `https://accounts.google.com/o/oauth2/auth`)<br>`token_uri` (Standard: `https://accounts.google.com/o/oauth2/token`)<br>`auth_provider_x509_cert_url` (Standard: `https://www.googleapis.com/oauth2/v1/certs`) | [Dokumentation](https://certbot-dns-google.readthedocs.io/en/stable/)                                 |
| `hetzner`         | Hetzner          | `api_token`                                                                                                  |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/ctrlaltcoop/certbot-dns-hetzner/blob/main/README.md)               |
| `infomaniak`      | Infomaniak       | `token`                                                                                                      |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/infomaniak/certbot-dns-infomaniak/blob/main/README.rst)            |
| `ionos`           | IONOS            | `prefix`<br>`secret`                                                                                         | `endpoint` (Standard: `https://api.hosting.ionos.com`)                                                                                                                                                                                                                       | [Dokumentation](https://github.com/helgeerbe/certbot-dns-ionos/blob/master/README.md)                 |
| `linode`          | Linode           | `key`                                                                                                        |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-linode.readthedocs.io/en/stable/)                                 |
| `luadns`          | LuaDNS           | `email`<br>`token`                                                                                           |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-luadns.readthedocs.io/en/stable/)                                 |
| `njalla`          | Njalla           | `token`                                                                                                      |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/chaptergy/certbot-dns-njalla/blob/main/README.md)                  |
| `nsone`           | NS1              | `api_key`                                                                                                    |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-nsone.readthedocs.io/en/stable/)                                  |
| `ovh`             | OVH              | `application_key`<br>`application_secret`<br>`consumer_key`                                                  | `endpoint` (Standard: `ovh-eu`)                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-ovh.readthedocs.io/en/stable/)                                    |
| `pdns`            | PowerDNS         | `endpoint`<br>`api_key`<br>`server_id` (default: `localhost`)<br>`disable_notify` (default: `false`)         |                                                                                                                                                                                                                                                                              | [Documentation](https://github.com/kaechele/certbot-dns-pdns/blob/main/README.md)                     |
| `porkbun`         | Porkbun          | `api_key`<br>`secret_api_key`                                                                                |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/infinityofspace/certbot_dns_porkbun/blob/main/Readme.md)           |
| `rfc2136`         | RFC 2136         | `server`<br>`name`<br>`secret`                                                                               | `port` (Standard: `53`)<br>`algorithm` (Standard: `HMAC-SHA512`)<br>`sign_query` (Standard: `false`)                                                                                                                                                                         | [Dokumentation](https://certbot-dns-rfc2136.readthedocs.io/en/stable/)                                |
| `route53`         | Amazon Route 53  | `access_key_id`<br>`secret_access_key`                                                                       |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-route53.readthedocs.io/en/stable/)                                |
| `sakuracloud`     | Sakura Cloud     | `api_token`<br>`api_secret`                                                                                  |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-sakuracloud.readthedocs.io/en/stable/)                            |
| `scaleway`        | Scaleway         | `application_token`                                                                                          |                                                                                                                                                                                                                                                                              | [Dokumentation](https://github.com/vanonox/certbot-dns-scaleway/blob/main/README.rst)                 |
| `transip`         | TransIP          | `key_file`<br>`username`                                                                                     |                                                                                                                                                                                                                                                                              | [Dokumentation](https://certbot-dns-transip.readthedocs.io/en/stable/)                                |

!!! info "Weitere Provider und lego-Zugangsdaten verwenden"
    Die Tabelle enthält die bisher von BunkerWeb dokumentierten Provider; ihre alten Schlüssel
    bleiben gültig. Jeder andere lego-Provider funktioniert ebenfalls: Verwenden Sie seinen Code
    für `LETS_ENCRYPT_DNS_PROVIDER` und seine lego-Variablennamen als
    `LETS_ENCRYPT_DNS_CREDENTIAL_ITEM`-Einträge (siehe
    [lego-DNS-Provider-Dokumentation](https://go-acme.github.io/lego/dns/)). Einige alte Namen
    entsprechen anderen lego-Codes: `google` → `gcloud`, `nsone` → `ns1`, `gandi` → `gandiv5`,
    `rfc2136` → `dnsupdate`, `domainoffensive` → `dode`. Beide Schreibweisen werden akzeptiert.

### Beispielkonfigurationen

=== "Grundlegende HTTP-Challenge"

    Einfache Konfiguration mit HTTP-Challenges für eine einzelne Domain:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    ```

=== "Cloudflare DNS mit Wildcard"

    Konfiguration für Wildcard-Zertifikate mit Cloudflare DNS:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "cloudflare"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "api_token IHR_API_TOKEN"
    USE_LETS_ENCRYPT_WILDCARD: "yes"
    ```

=== "AWS Route53-Konfiguration"

    Konfiguration mit Amazon Route53 für DNS-Challenges:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "route53"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "aws_access_key_id IHR_ZUGRIFFSSCHLUESSEL"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "aws_secret_access_key IHR_GEHEIMSCHLUESSEL"
    ```

=== "Testen mit Staging-Umgebung und Wiederholungen"

    Konfiguration zum Testen der Einrichtung mit der Staging-Umgebung und erweiterten Wiederholungseinstellungen:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "http"
    USE_LETS_ENCRYPT_STAGING: "yes"
    LETS_ENCRYPT_MAX_RETRIES: "5"
    ```

=== "DigitalOcean mit benutzerdefinierter Propagationszeit"

    Konfiguration mit DigitalOcean DNS mit einer längeren Propagationswartezeit:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "digitalocean"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "token IHR_API_TOKEN"
    LETS_ENCRYPT_DNS_PROPAGATION: "120"
    ```

=== "Google Cloud DNS"

    Konfiguration mit Google Cloud DNS mit Anmeldeinformationen für ein Dienstkonto:

    ```yaml
    AUTO_LETS_ENCRYPT: "yes"
    EMAIL_LETS_ENCRYPT: "admin@example.com"
    LETS_ENCRYPT_CHALLENGE: "dns"
    LETS_ENCRYPT_DNS_PROVIDER: "google"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM: "project_id ihre-projekt-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_2: "private_key_id ihre-private-key-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_3: "private_key ihr-private-key"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_4: "client_email ihre-dienstkonto-email"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_5: "client_id ihre-client-id"
    LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_6: "client_x509_cert_url ihre-zertifikats-url"
    ```

### Zertifikate für öffentliche IPv4-Adressen

Öffentliche IPv4-Adressen in SERVER_NAME erfordern LETS_ENCRYPT_SERVER=letsencrypt, LETS_ENCRYPT_CHALLENGE=http und LETS_ENCRYPT_PROFILE=shortlived; IPv6 und nicht öffentliche Adressen werden abgelehnt.

Für eine IP-Kennung ist kein DNS-Eintrag nötig. Port 80 muss BunkerWeb für HTTP-01 direkt erreichen. Lassen Sie DISABLE_DEFAULT_SERVER_STRICT_SNI=no, da IP-Clients normalerweise kein SNI senden. Ohne SNI wird ein Zertifikat nur ausgewählt, wenn die lokale IPv4-Zieladresse in SERVER_NAME konfiguriert und in seinen IP-SANs enthalten ist. Kein Rückgriff auf das einzige zwischengespeicherte IP-Zertifikat: Hinter NAT muss die lokale Adresse der konfigurierten öffentlichen Adresse entsprechen. HTTP Host wählt kein Zertifikat aus. Das benutzerdefinierte Zertifikat des Standardservers behält Vorrang. DNS-Zertifikate und Kontoberechtigungen bleiben unverändert.

Im Single-Site-Modus (`MULTISITE=no`) sind die weiteren `SERVER_NAME`-Einträge Aliase des ersten und landen alle im selben Zertifikat. Werden Namen (Hostnamen oder IP-Adressen) zu einem Dienst hinzugefügt, der bereits ein Zertifikat hat, erweitert BunkerWeb es und behält das aktuelle Zertifikat, falls die Validierung eines neuen Namens fehlschlägt. Das Entfernen oder Austauschen eines Namens oder das Ändern der DNS-Zugangsdaten, des Profils, des Staging-Flags oder des ACME-Servers stellt ein neues Zertifikat aus. Eine solche erzwungene Erneuerung bestellt in ein temporäres Verzeichnis und ersetzt das aktuelle Zertifikat erst, wenn das neue installiert ist, sodass eine fehlgeschlagene Bestellung den Dienst bei seinem aktuellen Zertifikat belässt. Der Erneuerungsjob meldet außerdem ein fehlgeschlagenes Speichern der erneuerten Zertifikate in der Datenbank (Exit-Status `2`, oder `3`, wenn ein Zertifikat erneuert wurde), statt erfolgreich zu enden.

```env
SERVER_NAME=<PUBLIC_IPV4>
AUTO_LETS_ENCRYPT=yes
LETS_ENCRYPT_SERVER=letsencrypt
LETS_ENCRYPT_CHALLENGE=http
LETS_ENCRYPT_PROFILE=shortlived
DISABLE_DEFAULT_SERVER_STRICT_SNI=no
```

## Limit

STREAM-Unterstützung :warning:

Das Limit-Plugin in BunkerWeb bietet robuste Funktionen zur Durchsetzung von Begrenzungsrichtlinien auf Ihrer Website, um eine faire Nutzung zu gewährleisten und Ihre Ressourcen vor Missbrauch, Denial-of-Service-Angriffen und übermäßigem Ressourcenverbrauch zu schützen. Diese Richtlinien umfassen:

- **Anzahl der Verbindungen pro IP-Adresse** (STREAM-Unterstützung :white_check_mark:)
- **Anzahl der Anfragen pro IP-Adresse und URL innerhalb eines bestimmten Zeitraums** (STREAM-Unterstützung :x:)
- **Aggregierte (globale) Anfragerate pro Dienst, über alle Clients und URLs hinweg** (STREAM-Unterstützung :x:)

### Wie es funktioniert

1.  **Ratenbegrenzung:** Verfolgt die Anzahl der Anfragen von jeder Client-IP-Adresse an bestimmte URLs. Wenn ein Client die konfigurierte Ratenbegrenzung überschreitet, werden nachfolgende Anfragen vorübergehend abgelehnt.
2.  **Globale Ratenbegrenzung:** Verfolgt die Gesamtzahl der Anfragen an einen Dienst unabhängig von Client-IP oder URL und schützt die Kapazität des Ursprungs-/Backend-Servers vor aggregierten Verkehrsspitzen. Dies ist unabhängig von der Begrenzung pro IP/URL und wird vor dieser ausgewertet.
3.  **Verbindungsbegrenzung:** Überwacht und beschränkt die Anzahl der gleichzeitigen Verbindungen von jeder Client-IP-Adresse. Je nach verwendetem Protokoll (HTTP/1, HTTP/2, HTTP/3 oder Stream) können unterschiedliche Verbindungsgrenzen angewendet werden.
4.  In allen Fällen erhalten Clients, die die definierten Grenzwerte überschreiten, den HTTP-Statuscode **„429 - Too Many Requests“**, was hilft, eine Serverüberlastung zu verhindern.

### Schritte zur Verwendung

1.  **Anforderungsratenbegrenzung aktivieren:** Verwenden Sie `USE_LIMIT_REQ`, um die Anforderungsratenbegrenzung zu aktivieren und URL-Muster zusammen mit ihren entsprechenden Ratenbegrenzungen zu definieren.
2.  **Globale Ratenbegrenzung aktivieren:** Verwenden Sie `USE_LIMIT_REQ_GLOBAL`, um die gesamte aggregierte Anfragerate für einen Dienst zu begrenzen, unabhängig von Client-IP oder URL — nützlich, wenn der Schutz der Ursprungskapazität wichtiger ist als Fairness pro Client.
3.  **Verbindungsbegrenzung aktivieren:** Verwenden Sie `USE_LIMIT_CONN`, um die Verbindungsbegrenzung zu aktivieren und die maximale Anzahl gleichzeitiger Verbindungen für verschiedene Protokolle festzulegen.
4.  **Granulare Kontrolle anwenden:** Erstellen Sie mehrere Ratenbegrenzungsregeln für verschiedene URLs, um unterschiedliche Schutzniveaus auf Ihrer gesamten Website bereitzustellen.
5.  **Wirksamkeit überwachen:** Verwenden Sie die [Web-Benutzeroberfläche](web-ui.md), um Statistiken über begrenzte Anfragen und Verbindungen anzuzeigen.

### Konfigurationseinstellungen

=== "Anforderungsratenbegrenzung"

    | Einstellung      | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                             |
    | ---------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
    | `USE_LIMIT_REQ`  | `yes`    | multisite | nein     | **Anforderungsbegrenzung aktivieren:** Auf `yes` setzen, um die Funktion zur Ratenbegrenzung von Anfragen zu aktivieren.                                                 |
    | `LIMIT_REQ_URL`  | `/`      | multisite | ja       | **URL-Muster:** URL-Muster (PCRE-Regex), auf das die Ratenbegrenzung angewendet wird; verwenden Sie `/`, um es für alle Anfragen anzuwenden.                             |
    | `LIMIT_REQ_RATE` | `2r/s`   | multisite | ja       | **Ratenbegrenzung:** Maximale Anfragerate im Format `Nr/t`, wobei N die Anzahl der Anfragen und t die Zeiteinheit ist: s (Sekunde), m (Minute), h (Stunde) oder d (Tag). |

    !!! tip "Format der Ratenbegrenzung"
        Das Format der Ratenbegrenzung wird als `Nr/t` angegeben, wobei:

        - `N` die Anzahl der erlaubten Anfragen ist
        - `r` ein literales 'r' ist (für 'requests')
        - `/` ein literaler Schrägstrich ist
        - `t` die Zeiteinheit ist: `s` (Sekunde), `m` (Minute), `h` (Stunde) oder `d` (Tag)

        Zum Beispiel bedeutet `5r/m`, dass 5 Anfragen pro Minute von jeder IP-Adresse erlaubt sind.

    !!! info "Zählgenauigkeit über Worker hinweg"
        Ohne Redis ist die Zählung über Worker hinweg bis zu 100 Anfragen pro Zeitfenster exakt, für `LIMIT_REQ_RATE` und für `LIMIT_REQ_GLOBAL_RATE`: gleichzeitige Anfragen können das Limit nicht umgehen. Oberhalb von 100 Anfragen pro Zeitfenster können gleichzeitige Anfragen das Limit geringfügig überschreiten, da die Serialisierung des Zählers einer langen Anfragehistorie bei jeder Anfrage Durchsatz kosten würde. Mit Redis ist die Zählung immer exakt.

=== "Globale Ratenbegrenzung"

    | Einstellung             | Standard  | Kontext   | Mehrfach | Beschreibung                                                                                                                                            |
    | ----------------------- | --------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_REQ_GLOBAL`  | `no`      | multisite | nein     | **Globale Ratenbegrenzung aktivieren:** Auf `yes` setzen, um die gesamte aggregierte Anfragerate für den Dienst zu begrenzen (alle Clients, alle URLs). |
    | `LIMIT_REQ_GLOBAL_RATE` | `1000r/s` | multisite | nein     | **Globale Ratenbegrenzung:** Maximale aggregierte Anfragerate im Format `Nr/t`, gleiche Syntax wie `LIMIT_REQ_RATE`.                                    |

    !!! note "`USE_LIMIT_REQ=no` schaltet die URL-Regeln ab"
        `USE_LIMIT_REQ=no` deaktiviert die URL-Regeln eines Dienstes auch bei `USE_LIMIT_REQ_GLOBAL=yes`: Die globalen Standard-URL-Regeln gelten für ihn dann nicht mehr. Nur die Gesamtobergrenze von `USE_LIMIT_REQ_GLOBAL` begrenzt den Dienst weiterhin.

    !!! tip "Wann globale Ratenbegrenzung verwenden"
        Die Begrenzung pro IP/URL schützt vor einem einzelnen missbräuchlichen Client. Die globale Ratenbegrenzung schützt den Ursprungsserver selbst: Sie begrenzt den gesamten Durchsatz zu einem Dienst, unabhängig davon, wer anfragt. Verwenden Sie sie, wenn Ihr Backend eine bekannte Kapazitätsgrenze hat (z. B. einen Datenbank-Verbindungspool oder eine langsame Drittanbieter-API), die vor jeder Verkehrsspitze geschützt werden muss, ob legitim oder nicht. Sie wird vor den Regeln pro IP/URL geprüft und ist somit die erste Verteidigungslinie unter Last.

=== "Verbindungsbegrenzung"

    | Einstellung             | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                          |
    | ----------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------- |
    | `USE_LIMIT_CONN`        | `yes`    | multisite | nein     | **Verbindungsbegrenzung aktivieren:** Auf `yes` setzen, um die Funktion zur Verbindungsbegrenzung zu aktivieren.      |
    | `LIMIT_CONN_MAX_HTTP1`  | `10`     | multisite | nein     | **HTTP/1.X-Verbindungen:** Maximale Anzahl gleichzeitiger HTTP/1.X-Verbindungen pro IP-Adresse. Bereich: 1 bis 65535. |
    | `LIMIT_CONN_MAX_HTTP2`  | `100`    | multisite | nein     | **HTTP/2-Streams:** Maximale Anzahl gleichzeitiger HTTP/2-Streams pro IP-Adresse. Bereich: 1 bis 65535.               |
    | `LIMIT_CONN_MAX_HTTP3`  | `100`    | multisite | nein     | **HTTP/3-Streams:** Maximale Anzahl gleichzeitiger HTTP/3-Streams pro IP-Adresse. Bereich: 1 bis 65535.               |
    | `LIMIT_CONN_MAX_STREAM` | `10`     | multisite | nein     | **Stream-Verbindungen:** Maximale Anzahl gleichzeitiger Stream-Verbindungen pro IP-Adresse. Bereich: 1 bis 65535.     |

Wenn `SECURITY_MODE` auf `detect` steht, werden die Verbindungsgrenzen ausgewertet und protokolliert (`limiting connections, dry run`), aber nicht durchgesetzt.

!!! info "Verbindungs- vs. Anforderungsbegrenzung"

    - **Verbindungsbegrenzung** beschränkt die Anzahl der gleichzeitigen Verbindungen, die eine einzelne IP-Adresse aufrechterhalten kann.
    - **Anforderungsratenbegrenzung** beschränkt die Anzahl der Anfragen, die eine IP-Adresse innerhalb eines definierten Zeitraums stellen kann.

    Die Verwendung beider Methoden bietet einen umfassenden Schutz gegen verschiedene Arten von Missbrauch.

!!! warning "Festlegen angemessener Grenzwerte"
    Zu restriktive Grenzwerte können legitime Benutzer beeinträchtigen, insbesondere bei HTTP/2 und HTTP/3, wo Browser oft mehrere Streams verwenden. Die Standardwerte sind für die meisten Anwendungsfälle ausgewogen, aber erwägen Sie, sie je nach den Bedürfnissen Ihrer Anwendung und dem Benutzerverhalten anzupassen.

### Beispielkonfigurationen

=== "Grundschutz"

    Eine einfache Konfiguration mit Standardeinstellungen zum Schutz Ihrer gesamten Website:

    ```yaml
    USE_LIMIT_REQ: "yes"
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "2r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "Schutz spezifischer Endpunkte"

    Konfiguration mit unterschiedlichen Ratenbegrenzungen für verschiedene Endpunkte:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Standardregel für alle Anfragen
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "10r/s"

    # Strengere Begrenzung für die Anmeldeseite
    LIMIT_REQ_URL_2: "^/login"
    LIMIT_REQ_RATE_2: "1r/s"

    # Strengere Begrenzung für die API
    LIMIT_REQ_URL_3: "^/api/"
    LIMIT_REQ_RATE_3: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "10"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "10"
    ```

=== "Konfiguration für eine Website mit hohem Verkehrsaufkommen"

    Konfiguration, die für Websites mit hohem Verkehrsaufkommen mit großzügigeren Grenzwerten optimiert ist:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Allgemeine Begrenzung
    LIMIT_REQ_URL: "/"
    LIMIT_REQ_RATE: "30r/s"

    # Schutz des Admin-Bereichs
    LIMIT_REQ_URL_2: "^/admin/"
    LIMIT_REQ_RATE_2: "5r/s"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "50"
    LIMIT_CONN_MAX_HTTP2: "200"
    LIMIT_CONN_MAX_HTTP3: "200"
    LIMIT_CONN_MAX_STREAM: "30"
    ```

=== "Konfiguration für einen API-Server"

    Konfiguration, die für einen API-Server mit Ratenbegrenzungen in Anfragen pro Minute optimiert ist:

    ```yaml
    USE_LIMIT_REQ: "yes"

    # Öffentliche API-Endpunkte
    LIMIT_REQ_URL: "^/api/public/"
    LIMIT_REQ_RATE: "120r/m"

    # Private API-Endpunkte
    LIMIT_REQ_URL_2: "^/api/private/"
    LIMIT_REQ_RATE_2: "300r/m"

    # Authentifizierungsendpunkt
    LIMIT_REQ_URL_3: "^/api/auth"
    LIMIT_REQ_RATE_3: "10r/m"

    USE_LIMIT_CONN: "yes"
    LIMIT_CONN_MAX_HTTP1: "20"
    LIMIT_CONN_MAX_HTTP2: "100"
    LIMIT_CONN_MAX_HTTP3: "100"
    LIMIT_CONN_MAX_STREAM: "20"
    ```

## Load Balancer <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/cOVp0rAt5nw?si=iVhDio8o8S4F_uag' title='Load Balancer' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#load-balancer-pro).

STREAM-Unterstützung :x:

Provides load balancing feature to group of upstreams with optional healthchecks.

| Einstellung                               | Standardwert  | Kontext | Mehrfach | Beschreibung                                                       |
| ----------------------------------------- | ------------- | ------- | -------- | ------------------------------------------------------------------ |
| `LOADBALANCER_HEALTHCHECK_DICT_SIZE`      | `10m`         | global  | nein     | Shared dict size (datastore for all healthchecks).                 |
| `LOADBALANCER_UPSTREAM_NAME`              |               | global  | ja       | Name of the upstream (used in REVERSE_PROXY_HOST).                 |
| `LOADBALANCER_UPSTREAM_SERVERS`           |               | global  | ja       | List of servers/IPs in the server group.                           |
| `LOADBALANCER_UPSTREAM_MODE`              | `round-robin` | global  | ja       | Load balancing mode (round-robin or sticky).                       |
| `LOADBALANCER_UPSTREAM_STICKY_METHOD`     | `ip`          | global  | ja       | Sticky session method (ip or cookie).                              |
| `LOADBALANCER_UPSTREAM_RESOLVE`           | `no`          | global  | ja       | Dynamically resolve upstream hostnames.                            |
| `LOADBALANCER_UPSTREAM_KEEPALIVE`         |               | global  | ja       | Number of keepalive connections to cache per worker.               |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIMEOUT` | `60s`         | global  | ja       | Keepalive timeout for upstream connections.                        |
| `LOADBALANCER_UPSTREAM_KEEPALIVE_TIME`    | `1h`          | global  | ja       | Keepalive time for upstream connections.                           |
| `LOADBALANCER_HEALTHCHECK_URL`            | `/status`     | global  | ja       | The healthcheck URL.                                               |
| `LOADBALANCER_HEALTHCHECK_INTERVAL`       | `2000`        | global  | ja       | Healthcheck interval in milliseconds.                              |
| `LOADBALANCER_HEALTHCHECK_TIMEOUT`        | `1000`        | global  | ja       | Healthcheck timeout in milliseconds.                               |
| `LOADBALANCER_HEALTHCHECK_FALL`           | `3`           | global  | ja       | Number of failed healthchecks before marking the server as down.   |
| `LOADBALANCER_HEALTHCHECK_RISE`           | `1`           | global  | ja       | Number of successful healthchecks before marking the server as up. |
| `LOADBALANCER_HEALTHCHECK_VALID_STATUSES` | `200`         | global  | ja       | HTTP status considered valid in healthchecks.                      |
| `LOADBALANCER_HEALTHCHECK_CONCURRENCY`    | `10`          | global  | ja       | Maximum number of concurrent healthchecks.                         |
| `LOADBALANCER_HEALTHCHECK_TYPE`           | `http`        | global  | ja       | Type of healthcheck (http or https).                               |
| `LOADBALANCER_HEALTHCHECK_SSL_VERIFY`     | `yes`         | global  | ja       | Verify SSL certificate in healthchecks.                            |
| `LOADBALANCER_HEALTHCHECK_HOST`           |               | global  | ja       | Host header for healthchecks (useful for HTTPS).                   |

## Maintenance <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#maintenance-pro).

STREAM-Unterstützung :x:

Serve a maintenance page instead of forwarding requests to the application.

| Einstellung       | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                              |
| ----------------- | ------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MAINTENANCE` | `no`         | multisite | nein     | Replace reverse proxy responses with a maintenance page. Ignored on services with USE_UI=yes to preserve Web UI access. Let's Encrypt challenges remain accessible. Customize the page with Custom Pages. |

## Metrics

STREAM-Unterstützung :warning:

Das Metrics-Plugin bietet umfassende Überwachungs- und Datenerfassungsfunktionen für Ihre BunkerWeb-Instanz. Mit dieser Funktion können Sie verschiedene Leistungsindikatoren, Sicherheitsereignisse und Systemstatistiken verfolgen und erhalten so wertvolle Einblicke in das Verhalten und den Zustand Ihrer geschützten Websites und Dienste.

**So funktioniert es:**

1.  BunkerWeb erfasst während der Verarbeitung von Anfragen und Antworten wichtige Metriken.
2.  Zu diesen Metriken gehören Zähler für blockierte Anfragen, Leistungsmessungen und verschiedene sicherheitsrelevante Statistiken.
3.  Die Daten werden effizient im Speicher gespeichert, mit konfigurierbaren Grenzwerten, um eine übermäßige Ressourcennutzung zu verhindern.
4.  Für Multi-Instanz-Setups kann Redis zur Zentralisierung und Aggregation von Metrikdaten verwendet werden.
5.  Auf die erfassten Metriken kann über die API zugegriffen oder in der [Web-Benutzeroberfläche](web-ui.md) visualisiert werden.
6.  Diese Informationen helfen Ihnen, Sicherheitsbedrohungen zu identifizieren, Probleme zu beheben und Ihre Konfiguration zu optimieren.

### Technische Umsetzung

Das Metrics-Plugin funktioniert durch:

- Verwendung gemeinsamer Wörterbücher in NGINX, wobei `metrics_datastore` für HTTP und `metrics_datastore_stream` für TCP/UDP-Verkehr verwendet wird
- Nutzung eines LRU-Cache für eine effiziente In-Memory-Speicherung
- Periodische Synchronisierung von Daten zwischen Workern mithilfe von Timern
- Speicherung detaillierter Informationen über blockierte Anfragen, einschließlich der Client-IP-Adresse, des Landes, des Zeitstempels, der Anfragedetails und des Blockierungsgrunds
- Unterstützung von Plugin-spezifischen Metriken über eine gemeinsame Schnittstelle zur Metrikerfassung
- Bereitstellung von API-Endpunkten zur Abfrage erfasster Metriken

Redis-Zähler und Verlaufsdaten der Plugins werden nach Instanz-Hostname, Subsystem und Worker getrennt. Jede Instanz mit gemeinsamem Redis muss einen eindeutigen, stabilen Hostnamen verwenden. Ist kein Hostname verfügbar, bleiben diese Metriken lokal. Unveränderte Verlaufsdaten werden nicht neu geschrieben; angehängte Stapel können nach einer verlorenen Antwort ohne Duplikate wiederholt werden.

Alte Zähler bleiben lesbar, ohne in jede Instanz kopiert zu werden. Bei `METRICS_REDIS_TTL` größer als null bleibt ihre vorhandene Ablaufzeit erhalten; permanente alte Zähler erhalten diese TTL einmalig. Aktualisierte Worker verlängern sie nicht ständig. Bei `0` bleiben alte Zähler gemäß der Einstellung dauerhaft erhalten.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Metrics-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Metrikerfassung ist standardmäßig aktiviert. Sie können dies mit der Einstellung `USE_METRICS` steuern.
2.  **Speicherzuweisung konfigurieren:** Legen Sie die Speichermenge fest, die für die Metrikspeicherung zugewiesen werden soll, indem Sie die Einstellung `METRICS_MEMORY_SIZE` verwenden.
3.  **Speichergrenzen festlegen:** Definieren Sie, wie viele blockierte Anfragen pro Worker und in Redis mit den entsprechenden Einstellungen gespeichert werden sollen.
4.  **Auf die Daten zugreifen:** Sehen Sie sich die erfassten Metriken über die [Web-Benutzeroberfläche](web-ui.md) oder API-Endpunkte an.
5.  **Informationen analysieren:** Verwenden Sie die gesammelten Daten, um Muster zu erkennen, Sicherheitsprobleme zu identifizieren und Ihre Konfiguration zu optimieren.

### Erfasste Metriken

Das Metrics-Plugin erfasst die folgenden Informationen:

1.  **Blockierte Anfragen**: Für jede blockierte Anfrage werden die folgenden Daten gespeichert:
    - Anfrage-ID und Zeitstempel
    - Client-IP-Adresse und Land (sofern verfügbar)
    - HTTP-Methode und URL
    - HTTP-Statuscode
    - User-Agent
    - Blockierungsgrund und Sicherheitsmodus
    - Servername
    - Zusätzliche Daten im Zusammenhang mit dem Blockierungsgrund

2.  **Plugin-Zähler**: Verschiedene Plugin-spezifische Zähler, die Aktivitäten und Ereignisse verfolgen.

### API-Zugriff

Auf Metrikdaten kann über die internen API-Endpunkte von BunkerWeb zugegriffen werden:

- **Endpunkt**: `/metrics/{filter}`
- **Methode**: GET
- **Beschreibung**: Ruft Metrikdaten basierend auf dem angegebenen Filter ab
- **Antwortformat**: JSON-Objekt, das die angeforderten Metriken enthält

Zum Beispiel gibt `/metrics/requests` Informationen über blockierte Anfragen zurück.

!!! info "Konfiguration des API-Zugriffs"
    Um über die API auf Metriken zuzugreifen, müssen Sie sicherstellen, dass:

    1. Die API-Funktion mit `USE_API: "yes"` aktiviert ist (standardmäßig aktiviert)
    2. Ihre Client-IP in der Einstellung `API_WHITELIST_IP` enthalten ist (Standard ist `127.0.0.0/8`)
    3. Sie auf die API über den konfigurierten Port zugreifen (Standard ist `5000` über die Einstellung `API_HTTP_PORT`)
    4. Sie den korrekten `API_SERVER_NAME`-Wert im Host-Header verwenden (Standard ist `bwapi`)
    5. Wenn `API_TOKEN` konfiguriert ist, fügen Sie `Authorization: Bearer <token>` in die Anfrage-Header ein.

    Typische Anfragen:

    Ohne Token (wenn `API_TOKEN` nicht gesetzt ist):
    ```bash
    curl -H "Host: bwapi" \
         http://ihre-bunkerweb-instanz:5000/metrics/requests
    ```

    Mit Token (wenn `API_TOKEN` gesetzt ist):
    ```bash
    curl -H "Host: bwapi" \
         -H "Authorization: Bearer $API_TOKEN" \
         http://ihre-bunkerweb-instanz:5000/metrics/requests
    ```

    Wenn Sie den `API_SERVER_NAME` auf einen anderen Wert als den Standard `bwapi` angepasst haben, verwenden Sie diesen Wert stattdessen im Host-Header.

    Für sichere Produktionsumgebungen beschränken Sie den API-Zugriff auf vertrauenswürdige IPs und aktivieren Sie `API_TOKEN`.

### Konfigurationseinstellungen

| Einstellung                          | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                              |
| ------------------------------------ | -------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_METRICS`                        | `yes`    | multisite | nein     | **Metriken aktivieren:** Auf `yes` setzen, um die Erfassung und den Abruf von Metriken zu aktivieren.                                     |
| `METRICS_MEMORY_SIZE`                | `16m`    | global    | nein     | **Speichergröße:** Größe des internen Speichers für Metriken (z. B. `8192`, `16m`, `32m`).                                                 |
| `METRICS_MAX_BLOCKED_REQUESTS`       | `1k`     | global    | nein     | **Max. blockierte Anfragen:** Maximale Anzahl blockierter Anfragen, die pro Worker gespeichert werden sollen. Akzeptiert die Kurzschreibweise `k`/`m`. |
| `METRICS_MAX_BLOCKED_REQUESTS_REDIS` | `10k`    | global    | nein     | **Max. Redis-blockierte Anfragen:** Maximale Anzahl blockierter Anfragen, die in Redis gespeichert werden sollen. Akzeptiert die Kurzschreibweise `k`/`m`. |
| `METRICS_REDIS_TTL` | `30d` | global | nein | **Metrik-Redis-TTL:** Sekunden, bis Redis-Metrikschlüssel ablaufen (`0` = dauerhaft); bei jeder Synchronisation aufgefrischt, so dass aktive Daten nie ablaufen und aufgegebene Daten unter `volatile-lru` verdrängbar werden, damit Redis sich von `maxmemory` erholt. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden. |
| `MAX_LRU_HISTORY`                    | `1k`     | global    | nein     | **Max. LRU-Verlauf:** Anzahl der LRU-Slots pro Worker und Limit des Ereignisverlaufsarrays pro Schlüssel (Blockierungsverläufe, Authentifizierungsverläufe usw.). Akzeptiert die Kurzschreibweise `k`/`m`. |
| `METRICS_SAVE_TO_REDIS`              | `yes`    | global    | nein     | **Metriken in Redis speichern:** Auf `yes` setzen, um Metriken (Zähler und Tabellen) zur clusterweiten Aggregation in Redis zu speichern. |
| `METRICS_COLLECT_TIMINGS` | `yes` | global | nein | **Plugin-Zeiten erfassen:** Misst, wie lange jedes Plugin in jeder Anfragephase braucht, als count/sum/max-Aggregat je (Plugin, Phase). Es erzwingt eine NGINX-Zeitaktualisierung um jeden Plugin-Aufruf — etwa eine Mikrosekunde pro Anfrage über eine volle Kette; auf `no` setzen, um diese Kosten zu entfernen. Die Gesamtdauer der Anfrage wird immer erfasst. |
| `METRICS_MEMORY_MAX_RETRIES` | `5` | global | nein | **Max. Speicher-Wiederholungen:** Maximale Anzahl von Wiederholungen für Speicheroperationen. |
| `METRICS_PERSIST_TO_DB` | `yes` | global | nein | **Berichte persistieren:** Speichert Berichte über blockierte Anfragen dauerhaft und abfragbar in der Datenbank, indem die Instanzen regelmäßig abgefragt werden. Deaktiviert leben die Berichte nur im Arbeitsspeicher und in Redis. |
| `METRICS_RETENTION_DAYS` | `90` | global | nein | **Berichtsaufbewahrung (Tage):** Maximales Alter persistierter Berichte über blockierte Anfragen, bevor der Aufbewahrungsjob sie löscht. |
| `METRICS_RETENTION_MAX_ROWS` | `1000000` | global | nein | **Berichtsaufbewahrung (Zeilen):** Maximale Anzahl persistierter Berichte; der Aufbewahrungsjob löscht die ältesten Zeilen darüber hinaus. |
| `METRICS_BASELINE_SAMPLE_RATE` | `1` | global | nein | **Baseline-Abtastrate:** Prozentsatz der *nicht blockierten* Anfragen, die als Verkehrs-Baseline aufgezeichnet werden, damit die Anomalieerkennung lernt, wie normal aussieht (`0` schaltet sie ab, `1` erfasst eine von hundert Anfragen). Die Abtastung ist deterministisch anhand der Request-ID, und die Client-IP wird nie gespeichert. |
| `METRICS_MAX_BASELINE_REQUESTS` | `1k` | global | nein | **Max. Baseline-Datensätze:** Maximale Anzahl abgetasteter Baseline-Datensätze je Worker, bevor die ältesten verworfen werden. Dieser Puffer teilt sich `METRICS_MEMORY_SIZE` mit den Berichten, wird aber verworfen, statt sie zu verdrängen, wenn der Platz ausgeht. Senken Sie lieber die Abtastrate. |
| `METRICS_BASELINE_RETENTION_DAYS` | `14` | global | nein | **Baseline-Aufbewahrung (Tage):** Maximales Alter abgetasteter Baseline-Datensätze, bevor der Aufbewahrungsjob sie löscht. Bewusst kürzer als die Berichtsaufbewahrung: eine Baseline wächst weit schneller, und ein Modell wird auf dem jüngsten Normalverhalten trainiert. |
| `METRICS_BASELINE_RETENTION_MAX_ROWS` | `2000000` | global | nein | **Baseline-Aufbewahrung (Zeilen):** Maximale Anzahl aufzubewahrender Baseline-Datensätze. Getrennt von der Berichtsobergrenze, weil beide Tabellen sehr unterschiedlich schnell wachsen. |

!!! tip "Dimensionierung der Speicherzuweisung"
    Die Einstellung `METRICS_MEMORY_SIZE` sollte basierend auf Ihrem Verkehrsaufkommen und der Anzahl der Instanzen angepasst werden. Rohwerte in Byte sowie die Suffixe `k`/`m` werden unterstützt. Bei stark frequentierten Websites sollten Sie diesen Wert erhöhen, um sicherzustellen, dass alle Metriken ohne Datenverlust erfasst werden.

!!! info "Redis-Integration"
    Wenn BunkerWeb für die Verwendung von [Redis](#redis) konfiguriert ist, synchronisiert das Metrics-Plugin blockierte Anfragedaten automatisch mit dem Redis-Server. Dies bietet eine zentralisierte Ansicht von Sicherheitsereignissen über mehrere BunkerWeb-Instanzen hinweg. Unter Redis-`maxmemory`-Druck werden neue Berichte pro Worker gepuffert und synchronisiert, sobald Speicher frei wird, sodass Berichte über blockierte Anfragen nicht verloren gehen, während Redis voll ist.

!!! warning "Leistungsüberlegungen"
    Das Festlegen sehr hoher Werte für `METRICS_MAX_BLOCKED_REQUESTS` oder `METRICS_MAX_BLOCKED_REQUESTS_REDIS` kann den Speicherverbrauch erhöhen. Überwachen Sie Ihre Systemressourcen und passen Sie diese Werte entsprechend Ihren tatsächlichen Bedürfnissen und verfügbaren Ressourcen an.

!!! note "Worker-spezifischer Speicher"
    Jeder NGINX-Worker verwaltet seine eigenen Metriken im Speicher. Beim Zugriff auf Metriken über die API werden die Daten aller Worker automatisch aggregiert, um eine vollständige Ansicht zu erhalten.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Standardkonfiguration, die für die meisten Bereitstellungen geeignet ist:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "16m"
    METRICS_MAX_BLOCKED_REQUESTS: "1k"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10k"
    MAX_LRU_HISTORY: "1k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Umgebung mit geringen Ressourcen"

    Konfiguration, die für Umgebungen mit begrenzten Ressourcen optimiert ist:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "8m"
    METRICS_MAX_BLOCKED_REQUESTS: "500"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "10000"
    MAX_LRU_HISTORY: "500"
    METRICS_SAVE_TO_REDIS: "no"
    ```

=== "Umgebung mit hohem Verkehrsaufkommen"

    Konfiguration für Websites mit hohem Verkehrsaufkommen, die mehr Sicherheitsereignisse verfolgen müssen:

    ```yaml
    USE_METRICS: "yes"
    METRICS_MEMORY_SIZE: "64m"
    METRICS_MAX_BLOCKED_REQUESTS: "5000"
    METRICS_MAX_BLOCKED_REQUESTS_REDIS: "500000"
    MAX_LRU_HISTORY: "5k"
    METRICS_SAVE_TO_REDIS: "yes"
    ```

=== "Metriken deaktiviert"

    Konfiguration mit deaktivierter Metrikerfassung:

    ```yaml
    USE_METRICS: "no"
    ```

## Migration <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#migration-pro).

STREAM-Unterstützung :white_check_mark:

Migration of BunkerWeb configuration between instances made easy via the web UI

## Miscellaneous

STREAM-Unterstützung :warning:

Das Plugin "Verschiedenes" (Miscellaneous) bietet **wesentliche Grundeinstellungen**, die helfen, die Sicherheit und Funktionalität Ihrer Website aufrechtzuerhalten. Diese Kernkomponente bietet umfassende Kontrollen für:

- **Serververhalten** - Konfigurieren Sie, wie Ihr Server auf verschiedene Anfragen reagiert
- **HTTP-Einstellungen** - Verwalten Sie Methoden, Anforderungsgrößen und Protokolloptionen
- **Dateiverwaltung** - Steuern Sie die Bereitstellung statischer Dateien und optimieren Sie deren Auslieferung
- **Protokollunterstützung** - Aktivieren Sie moderne HTTP-Protokolle für eine bessere Leistung
- **Systemkonfigurationen** - Erweitern Sie die Funktionalität und verbessern Sie die Sicherheit

Ob Sie HTTP-Methoden einschränken, Anforderungsgrößen verwalten, das Datei-Caching optimieren oder steuern müssen, wie Ihr Server auf verschiedene Anfragen reagiert, dieses Plugin gibt Ihnen die Werkzeuge, um **das Verhalten Ihres Webdienstes feinabzustimmen** und gleichzeitig Leistung und Sicherheit zu optimieren.

### Hauptmerkmale

| Funktionskategorie                    | Beschreibung                                                                                                   |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| **Steuerung der HTTP-Methoden**       | Definieren Sie, welche HTTP-Methoden für Ihre Anwendung zulässig sind                                          |
| **Schutz des Standardservers**        | Verhindern Sie unbefugten Zugriff durch falsche Hostnamen und erzwingen Sie SNI für sichere Verbindungen       |
| **Verwaltung der Anforderungsgröße**  | Legen Sie Grenzwerte für Client-Anforderungskörper und Datei-Uploads fest                                      |
| **Bereitstellung statischer Dateien** | Konfigurieren und optimieren Sie die Auslieferung von statischen Inhalten aus benutzerdefinierten Stammordnern |
| **Datei-Caching**                     | Verbessern Sie die Leistung durch fortschrittliche Caching-Mechanismen für Dateideskriptoren                   |
| **Protokollunterstützung**            | Konfigurieren Sie moderne HTTP-Protokolloptionen (HTTP2/HTTP3) und Alt-Svc-Porteinstellungen                   |
| **Anonyme Berichterstattung**         | Optionale Nutzungsstatistik-Berichterstattung zur Verbesserung von BunkerWeb                                   |
| **Unterstützung für externe Plugins** | Erweitern Sie die Funktionalität durch die Integration externer Plugins über URLs                              |
| **Steuerung des HTTP-Status**         | Konfigurieren Sie, wie Ihr Server bei der Ablehnung von Anfragen reagiert (einschließlich Verbindungsabbruch)  |

### Konfigurationsanleitung

=== "Sicherheit des Standardservers"

    **Steuerung des Standardservers**

    In HTTP gibt der `Host`-Header den Zielserver an, aber er kann fehlen oder unbekannt sein, oft aufgrund von Bots, die nach Schwachstellen suchen.

    Um solche Anfragen zu blockieren:

    - Setzen Sie `DISABLE_DEFAULT_SERVER` auf `yes`, um solche Anfragen stillschweigend mit dem [NGINX-Statuscode `444`](https://http.dev/444) abzulehnen.
    - Für eine strengere Sicherheit aktivieren Sie `DISABLE_DEFAULT_SERVER_STRICT_SNI`, um SSL/TLS-Verbindungen ohne gültiges SNI abzulehnen.

    !!! success "Sicherheitsvorteile"
        - Blockiert die Manipulation des Host-Headers und das Scannen von virtuellen Hosts
        - Mindert die Risiken von HTTP-Request-Smuggling
        - Entfernt den Standardserver als Angriffsvektor

    | Einstellung                         | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                               |
    | ----------------------------------- | -------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
    | `DISABLE_DEFAULT_SERVER`            | `no`     | global  | nein     | **Standardserver:** Auf `yes` setzen, um den Standardserver zu deaktivieren, wenn kein Hostname mit der Anfrage übereinstimmt.             |
    | `DISABLE_DEFAULT_SERVER_STRICT_SNI` | `no`     | global  | nein     | **Striktes SNI:** Wenn auf `yes` gesetzt, ist SNI für HTTPS-Verbindungen erforderlich und Verbindungen ohne gültiges SNI werden abgelehnt. |

    !!! warning "SNI-Erzwingung"
        Die Aktivierung der strikten SNI-Validierung bietet eine stärkere Sicherheit, kann jedoch Probleme verursachen, wenn BunkerWeb hinter einem Reverse-Proxy betrieben wird, der HTTPS-Anfragen ohne Beibehaltung der SNI-Informationen weiterleitet. Testen Sie gründlich, bevor Sie dies in Produktionsumgebungen aktivieren. `DISABLE_DEFAULT_SERVER_STRICT_SNI` hat nur dann einen Standardserver, auf dem es durchgesetzt werden kann (`MULTISITE=yes`, oder `DISABLE_DEFAULT_SERVER=yes` im Single-Site-Modus) — im reinen Single-Site-Modus ist es stillschweigend wirkungslos, da der Block Ihres eigenen Dienstes bereits der NGINX-Standard ist.

=== "Dienstmodus"

    **Zweck eines Dienstes deklarieren**

    | Einstellung | Standard | Kontext | Mehrfach | Beschreibung |
    | ----------- | -------- | ------- | -------- | ------------ |
    | `SERVICE_MODE` | `standard` | multisite | nein | **Dienstmodus:** `standard` für einen gewöhnlichen Dienst, `redirect_only` für einen Listener, der ausschließlich weiterleitet. |

    `SERVICE_MODE` deklariert den Zweck eines Dienstes für die zentrale PRO-Kontingentklassifizierung.
    Ein ausdrücklich als `redirect_only` deklarierter Dienst mit **ausschließlich** einem
    Weiterleitungsprofil — ohne Reverse Proxy, eigene Konfiguration oder zugewiesene Ressourcen
    außer Weiterleitung oder Zertifikat — soll ohne Mengenbegrenzung vom PRO-Dienstkontingent
    ausgenommen werden. Dies wird nie aus `REDIRECT_TO` oder anderen Einstellungen abgeleitet.

    !!! info "Die Ausnahme ist noch nicht aktiv"
        Klassifizierungsregel und Tests sind vollständig, aber die Ausnahme hängt an einem internen
        Schalter, den eine spätere Version aktiviert. Bis dahin zählt auch eine gültige
        `redirect_only`-Deklaration genau wie ein gewöhnlicher Dienst. Heute ändert sie die
        Abrechnung nicht, sondern bereitet den Dienst auf die spätere Ausnahme vor. Ein
        `redirect_only`-Dienst mit einer unzulässigen Funktion zählt unabhängig vom Schalter
        weiterhin: Die Ausnahme ist eine bewusste Auswahl, kein Abmelden von der Abrechnung.

=== "Konfiguration des Standardservers"

    **Der Standardserver ist ein Dienst, den Sie bearbeiten können**

    Der Block, der Anfragen beantwortet, die zu keinem konfigurierten Dienst passen – ein unbekannter Hostname, eine rohe IP-Adresse, ein `Host`, den niemand bedient –, wird als **reservierter Dienst namens `default-server`** angezeigt. Er erscheint oben in der Dienstliste der Web-UI angeheftet und wird von `GET /services` mit `reserved: true` gekennzeichnet zurückgegeben.

    !!! warning "Nur Multisite"
        Dies ist eine **Multisite-Funktion**: Alles auf dieser Seite gilt, wenn `MULTISITE` auf `yes` steht. Dienstspezifische Einstellungen werden nur im Multisite-Modus materialisiert und zur Laufzeit aufgelöst, sodass bei `MULTISITE=no` der reservierte Dienst wirkungslos und unsichtbar ist – die reservierte Zeile wird nicht von `GET /services` aufgelistet, nicht in der Web-UI angezeigt, erscheint nie in `SERVER_NAME` – ein Dienst von Ihnen, der zufällig diesen Namen trägt, ist eine andere Sache, siehe den Upgrade-Hinweis am Ende dieses Absatzes – und die drei unten beschriebenen Phasenläufer werden nicht gerendert. Der Standardserver verhält sich genau wie vor 1.7, und die globale `DEFAULT_SERVER_SSL_*`-Zertifikatsüberschreibung wird gespeichert, aber nur bereitgestellt, wo ein Standardserver-Block existiert: Bei `MULTISITE=no` bedeutet das `DISABLE_DEFAULT_SERVER=yes`, andernfalls ist der Block Ihres einzelnen Dienstes der NGINX-Standard und beantwortet nicht zugeordnete Anfragen mit seinem eigenen Zertifikat (der Job protokolliert dazu eine Warnung). Bei einer bestehenden Single-Site-Bereitstellung wird die Zeile überhaupt nicht erstellt; bei einer neuen Installation kann sie erstellt werden, bevor `MULTISITE` zum ersten Mal geschrieben wurde – dann liegt sie einfach wirkungslos in der Datenbank. Setzen Sie `MULTISITE=yes`, und der reservierte Dienst ist bei der nächsten Konfigurationsspeicherung ohne Neustart vorhanden. Wenn bereits ein Dienst von Ihnen `default-server` heißt, wird er **nicht** übernommen: Ein Fehler wird protokolliert, der ihn benennt, und – anders als der reservierte Dienst – er kann weiterhin umbenannt und gelöscht werden, damit Sie ihn aus dem Weg räumen können. Bei `MULTISITE=no` wird er weiterhin genau wie jeder andere Ihrer Dienste bedient: Der Name bleibt in `SERVER_NAME`, und sein `server{}`-Block wird gerendert, mit einer Warnung bei jeder Generierung, die Sie bittet, ihn umzubenennen, bevor Sie `MULTISITE` aktivieren.

    Es ist eine echte Dienstzeile, daher werden Zertifikat, TLS-Einstellungen, Antwort-Header, Fehlerseiten und Whitelist genau wie bei jedem anderen Dienst gespeichert und bearbeitet. Er ist außerdem dauerhaft: Er kann nicht erstellt, umbenannt, in einen Entwurf umgewandelt oder gelöscht werden, er wird nie auf das PRO-Dienstkontingent angerechnet, und eine Autoconf-Bereitstellung, die ihren letzten Ingress entfernt, entfernt ihn nicht.

    Auf seiner Seite werden nur die Einstellungen angeboten, die ohne Hostname sinnvoll sind: die Zertifikatsanbieter, TLS, `errors`, `headers`, `whitelist` und die sonstigen Einstellungen. Reverse Proxy, gRPC, Weiterleitungen, Sessions, Antibot, mTLS, CORS und HTTP-Basic-Auth sind es nicht – es gibt keinen `Host`, an den geroutet werden könnte, und keine Dienstidentität, an die gebunden werden könnte, sodass diese Einstellungen gespeichert, aber nie angewendet würden.

    Diese Einstellungen laufen wirklich: Der Standardserver führt die Phasen `set`, `access` und `header` dieser kuratierten Teilmenge aus, was er zuvor nie tat. Damit ein Upgrade einer Bereitstellung nicht ändert, was der Catch-all-Block beantwortet, wird der reservierte Dienst bei der Erstellung mit `AUTO_REDIRECT_HTTP_TO_HTTPS=no`, `REDIRECT_HTTP_TO_HTTPS=no` und `USE_WHITELIST=no` **vorbelegt** – sichtbar auf seiner Seite und von Ihnen änderbar. Nur bei der Erstellung: Eine bestehende Zeile wird nie überschrieben. Bei einer **frischen** Installation kann die Zeile erstellt werden, bevor die Einstellungstabelle befüllt ist; in diesem Fall trägt sie keine vorbelegten Werte, und der Catch-all folgt Ihren globalen Einstellungen; bei Upgrades, bei denen Verhalten erhalten werden muss, wird immer vorbelegt.

    Ein Verhalten ist bewusst neu: `ALLOWED_METHODS` gilt jetzt auch hier, sodass eine Anfrage an einen von Ihnen nicht bedienten Hostnamen mit einer Methode außerhalb von `GET|POST|HEAD|QUERY` mit `405` statt der Standardseite beantwortet wird. Bans werden auf dem Standardserver durchgesetzt, und die Antwort-Header werden dort ausgegeben – beides der Sinn, ihn konfigurierbar zu machen.

    !!! info "Wo das Zertifikat liegt"
        Das vom Standardserver präsentierte Zertifikat wird über die vier **globalen** `DEFAULT_SERVER_SSL_*`-Einstellungen des Plugins [Benutzerdefiniertes SSL-Zertifikat](#custom-ssl-certificate) festgelegt, nicht über eine dienstspezifische. Die Seite des Standardservers verlinkt direkt dorthin.

    **Stream-(TCP-)Catch-all**

    Bei `stream` gibt es kein SNI bei reinem TCP und überhaupt keins bei UDP, sodass NGINX einen Block allein nach `address:port` auswählt: Ein Standardserver auf einem Port, den ein Dienst abhört, würde dort gewinnen und den Traffic dieses Dienstes beantworten. Der Stream-Standardserver ist daher opt-in und besitzt seine eigenen Ports.

    | Einstellung                        | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                             |
    | ------------------------------ | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `DEFAULT_SERVER_STREAM_PORTS`  |         | multisite | ja      | **Standardserver-Stream-Ports:** Ports, auf denen der Standardserver Stream-(TCP-)Verbindungen akzeptiert, die zu keinem konfigurierten Dienst passen. Leer deaktiviert dies, was der Standard ist. |
    | `DEFAULT_SERVER_STREAM_PORTS_SSL` |      | multisite | ja      | **Standardserver-Stream-Ports (TLS):** Welche dieser Ports über TLS bereitgestellt werden. Muss eine Teilmenge von `DEFAULT_SERVER_STREAM_PORTS` sein; leer bedeutet nur reines TCP.               |

    Legen Sie dies auf dem reservierten Dienst fest, zum Beispiel `default-server_DEFAULT_SERVER_STREAM_PORTS=9000` (und `_1`, `_2`, … für weitere Ports). Es ist eine Multisite-Einstellung wie jede andere, sodass eine **globale** Festlegung auch den Standardserver erreicht und dort den Listener öffnet – wenn das nicht gewünscht ist, schränken Sie es auf `default-server` ein.

    Drei Arten von Ports werden **abgelehnt**, wenn Sie sie auf dem reservierten Dienst speichern – dessen Seite in der Web-UI oder `PATCH /services/default-server` – jeweils mit Nennung dessen, was sie bereits belegt: ein Port, den ein Stream-Dienst abhört (ohne SNI würde der Standardserver den Traffic dieses Dienstes beantworten), ein von einem HTTP- oder HTTPS-Listener irgendwo in der Bereitstellung verwendeter Port, und ein Port, den BunkerWeb selbst bindet (der Healthcheck-Server, die interne API, und beim All-in-one-Image dessen Web-UI- und API-Dienst). Der mittlere ist keine Präferenz: `http{}` und `stream{}` öffnen ihre eigenen Sockets, sodass derselbe Port in beiden NGINX den Start verweigern lässt – und `8080`, der Standard-`HTTP_PORT`, ist genau dieser Fall.

    Wird er stattdessen **global** geschrieben, wird derselbe Wert akzeptiert – die Seite der globalen Einstellungen ist nicht der Speicherpfad des reservierten Dienstes – und zur Generierungszeit aufgelöst: Der störende Port wird aus dem Block des Standardservers entfernt, und der Grund wird protokolliert. Dasselbe geschieht mit einem Port, den ein Stream-Dienst *nach* dem Speichern beansprucht. So oder so behält der echte Dienst immer seinen Port.

    Ein auch in `DEFAULT_SERVER_STREAM_PORTS_SSL` aufgeführter Port wird mit `ssl` bereitgestellt und präsentiert das `DEFAULT_SERVER_SSL_*`-Zertifikat. Diese Liste ist der TLS-Schalter der obigen Ports, kein zweiter Satz von Listenern: Ein Port darin, den `DEFAULT_SERVER_STREAM_PORTS` nicht enthält, wird beim Speichern abgelehnt und mit einer Protokollzeile verworfen, falls er auf anderem Weg in die Datenbank gelangte. Jede Verbindung wird beantwortet und geschlossen; der Stream-Standardserver leitet niemals weiter.

=== "HTTP-Status bei Ablehnung"

    **Steuerung des HTTP-Status**

    Der erste Schritt bei der Behandlung von verweigertem Client-Zugriff ist die Definition der geeigneten Aktion. Dies kann mit der Einstellung `DENY_HTTP_STATUS` konfiguriert werden. Wenn BunkerWeb eine Anfrage ablehnt, können Sie seine Antwort steuern. Standardmäßig gibt es einen `403 Forbidden`-Status zurück und zeigt dem Client eine Webseite oder benutzerdefinierten Inhalt an.

    Alternativ schließt das Setzen auf `444` die Verbindung sofort, ohne eine Antwort zu senden. Dieser [nicht standardmäßige Statuscode](https://http.dev/444), der spezifisch für NGINX ist, ist nützlich, um unerwünschte Anfragen stillschweigend zu verwerfen.

    | Einstellung        | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                                          |
    | ------------------ | -------- | ------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `DENY_HTTP_STATUS` | `403`    | global  | nein     | **HTTP-Status bei Ablehnung:** HTTP-Statuscode, der gesendet wird, wenn eine Anfrage abgelehnt wird (403 oder 444). Code 444 schließt die Verbindung. |

    !!! warning "Überlegungen zum Statuscode 444"
        Da Clients kein Feedback erhalten, kann die Fehlerbehebung schwieriger sein. Das Setzen von `444` wird nur empfohlen, wenn Sie Falsch-Positive gründlich behandelt haben, mit BunkerWeb erfahren sind und ein höheres Sicherheitsniveau benötigen.

    !!! info "Stream-Modus"
        Im **Stream-Modus** wird diese Einstellung immer als `444` erzwungen, was bedeutet, dass die Verbindung geschlossen wird, unabhängig vom konfigurierten Wert.

=== "HTTP-Methoden"

    **Steuerung der HTTP-Methoden**

    Die Beschränkung der HTTP-Methoden auf nur diejenigen, die von Ihrer Anwendung benötigt werden, ist eine grundlegende Sicherheitsmaßnahme, die dem Prinzip der geringsten Rechte folgt. Indem Sie explizit zulässige HTTP-Methoden definieren, können Sie das Risiko der Ausnutzung durch ungenutzte oder gefährliche Methoden minimieren.

    Diese Funktion wird mit der Einstellung `ALLOWED_METHODS` konfiguriert, wobei die Methoden aufgelistet und durch ein `|` getrennt sind (Standard: `GET|POST|HEAD|QUERY`). Wenn ein Client versucht, eine nicht aufgelistete Methode zu verwenden, antwortet der Server mit einem **405 - Method Not Allowed**-Status.

    Für die meisten Websites ist der Standardwert `GET|POST|HEAD|QUERY` ausreichend. Wenn Ihre Anwendung RESTful-APIs verwendet, müssen Sie möglicherweise Methoden wie `PUT` und `DELETE` hinzufügen. Benutzerdefinierte Großbuchstaben-Methoden dürfen zudem Unterstriche und Bindestriche enthalten, um mit nicht standardisierten Protokollen kompatibel zu sein (z. B. `CCM_POST`, `M-SEARCH`).

    !!! success "Sicherheitsvorteile"
        - Verhindert die Ausnutzung von ungenutzten oder unnötigen HTTP-Methoden
        - Reduziert die Angriffsfläche durch Deaktivierung potenziell schädlicher Methoden
        - Blockiert von Angreifern verwendete Techniken zur Aufzählung von HTTP-Methoden

    | Einstellung       | Standard          | Kontext   | Mehrfach | Beschreibung                                                                         |
    | ----------------- | ----------------- | --------- | -------- | ------------------------------------------------------------------------------------ |
    | `ALLOWED_METHODS` | `GET\|POST\|HEAD\|QUERY` | multisite | nein     | **HTTP-Methoden:** Liste der erlaubten HTTP-Methoden, getrennt durch Pipe-Zeichen (` | `). Benutzerdefinierte Großbuchstaben-Methoden dürfen Unterstriche und Bindestriche enthalten. |

    !!! abstract "CORS und Preflight-Anfragen"
        Wenn `USE_CORS` auf `yes` steht, erreichen CORS-Preflight-Anfragen (eine `OPTIONS`-Anfrage mit den Headern `Origin` und `Access-Control-Request-Method`) das [CORS](#cors)-Plugin, auch wenn `OPTIONS` nicht in `ALLOWED_METHODS` steht. Jede andere `OPTIONS`-Anfrage benötigt `OPTIONS` weiterhin in dieser Liste.

    !!! danger "Sicherheitsüberlegungen"
        - **Vermeiden Sie die Aktivierung von `TRACE` oder `CONNECT`:** Diese Methoden werden selten benötigt und können erhebliche Sicherheitsrisiken mit sich bringen, wie z. B. die Ermöglichung von Cross-Site-Tracing (XST) oder Tunneling-Angriffen.
        - **Überprüfen Sie regelmäßig die erlaubten Methoden:** Überprüfen Sie die `ALLOWED_METHODS`-Einstellung regelmäßig, um sicherzustellen, dass sie den aktuellen Anforderungen Ihrer Anwendung entspricht.
        - **Testen Sie gründlich vor der Bereitstellung:** Änderungen an den Einschränkungen von HTTP-Methoden können die Anwendungsfunktionalität beeinträchtigen. Validieren Sie Ihre Konfiguration in einer Staging-Umgebung, bevor Sie sie in der Produktion anwenden.

=== "Größenbeschränkungen für Anfragen"

    **Größenbeschränkungen für Anfragen**

    Die maximale Größe des Anforderungskörpers kann mit der Einstellung `MAX_CLIENT_SIZE` gesteuert werden (Standard: `10m`). Akzeptierte Werte folgen der [hier](https://nginx.org/en/docs/syntax.html) beschriebenen Syntax.

    !!! success "Sicherheitsvorteile"
        - Schützt vor Denial-of-Service-Angriffen durch übermäßige Payload-Größen
        - Mildert Pufferüberlauf-Schwachstellen
        - Verhindert Angriffe durch Datei-Uploads
        - Reduziert das Risiko der Erschöpfung von Serverressourcen

    | Einstellung       | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                          |
    | ----------------- | -------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `MAX_CLIENT_SIZE` | `10m`    | multisite | nein     | **Maximale Anforderungsgröße:** Die maximal zulässige Größe für Client-Anforderungskörper (z. B. Datei-Uploads).                                      |
    | `MAX_HEADERS`     | `100`    | global    | nein     | **Maximale Header:** Maximale Anzahl an Header-Zeilen pro Anfrage. Anfragen, die dieses Limit überschreiten, werden mit `400 Bad Request` abgewiesen. |

    !!! tip "Best Practices für die Konfiguration der Anforderungsgröße"
        Wenn Sie einen Anforderungskörper von unbegrenzter Größe zulassen müssen, können Sie den Wert `MAX_CLIENT_SIZE` auf `0` setzen. Dies wird jedoch aufgrund potenzieller Sicherheits- und Leistungsrisiken **nicht empfohlen**.

        **Best Practices:**

        - Konfigurieren Sie `MAX_CLIENT_SIZE` immer auf den kleinstmöglichen Wert, der die legitimen Anforderungen Ihrer Anwendung erfüllt.
        - Überprüfen und passen Sie diese Einstellung regelmäßig an die sich ändernden Bedürfnisse Ihrer Anwendung an.
        - Vermeiden Sie es, `0` zu setzen, es sei denn, es ist absolut notwendig, da dies Ihren Server Denial-of-Service-Angriffen und Ressourcenerschöpfung aussetzen kann.

        Durch sorgfältige Verwaltung dieser Einstellung können Sie optimale Sicherheit und Leistung für Ihre Anwendung gewährleisten.

=== "Protokollunterstützung"

    **HTTP-Protokolleinstellungen**

    Moderne HTTP-Protokolle wie HTTP/2 und HTTP/3 verbessern Leistung und Sicherheit. BunkerWeb ermöglicht eine einfache Konfiguration dieser Protokolle.

    !!! success "Sicherheits- und Leistungsvorteile"
        - **Sicherheitsvorteile:** Moderne Protokolle wie HTTP/2 und HTTP/3 erzwingen standardmäßig TLS/HTTPS, reduzieren die Anfälligkeit für bestimmte Angriffe und verbessern die Privatsphäre durch verschlüsselte Header (HTTP/3).
        - **Leistungsvorteile:** Funktionen wie Multiplexing, Header-Komprimierung, Server-Push und binäre Datenübertragung verbessern Geschwindigkeit und Effizienz.

    | Einstellung          | Standard | Kontext   | Mehrfach | Beschreibung                                                                      |
    | -------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------- |
    | `LISTEN_HTTP`        | `yes`    | multisite | nein     | **HTTP-Listen:** Auf (unsichere) HTTP-Anfragen antworten, wenn auf `yes` gesetzt. Kann auch durch Leerlassen von `HTTP_PORT` deaktiviert werden. |
    | `HTTP2`              | `yes`    | multisite | nein     | **HTTP2:** Unterstützt das HTTP2-Protokoll, wenn HTTPS aktiviert ist.             |
    | `HTTP3`              | `yes`    | multisite | nein     | **HTTP3:** Unterstützt das HTTP3-Protokoll, wenn HTTPS aktiviert ist.             |
    | `HTTP3_ALT_SVC_PORT` | `443`    | multisite | nein     | **HTTP3 Alt-Svc Port:** Port, der im Alt-Svc-Header für HTTP3 verwendet wird.     |

    !!! example "Über HTTP/3"
        HTTP/3, die neueste Version des Hypertext Transfer Protocol, verwendet QUIC über UDP anstelle von TCP und behebt Probleme wie das Head-of-Line-Blocking für schnellere, zuverlässigere Verbindungen.

        NGINX hat ab Version 1.25.0 experimentelle Unterstützung für HTTP/3 und QUIC eingeführt. Diese Funktion ist jedoch noch experimentell, und bei der Verwendung in der Produktion ist Vorsicht geboten. Weitere Einzelheiten finden Sie in der [offiziellen Dokumentation von NGINX](https://nginx.org/en/docs/quic.html).

        Gründliche Tests werden empfohlen, bevor HTTP/3 in Produktionsumgebungen aktiviert wird.

        HTTP/3 wird stillschweigend deaktiviert, wenn `USE_PROXY_PROTOCOL` auf `yes` gesetzt ist. NGINX kann den PROXY-Protocol-Header auf einem QUIC-Listener nicht lesen, daher werden weder ein `quic`-Listener noch ein `Alt-Svc`-Header erzeugt, obwohl `HTTP3` weiterhin `yes` meldet, und `LIMIT_CONN_MAX_HTTP3` bleibt wirkungslos. Beenden Sie das PROXY-Protocol vorgelagert oder beschränken Sie sich auf HTTP/1.1 und HTTP/2.

=== "Bereitstellung statischer Dateien"

    **Konfiguration der Dateibereitstellung**

    BunkerWeb kann statische Dateien direkt bereitstellen oder als Reverse-Proxy zu einem Anwendungsserver fungieren. Standardmäßig werden Dateien aus `/var/www/html/{server_name}` bereitgestellt.

    | Einstellung   | Standard                      | Kontext   | Mehrfach | Beschreibung                                                                                                                           |
    | ------------- | ----------------------------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------- |
    | `SERVE_FILES` | `yes`                         | multisite | nein     | **Dateien bereitstellen:** Wenn auf `yes` gesetzt, stellt BunkerWeb statische Dateien aus dem konfigurierten Stammordner bereit.       |
    | `ROOT_FOLDER` | `/var/www/html/{server_name}` | multisite | nein     | **Stammordner:** Das Verzeichnis, aus dem statische Dateien bereitgestellt werden sollen. Leer bedeutet, den Standardort zu verwenden. |

    !!! tip "Best Practices für die Bereitstellung statischer Dateien"
        - **Direkte Bereitstellung:** Aktivieren Sie die Dateibereitstellung (`SERVE_FILES=yes`), wenn BunkerWeb für die direkte Bereitstellung statischer Dateien verantwortlich ist.
        - **Reverse-Proxy:** Wenn BunkerWeb als Reverse-Proxy fungiert, **deaktivieren Sie die Dateibereitstellung** (`SERVE_FILES=no`), um die Angriffsfläche zu reduzieren und die Exposition unnötiger Verzeichnisse zu vermeiden.
        - **Berechtigungen:** Stellen Sie sicher, dass die Dateiberechtigungen und Pfadkonfigurationen korrekt sind, um unbefugten Zugriff zu verhindern.
        - **Sicherheit:** Vermeiden Sie die Exposition sensibler Verzeichnisse oder Dateien durch Fehlkonfigurationen.

        Durch sorgfältige Verwaltung der Bereitstellung statischer Dateien können Sie die Leistung optimieren und gleichzeitig eine sichere Umgebung aufrechterhalten.

=== "Systemeinstellungen"

    **Plugin- und Systemverwaltung**

    Diese Einstellungen verwalten die Interaktion von BunkerWeb mit externen Systemen und tragen durch optionale anonyme Nutzungsstatistiken zur Verbesserung des Produkts bei.

    **Anonyme Berichterstattung**

    Die anonyme Berichterstattung gibt dem BunkerWeb-Team Einblicke, wie die Software verwendet wird. Dies hilft, Verbesserungsbereiche zu identifizieren und die Entwicklung von Funktionen zu priorisieren. Die Berichte sind rein statistisch und enthalten keine sensiblen oder persönlich identifizierbaren Informationen. Sie umfassen:

    - Aktivierte Funktionen
    - Allgemeine Konfigurationsmuster

    Sie können diese Funktion bei Bedarf deaktivieren, indem Sie `SEND_ANONYMOUS_REPORT` auf `no` setzen.

    **Externe Plugins**

    Externe Plugins ermöglichen es Ihnen, die Funktionalität von BunkerWeb durch die Integration von Drittanbieter-Modulen zu erweitern. Dies ermöglicht zusätzliche Anpassungen und fortgeschrittene Anwendungsfälle.

    !!! danger "Sicherheit externer Plugins"
        **Externe Plugins können Sicherheitsrisiken mit sich bringen, wenn sie nicht ordnungsgemäß überprüft werden.** Befolgen Sie diese Best Practices, um potenzielle Bedrohungen zu minimieren:

        - Verwenden Sie nur Plugins aus vertrauenswürdigen Quellen.
        - Überprüfen Sie die Integrität der Plugins mithilfe von Prüfsummen, sofern verfügbar.
        - Überprüfen und aktualisieren Sie Plugins regelmäßig, um Sicherheit und Kompatibilität zu gewährleisten.

        Weitere Einzelheiten finden Sie in der [Plugin-Dokumentation](plugins.md).

    | Einstellung             | Standard | Kontext | Mehrfach | Beschreibung                                                                                  |
    | ----------------------- | -------- | ------- | -------- | --------------------------------------------------------------------------------------------- |
    | `SEND_ANONYMOUS_REPORT` | `yes`    | global  | nein     | **Anonyme Berichte:** Senden Sie anonyme Nutzungsberichte an die BunkerWeb-Maintainer.        |
    | `EXTERNAL_PLUGIN_URLS`  |          | global  | nein     | **Externe Plugins:** URLs für externe Plugins zum Herunterladen (durch Leerzeichen getrennt). Höchstens 50 MiB pro URL; `#sha256=<digest>` anhängen, um den Inhalt zu pinnen; einfaches `http://` ist veraltet und wird ab 1.7.0 final abgelehnt. Das Entfernen einer URL deinstalliert die davon stammenden Plugins samt ihren gespeicherten Werten, sobald alle übrigen URLs heruntergeladen werden; von Hand hinzugefügte oder in der Web-Oberfläche hochgeladene Plugins werden nie entfernt. |

=== "Datei-Caching"

    **Optimierung des Datei-Cache**

    Der Cache für offene Dateien verbessert die Leistung, indem er Dateideskriptoren und Metadaten im Speicher speichert und so die Notwendigkeit wiederholter Dateisystemoperationen reduziert.

    !!! success "Vorteile des Datei-Caching"
        - **Leistung:** Reduziert Dateisystem-I/O, verringert die Latenz und senkt die CPU-Auslastung für Dateioperationen.
        - **Sicherheit:** Mildert Timing-Angriffe durch Caching von Fehlerantworten und reduziert die Auswirkungen von DoS-Angriffen auf das Dateisystem.

    | Einstellung                | Standard                | Kontext   | Mehrfach | Beschreibung                                                                                                                |
    | -------------------------- | ----------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------- |
    | `USE_OPEN_FILE_CACHE`      | `no`                    | multisite | nein     | **Cache aktivieren:** Aktivieren Sie das Caching von Dateideskriptoren und Metadaten, um die Leistung zu verbessern.        |
    | `OPEN_FILE_CACHE`          | `max=1000 inactive=20s` | multisite | nein     | **Cache-Konfiguration:** Konfigurieren Sie den Cache für offene Dateien (z. B. maximale Einträge und Inaktivitäts-Timeout). |
    | `OPEN_FILE_CACHE_ERRORS`   | `yes`                   | multisite | nein     | **Fehler zwischenspeichern:** Speichert Fehler bei der Suche nach Dateideskriptoren sowie erfolgreiche Suchen zwischen.     |
    | `OPEN_FILE_CACHE_MIN_USES` | `2`                     | multisite | nein     | **Mindestverwendungen:** Mindestanzahl von Zugriffen während des inaktiven Zeitraums, damit eine Datei im Cache verbleibt.  |
    | `OPEN_FILE_CACHE_VALID`    | `30s`                   | multisite | nein     | **Cache-Gültigkeit:** Zeit, nach der zwischengespeicherte Elemente erneut validiert werden.                                 |

    **Konfigurationsanleitung**

    So aktivieren und konfigurieren Sie das Datei-Caching:
    1. Setzen Sie `USE_OPEN_FILE_CACHE` auf `yes`, um die Funktion zu aktivieren.
    2. Passen Sie die `OPEN_FILE_CACHE`-Parameter an, um die maximale Anzahl von Cache-Einträgen und deren Inaktivitäts-Timeout festzulegen.
    3. Verwenden Sie `OPEN_FILE_CACHE_ERRORS`, um sowohl erfolgreiche als auch fehlgeschlagene Suchen zwischenzuspeichern und so wiederholte Dateisystemoperationen zu reduzieren.
    4. Legen Sie mit `OPEN_FILE_CACHE_MIN_USES` die Mindestanzahl von Zugriffen fest, die erforderlich ist, damit eine Datei im Cache verbleibt.
    5. Definieren Sie die Gültigkeitsdauer des Caches mit `OPEN_FILE_CACHE_VALID`, um zu steuern, wie oft zwischengespeicherte Elemente erneut validiert werden.

    !!! tip "Bewährte Praktiken"
        - Aktivieren Sie das Datei-Caching für Websites mit vielen statischen Dateien, um die Leistung zu verbessern.
        - Überprüfen und optimieren Sie die Cache-Einstellungen regelmäßig, um Leistung und Ressourcenverbrauch auszugleichen.
        - In dynamischen Umgebungen, in denen sich Dateien häufig ändern, sollten Sie die Gültigkeitsdauer des Caches verkürzen oder die Funktion deaktivieren, um die Aktualität der Inhalte zu gewährleisten.

### Beispielkonfigurationen

=== "Sicherheit des Standardservers"

    Beispielkonfiguration zum Deaktivieren des Standardservers und Erzwingen von striktem SNI:

    ```yaml
    DISABLE_DEFAULT_SERVER: "yes"
    DISABLE_DEFAULT_SERVER_STRICT_SNI: "yes"
    ```

=== "HTTP-Status bei Ablehnung"

    Beispielkonfiguration zum stillschweigenden Verwerfen unerwünschter Anfragen:

    ```yaml
    DENY_HTTP_STATUS: "444"
    ```

=== "HTTP-Methoden"

    Beispielkonfiguration zur Beschränkung der HTTP-Methoden auf die für eine RESTful-API erforderlichen:

    ```yaml
    ALLOWED_METHODS: "GET|POST|PUT|DELETE"
    ```

=== "Größenbeschränkungen für Anfragen"

    Beispielkonfiguration zur Begrenzung der maximalen Größe des Anforderungskörpers:

    ```yaml
    MAX_CLIENT_SIZE: "5m"
    ```

=== "Protokollunterstützung"

    Beispielkonfiguration zur Aktivierung von HTTP/2 und HTTP/3 mit einem benutzerdefinierten Alt-Svc-Port:

    ```yaml
    HTTP2: "yes"
    HTTP3: "yes"
    HTTP3_ALT_SVC_PORT: "443"
    ```

=== "Bereitstellung statischer Dateien"

    Beispielkonfiguration zur Bereitstellung statischer Dateien aus einem benutzerdefinierten Stammordner:

    ```yaml
    SERVE_FILES: "yes"
    ROOT_FOLDER: "/var/www/custom-folder"
    ```

=== "Datei-Caching"

    Beispielkonfiguration zur Aktivierung und Optimierung des Datei-Caching:

    ```yaml
    USE_OPEN_FILE_CACHE: "yes"
    OPEN_FILE_CACHE: "max=2000 inactive=30s"
    OPEN_FILE_CACHE_ERRORS: "yes"
    OPEN_FILE_CACHE_MIN_USES: "3"
    OPEN_FILE_CACHE_VALID: "60s"
    ```

## ModSecurity

STREAM-Unterstützung :x:

Das ModSecurity-Plugin integriert die leistungsstarke [ModSecurity](https://modsecurity.org) Web Application Firewall (WAF) in BunkerWeb. Diese Integration bietet robusten Schutz gegen eine Vielzahl von Webangriffen, indem sie das [OWASP Core Rule Set (CRS)](https://coreruleset.org) nutzt, um Bedrohungen wie SQL-Injection, Cross-Site-Scripting (XSS), Local File Inclusion und mehr zu erkennen und zu blockieren.

**So funktioniert es:**

1.  Wenn eine Anfrage empfangen wird, bewertet ModSecurity sie anhand des aktiven Regelsatzes.
2.  Das OWASP Core Rule Set überprüft Header, Cookies, URL-Parameter und den Body-Inhalt.
3.  Jeder erkannte Verstoß trägt zu einem Gesamt-Anomalie-Score bei.
4.  Wenn dieser Score den konfigurierten Schwellenwert überschreitet, wird die Anfrage blockiert.
5.  Detaillierte Protokolle werden erstellt, um zu diagnostizieren, welche Regeln ausgelöst wurden und warum.

!!! success "Wichtige Vorteile"

      1. **Branchenstandard-Schutz:** Verwendet die weit verbreitete Open-Source-Firewall ModSecurity.
      2. **OWASP Core Rule Set:** Verwendet von der Community gepflegte Regeln, die die OWASP Top Ten und mehr abdecken.
      3. **Konfigurierbare Sicherheitsstufen:** Passen Sie die Paranoia-Stufen an, um die Sicherheit mit potenziellen Falsch-Positiven auszugleichen.
      4. **Detaillierte Protokollierung:** Bietet gründliche Audit-Protokolle zur Analyse von Angriffen.
      5. **Plugin-Unterstützung:** Erweitern Sie den Schutz mit optionalen CRS-Plugins, die auf Ihre Anwendungen zugeschnitten sind.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um ModSecurity zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** ModSecurity ist standardmäßig aktiviert. Dies kann mit der Einstellung `USE_MODSECURITY` gesteuert werden.
2.  **Wählen Sie eine CRS-Version:** Wählen Sie eine Version des OWASP Core Rule Set (v3 oder v4).
3.  **Plugins hinzufügen:** Aktivieren Sie optional CRS-Plugins, um die Regelabdeckung zu verbessern.
4.  **Überwachen und anpassen:** Verwenden Sie Protokolle und die [Web-Benutzeroberfläche](web-ui.md), um Falsch-Positive zu identifizieren und die Einstellungen anzupassen.

### Konfigurationseinstellungen

| Einstellung                           | Standard                              | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                         |
| ------------------------------------- | ------------------------------------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MODSECURITY`                     | `yes`                                 | multisite | nein     | **ModSecurity aktivieren:** Schalten Sie den Schutz der ModSecurity Web Application Firewall ein.                                                                                                                                                    |
| `USE_MODSECURITY_CRS`                 | `yes`                                 | multisite | nein     | **Core Rule Set verwenden:** Aktivieren Sie das OWASP Core Rule Set für ModSecurity.                                                                                                                                                                 |
| `MODSECURITY_CRS_VERSION`             | `4`                                   | multisite | nein     | **CRS-Version:** Die Version des zu verwendenden OWASP Core Rule Set. Optionen: `3` oder `4`. Hinweis: `nightly` ist veraltet und verwendet standardmäßig v4.                                                                                        |
| `MODSECURITY_SEC_RULE_ENGINE`         | `On`                                  | multisite | nein     | **Regel-Engine:** Steuern Sie, ob Regeln erzwungen werden. Optionen: `On`, `DetectionOnly` oder `Off`.                                                                                                                                               |
| `MODSECURITY_SEC_AUDIT_ENGINE`        | `RelevantOnly`                        | multisite | nein     | **Audit-Engine:** Steuern Sie, wie die Audit-Protokollierung funktioniert. Optionen: `On`, `Off` oder `RelevantOnly`.                                                                                                                                |
| `MODSECURITY_SEC_AUDIT_LOG_PARTS`     | `BCFH`                                | multisite | nein     | **Audit-Protokoll-Teile:** Welche Teile von Anfragen/Antworten in Audit-Protokolle aufgenommen werden sollen.                                                                                                                                        |
| `MODSECURITY_SEC_AUDIT_LOG`           | `/var/log/bunkerweb/modsec_audit.log` | multisite | nein     | **Audit-Protokoll-Pfad:** Pfad der Datei, in die ModSecurity Audit-Einträge schreibt. Muss eine reguläre Datei sein: Der serielle Audit-Writer sperrt sie, was bei einer Pipe oder einem Stream nicht möglich ist. Muss unter `/var/log/bunkerweb/` liegen und auf `.log` enden.                                   |
| `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` | `131072`                              | multisite | nein     | **Body-Limit ohne Dateien:** Maximale Größe des Anfrageinhalts ohne Datei-Uploads. Akzeptiert Bytes oder Suffixe (`k`, `m`, `g`), etwa `131072`, `256k`, `1m`, `2g`. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT` | | multisite | nein | **Request-Body-Limit:** Maximale von ModSecurity geprüfte Größe des Anfrageinhalts, mit Suffixen `k`/`m`/`g`. Größere Anfragen werden gemäß `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` behandelt. Leer leitet den Wert aus `MAX_CLIENT_SIZE` ab. NGINX erzwingt `MAX_CLIENT_SIZE` vor ModSecurity, daher bleibt ein höherer Wert wirkungslos. |
| `MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION` | `Reject` | multisite | nein | **Aktion bei überschrittenem Body-Limit:** `Reject` antwortet mit `403` (eine Anfrage über `MAX_CLIENT_SIZE` erhält vorher `413` von NGINX); `ProcessPartial` prüft nur den Teil innerhalb des Limits und leitet den Rest ans Backend weiter. Nützlich für große Uploads, reduziert jedoch die WAF-Abdeckung für andere Inhaltstypen wie JSON oder Formulardaten. |
| `USE_MODSECURITY_CRS_PLUGINS`         | `yes`                                 | multisite | nein     | **CRS-Plugins aktivieren:** Aktivieren Sie zusätzliche Plugin-Regelsätze für das Core Rule Set.                                                                                                                                                      |
| `MODSECURITY_CRS_PLUGINS`             |                                       | multisite | nein     | **CRS-Plugin-Liste:** Leerzeichengetrennte Liste von Plugins zum Herunterladen und Installieren (`plugin-name[/tag]` oder URL).                                                                                                                      |
| `USE_MODSECURITY_GLOBAL_CRS`          | `no`                                  | global    | nein     | **Globales CRS:** Wenn aktiviert, werden CRS-Regeln global auf HTTP-Ebene anstatt pro Server angewendet.                                                                                                                                             |

!!! warning "ModSecurity und das OWASP Core Rule Set"
    **Wir empfehlen dringend, sowohl ModSecurity als auch das OWASP Core Rule Set (CRS) aktiviert zu lassen**, um einen robusten Schutz gegen gängige Web-Schwachstellen zu bieten. Obwohl gelegentlich Falsch-Positive auftreten können, können diese mit etwas Aufwand durch Feinabstimmung von Regeln oder die Verwendung vordefinierter Ausschlüsse behoben werden.

    Das CRS-Team pflegt aktiv eine Liste von Ausschlüssen für beliebte Anwendungen wie WordPress, Nextcloud, Drupal und Cpanel, was die Integration erleichtert, ohne die Funktionalität zu beeinträchtigen. Die Sicherheitsvorteile überwiegen bei weitem den minimalen Konfigurationsaufwand, der zur Behebung von Falsch-Positiven erforderlich ist.

!!! warning "Sicherheitsempfehlung für große Uploads"
    ModSecurity puffert den vollständigen Anforderungskörper im Arbeitsspeicher und kann ihn bei Uploads mit mehreren GB nicht begrenzen, was zu einem OOM des Workers führen kann. Wenn — **und nur wenn** — eine Reverse-Proxy-URL *ausschließlich* für Datei-Uploads verwendet wird (z. B. ein dedizierter `/upload`-Endpunkt), setzen Sie `REVERSE_PROXY_MODSECURITY_N: "no"` für diese URL, um `modsecurity off;` in ihrem `location`-Block auszugeben. Deaktivieren Sie dies nicht für gemischt genutzte URLs: Sie würden die WAF-Abdeckung für alles verlieren, was von dieser Location bereitgestellt wird.

    Um Uploads nach dem Umgehen von ModSecurity weiterhin zu schützen, kombinieren Sie dies mit einem Datei-Scan-Plugin wie [ClamAV](https://github.com/bunkerity/bunkerweb-plugins/tree/main/clamav) oder [VirusTotal](https://github.com/bunkerity/bunkerweb-plugins/tree/main/virustotal) — sie prüfen die hochgeladene Datei selbst statt des rohen Anforderungskörpers.

!!! warning "Range-Anfragen"
    Solange ModSecurity aktiv ist, ignoriert der Connector die Anfrage-Header `Range` und `If-Range` bei Antworten, die BunkerWeb selbst erzeugt, also statische Dateien und gecachte Antworten, und entfernt `Accept-Ranges`. Diese kommen vollständig zurück (200 statt 206), sodass ein Client nicht wählen kann, welche Bytes davon geprüft werden. Eine nicht gecachte Reverse-Proxy-Anfrage erreicht das Backend weiterhin mit ihrem `Range`-Header, das Backend kann also mit 206 antworten und nur dieser Teil kann geprüft werden.

    Lassen Sie ModSecurity für den Dienst aktiviert. Benötigt ein Pfad wirklich Byte-Bereiche (Video, fortsetzbare Downloads), schalten Sie ModSecurity nur für diesen Pfad ab: Setzen Sie `REVERSE_PROXY_MODSECURITY_N=no` auf einer Reverse-Proxy-URL, die nur diesen Dateien dient, oder fügen Sie eine benutzerdefinierte Konfiguration `server-http` mit einer `location` für diesen Pfad hinzu, die `modsecurity off;` enthält. Alles außerhalb dieses Pfads bleibt geprüft.

### Verfügbare CRS-Versionen

Wählen Sie eine CRS-Version, die Ihren Sicherheitsanforderungen am besten entspricht:

- **`3`**: Stabile [v3.3.10](https://github.com/coreruleset/coreruleset/releases/tag/v3.3.10).
- **`4`**: Stabile [v4.32.0](https://github.com/coreruleset/coreruleset/releases/tag/v4.32.0) (**Standard**).

!!! warning "Nightly-Build veraltet"
    Die Option `nightly` für `MODSECURITY_CRS_VERSION` ist veraltet, da das OWASP Core Rule Set-Projekt die Nightly-Releases eingestellt hat. Wenn Ihre Konfiguration noch `nightly` verwendet, wird stattdessen CRS v4 verwendet. Bitte aktualisieren Sie Ihre Konfiguration auf `MODSECURITY_CRS_VERSION=4`.

!!! tip "Paranoia-Stufen"
    Das OWASP Core Rule Set verwendet "Paranoia-Stufen" (PL), um die Strenge der Regeln zu steuern:

    - **PL1 (Standard):** Grundlegender Schutz mit minimalen Falsch-Positiven
    - **PL2:** Strengere Sicherheit mit strengerem Musterabgleich
    - **PL3:** Erhöhte Sicherheit mit strengerer Validierung
    - **PL4:** Maximale Sicherheit mit sehr strengen Regeln (kann viele Falsch-Positive verursachen)

    Sie können die Paranoia-Stufe festlegen, indem Sie eine benutzerdefinierte Konfigurationsdatei in `/etc/bunkerweb/configs/modsec-crs/` hinzufügen.

### Benutzerdefinierte Konfigurationen {#custom-configurations}

Die Feinabstimmung von ModSecurity und dem OWASP Core Rule Set (CRS) kann durch benutzerdefinierte Konfigurationen erreicht werden. Diese Konfigurationen ermöglichen es Ihnen, das Verhalten in bestimmten Phasen der Verarbeitung von Sicherheitsregeln anzupassen:

- **`modsec-crs`**: Wird **vor** dem Laden des OWASP Core Rule Set angewendet.
- **`modsec`**: Wird **nach** dem Laden des OWASP Core Rule Set angewendet. Dies wird auch verwendet, wenn das CRS überhaupt nicht geladen wird.
- **`crs-plugins-before`**: Wird **vor** dem Laden der CRS-Plugins angewendet.
- **`crs-plugins-after`**: Wird **nach** dem Laden der CRS-Plugins angewendet.

Diese Struktur bietet Flexibilität und ermöglicht es Ihnen, die Einstellungen von ModSecurity und CRS an die spezifischen Anforderungen Ihrer Anwendung anzupassen, während ein klarer Konfigurationsfluss beibehalten wird.

#### Hinzufügen von CRS-Ausschlüssen mit `modsec-crs`

Sie können eine benutzerdefinierte Konfiguration vom Typ `modsec-crs` verwenden, um Ausschlüsse für bestimmte Anwendungsfälle hinzuzufügen, z. B. das Aktivieren vordefinierter Ausschlüsse für WordPress:

```conf
SecAction \
 "id:900130,\
  phase:1,\
  nolog,\
  pass,\
  t:none,\
  setvar:tx.crs_exclusions_wordpress=1"
```

In diesem Beispiel:

- Die Aktion wird in **Phase 1** (früh im Anfrage-Lebenszyklus) ausgeführt.
- Sie aktiviert WordPress-spezifische CRS-Ausschlüsse, indem sie die Variable `tx.crs_exclusions_wordpress` setzt.

#### Aktualisieren von CRS-Regeln mit `modsec`

Um die geladenen CRS-Regeln zu optimieren, können Sie eine benutzerdefinierte Konfiguration vom Typ `modsec` verwenden. Sie können beispielsweise bestimmte Regeln oder Tags für bestimmte Anfragepfade entfernen:

```conf
SecRule REQUEST_FILENAME "/wp-admin/admin-ajax.php" "id:1,ctl:ruleRemoveByTag=attack-xss,ctl:ruleRemoveByTag=attack-rce"
SecRule REQUEST_FILENAME "/wp-admin/options.php" "id:2,ctl:ruleRemoveByTag=attack-xss"
SecRule REQUEST_FILENAME "^/wp-json/yoast" "id:3,ctl:ruleRemoveById=930120"
```

In diesem Beispiel:

- **Regel 1**: Entfernt Regeln mit den Tags `attack-xss` und `attack-rce` für Anfragen an `/wp-admin/admin-ajax.php`.
- **Regel 2**: Entfernt Regeln mit dem Tag `attack-xss` für Anfragen an `/wp-admin/options.php`.
- **Regel 3**: Entfernt eine bestimmte Regel (ID `930120`) für Anfragen, die auf `/wp-json/yoast` passen.

!!! info "Reihenfolge der Ausführung"
    Die Ausführungsreihenfolge für ModSecurity in BunkerWeb ist wie folgt, um eine klare und logische Abfolge der Regelanwendung zu gewährleisten:

    1.  **OWASP CRS-Konfiguration**: Basiskonfiguration für das OWASP Core Rule Set.
    2.  **Konfiguration benutzerdefinierter Plugins (`crs-plugins-before`)**: Einstellungen, die für Plugins spezifisch sind und vor allen CRS-Regeln angewendet werden.
    3.  **Regeln benutzerdefinierter Plugins (vor CRS-Regeln) (`crs-plugins-before`)**: Benutzerdefinierte Regeln für Plugins, die vor den CRS-Regeln ausgeführt werden.
    4.  **Konfiguration heruntergeladener Plugins**: Konfiguration für extern heruntergeladene Plugins.
    5.  **Regeln heruntergeladener Plugins (vor CRS-Regeln)**: Regeln für heruntergeladene Plugins, die vor den CRS-Regeln ausgeführt werden.
    6.  **Benutzerdefinierte CRS-Regeln (`modsec-crs`)**: Benutzerdefinierte Regeln, die vor dem Laden der CRS-Regeln angewendet werden.
    7.  **OWASP CRS-Regeln**: Der Kernsatz von Sicherheitsregeln, der von OWASP bereitgestellt wird.
    8.  **Regeln benutzerdefinierter Plugins (nach CRS-Regeln) (`crs-plugins-after`)**: Benutzerdefinierte Plugin-Regeln, die nach den CRS-Regeln ausgeführt werden.
    9.  **Regeln heruntergeladener Plugins (nach CRS-Regeln)**: Regeln für heruntergeladene Plugins, die nach den CRS-Regeln ausgeführt werden.
    10. **Benutzerdefinierte Regeln (`modsec`)**: Benutzerdefinierte Regeln, die nach allen CRS- und Plugin-Regeln angewendet werden.

    **Wichtige Hinweise**:

    -   **Pre-CRS-Anpassungen** (`crs-plugins-before`, `modsec-crs`) ermöglichen es Ihnen, Ausnahmen oder vorbereitende Regeln zu definieren, bevor die Kern-CRS-Regeln geladen werden.
    -   **Post-CRS-Anpassungen** (`crs-plugins-after`, `modsec`) sind ideal, um Regeln zu überschreiben oder zu erweitern, nachdem CRS- und Plugin-Regeln angewendet wurden.
    -   Diese Struktur bietet maximale Flexibilität und ermöglicht eine präzise Steuerung der Regelausführung und -anpassung bei gleichzeitiger Aufrechterhaltung einer starken Sicherheitsgrundlage.

### OWASP CRS-Plugins

Das OWASP Core Rule Set unterstützt auch eine Reihe von **Plugins**, die entwickelt wurden, um seine Funktionalität zu erweitern und die Kompatibilität mit bestimmten Anwendungen oder Umgebungen zu verbessern. Diese Plugins können dabei helfen, das CRS für die Verwendung mit beliebten Plattformen wie WordPress, Nextcloud und Drupal oder sogar benutzerdefinierten Setups zu optimieren. Weitere Informationen und eine Liste der verfügbaren Plugins finden Sie im [OWASP CRS Plugin-Verzeichnis](https://github.com/coreruleset/plugin-registry).

!!! tip "Plugin-Download"
    Die Einstellung `MODSECURITY_CRS_PLUGINS` ermöglicht es Ihnen, Plugins herunterzuladen und zu installieren, um die Funktionalität des OWASP Core Rule Set (CRS) zu erweitern. Diese Einstellung akzeptiert eine Liste von Plugin-Namen mit optionalen Tags oder URLs, was es einfach macht, zusätzliche Sicherheitsfunktionen zu integrieren, die auf Ihre spezifischen Bedürfnisse zugeschnitten sind.

    Hier ist eine nicht erschöpfende Liste der akzeptierten Werte für die Einstellung `MODSECURITY_CRS_PLUGINS`:

    *   `fake-bot` - Lädt die neueste Version des Plugins herunter.
    *   `wordpress-rule-exclusions/v1.0.0` - Lädt die Version 1.0.0 des Plugins herunter.
    *   `https://github.com/coreruleset/dos-protection-plugin-modsecurity/archive/refs/heads/main.zip` - Lädt das Plugin direkt von der URL herunter.

Kann ein angefordertes Plugin nicht aufgelöst oder heruntergeladen werden, etwa weil sein Name nicht im Verzeichnis steht, behält der Job den gesamten zuvor installierten Satz und protokolliert einen Fehler. Das gilt, bis Sie diesen Eintrag korrigieren oder entfernen.

!!! warning "Falsch-Positive"
    Höhere Sicherheitseinstellungen können legitimen Verkehr blockieren. Beginnen Sie mit den Standardeinstellungen und überwachen Sie die Protokolle, bevor Sie die Sicherheitsstufen erhöhen. Seien Sie bereit, Ausnahmeregeln für die spezifischen Anforderungen Ihrer Anwendung hinzuzufügen.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine Standardkonfiguration mit aktiviertem ModSecurity und CRS v4:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Nur-Erkennungsmodus"

    Konfiguration zur Überwachung potenzieller Bedrohungen ohne Blockierung:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "DetectionOnly"
    MODSECURITY_SEC_AUDIT_ENGINE: "On"
    MODSECURITY_SEC_AUDIT_LOG_PARTS: "BCEFHJK"
    ```

=== "Erweiterte Konfiguration mit Plugins"

    Konfiguration mit CRS v4 und aktivierten Plugins für zusätzlichen Schutz:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    USE_MODSECURITY_CRS_PLUGINS: "yes"
    MODSECURITY_CRS_PLUGINS: "wordpress-rule-exclusions fake-bot"
    MODSECURITY_REQ_BODY_NO_FILES_LIMIT: "262144"
    ```

=== "Legacy-Konfiguration"

    Konfiguration mit CRS v3 zur Kompatibilität mit älteren Setups:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "3"
    MODSECURITY_SEC_RULE_ENGINE: "On"
    ```

=== "Globales ModSecurity"

    Konfiguration, die ModSecurity global auf alle HTTP-Verbindungen anwendet:

    ```yaml
    USE_MODSECURITY: "yes"
    USE_MODSECURITY_CRS: "yes"
    MODSECURITY_CRS_VERSION: "4"
    USE_MODSECURITY_GLOBAL_CRS: "yes"
    ```

!!! note "Menschenlesbare Größenwerte"
    Für Größeneinstellungen wie `MODSECURITY_REQ_BODY_NO_FILES_LIMIT` werden die Suffixe `k`, `m` und `g` (Groß- und Kleinschreibung wird nicht beachtet) unterstützt und stehen für Kibibyte, Mebibyte und Gibibyte (Vielfache von 1024). Beispiele: `256k` = 262144, `1m` = 1048576, `2g` = 2147483648.

### Änderungen ohne Neuladen

Die laufenden NGINX-Worker übernehmen Änderungen an Folgendem ohne Neuladen: den Einstellungen dieser Seite, `SECURITY_MODE`, der CRS-Version und den CRS-Plugins sowie den benutzerdefinierten Konfigurationen `modsec`, `modsec-crs`, `crs-plugins-before` und `crs-plugins-after`. Jeder Worker baut die neuen Regeln neben den aktuellen auf und tauscht sie dann aus. Eine bereits laufende Anfrage endet mit den Regeln, mit denen sie begonnen hat.

BunkerWeb lädt stattdessen neu, wenn:

- sich `USE_MODSECURITY`, `USE_MODSECURITY_GLOBAL_CRS`, `DENY_HTTP_STATUS` oder `MAX_CLIENT_SIZE` ändert;
- eine Regeldatei nicht geladen werden kann: Das Neuladen weist sie dann ab, und die laufende Konfiguration bleibt bestehen;
- ein Worker zu viele eigene Regelsätze halten würde, zum Beispiel nach einer globalen Einstellung, die die Regeln vieler Dienste ändert: höchstens 4, bei vielen `WORKER_PROCESSES` weniger. Ein Regelsatz mit dem Core Rule Set belegt bis zum nächsten Neuladen etwa 30 MB in jedem Worker;
- sich in diesen benutzerdefinierten Konfigurationen oder in einem CRS-Plugin eine Datei ändert, die keine `.conf`-Datei ist und von der nicht bekannt ist, dass eine Regel sie liest, zum Beispiel wenn Sie ein CRS-Plugin entfernen, das ein Skript oder eine Datendatei mitbringt;
- BunkerWeb nicht erkennen kann, welche Dateien Ihre Regeln einbinden (ein Platzhalter in einem Ordnernamen oder außerhalb der BunkerWeb-Ordner, eine Datei außerhalb dieser Ordner, ein `Include` oder eine Datendatei innerhalb von `modsecurity_rules`), oder sie `modsecurity_rules_remote` verwenden.

Ein Worker, den NGINX nach einer solchen Änderung startet, lädt die neuen Regeln, bevor er Anfragen bedient. Kann er das nicht, antwortet er auf jede Anfrage, die ModSecurity prüfen würde, mit 503, bis er es kann.

### Concurrent-Auditprotokolle

| Einstellung | Standard | Beschreibung |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_TYPE` | `Serial` | Schreibmodus: `Serial` (Standard) oder `Concurrent`. |
| `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR` | | Standardmäßig leer; für `Concurrent` ist ein absoluter Speicherpfad erforderlich. |

Setzen Sie `MODSECURITY_SEC_AUDIT_LOG_TYPE=Concurrent` und `MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR=/var/log/bunkerweb/audit`. BunkerWeb erstellt ein fehlendes Verzeichnis auf jeder Instanz beim Start und vor jedem Reload, mit dem Benutzer nginx als Eigentümer und Modus `0750` (nie für andere zugänglich). Ein selbst bereitgestelltes Verzeichnis, etwa ein persistentes Volume, bleibt unverändert und muss für den nginx-Worker beschreibbar und durchsuchbar sein. Verwenden Sie für aufzubewahrende Daten ein persistentes Volume. BunkerWeb lehnt ungültige Konfigurationen vor der Anwendung ab: Ein Start oder Reload, der das Verzeichnis nicht erstellen oder verwenden kann, wird abgelehnt, und die laufende Konfiguration bleibt bestehen. Im globalen CRS-Modus (`USE_MODSECURITY_GLOBAL_CRS=yes`) müssen beide Einstellungen global gesetzt werden; Dienstüberschreibungen wählen keinen eigenen Schreibmodus.

`MODSECURITY_SEC_AUDIT_LOG` bleibt eine normale, sperrbare `.log`-Datei: Bei `Serial` enthält sie vollständige Datensätze, bei `Concurrent` einen Index zu den Transaktionsdateien. Indexpfad und Rotationsregeln bleiben unverändert. Der Betreiber verwaltet Speicherplatz, Zugriffsrechte und die rekursive Aufbewahrung der datierten Unterverzeichnisse. Die Rotation des Index entfernt keine Transaktionsdateien. Prüfen Sie vor dem Wechsel die Kompatibilität der Protokollleser, die Serial-Datensätze erwarten.

Concurrent ändert die Speicherung der Einträge; es führt keine Stichprobenauswahl von Anfragen durch und reduziert nicht die mit `MODSECURITY_SEC_AUDIT_LOG_PARTS` ausgewählten Auditdaten. Planen Sie den Speicher anhand der Anfragerate, der ausgewählten Teile und der Aufbewahrungsdauer. Messen Sie die Eintragsgrößen mit repräsentativem Datenverkehr, statt einen festen Aufwand pro blockierter Anfrage anzunehmen.

### Format des Audit-Logs

| Einstellung | Standard | Beschreibung |
| --- | --- | --- |
| `MODSECURITY_SEC_AUDIT_LOG_FORMAT` | `Native` | Format des Audit-Logs: `Native` (Standard) oder `JSON` (ein JSON-Objekt pro Eintrag). Im globalen CRS-Modus global setzen. |

`Native` rendert keine `SecAuditLogFormat`-Direktive, sodass ein `SecAuditLogFormat JSON` in Ihrer eigenen benutzerdefinierten `modsec`-Konfiguration weiter funktioniert. `JSON` schreibt ein JSON-Objekt pro Audit-Eintrag, das Log-Shipper wie Splunk direkt auswerten (siehe [Protokolle an Splunk senden](advanced.md#send-logs-to-splunk)).

## Monitoring <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM-Unterstützung :x:

BunkerWeb monitoring pro system. This plugin is a prerequisite for some other plugins.

| Einstellung                    | Standardwert | Kontext | Mehrfach | Beschreibung                                                                |
| ------------------------------ | ------------ | ------- | -------- | --------------------------------------------------------------------------- |
| `USE_MONITORING`               | `yes`        | global  | nein     | Enable monitoring of BunkerWeb.                                             |
| `MONITORING_METRICS_DICT_SIZE` | `10M`        | global  | nein     | Size of the dict to store monitoring metrics.                               |
| `MONITORING_IGNORE_URLS`       |              | global  | nein     | List of URLs to ignore when monitoring separated with spaces (e.g. /health) |

## Mutual TLS

STREAM-Unterstützung :warning:

Das Mutual-TLS-Plugin (mTLS) schützt sensible Anwendungen, indem nur Clients mit Zertifikaten akzeptiert werden, die von Ihren vertrauenswürdigen Zertifizierungsstellen ausgestellt wurden. Mit aktivem Plugin authentifiziert BunkerWeb jede Anfrage bereits an der Perimeter-Grenze und hält interne Tools sowie Partner-Integrationen abgeschirmt.

BunkerWeb bewertet jeden TLS-Handshake anhand des von Ihnen bereitgestellten CA-Bundles und Ihrer Richtlinien. Clients, die diese Vorgaben nicht erfüllen, werden abgeblockt, während konforme Verbindungen ihre Zertifikatsdetails an nachgelagerte Anwendungen weitergeben können.

**Funktionsweise:**

1. Das Plugin überwacht die HTTPS-Handshakes der ausgewählten Site.
2. Während des TLS-Austauschs prüft BunkerWeb das Client-Zertifikat und vergleicht die Kette mit Ihrem Vertrauensspeicher.
3. Der gewählte Verifizierungsmodus entscheidet, ob nicht authentifizierte Clients abgewiesen, durchgelassen oder zu Diagnosezwecken zugelassen werden. Siehe unten "Was jeder Modus schützt".
4. (Optional) BunkerWeb stellt die Ergebnisse über `X-SSL-Client-*`-Header bereit, damit Ihre Anwendungen eigene Autorisierungsregeln anwenden können.

!!! success "Wesentliche Vorteile"

      1. **Starker Perimeterschutz:** Nur authentifizierte Maschinen und Benutzer erreichen Ihre sensiblen Routen.
      2. **Flexible Vertrauensrichtlinien:** Kombinieren Sie strikte und optionale Modi passend zu Ihrem Onboarding.
      3. **Transparenz für Anwendungen:** Geben Sie Fingerabdrücke und Identitäten an Downstream-Services weiter.
      4. **Geschichtete Sicherheit:** Ergänzen Sie mTLS mit weiteren BunkerWeb-Plugins wie Rate Limiting oder IP-Filterung.

### Schritt-für-Schritt

Gehen Sie diese Schritte durch, um Mutual TLS kontrolliert einzuführen:

1. **Funktion aktivieren:** Setzen Sie `USE_MTLS` auf `yes` für die Site, die Zertifikatsauthentifizierung benötigt.
2. **CA-Bundle bereitstellen:** Verweisen Sie mit `MTLS_CA_CERTIFICATE` auf eine PEM-Datei, die für den Worker lesbar ist, oder übergeben Sie das Bundle direkt als base64/PEM-Daten mit `MTLS_CA_CERTIFICATE_DATA`. Der Worker validiert, cached und verteilt das Bundle an jede Instanz, sodass keine Einbindung pro Instanz nötig ist.
3. **Verifizierungsmodus wählen:** Nutzen Sie `on` für verpflichtende Zertifikate, `optional`, um Clients ohne Zertifikat durchzulassen (und ein Zertifikat nur auf den in `MTLS_URL` aufgeführten Pfaden zu verlangen), oder `optional_no_ca` kurzfristig zur Diagnose.
4. **Kettentiefe anpassen:** Erhöhen oder verringern Sie `MTLS_VERIFY_DEPTH`, falls Ihre PKI mehrere Zwischenstellen nutzt.
5. **Ergebnisse weiterreichen (optional):** Belassen Sie `MTLS_FORWARD_CLIENT_HEADERS` auf `yes`, wenn nachgelagerte Anwendungen Zertifikatsinformationen benötigen.
6. **Revokationslisten pflegen:** Setzen Sie `MTLS_CRL` (oder `MTLS_CRL_DATA`), sobald Sie eine CRL publizieren, damit BunkerWeb widerrufene Zertifikate ablehnt.
7. **Verhalten bei einfachem HTTP festlegen:** `MTLS_HTTP_POLICY` (standardmäßig `redirect`) bestimmt, was mit einfachen HTTP-Anfragen geschieht, die mTLS hätte schützen sollen.
8. **Festlegen, ob Zertifikatsfehler zu Sperren zählen (optional):** Mit `MTLS_COUNT_BAD_BEHAVIOR` (standardmäßig `no`) zählt Bad Behavior sie mit.

Der Worker prüft das vollständige neue CA-Bundle sowie jede CRL, bevor eine der Cache-Dateien ersetzt wird. Eine Bundle- oder CRL-Quelle, die einen privaten Schlüssel enthält, wird abgewiesen, weil die veröffentlichten Dateien auf jede Instanz kopiert werden. Eine CRL wird abgelehnt, wenn sie nicht gelesen werden kann oder wenn ihr Aussteller Teil des Bundles ist und die Signatur nicht dagegen verifiziert; eine CRL, die von einer CA außerhalb des Bundles signiert wurde, wird mit einer Warnung veröffentlicht, da NGINX die Kette aus den vom Client gesendeten Zwischenzertifikaten aufbaut. Bei unlesbaren, ungültigen oder nicht zusammenpassenden Daten bleibt das bisherige CA/CRL-Paar erhalten und ein Fehler wird protokolliert. Erneuern Sie CA und CRL gemeinsam und korrigieren Sie ungültige Quellen zeitnah, insbesondere vor Ablauf einer CRL. Wenn sowohl `MTLS_CRL` als auch `MTLS_CRL_DATA` geleert werden, wird die Sperrlistenprüfung bewusst entfernt. Das Entfernen der CA-Konfiguration, das Deaktivieren von mTLS oder das Löschen des Dienstes entfernt dessen Cache-Dateien; solange `USE_MTLS` auf `yes` bleibt und der Modus nicht `optional_no_ca` ist, gilt `ssl_verify_client` dann gegen eine eingebaute Platzhalter-CA: mit `on` erhält jeder Client eine 400, mit `optional` jeder Client, der ein Zertifikat vorlegt, bis wieder eine CA konfiguriert ist. Tatsächliche Entfernungen lösen eine Neuladung aus.

Der Job `client-cert` läuft stündlich, sodass eine auf dem Datenträger ersetzte CA-Bundle- oder CRL-Datei innerhalb einer Stunde übernommen wird. Er protokolliert einen Fehler für eine abgelaufene CRL (jeder Client der CA, die sie signiert hat, wird abgewiesen, bis eine neue CRL veröffentlicht ist) und für ein abgelaufenes CA-Zertifikat. Er protokolliert eine Warnung für eine CRL, die innerhalb von 7 Tagen abläuft, für ein CA-Zertifikat, das innerhalb von 30 Tagen abläuft, für ein Zertifikat des Bundles, das keine CA ist, und, sobald mindestens eine CRL konfiguriert ist, für jede CA des Bundles ohne CRL. Die Warnung für eine fehlende CRL nennt jede CA ohne CRL: Jede CA, die ein Zertifikat der Kette ausstellt, auch die Root-CA, muss mit ihrer CRL im Satz vertreten sein, sonst werden Clients abgewiesen, deren Kette ein von ihr ausgestelltes Zertifikat enthält. Der Job veröffentlicht das Material in jedem dieser Fälle trotzdem: NGINX weist die betroffenen Clients ohnehin ab, und ältere Daten zu behalten wäre nicht besser.

### Was jeder Modus schützt

"Erreicht Ihr Backend" bedeutet: Die Anfrage wird an den Dienst weitergeleitet, nachdem auch die übrigen BunkerWeb-Plugins sie akzeptiert haben.

- **`on`:** Jede HTTPS-Anfrage braucht ein Zertifikat, das sich gegen das CA-Bundle validieren lässt. Eine Anfrage ohne Zertifikat oder mit ungültigem Zertifikat erhält von NGINX eine `400` und erreicht Ihr Backend nie. Einfaches HTTP folgt `MTLS_HTTP_POLICY`, auf jedem Pfad.
- **`optional` ohne `MTLS_URL`:** Erzwingt von sich aus nichts. Ein Client ohne Zertifikat erreicht Ihr Backend, über HTTPS und über einfaches HTTP. Ein Client, der ein ungültiges Zertifikat vorlegt, wird über HTTPS weiterhin abgewiesen (`400`). Nutzen Sie diesen Modus, wenn Ihre Anwendung die weitergeleiteten `X-SSL-Client-*`-Header liest und selbst entscheidet.
- **`optional` mit `MTLS_URL`:** Legt der Client auf einem passenden HTTPS-Pfad kein Zertifikat vor, lehnt BunkerWeb die Anfrage ab, standardmäßig mit `403`; bei `DENY_HTTP_STATUS=444` schließt es die Verbindung. Über einfaches HTTP folgen diese Pfade `MTLS_HTTP_POLICY`. Andere Pfade passieren über einfaches HTTP die mTLS-Prüfung. Auf anderen HTTPS-Pfaden lässt mTLS Clients mit gültigem Zertifikat oder ohne Zertifikat zu. NGINX weist ungültige Zertifikate zurück (`400`).
- **`optional_no_ca`:** Zur Diagnose, nicht zum Schutz. NGINX fordert ein Zertifikat an und toleriert die Fehler der Vertrauenskette (selbst signiertes Zertifikat, unbekannter Aussteller, nicht vertrauenswürdige Kette), sodass ein Client, für den keine CA bürgt, den Handshake trotzdem besteht. Jeder andere Prüffehler weist den Client über HTTPS weiterhin mit `400` ab, zum Beispiel ein abgelaufenes oder gesperrtes Zertifikat. Ohne `MTLS_URL` erzwingt der Modus nichts. Mit `MTLS_URL` brauchen die passenden Pfade weiterhin ein Zertifikat, das sich gegen ein CA-Bundle validieren lässt; ist kein CA-Bundle konfiguriert, kann nichts validiert werden, sodass diese Pfade jeden Client ablehnen.

Mit `SECURITY_MODE=detect` werden die Ablehnungen und Weiterleitungen, die BunkerWeb selbst ausspricht (Pfadregel, Richtlinie für einfaches HTTP, ungültige `MTLS_URL`-Regel), nur protokolliert und nicht durchgesetzt; die Anfrage geht an das nächste Plugin weiter. Die Prüfung auf Handshake-Ebene bei `on` und `optional` übernimmt NGINX, der Sicherheitsmodus beeinflusst sie nicht.

### Einfache HTTP-Anfragen

Ein Client-Zertifikat wird nur innerhalb von TLS übertragen, daher kann die Handshake-Prüfung einfaches HTTP nicht schützen. Für einen Dienst mit `USE_MTLS` auf `yes` legt `MTLS_HTTP_POLICY` fest, was mit einer einfachen HTTP-Anfrage geschieht, die mTLS hätte schützen sollen: jeder Pfad, wenn `MTLS_VERIFY_CLIENT` auf `on` steht, sonst die `MTLS_URL`-Pfade. Mit `optional` oder `optional_no_ca` ohne `MTLS_URL` schützt mTLS über HTTPS nichts, also auch über HTTP nichts.

- `redirect` (Standard): Der Client erhält eine `301` auf dieselbe URL über HTTPS. Eine Anfrage ohne brauchbaren `Host`-Header wird stattdessen abgelehnt. Sie behält den Port des `Host`-Headers bei oder verwendet den eigenen HTTPS-Port des Dienstes, wenn dieser einen festlegt, wie die Weiterleitung des SSL-Plugins: Wo sich HTTP- und HTTPS-Port ohne eine solche Festlegung unterscheiden und nicht das Standardpaar 80/443 sind, wird der Client über HTTPS auf die HTTP-Portnummer weitergeleitet. Verwenden Sie dort `MTLS_HTTP_POLICY=deny` oder leiten Sie vor BunkerWeb weiter.
- `deny`: Die Anfrage wird mit dem Ablehnungsstatus abgewiesen (`DENY_HTTP_STATUS`, standardmäßig `403`).
- `allow`: Einfaches HTTP wird wie zuvor ausgeliefert, wenn `MTLS_VERIFY_CLIENT` auf `on` steht. Die `MTLS_URL`-Pfade bleiben abgelehnt.

Eine HTTPS-Weiterleitung, die das SSL-Plugin bereits ausgibt (`REDIRECT_HTTP_TO_HTTPS`, oder `AUTO_REDIRECT_HTTP_TO_HTTPS`, wenn es HTTPS erkennt), hat Vorrang; die Richtlinie sieht daher nur die einfachen HTTP-Anfragen, die diese Weiterleitung durchlässt. ACME-HTTP-01-Challenges bleiben erreichbar: Ein einfaches HTTP-`GET` oder `HEAD` auf `/.well-known/acme-challenge/<token>` wird nicht angetastet, wenn ein Solver es besitzt, also der lokale Let's-Encrypt-Solver mit vorhandenem Token oder `LETS_ENCRYPT_PASSTHROUGH` bzw. `ACME_PASSTHROUGH` auf `yes`. Jeder andere Pfad unter `/.well-known/acme-challenge/` folgt der Richtlinie. Setzen Sie `LISTEN_HTTP` für den Dienst auf `no`, um den HTTP-Port ganz zu schließen.

### Konfigurationseinstellungen

| Einstellung                    | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| ------------------------------ | ------------ | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_MTLS`                     | `no`         | multisite | nein     | **Mutual TLS verwenden:** Aktiviert die Client-Zertifikatsauthentifizierung für die aktuelle Site.                                                                                                                                                                                                                                                                                                                                                                                                |
| `MTLS_CA_CERTIFICATE_PRIORITY` | `file`       | multisite | nein     | **Priorität des Client-CA-Bundles:** Quelle des Client-CA-Bundles: `file` (Pfad) oder `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                                                        |
| `MTLS_CA_CERTIFICATE`          |              | multisite | nein     | **Client-CA-Bundle-Pfad:** Pfad zum vertrauenswürdigen Client-CA-Bundle (PEM), lesbar für den Worker. Erforderlich, wenn `MTLS_VERIFY_CLIENT` `on` oder `optional` ist.                                                                                                                                                                                                                                                                                                                        |
| `MTLS_CA_CERTIFICATE_DATA`     |              | multisite | nein     | **Client-CA-Bundle-Daten:** Vertrauenswürdiges Client-CA-Bundle direkt als base64 oder PEM (z. B. über die Web-UI).                                                                                                                                                                                                                                                                                                                                                                               |
| `MTLS_VERIFY_CLIENT`           | `on`         | multisite | nein     | **Verifizierungsmodus:** `on` verlangt auf jeder HTTPS-Anfrage ein gültiges Zertifikat. `optional` fordert ein Zertifikat an, weist ein ungültiges ab und erzwingt nichts weiter, solange `MTLS_URL` nicht gesetzt ist. `optional_no_ca` fordert ein Zertifikat an, ohne es gegen eine CA zu validieren (nur zur Diagnose). Siehe "Was jeder Modus schützt".                                                                                                                                      |
| `MTLS_URL`                     |              | multisite | ja       | **mTLS-URL:** Regex für die normalisierte Anfrage-URI. Auf passenden HTTPS-Pfaden muss ein gültiges Client-Zertifikat vorliegen. Für passende HTTP-Anfragen gilt `MTLS_HTTP_POLICY`. Verwenden Sie `optional` für pfadbezogenen Schutz. Unterscheidet Groß- und Kleinschreibung, an einem Verzeichnis verankern. Leer lassen für keine Pfadregel: mit `optional` oder `optional_no_ca` wird dann nichts erzwungen, und ein Zertifikat für die gesamte Site verlangt `MTLS_VERIFY_CLIENT` auf `on`. |
| `MTLS_HTTP_POLICY`             | `redirect`   | multisite | nein     | **HTTP-Richtlinie:** Was mit einer einfachen HTTP-Anfrage geschieht, die mTLS hätte schützen sollen: per `redirect` auf HTTPS weiterleiten, per `deny` ablehnen oder per `allow` zulassen (nur im Modus für die ganze Site, die `MTLS_URL`-Pfade bleiben abgelehnt).                                                                                                                                                                                                                              |
| `MTLS_COUNT_BAD_BEHAVIOR`      | `no`         | multisite | nein     | **mTLS-Fehler in Bad Behavior zählen:** Bad Behavior zählt die `400`, mit der NGINX bei fehlendem oder ungültigem Client-Zertifikat antwortet, und die Ablehnungen, die mTLS selbst ausspricht. Bei `no` wird ein Client ohne gültiges Zertifikat dafür allein nicht gesperrt.                                                                                                                                                                                                                        |
| `MTLS_VERIFY_DEPTH`            | `2`          | multisite | nein     | **Verifizierungstiefe:** Maximale akzeptierte Zertifikatskettentiefe für Client-Zertifikate.                                                                                                                                                                                                                                                                                                                                                                                                      |
| `MTLS_FORWARD_CLIENT_HEADERS`  | `yes`        | multisite | nein     | **Client-Header weiterleiten:** Gibt Verifizierungsergebnisse (`X-SSL-Client-*`-Header mit Status, DN, Aussteller, Seriennummer, Fingerabdruck, Gültigkeit) weiter. Vom Client gesendete `X-SSL-*`-Header werden beim Eingang stets entfernt, sodass diese Werte nicht gefälscht werden können.                                                                                                                                                                                                   |
| `MTLS_CRL_PRIORITY`            | `file`       | multisite | nein     | **Priorität der Client-CRL:** Quelle der CRL: `file` (Pfad) oder `data` (base64/PEM).                                                                                                                                                                                                                                                                                                                                                                                                             |
| `MTLS_CRL`                     |              | multisite | nein     | **Client-CRL-Pfad:** Optionaler Pfad zu einer PEM-codierten Sperrliste, lesbar für den Worker. Wird nur angewendet, wenn das CA-Bundle erfolgreich geladen wurde. NGINX braucht eine CRL von jeder CA, die ein Zertifikat der Kette ausstellt, einschließlich der Root-CA. Eine abgelaufene CRL weist die Clients ihrer CA ab.                                                                                                                                                                 |
| `MTLS_CRL_DATA`                |              | multisite | nein     | **Client-CRL-Daten:** Sperrliste direkt als base64 oder PEM.                                                                                                                                                                                                                                                                                                                                                                                                                                      |

!!! info "Eine neue CRL oder eine geänderte Client-CA verwirft die zwischengespeicherten TLS-Sitzungen"
    Eine Änderung der CRL oder des Client-CA-Bundles verwirft einmalig alle zwischengespeicherten TLS-Sitzungen der Instanz, weil der Sitzungscache nach einem Hash der veröffentlichten CA-Bundles und CRLs benannt ist. Ein widerrufenes Zertifikat kann keine frühere Sitzung wieder aufnehmen, und alle anderen Clients führen einmal einen vollständigen Handshake durch.

!!! tip "Schreiben Sie `MTLS_URL`-Regeln mit Sorgfalt"
    - Der Abgleich unterscheidet Groß- und Kleinschreibung: `^/admin` trifft `/Admin` nicht. Beginnen Sie das Muster mit `(?i)`, um die Schreibweise zu ignorieren.
    - Die Regex läuft auf der URI, wie NGINX sie normalisiert (dekodiert, Punktsegmente aufgelöst, doppelte Schrägstriche zusammengeführt), ohne Query-String; `/a/../admin` und `//admin` sind daher schon abgedeckt.
    - Verankern Sie die Regel an einem Verzeichnis, nicht an einem Dateinamen. Schreiben Sie `^/admin(/|$)` statt `^/admin$`, das `/admin/` nicht trifft. Eine an einem Dateinamen verankerte Regel wie `^/admin/index\.html$` deckt `/admin/` ebenfalls nicht ab: NGINX liefert diesen Pfad per internem Redirect aus dieser Datei aus.
    - Pfadparameter wie `/admin;x=1` und jede weitere Normalisierung, die Ihr Backend zusätzlich zu der von NGINX vornimmt (zum Beispiel `..;/` oder Backslashes), müssen Sie selbst in der Regex abdecken. BunkerWeb gleicht die URI ab, die NGINX sieht.
    - Eine ungültige Regex schlägt geschlossen fehl: Jede Anfrage, auf die keine frühere Regel gepasst hat, wird abgelehnt (standardmäßig `403`, Verbindungsabbruch bei `DENY_HTTP_STATUS=444`), bis Sie sie korrigieren. BunkerWeb protokolliert beim Start und nach jedem Reload einen Fehler, der den Dienst und das Muster nennt.

!!! tip "Einmal konfigurieren, überall verteilt"
    CA-Bundles und Sperrlisten müssen nicht in die BunkerWeb-Container eingehängt werden. Stellen Sie sie nur dem Worker bereit, als Dateipfad oder als Inline-Daten; der Worker validiert sie, cached sie und verteilt sie an jede Instanz. Aktualisierungen werden beim nächsten Job-Lauf automatisch übernommen und neu verteilt.

!!! warning "CA-Bundle für strenge Modi obligatorisch"
    Sobald `MTLS_VERIFY_CLIENT` auf `on` oder `optional` steht, muss der Worker ein Client-CA-Bundle validieren und cachen können. Solange keines validiert und verteilt wurde, greift jede Instanz auf eine Platzhalter-CA zurück, zu der kein Client eine Vertrauenskette bilden kann. Bei `on` wird damit jeder Client abgewiesen. Bei `optional` wird ein Client ohne Zertifikat weiterhin durchgelassen, denn genau das bedeutet dieser Modus; die Durchsetzung für solche Anfragen kommt aus `MTLS_URL`, sofern es gesetzt ist, und bleibt ganz aus, wenn es leer ist. Ein Client, der ein Zertifikat vorlegt, wird abgewiesen, weil sich gegen die Platzhalter-CA keine Vertrauenskette bilden lässt. Verwenden Sie `optional_no_ca` nur zur Fehlersuche, denn dieser Modus schwächt die Client-Authentifizierung.

!!! warning "mTLS läuft vor der Whitelist"
    mTLS wird direkt nach dem SSL-Plugin und vor der Whitelist ausgewertet. Ein Client, der auf `WHITELIST_IP`, `WHITELIST_URI`, `WHITELIST_USER_AGENT` (oder einen Standardeintrag von `WHITELIST_RDNS` oder `WHITELIST_ASN`) passt, braucht dort ein Zertifikat, wo mTLS eines verlangt. In früheren Versionen übersprang die Whitelist die `MTLS_URL`-Prüfung. Um diese Rangfolge wiederherzustellen, setzen Sie `PLUGINS_ORDER_ACCESS` auf `ssl whitelist mtls`. Wenn Sie `PLUGINS_ORDER_ACCESS` selbst setzen, global oder pro Service, bleibt Ihr Wert erhalten: Nennt er `whitelist`, aber nicht `mtls`, läuft mTLS dort weiterhin nach der Whitelist; nennt er keines von beiden, folgen die nicht aufgeführten Plugins der Standardreihenfolge, in der mTLS vor der Whitelist läuft. Setzen Sie `mtls` in diesem Wert direkt hinter `ssl`.

!!! info "Bad Behavior zählt Zertifikatsfehler standardmäßig nicht"
    Mit `MTLS_COUNT_BAD_BEHAVIOR` auf `no` zählt das Plugin Bad Behavior die `400`, mit der NGINX bei fehlendem oder ungültigem Client-Zertifikat antwortet, sowie die Ablehnungen, die mTLS selbst ausspricht (Pfadregel, Richtlinie für einfaches HTTP, ungültige `MTLS_URL`-Regex), nicht mit. Ein Client ohne gültiges Zertifikat wird dafür allein also nicht gesperrt. Jede andere `400` auf demselben Dienst zählt weiterhin. Setzen Sie die Einstellung auf `yes`, um sie wieder mitzuzählen. Die Antwort auf ein fehlendes oder ungültiges Zertifikat ist jetzt die `400`-Fehlerseite von BunkerWeb, wenn das Errors-Plugin `400` behandelt (Standard, sofern `ERRORS` keine eigene Seite für `400` setzt); andernfalls bleibt es die Standardseite von NGINX.

!!! info "Stream-Dienste"
    Nur `on` verlangt von jedem Stream-Client ein Zertifikat. Beide optionalen Modi prüfen vorgelegte Zertifikate. `optional_no_ca` toleriert bestimmte Fehler in der Vertrauenskette. `optional` und `optional_no_ca` lassen einen Client ohne Zertifikat durch, und `MTLS_URL` sowie `MTLS_HTTP_POLICY` gelten nur für HTTP. Ein Dienst, der sowohl auf einem unverschlüsselten als auch auf einem TLS-Stream-Port lauscht, verlangt Zertifikate nur auf dem TLS-Port: Der unverschlüsselte Port bleibt offen. Setzen Sie deshalb `LISTEN_STREAM` bei einem Dienst, der Zertifikate verlangt, auf `no`.

!!! info "`X-SSL-Client-*`-Header erreichen nur Reverse-Proxy- und gRPC-Upstreams"
    BunkerWeb leitet die Verifizierungsergebnisse an Dienste weiter, die mit den Plugins Reverse Proxy oder gRPC konfiguriert sind. PHP/FastCGI und eigene Locations erhalten sie nicht: Reichen Sie die NGINX-Variablen `$ssl_client_*` in Ihrer Konfiguration selbst weiter.

!!! info "Vertrauensquelle und Verifizierung"
    `ssl_client_certificate` und `ssl_trusted_certificate` sind beide Vertrauensspeicher für die Prüfung von Client-Zertifikaten; der einzige Unterschied ist, dass der erste seine CAs im CertificateRequest an den Client ankündigt und der zweite nicht. BunkerWeb richtete beide auf dieselbe Datei aus, sodass der zweite nichts beitrug und entfernt wurde. Er ist zugleich der Speicher, mit dem OCSP-Antworten geprüft werden, sobald `ssl_stapling` aktiv ist – was BunkerWeb nie aktiviert. Auf das *Client*-CA-Bundle gerichtet blieb er daher wirkungslos, war aber eine Falle und ist nun weg.

!!! info "Eingehende `X-SSL-*`-Header werden stets entfernt"
    BunkerWeb entfernt jeden vom Client gesendeten `X-SSL-*`-Request-Header, bevor die Anfrage Ihre Anwendung erreicht – auf jeder Site, unabhängig davon, ob mTLS aktiviert ist, und gleichermaßen unter HTTP/1.1, HTTP/2 und HTTP/3. Weitergegeben werden nur die Werte, die BunkerWeb aus dem verifizierten TLS-Handshake ableitet, und auch nur dann, wenn `MTLS_FORWARD_CLIENT_HEADERS` auf `yes` steht. Ein Client kann `X-SSL-Client-Verify: SUCCESS` somit nicht fälschen. Ihre Anwendung muss dennoch prüfen, ob `X-SSL-Client-Verify` den Wert `SUCCESS` hat: Unter `MTLS_VERIFY_CLIENT=optional` wird auch eine anonyme Anfrage weitergereicht – mit `X-SSL-Client-Verify: NONE` und leerem `X-SSL-Client-DN`. Wer den DN als Authentifizierungsnachweis behandelt, akzeptiert sie.

    Steht BunkerWeb hinter einem weiteren Proxy, der mTLS terminiert und diese Header selbst setzt, müssen Sie den Wert vor dem Entfernen sichern und erneut veröffentlichen. Legen Sie dazu eine eigene `server-http`-Konfiguration an:

    ```nginx
    set $trusted_ssl_verify $http_x_ssl_client_verify;
    ```

    und geben Sie ihn anschließend mit `REVERSE_PROXY_HEADERS: "X-SSL-Client-Verify $trusted_ssl_verify"` weiter. `REVERSE_PROXY_HEADERS` allein genügt nicht: `$http_x_ssl_client_verify` ist bereits leer, wenn `proxy_set_header` ausgewertet wird, während `set` in der Server-Rewrite-Phase und damit vor dem Entfernen läuft.

!!! warning "Pfadbezogenes mTLS konfigurieren"
    Die NGINX-Direktive `ssl_verify_client` ist nur im `server`-Kontext gültig: Sie kann nicht in einem `location`-Block stehen. Um ein Zertifikat nur auf bestimmten Pfaden zu verlangen, setzen Sie `MTLS_VERIFY_CLIENT` auf `optional`, damit der Handshake für jeden Pfad abgeschlossen wird, und listen Sie die geschützten Pfade in `MTLS_URL_n` auf. BunkerWeb erzwingt das Zertifikat dann pro Anfrage in Lua auf den passenden URLs. Verwenden Sie `optional` für echte Durchsetzung: `optional_no_ca` überspringt die CA-Prüfung beim Handshake, und die Pfadprüfung braucht trotzdem ein Zertifikat, das sich gegen ein CA-Bundle validieren lässt; ist kein CA-Bundle konfiguriert, lehnen die passenden Pfade jeden Client ab. Belassen Sie `MTLS_VERIFY_CLIENT` auf `on`, während Sie `MTLS_URL_n` setzen, weist NGINX Clients ohne Zertifikat bereits beim Handshake ab, bevor die pfadbezogene Logik greift; die Erzwingung bleibt dann site-weit (BunkerWeb protokolliert in diesem Fall beim Start eine Warnung).

!!! info "Browser-Zertifikatsabfragen im optionalen Modus"
    Der TLS-Handshake erfolgt, bevor NGINX die angeforderte URL kennt; im Modus `optional` sendet NGINX daher weiterhin bei jeder Verbindung einen `CertificateRequest`. Die Erzwingung wird pfadbezogen, die Einladung auf Handshake-Ebene jedoch nicht: Browser fragen unter Umständen auch auf ungeschützten Pfaden nach einem Zertifikat (Verhalten je nach Browser unterschiedlich). Auf anderen HTTPS-Pfaden lässt mTLS Clients mit gültigem Zertifikat oder ohne Zertifikat zu. NGINX weist ungültige Zertifikate zurück.

### Konfigurationsbeispiele

=== "Strikte Zugriffskontrolle"

    Verlangen Sie gültige Client-Zertifikate Ihrer privaten CA und leiten Sie die Verifizierungsergebnisse an das Backend weiter:

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/engineering-ca.pem"
    MTLS_VERIFY_CLIENT: "on"
    MTLS_VERIFY_DEPTH: "2"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Optionale Client-Authentifizierung"

    Erlauben Sie anonyme Nutzer, übermitteln Sie aber Zertifikatsdetails, sobald ein Client eines präsentiert. Das erzwingt von sich aus nichts: Ihre Anwendung entscheidet anhand der weitergeleiteten Header:

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

=== "Diagnose ohne CA"

    Lassen Sie Verbindungen auch dann zu, wenn ein Zertifikat nicht zu einem vertrauenswürdigen CA-Bundle verknüpft werden kann. Nur für Fehlersuche geeignet:

    ```yaml
    USE_MTLS: "yes"
    MTLS_VERIFY_CLIENT: "optional_no_ca"
    MTLS_FORWARD_CLIENT_HEADERS: "no"
    ```

=== "Pfadbezogenes mTLS (z. B. nur `/login`)"

    Verlangen Sie Client-Zertifikate nur auf ausgewählten Pfaden und lassen Sie den Rest der Site offen. Die Verifizierung läuft im Modus `optional`, damit der Handshake auf nicht authentifizierten Pfaden abgeschlossen wird; BunkerWeb erzwingt das Zertifikat anschließend pro Anfrage auf URLs, die zu `MTLS_URL_n` passen (eine Regex pro Eintrag):

    ```yaml
    USE_MTLS: "yes"
    MTLS_CA_CERTIFICATE: "/etc/bunkerweb/mtls/partner-ca.pem"
    MTLS_VERIFY_CLIENT: "optional"
    MTLS_URL_1: "^/login(/|$)"
    MTLS_URL_2: "^/admin(/|$)"
    MTLS_FORWARD_CLIENT_HEADERS: "yes"
    ```

    | Anfrage             | Zertifikat            | Ergebnis                                                                       |
    | ------------------- | --------------------- | ------------------------------------------------------------------------------ |
    | `GET /`             | keines                | Erlaubt (Pfad ohne mTLS)                                                       |
    | `GET /login`        | keines                | Abgelehnt (standardmäßig `403`, Verbindungsabbruch bei `DENY_HTTP_STATUS=444`) |
    | `GET /login`        | gültig                | Erlaubt, `X-SSL-Client-*` weitergeleitet                                       |
    | beliebiger Pfad     | ungültig / abgelaufen | Von NGINX abgewiesen (`400`)                                                   |
    | `GET /login` (HTTP) | keines                | Auf HTTPS weitergeleitet (`MTLS_HTTP_POLICY` ist `redirect`)                   |

## OpenAPI Validator <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/3oZOO1XdSlc' title='OpenAPI Validator' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#openapi-validator-pro).

STREAM-Unterstützung :x:

Validates incoming HTTP requests against an OpenAPI / Swagger specification.

| Einstellung                  | Standardwert                        | Kontext   | Mehrfach | Beschreibung                                                                                    |
| ---------------------------- | ----------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------- |
| `USE_OPENAPI_VALIDATOR`      | `no`                                | multisite | nein     | Enable OpenAPI route validation for this site.                                                  |
| `OPENAPI_SPEC`               |                                     | multisite | nein     | Absolute path or HTTP(S) URL to the OpenAPI (swagger) document in JSON/YAML format.             |
| `OPENAPI_BASE_PATH`          |                                     | multisite | nein     | Optional base path prefix to prepend to every path in the spec (overrides servers[*].url path). |
| `OPENAPI_ALLOW_UNSPECIFIED`  | `no`                                | multisite | nein     | Allow requests to paths not listed in the specification (otherwise they are denied).            |
| `OPENAPI_ALLOW_INSECURE_URL` | `no`                                | multisite | nein     | Allow fetching the OpenAPI spec over plain HTTP (not recommended).                              |
| `OPENAPI_IGNORE_URLS`        | `^/docs$ ^/redoc$ ^/openapi\.json$` | multisite | nein     | List of URL regexes to bypass OpenAPI validation (space separated).                             |
| `OPENAPI_MAX_SPEC_SIZE`      | `2M`                                | global    | nein     | Maximum allowed size of the OpenAPI document (accepts suffix k/M/G).                            |
| `OPENAPI_VALIDATE_PARAMS`    | `yes`                               | multisite | nein     | Validate query, header, cookie, and path parameters against the OpenAPI specification.          |

## OpenID Connect <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/0e4lcXTIIfs' title='OpenID Connect' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#openid-connect-pro).

STREAM-Unterstützung :x:

OpenID Connect authentication plugin providing SSO capabilities with identity providers.

| Einstellung                               | Standardwert           | Kontext   | Mehrfach | Beschreibung                                                                                                                                                |
| ----------------------------------------- | ---------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_OPENIDC`                             | `no`                   | multisite | nein     | Enable or disable OpenID Connect authentication.                                                                                                            |
| `OPENIDC_DISCOVERY`                       |                        | multisite | nein     | OpenID Connect discovery URL (e.g. https://idp.example.com/.well-known/openid-configuration).                                                               |
| `OPENIDC_CLIENT_ID`                       |                        | multisite | nein     | OAuth 2.0 client identifier registered with the IdP.                                                                                                        |
| `OPENIDC_CLIENT_SECRET`                   |                        | multisite | nein     | OAuth 2.0 client secret registered with the IdP.                                                                                                            |
| `OPENIDC_TOKEN_ENDPOINT_AUTH_METHOD`      | `basic`                | multisite | nein     | Token endpoint auth method: basic (recommended, HTTP Basic), post (POST body), secret_jwt (JWT with client secret), private_key_jwt (JWT with RSA key).     |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY`          |                        | multisite | nein     | PEM-encoded RSA private key for private_key_jwt authentication.                                                                                             |
| `OPENIDC_CLIENT_RSA_PRIVATE_KEY_ID`       |                        | multisite | nein     | Optional key ID (kid) for private_key_jwt authentication.                                                                                                   |
| `OPENIDC_CLIENT_JWT_ASSERTION_EXPIRES_IN` |                        | multisite | nein     | JWT assertion lifetime in seconds (empty to use library default).                                                                                           |
| `OPENIDC_REDIRECT_URI`                    | `/callback`            | multisite | nein     | URI path where the IdP redirects after authentication.                                                                                                      |
| `OPENIDC_SCOPE`                           | `openid email profile` | multisite | nein     | Space-separated list of OAuth 2.0 scopes to request.                                                                                                        |
| `OPENIDC_AUTHORIZATION_PARAMS`            |                        | multisite | nein     | Additional authorization params as comma-separated key=value pairs (e.g. audience=api,resource=xyz). URL-encode values if needed.                           |
| `OPENIDC_USE_NONCE`                       | `yes`                  | multisite | nein     | Use nonce in authentication requests to prevent replay attacks.                                                                                             |
| `OPENIDC_USE_PKCE`                        | `no`                   | multisite | nein     | Use PKCE (Proof Key for Code Exchange) for authorization code flow.                                                                                         |
| `OPENIDC_FORCE_REAUTHORIZE`               | `no`                   | multisite | nein     | Force re-authorization on every request (not recommended for production).                                                                                   |
| `OPENIDC_REFRESH_SESSION_INTERVAL`        |                        | multisite | nein     | Interval in seconds to silently re-authenticate (empty to disable).                                                                                         |
| `OPENIDC_IAT_SLACK`                       | `120`                  | multisite | nein     | Allowed clock skew in seconds for token validation.                                                                                                         |
| `OPENIDC_ACCESS_TOKEN_EXPIRES_IN`         | `3600`                 | multisite | nein     | Default access token lifetime (seconds) if not provided by IdP.                                                                                             |
| `OPENIDC_RENEW_ACCESS_TOKEN_ON_EXPIRY`    | `yes`                  | multisite | nein     | Automatically renew access token using refresh token when expired.                                                                                          |
| `OPENIDC_ACCEPT_UNSUPPORTED_ALG`          | `no`                   | multisite | nein     | Accept tokens signed with unsupported algorithms (not recommended).                                                                                         |
| `OPENIDC_LOGOUT_PATH`                     | `/logout`              | multisite | nein     | URI path for logout requests.                                                                                                                               |
| `OPENIDC_REVOKE_TOKENS_ON_LOGOUT`         | `no`                   | multisite | nein     | Revoke tokens at the IdP when logging out.                                                                                                                  |
| `OPENIDC_REDIRECT_AFTER_LOGOUT_URI`       |                        | multisite | nein     | URI to redirect after logout (leave empty for IdP default).                                                                                                 |
| `OPENIDC_POST_LOGOUT_REDIRECT_URI`        |                        | multisite | nein     | URI to redirect after IdP logout is complete.                                                                                                               |
| `OPENIDC_TIMEOUT_CONNECT`                 | `10000`                | multisite | nein     | Connection timeout in milliseconds for IdP requests.                                                                                                        |
| `OPENIDC_TIMEOUT_SEND`                    | `10000`                | multisite | nein     | Send timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_TIMEOUT_READ`                    | `10000`                | multisite | nein     | Read timeout in milliseconds for IdP requests.                                                                                                              |
| `OPENIDC_SSL_VERIFY`                      | `yes`                  | multisite | nein     | Verify SSL certificates when communicating with the IdP.                                                                                                    |
| `OPENIDC_KEEPALIVE`                       | `yes`                  | multisite | nein     | Enable HTTP keepalive for connections to the IdP.                                                                                                           |
| `OPENIDC_HTTP_PROXY`                      |                        | multisite | nein     | HTTP proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                                |
| `OPENIDC_HTTPS_PROXY`                     |                        | multisite | nein     | HTTPS proxy URL for IdP connections (e.g. http://proxy:8080).                                                                                               |
| `OPENIDC_USER_HEADER`                     | `X-User`               | multisite | nein     | Header to pass user info to upstream (empty to disable).                                                                                                    |
| `OPENIDC_USER_HEADER_CLAIM`               | `sub`                  | multisite | nein     | ID token claim to use for the user header (e.g. sub, email, preferred_username).                                                                            |
| `OPENIDC_DISPLAY_CLAIM`                   | `preferred_username`   | multisite | nein     | Claim to use for display in logs and metrics (e.g. preferred_username, name, email). Falls back to User Header Claim if not found.                          |
| `OPENIDC_EMAIL_HEADER`                    | `X-Email`              | multisite | nein     | Header to pass the user email to upstream (empty to disable).                                                                                               |
| `OPENIDC_EMAIL_CLAIM`                     | `email`                | multisite | nein     | ID token/userinfo claim used for the email header (e.g. email).                                                                                             |
| `OPENIDC_GROUPS_HEADER`                   | `X-Groups`             | multisite | nein     | Header to pass the user groups to upstream (empty to disable).                                                                                              |
| `OPENIDC_GROUPS_CLAIM`                    | `groups`               | multisite | nein     | ID token/userinfo claim used for the groups header (e.g. groups, roles).                                                                                    |
| `OPENIDC_GROUPS_SEPARATOR`                | `,`                    | multisite | nein     | Separator used to join multiple group values in the groups header.                                                                                          |
| `OPENIDC_NAME_HEADER`                     | `X-Name`               | multisite | nein     | Header to pass the user display name to upstream (empty to disable).                                                                                        |
| `OPENIDC_NAME_CLAIM`                      | `name`                 | multisite | nein     | ID token/userinfo claim used for the display name header (e.g. name).                                                                                       |
| `OPENIDC_DISCOVERY_DICT_SIZE`             | `1m`                   | global    | nein     | Size of the shared dictionary to cache discovery data.                                                                                                      |
| `OPENIDC_JWKS_DICT_SIZE`                  | `1m`                   | global    | nein     | Size of the shared dictionary to cache JWKS data.                                                                                                           |
| `OPENIDC_USE_ACL`                         | `no`                   | multisite | nein     | Enable claim-based access control (ACL) after OIDC authentication. When enabled, only users whose claims match the configured rules will be granted access. |
| `OPENIDC_ACL_MATCH_MODE`                  | `all`                  | multisite | nein     | How multiple ACL rules are evaluated. 'all' means every rule must pass (AND logic). 'any' means at least one rule must pass (OR logic).                     |
| `OPENIDC_ACL_DENIED_URL`                  |                        | multisite | nein     | URL to redirect to when access is denied by ACL. If empty, returns a 403 Forbidden response.                                                                |
| `OPENIDC_ACL_CLAIM`                       |                        | multisite | ja       | Name of the OIDC claim to check (e.g. groups, email, sub, preferred_username).                                                                              |
| `OPENIDC_ACL_CLAIM_VALUE`                 |                        | multisite | ja       | Expected value for the claim. For array claims (e.g. groups), checks if this value is a member. For string claims, checks strict equality.                  |

## PHP

STREAM-Unterstützung :x:

Das PHP-Plugin bietet eine nahtlose Integration mit PHP-FPM für BunkerWeb und ermöglicht die dynamische PHP-Verarbeitung für Ihre Websites. Diese Funktion unterstützt sowohl lokale PHP-FPM-Instanzen, die auf derselben Maschine laufen, als auch entfernte PHP-FPM-Server, was Ihnen Flexibilität bei der Konfiguration Ihrer PHP-Umgebung gibt.

**So funktioniert es:**

1.  Wenn ein Client eine PHP-Datei von Ihrer Website anfordert, leitet BunkerWeb die Anfrage an die konfigurierte PHP-FPM-Instanz weiter.
2.  Bei lokalem PHP-FPM kommuniziert BunkerWeb mit dem PHP-Interpreter über eine Unix-Socket-Datei.
3.  Bei entferntem PHP-FPM leitet BunkerWeb Anfragen an den angegebenen Host und Port über das FastCGI-Protokoll weiter.
4.  PHP-FPM verarbeitet das Skript und gibt den generierten Inhalt an BunkerWeb zurück, das ihn dann an den Client ausliefert.
5.  Die URL-Umschreibung wird automatisch konfiguriert, um gängige PHP-Frameworks und Anwendungen zu unterstützen, die "schöne URLs" verwenden.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die PHP-Funktion zu konfigurieren und zu verwenden:

1.  **Wählen Sie Ihr PHP-FPM-Setup:** Entscheiden Sie, ob Sie eine lokale oder eine entfernte PHP-FPM-Instanz verwenden möchten.
2.  **Konfigurieren Sie die Verbindung:** Geben Sie für lokales PHP den Socket-Pfad an; für entferntes PHP geben Sie den Hostnamen und den Port an.
3.  **Legen Sie das Dokumentenstammverzeichnis fest:** Konfigurieren Sie den Stammordner, der Ihre PHP-Dateien enthält, mit der entsprechenden Pfadeinstellung.
4.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration leitet BunkerWeb PHP-Anfragen automatisch an Ihre PHP-FPM-Instanz weiter.

### Konfigurationseinstellungen

| Einstellung       | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                        |
| ----------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------- |
| `REMOTE_PHP`      |          | multisite | nein     | **Entfernter PHP-Host:** Hostname der entfernten PHP-FPM-Instanz. Leer lassen, um lokales PHP zu verwenden.         |
| `REMOTE_PHP_PATH` |          | multisite | nein     | **Entfernter Pfad:** Stammordner mit Dateien in der entfernten PHP-FPM-Instanz.                                     |
| `REMOTE_PHP_PORT` | `9000`   | multisite | nein     | **Entfernter Port:** Port der entfernten PHP-FPM-Instanz.                                                           |
| `LOCAL_PHP`       |          | multisite | nein     | **Lokaler PHP-Socket:** Pfad zur PHP-FPM-Socket-Datei. Leer lassen, um eine entfernte PHP-FPM-Instanz zu verwenden. |
| `LOCAL_PHP_PATH`  |          | multisite | nein     | **Lokaler Pfad:** Stammordner mit Dateien in der lokalen PHP-FPM-Instanz.                                           |

!!! tip "Lokales vs. entferntes PHP-FPM"
    Wählen Sie das Setup, das am besten zu Ihrer Infrastruktur passt:

    - **Lokales PHP-FPM** bietet aufgrund der Socket-basierten Kommunikation eine bessere Leistung und ist ideal, wenn PHP auf derselben Maschine wie BunkerWeb läuft.
    - **Entferntes PHP-FPM** bietet mehr Flexibilität und Skalierbarkeit, indem die PHP-Verarbeitung auf separaten Servern erfolgen kann.

!!! warning "Pfadkonfiguration"
    Der `REMOTE_PHP_PATH` oder `LOCAL_PHP_PATH` muss mit dem tatsächlichen Dateisystempfad übereinstimmen, in dem Ihre PHP-Dateien gespeichert sind; andernfalls tritt ein "Datei nicht gefunden"-Fehler auf.

!!! info "URL-Umschreibung"
    Das PHP-Plugin konfiguriert automatisch die URL-Umschreibung, um moderne PHP-Anwendungen zu unterstützen. Anfragen für nicht existierende Dateien werden an `index.php` weitergeleitet, wobei die ursprüngliche Anfrage-URI als Abfrageparameter verfügbar ist.

### Beispielkonfigurationen

=== "Lokale PHP-FPM-Konfiguration"

    Konfiguration für die Verwendung einer lokalen PHP-FPM-Instanz:

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html"
    ```

=== "Entfernte PHP-FPM-Konfiguration"

    Konfiguration für die Verwendung einer entfernten PHP-FPM-Instanz:

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9000"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "Konfiguration mit benutzerdefiniertem Port"

    Konfiguration für die Verwendung von PHP-FPM auf einem nicht standardmäßigen Port:

    ```yaml
    REMOTE_PHP: "php-server.example.com"
    REMOTE_PHP_PORT: "9001"
    REMOTE_PHP_PATH: "/var/www/html"
    ```

=== "WordPress-Konfiguration"

    Für WordPress optimierte Konfiguration:

    ```yaml
    LOCAL_PHP: "/var/run/php/php8.1-fpm.sock"
    LOCAL_PHP_PATH: "/var/www/html/wordpress"
    ```

## Pro

STREAM-Unterstützung :x:

Das Pro-Plugin bündelt erweiterte Funktionen und Verbesserungen für Unternehmensbereitstellungen von BunkerWeb. Es schaltet zusätzliche Funktionen, Premium-Plugins und erweiterte Funktionalität frei, die die Kernplattform von BunkerWeb ergänzen. Es bietet verbesserte Sicherheit, Leistung und Verwaltungsoptionen für unternehmenstaugliche Bereitstellungen.

**So funktioniert es:**

1.  Mit einem gültigen Pro-Lizenzschlüssel verbindet sich BunkerWeb mit dem Pro-API-Server, um Ihr Abonnement zu validieren.
2.  Nach der Authentifizierung lädt das Plugin automatisch Pro-exklusive Plugins und Erweiterungen herunter und installiert sie.
3.  Ihr Pro-Status wird regelmäßig überprüft, um den fortgesetzten Zugriff auf Premium-Funktionen sicherzustellen.
4.  Premium-Plugins werden nahtlos in Ihre bestehende BunkerWeb-Konfiguration integriert.
5.  Alle Pro-Funktionen arbeiten harmonisch mit dem Open-Source-Kern zusammen und erweitern die Funktionalität, anstatt sie zu ersetzen.

!!! success "Wichtige Vorteile"

      1. **Premium-Erweiterungen:** Zugriff auf exklusive Plugins und Funktionen, die in der Community-Edition nicht verfügbar sind.
      2. **Verbesserte Leistung:** Optimierte Konfigurationen und fortschrittliche Caching-Mechanismen.
      3. **Unternehmens-Support:** Vorrangige Unterstützung und dedizierte Support-Kanäle.
      4. **Nahtlose Integration:** Pro-Funktionen arbeiten ohne Konfigurationskonflikte neben den Community-Funktionen.
      5. **Automatische Updates:** Premium-Plugins werden automatisch heruntergeladen und auf dem neuesten Stand gehalten.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Pro-Funktionen zu konfigurieren und zu verwenden:

1.  **Lizenzschlüssel erhalten:** Starten Sie eine kostenlose 30-tägige Testversion oder kaufen Sie eine Pro-Lizenz im [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=german&utm_campaign=self&utm_source=doc) ([Schritt-für-Schritt-Anleitung](index.md#pro-version)).
2.  **Lizenzschlüssel konfigurieren:** Verwenden Sie die Einstellung `PRO_LICENSE_KEY`, um Ihre Lizenz zu konfigurieren.
3.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration mit einer gültigen Lizenz werden Pro-Plugins automatisch heruntergeladen und aktiviert.
4.  **Überwachen Sie Ihren Pro-Status:** Überprüfen Sie die Zustandsindikatoren in der [Web-Benutzeroberfläche](web-ui.md), um Ihren Pro-Abonnementstatus zu bestätigen.

### Konfigurationseinstellungen

| Einstellung       | Standard | Kontext | Mehrfach | Beschreibung                                                                      |
| ----------------- | -------- | ------- | -------- | --------------------------------------------------------------------------------- |
| `PRO_LICENSE_KEY` |          | global  | nein     | **Pro-Lizenzschlüssel:** Ihr BunkerWeb Pro-Lizenzschlüssel zur Authentifizierung. |

!!! tip "Lizenzverwaltung"
    Ihre Pro-Lizenz ist an Ihre spezifische Bereitstellungsumgebung gebunden. Wenn Sie Ihre Lizenz übertragen müssen oder Fragen zu Ihrem Abonnement haben, wenden Sie sich bitte über das [BunkerWeb Panel](https://panel.bunkerweb.io/contact.php?utm_campaign=self&utm_source=doc) an den Support.

!!! info "Pro-Funktionen"
    Die spezifischen verfügbaren Pro-Funktionen können sich im Laufe der Zeit weiterentwickeln, wenn neue Funktionen hinzugefügt werden. Das Pro-Plugin übernimmt automatisch die Installation und Konfiguration aller verfügbaren Funktionen.

!!! warning "Netzwerkanforderungen"
    Das Pro-Plugin benötigt ausgehenden Internetzugang, um sich zur Lizenzüberprüfung mit der BunkerWeb-API zu verbinden und Premium-Plugins herunterzuladen. Stellen Sie sicher, dass Ihre Firewall Verbindungen zu `api.bunkerweb.io` auf Port 443 (HTTPS) zulässt.

### Häufig gestellte Fragen

**F: Was passiert, wenn meine Pro-Lizenz abläuft?**

**A:** Wenn Ihre Pro-Lizenz abläuft, wird der Zugriff auf Premium-Funktionen und -Plugins deaktiviert. Ihre BunkerWeb-Installation wird jedoch weiterhin mit allen Funktionen der Community-Edition betrieben. Um wieder Zugriff auf die Pro-Funktionen zu erhalten, erneuern Sie einfach Ihre Lizenz.

**F: Werden die Pro-Funktionen meine bestehende Konfiguration stören?**

**A:** Nein, die Pro-Funktionen sind so konzipiert, dass sie sich nahtlos in Ihr aktuelles BunkerWeb-Setup integrieren. Sie erweitern die Funktionalität, ohne Ihre bestehende Konfiguration zu verändern oder zu stören, und gewährleisten so ein reibungsloses und zuverlässiges Erlebnis.

**F: Kann ich die Pro-Funktionen vor dem Kauf ausprobieren?**

**A:** Auf jeden Fall! BunkerWeb bietet zwei Pro-Pläne, die Ihren Bedürfnissen entsprechen:

- **BunkerWeb PRO Standard:** Voller Zugriff auf die Pro-Funktionen ohne technischen Support.
- **BunkerWeb PRO Enterprise:** Voller Zugriff auf die Pro-Funktionen mit dediziertem technischen Support.

Sie können die Pro-Funktionen 30 Tage lang kostenlos testen. Starten Sie Ihre Testversion im [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=german&utm_campaign=self&utm_source=doc) und erfahren Sie mehr über flexible Preisoptionen basierend auf der Anzahl der von BunkerWeb PRO geschützten Dienste: Bestellen Sie einen Tarif und lassen Sie beim Bestellabschluss **Free 30 Days Trial** als Zahlungsmethode ausgewählt ([Schritt-für-Schritt-Anleitung](index.md#pro-version)).

## Prometheus exporter <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM-Unterstützung :x:

Prometheus exporter for BunkerWeb internal metrics.

| Einstellung                    | Standardwert                                          | Kontext | Mehrfach | Beschreibung                                                             |
| ------------------------------ | ----------------------------------------------------- | ------- | -------- | ------------------------------------------------------------------------ |
| `USE_PROMETHEUS_EXPORTER`      | `no`                                                  | global  | nein     | Enable the Prometheus export.                                            |
| `PROMETHEUS_EXPORTER_IP`       | `0.0.0.0`                                             | global  | nein     | Listening IP of the Prometheus exporter.                                 |
| `PROMETHEUS_EXPORTER_PORT`     | `9113`                                                | global  | nein     | Listening port of the Prometheus exporter.                               |
| `PROMETHEUS_EXPORTER_URL`      | `/metrics`                                            | global  | nein     | HTTP URL of the Prometheus exporter.                                     |
| `PROMETHEUS_EXPORTER_ALLOW_IP` | `127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16` | global  | nein     | List of IP/networks allowed to contact the Prometheus exporter endpoint. |

### Grafana-Dashboard

Das Plugin installiert ein Grafana-Dashboard unter `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/dashboards/bunkerweb.json`. Importieren Sie es in Grafana und wählen Sie eine Prometheus-Datenquelle aus, die den Exporter abfragt. Setzen Sie `USE_MONITORING=yes` und `USE_PROMETHEUS_EXPORTER=yes` und fügen Sie die Adresse des Prometheus-Servers zu `PROMETHEUS_EXPORTER_ALLOW_IP` hinzu. Der Endpunkt lehnt die Abfrage ab, wenn diese Adresse nicht in der Zulassungsliste steht.

Das Dashboard zeigt Anfrageraten und Statusklassen, Angriffe mit Ranglisten für Angreifer-IPs und URIs, Latenzperzentile aus den Histogramm-Buckets, Upstream-Status und -Latenz, die Verteilung der TLS-Protokolle, Cache-Ergebnisse und die Auslastung der NGINX Shared Dictionaries. Die Prognosezeile zeigt die voraussichtliche Erschöpfung der Shared Dictionaries. Die Template-Variablen `job`, `instance` und `server_name` filtern die Panels.

### Zabbix-Vorlage

Das Plugin installiert eine Vorlage im Zabbix-7.0-LTS-Exportformat unter `/etc/bunkerweb/pro/plugins/prometheus_exporter/assets/templates/zabbix/bunkerweb.yaml`. Öffnen Sie in Zabbix _Data collection → Templates → Import_, importieren Sie die Vorlage und erstellen Sie anschließend einen Host pro BunkerWeb-Instanz. Weisen Sie jedem Host eine Schnittstelle zu, deren Adresse auf die jeweilige Instanz verweist, und verknüpfen Sie die Vorlage _BunkerWeb by HTTP_ mit dem Host. Die Scrape-URL verwendet `{HOST.CONN}`, sodass die Schnittstellenadresse die Instanz auswählt. Jeder Host muss genau eine Instanz darstellen, da der Exporter instanzbezogene In-Memory-Zähler bereitstellt und keine Daten über einen Cluster aggregiert.

Ein HTTP-Agent-Master-Item ruft `/metrics` einmal pro Intervall ab. Alle anderen Items beziehen ihre Werte aus dieser Antwort. Auf der BunkerWeb-Seite müssen Sie nichts weiter installieren. Low-Level Discovery erstellt Items für jeden Dienst und jedes NGINX Shared Dictionary. Zabbix löst die enthaltenen Trigger bei einem nicht erreichbaren Exporter, einem nicht initialisierten Monitoring-Plugin, Fehlern bei der Metrikerfassung, anhaltenden Serverfehlern, erhöhten Angriffsraten, einem fehlerhaften Backend, veralteten TLS-Versionen und der voraussichtlichen Erschöpfung eines Shared Dictionary aus.

Setzen Sie `USE_MONITORING=yes` und `USE_PROMETHEUS_EXPORTER=yes` und fügen Sie die Adresse des Zabbix-Servers oder -Proxys zu `PROMETHEUS_EXPORTER_ALLOW_IP` hinzu. Der Endpunkt lehnt die Abfrage ab, wenn diese Adresse nicht in der Zulassungsliste steht. Jeder Schwellenwert verwendet ein Makro, darunter `{$BUNKERWEB.5XX.WARN}`, `{$BUNKERWEB.ATTACKS.MAX}` und `{$BUNKERWEB.SHM.TIMELEFT}`. Sie können die Schwellenwerte pro Host überschreiben, ohne die Vorlage zu bearbeiten. Wenn Sie `PROMETHEUS_EXPORTER_PORT` oder `PROMETHEUS_EXPORTER_URL` geändert haben, setzen Sie `{$BUNKERWEB.EXPORTER.PORT}` und `{$BUNKERWEB.EXPORTER.PATH}` auf die entsprechenden Werte.

## Real IP

STREAM-Unterstützung :warning:

Das Real IP Plugin stellt sicher, dass BunkerWeb die IP-Adresse des Clients auch hinter Proxys korrekt identifiziert. Dies ist unerlässlich für die Anwendung von Sicherheitsregeln, Ratenbegrenzung und zuverlässige Protokolle; andernfalls würden alle Anfragen von der IP des Proxys zu kommen scheinen.

So funktioniert's:

1.  Nach der Aktivierung prüft BunkerWeb die Header (z.B. [`X-Forwarded-For`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Forwarded-For)), die die ursprüngliche IP enthalten.
2.  Es wird überprüft, ob die Quell-IP in `REAL_IP_FROM` (Liste vertrauenswürdiger Proxys) enthalten ist, um nur legitime Proxys zu akzeptieren.
3.  Die Client-IP wird aus dem Header `REAL_IP_HEADER` extrahiert und für die Sicherheitsbewertung und Protokollierung verwendet.
4.  Bei IP-Ketten kann eine rekursive Suche die ursprüngliche IP ermitteln.
5.  Die Unterstützung für das [PROXY-Protokoll](https://netnut.io/what-is-proxy-protocol-and-how-does-it-work/) kann aktiviert werden, um die Client-IP direkt von kompatiblen Proxys (z.B. [HAProxy](https://www.haproxy.org/)) zu empfangen.
6.  Listen mit vertrauenswürdigen Proxy-IPs können automatisch über URLs heruntergeladen werden.

### Verwendung

1.  Aktivieren: Setzen Sie den Parameter `USE_REAL_IP` auf `yes`.
2.  Vertrauenswürdige Proxys: Geben Sie IP/Bereiche in `REAL_IP_FROM` ein.
3.  Header: Geben Sie an, welcher Header die echte IP über `REAL_IP_HEADER` enthält.
4.  Rekursiv: Aktivieren Sie `REAL_IP_RECURSIVE` bei Bedarf.
5.  URL-Quellen: Verwenden Sie `REAL_IP_FROM_URLS`, um Listen herunterzuladen.
6.  PROXY-Protokoll: Aktivieren Sie `USE_PROXY_PROTOCOL`, wenn das Upstream-System es unterstützt.

!!! danger "Warnung PROXY-Protokoll"
    Das Aktivieren von `USE_PROXY_PROTOCOL` ohne ein korrekt konfiguriertes Upstream-System, das es aussendet, führt dazu, dass Ihre Anwendung nicht funktioniert. Stellen Sie sicher, dass Sie es vor der Aktivierung konfiguriert haben.

### Parameter

| Parameter            | Standard                                  | Kontext   | Mehrfach | Beschreibung                                                                                 |
| :------------------- | :---------------------------------------- | :-------- | :------- | :------------------------------------------------------------------------------------------- |
| `USE_REAL_IP`        | `no`                                      | multisite | nein     | Aktiviert die Abfrage der echten IP aus Headern oder dem PROXY-Protokoll.                    |
| `REAL_IP_FROM`       | `192.168.0.0/16 172.16.0.0/12 10.0.0.0/8` | multisite | nein     | Vertrauenswürdige Proxys: Liste von IP/Netzwerken, durch Leerzeichen getrennt.               |
| `REAL_IP_HEADER`     | `X-Forwarded-For`                         | multisite | nein     | Header, der die echte IP enthält, oder der spezielle Wert `proxy_protocol`.                  |
| `REAL_IP_RECURSIVE`  | `yes`                                     | multisite | nein     | Rekursive Suche in einem Header, der mehrere IPs enthält.                                    |
| `REAL_IP_FROM_URLS`  |                                           | multisite | nein     | URLs, die IPs/Netzwerke von vertrauenswürdigen Proxys bereitstellen (unterstützt `file://`). |
| `USE_PROXY_PROTOCOL` | `no`                                      | global    | nein     | Aktiviert die PROXY-Protokoll-Unterstützung für die direkte Proxy→BunkerWeb-Kommunikation.   |

!!! info "Listenformate"
    URL-Listen können einen Eintrag pro Zeile enthalten (Zeilen, die mit `#` oder `;` beginnen, sind Kommentare; von jeder Zeile wird nur das erste Wort gelesen), CSV, ein JSON-Dokument oder JSON Lines. In IP-Listen trennen Kommas ebenfalls Felder, und JSON-Listen behalten jede Zeichenfolge bei, die eine IP-Adresse oder ein Netzwerk darstellt. Fügen Sie ein Fragment hinzu, um nur einen Teil einer JSON-Liste zu behalten: `#key` behält die Werte unter `key`, `#key=value` behält Objekte, bei denen `key` gleich `value` ist oder `value` enthält, und `&` verbindet die Bedingungen. Beispiel: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Eine URL mit Fragment behält nur die ausgewählten Einträge; ist die Liste kein JSON, bleibt sie leer.


!!! tip "Cloud-Anbieter"
    Fügen Sie die IPs Ihrer Load Balancer (AWS/GCP/Azure…) zu `REAL_IP_FROM` hinzu, um eine korrekte Identifizierung zu gewährleisten.

!!! danger "Sicherheitsaspekte"
    Fügen Sie nur vertrauenswürdige Quellen hinzu, da sonst die Gefahr der IP-Spoofing über manipulierte Header besteht.

!!! info "Mehrere Adressen"
    Mit `REAL_IP_RECURSIVE` wird, wenn der Header mehrere IPs enthält, die letzte (am weitesten rechts stehende) IP, die nicht als vertrauenswürdiger Proxy aufgeführt ist, als Client-IP verwendet.

### Beispiele

=== "Basis (hinter Reverse Proxy)"

    Einfache Konfiguration für eine Website hinter einem Reverse Proxy:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24 10.0.0.5"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Cloud Load Balancer"

    Konfiguration für eine Website hinter einem Cloud Load Balancer:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

=== "PROXY-Protokoll"

    Konfiguration mit PROXY-Protokoll und einem kompatiblen Load Balancer:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.1.0/24"
    REAL_IP_HEADER: "proxy_protocol"
    USE_PROXY_PROTOCOL: "yes"
    ```

=== "Mehrere Proxy-Quellen mit URLs"

    Erweiterte Konfiguration mit automatisch aktualisierten Proxy-IP-Listen:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_HEADER: "X-Real-IP"
    REAL_IP_RECURSIVE: "yes"
    REAL_IP_FROM_URLS: "https://example.com/proxy-ips.txt file:///etc/bunkerweb/custom-proxies.txt"
    ```

=== "CDN-Konfiguration"

    Konfiguration für eine Website hinter einem CDN:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "192.168.0.0/16 172.16.0.0/12 10.0.0.0/8"
    REAL_IP_FROM_URLS: "https://cdn-provider.com/ip-ranges.txt"
    REAL_IP_HEADER: "CF-Connecting-IP"  # Beispiel für Cloudflare
    REAL_IP_RECURSIVE: "no"  # Bei Headern mit einzelner IP nicht erforderlich
    ```

=== "Hinter Cloudflare"

    Konfiguration für eine Website hinter Cloudflare:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # Wir vertrauen nur Cloudflare-IPs
    REAL_IP_FROM_URLS: "https://www.cloudflare.com/ips-v4/ https://www.cloudflare.com/ips-v6/" # Cloudflare-IPs automatisch herunterladen
    REAL_IP_HEADER: "CF-Connecting-IP"  # Cloudflare-Header für Client-IP
    REAL_IP_RECURSIVE: "yes"
    ```

=== "Hinter AWS CloudFront"

    Konfiguration für eine Website hinter AWS CloudFront:

    ```yaml
    USE_REAL_IP: "yes"
    REAL_IP_FROM: "" # We only trust CloudFront IPs
    REAL_IP_FROM_URLS: "https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT" # IPv4 and IPv6 CloudFront edges
    REAL_IP_HEADER: "X-Forwarded-For"
    REAL_IP_RECURSIVE: "yes"
    ```

## Redirect

STREAM-Unterstützung :x:

Das Redirect-Plugin bietet einfache und effiziente HTTP-Umleitungsfunktionen für Ihre von BunkerWeb geschützten Websites. Mit dieser Funktion können Sie Besucher problemlos von einer URL zu einer anderen umleiten und dabei sowohl Umleitungen für die gesamte Domain als auch für bestimmte Pfade mit Beibehaltung des Pfades unterstützen.

**So funktioniert es:**

1.  Wenn ein Besucher auf Ihre Website zugreift, überprüft BunkerWeb, ob eine Umleitung konfiguriert ist.
2.  Wenn aktiviert, leitet BunkerWeb den Besucher an die angegebene Ziel-URL weiter.
3.  Sie können konfigurieren, ob der ursprüngliche Anfragepfad beibehalten (automatisch an die Ziel-URL angehängt) oder direkt zur exakten Ziel-URL umgeleitet werden soll.
4.  Der für die Umleitung verwendete HTTP-Statuscode kann zwischen permanenten (301) und temporären (302) Umleitungen angepasst werden.
5.  Diese Funktionalität ist ideal für Domain-Migrationen, die Einrichtung kanonischer Domains oder die Umleitung veralteter URLs.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Umleitungsfunktion zu konfigurieren und zu verwenden:

1.  **Quellpfad festlegen:** Konfigurieren Sie den Pfad, von dem umgeleitet werden soll, mit der Einstellung `REDIRECT_FROM` (z. B. `/`, `/old-page`).
2.  **Ziel-URL festlegen:** Konfigurieren Sie die Ziel-URL, zu der Besucher umgeleitet werden sollen, mit der Einstellung `REDIRECT_TO`.
3.  **Umleitungstyp wählen:** Entscheiden Sie mit der Einstellung `REDIRECT_TO_REQUEST_URI`, ob der ursprüngliche Anfragepfad beibehalten werden soll.
4.  **Statuscode auswählen:** Legen Sie den entsprechenden HTTP-Statuscode mit der Einstellung `REDIRECT_TO_STATUS_CODE` fest, um eine permanente oder temporäre Umleitung anzuzeigen.
5.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration werden alle Anfragen an die Website automatisch basierend auf Ihren Einstellungen umgeleitet.

### Wiederverwendbare Weiterleitungen

Über die dienstbezogenen Einstellungen unten hinaus kann eine Weiterleitung einmalig als **benannte, wiederverwendbare Regel** gespeichert und an beliebig viele Dienste angehängt werden — über die Seite **Weiterleitungen** in der Weboberfläche oder über die `/redirects`-API-Endpunkte. Änderungen an der Regel aktualisieren jeden zugeordneten Dienst.

- Eine Regel trägt dieselben vier Werte wie die Inline-Einstellungen: Quellpfad, Ziel-URL, Statuscode und ob die Request-URI angehängt wird.
- Inline-`REDIRECT_*`-Einstellungen funktionieren genau wie bisher. Angehängte Regeln werden **danach** gerendert und belegen die nächsten freien Suffixe, so dass bestehende Konfigurationen unverändert bleiben und keine Migration nötig ist.
- Eine Regel, die an nichts angehängt ist, rendert nichts.
- **Ein Pfad, ein Eigentümer.** Eine Weiterleitung rendert ein `location` in denselben Server wie die Reverse-Proxy- und gRPC-Plugins, und NGINX lehnt zwei `location`-Blöcke mit derselben URI ab. Ein Quellpfad ist daher über alle drei hinweg belegt — ob von einer angehängten Regel, einem angehängten Upstream-Pool oder einer Inline-Einstellung `REVERSE_PROXY_*`/`GRPC_*` — und die kollidierende Änderung wird mit einer Meldung abgelehnt, die nennt, was ihn bereits hält.
- Das Löschen einer Regel wird abgelehnt, solange sie noch an einen Dienst angehängt ist; hängen Sie sie zuerst ab.

### Konfigurationseinstellungen

| Einstellung               | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                |
| ------------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------- |
| `REDIRECT_FROM`           | `/`      | multisite | ja       | **Pfad, von dem umgeleitet wird:** Der Pfad, der umgeleitet wird. Ein Wert, der mit `^` beginnt oder mit `$` endet, wird als Regex-Location behandelt. Optional kann ein Präfix `~`, `~*`, `=` oder `^~` gefolgt von einem Leerzeichen den nginx-Location-Modifikator explizit setzen; an anderer Stelle im Wert sind keine Leerzeichen, `;`, `{` oder `}` erlaubt. |
| `REDIRECT_TO`             |          | multisite | ja       | **Ziel-URL:** Die Ziel-URL, zu der Besucher umgeleitet werden. Leer lassen, um die Umleitung zu deaktivieren.               |
| `REDIRECT_TO_REQUEST_URI` | `no`     | multisite | ja       | **Pfad beibehalten:** Wenn auf `yes` gesetzt, wird die ursprüngliche Anfrage-URI an die Ziel-URL angehängt.                 |
| `REDIRECT_TO_STATUS_CODE` | `301`    | multisite | ja       | **HTTP-Statuscode:** Der für die Umleitung zu verwendende HTTP-Statuscode. Optionen: `301`, `302`, `303`, `307` oder `308`. |

!!! tip "Wahl des richtigen Statuscodes"
    - **`301` (Moved Permanently):** Permanente Umleitung, wird von Browsern zwischengespeichert. Kann POST zu GET ändern. Ideal für Domain-Migrationen.
    - **`302` (Found):** Temporäre Umleitung. Kann POST zu GET ändern.
    - **`303` (See Other):** Leitet immer mit GET-Methode um. Nützlich nach Formularübermittlungen.
    - **`307` (Temporary Redirect):** Temporäre Umleitung, die die HTTP-Methode beibehält. Ideal für API-Umleitungen.
    - **`308` (Permanent Redirect):** Permanente Umleitung, die die HTTP-Methode beibehält. Für permanente API-Migrationen.

!!! info "Beibehaltung des Pfades"
    Wenn `REDIRECT_TO_REQUEST_URI` auf `yes` gesetzt ist, behält BunkerWeb den ursprünglichen Anfragepfad bei. Wenn ein Benutzer beispielsweise `https://old-domain.com/blog/post-1` besucht und Sie eine Umleitung zu `https://new-domain.com` eingerichtet haben, wird er zu `https://new-domain.com/blog/post-1` umgeleitet.

### Beispielkonfigurationen

=== "Umleitung mehrerer Pfade"

    Eine Konfiguration, die mehrere Pfade an verschiedene Ziele umleitet:

    ```yaml
    # Leitet /blog zu einer neuen Blog-Domain um
    REDIRECT_FROM: "/blog/"
    REDIRECT_TO: "https://blog.example.com/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"

    # Leitet /shop zu einer anderen Domain um
    REDIRECT_FROM_2: "/shop/"
    REDIRECT_TO_2: "https://shop.example.com/"
    REDIRECT_TO_REQUEST_URI_2: "no"
    REDIRECT_TO_STATUS_CODE_2: "301"

    # Leitet den Rest der Website um
    REDIRECT_FROM_3: "/"
    REDIRECT_TO_3: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI_3: "no"
    REDIRECT_TO_STATUS_CODE_3: "301"
    ```

=== "Einfache Domain-Umleitung"

    Eine Konfiguration, die alle Besucher auf eine neue Domain umleitet:

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Pfadbeibehaltende Umleitung"

    Eine Konfiguration, die Besucher auf eine neue Domain umleitet und dabei den angeforderten Pfad beibehält:

    ```yaml
    REDIRECT_TO: "https://new-domain.com"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "Temporäre Umleitung"

    Eine Konfiguration für eine temporäre Umleitung zu einer Wartungsseite:

    ```yaml
    REDIRECT_TO: "https://maintenance.example.com"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "302"
    ```

=== "Subdomain-Konsolidierung"

    Eine Konfiguration zur Umleitung einer Subdomain auf einen bestimmten Pfad der Hauptdomain:

    ```yaml
    REDIRECT_TO: "https://example.com/support"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "301"
    ```

=== "API-Endpunkt-Migration"

    Eine Konfiguration für die permanente Umleitung eines API-Endpunkts unter Beibehaltung der HTTP-Methode:

    ```yaml
    REDIRECT_FROM: "/api/v1/"
    REDIRECT_TO: "https://api.example.com/v2/"
    REDIRECT_TO_REQUEST_URI: "yes"
    REDIRECT_TO_STATUS_CODE: "308"
    ```

=== "Nach Formularübermittlung"

    Eine Konfiguration zur Umleitung nach einer Formularübermittlung mit GET-Methode:

    ```yaml
    REDIRECT_TO: "https://example.com/danke"
    REDIRECT_TO_REQUEST_URI: "no"
    REDIRECT_TO_STATUS_CODE: "303"
    ```

## Redis

STREAM-Unterstützung :white_check_mark:

Der Redis-Plugin integriert [Redis](https://redis.io/) oder [Valkey](https://valkey.io/) in BunkerWeb zur Zwischenspeicherung und für schnellen Datenzugriff. Dies ist unerlässlich in Hochverfügbarkeitsumgebungen, um Sitzungen, Metriken und andere Informationen zwischen mehreren Knoten zu teilen.

Mit `REDIS_SSL=yes` und `REDIS_SSL_VERIFY=yes` muss ein per IP geprüfter TLS-Endpunkt diese Adresse in einem Subject Alternative Name (SAN) vom Typ IP enthalten. Ein DNS-SAN oder ein rein numerischer Common Name genügt nicht. Dies gilt auch für eigenständige Redis-Server und Sentinel-Endpunkte. Stellen Sie betroffene Zertifikate vor dem Upgrade mit dem richtigen IP-SAN neu aus oder verwenden Sie einen passenden DNS-Namen; lassen Sie die Zertifikatsprüfung aktiviert.

**Funktionsweise:**

1.  Nach der Aktivierung verbindet sich BunkerWeb mit dem konfigurierten Redis-/Valkey-Server.
2.  Kritische Daten (Sitzungen, Metriken, Sicherheit) werden dort gespeichert.
3.  Mehrere Instanzen teilen diese Daten für ein reibungsloses Clustering.
4.  Unterstützt Standalone-Bereitstellungen, passwortbasierte Authentifizierung, SSL/TLS und Redis Sentinel.
5.  Automatische Wiederverbindung und konfigurierbare Timeouts sorgen für Robustheit.

### Verwendung

1.  **Aktivieren:** Setzen Sie den Parameter `USE_REDIS` auf `yes`.
2.  **Verbindung:** Host/IP und Port.
3.  **Sicherheit:** Anmeldeinformationen, falls erforderlich.
4.  **Erweitert:** Datenbank, SSL und Timeouts.
5.  **Hochverfügbarkeit:** Konfigurieren Sie Sentinel, falls verwendet.

### Parameter

| Parameter                 | Standard   | Kontext | Mehrfach | Beschreibung                                                  |
| :------------------------ | :--------- | :------ | :------- | :------------------------------------------------------------ |
| `USE_REDIS`               | `no`       | global  | nein     | Aktiviert die Redis-/Valkey-Integration (Cluster-Modus).      |
| `REDIS_HOST`              |            | global  | nein     | Host/IP des Redis-/Valkey-Servers. Nicht erforderlich, wenn `REDIS_SENTINEL_HOSTS` gesetzt ist (der Master wird über die Sentinels aufgelöst). |
| `REDIS_PORT`              | `6379`     | global  | nein     | Redis-/Valkey-Port.                                           |
| `REDIS_DATABASE`          | `0`        | global  | nein     | Datenbanknummer (0–15).                                       |
| `REDIS_SSL`               | `no`       | global  | nein     | Aktiviert SSL/TLS.                                            |
| `REDIS_SSL_VERIFY`        | `yes`      | global  | nein     | Überprüft das SSL-Zertifikat des Servers.                     |
| `REDIS_SSL_CA`            |            | global  | nein     | PEM-CA-Bundle zur Überprüfung des Serverzertifikats (private CA). Wird von den Python-Clients und, über das generierte Trust-Bundle, vom Request-Pfad genutzt. Eine fehlende oder ungültige Datei lässt die Konfigurationsgenerierung fehlschlagen. |
| `REDIS_TIMEOUT`           | `1s`       | global  | nein     | Timeout (ms) für Verbindung/Lesen/Schreiben. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `REDIS_USERNAME`          |            | global  | nein     | Benutzername (Redis ≥ 6.0).                                   |
| `REDIS_PASSWORD`          |            | global  | nein     | Passwort.                                                     |
| `REDIS_CLUSTER_NODES` | | global | nein | Startknoten als durch Leerzeichen getrennte `host[:port]`-Einträge (der Port ist standardmäßig `6379`; `[ipv6]:port` für IPv6). Leer behält den Einzelserver- oder Sentinel-Modus bei. |
| `REDIS_SENTINEL_HOSTS`    |            | global  | nein     | Sentinel-Hosts (durch Leerzeichen getrennt, `host:port`).     |
| `REDIS_SENTINEL_USERNAME` |            | global  | nein     | Sentinel-Benutzer.                                            |
| `REDIS_SENTINEL_PASSWORD` |            | global  | nein     | Sentinel-Passwort.                                            |
| `REDIS_SENTINEL_MASTER`   | `mymaster` | global  | nein     | Name des Sentinel-Masters.                                    |
| `REDIS_KEEPALIVE_IDLE`    | `30s`      | global  | nein     | Maximale Leerlaufzeit (ms), bevor eine gepoolte Redis-/Valkey-Verbindung geschlossen wird. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |
| `REDIS_KEEPALIVE_POOL`    | `64`       | global  | nein     | Maximale Anzahl der im Pool gehaltenen Verbindungen, pro NGINX-Worker. |

!!! info "Private CA: So wird `REDIS_SSL_CA` vertraut"
    Mit `REDIS_SSL_VERIFY: "yes"` (Standard) verwendet die Prüfung den System-/certifi-Speicher,
    der keine private CA enthält. Selbst ein gültiges Zertifikat scheitert dann mit
    `CERTIFICATE_VERIFY_FAILED`; bisher musste die Prüfung für alle Verbraucher deaktiviert werden.
    `REDIS_SSL_CA` benennt stattdessen ein vertrauenswürdiges PEM-CA-Bundle. Es erreicht beide
    Produkthälften über unterschiedliche Wege:

    - **Python-Clients erhalten den Dateipfad:** Celery-Broker-URL (Worker und API), Jobs
      (`push-configs`, `sync-bans`), API-Ratenbegrenzer, `bwcli` und Web-UI. Broker-URL und
      API-Ratenbegrenzer erhalten die CA nur bei aktiver Prüfung; mit `REDIS_SSL_VERIFY: "no"`
      wird keine CA übergeben.
    - **NGINX-Lua-Anfragepfad (`clusterstore.lua`, bei `USE_REDIS: "yes"`): Die CA wird an das
      Trust-Bundle angehängt.** Ein OpenResty-Cosocket hat keinen eigenen Vertrauensspeicher je
      Verbindung, sondern prüft gegen die globale Datei `lua_ssl_trusted_certificate`. Der
      Generator hängt Ihre CA an das ausgelieferte Root-Bundle an und setzt die Direktive auf
      das Ergebnis, das mit der Konfiguration jede Instanz erreicht. Das Bundle wird ergänzt,
      nie ersetzt: Antibot, BunkerNet und CrowdSec prüfen HTTPS gegen denselben Speicher und
      vertrauen weiterhin allen bisherigen CAs.

    **Wo die Datei liegen muss:** Sie wird bei der Generierung (Worker) und von jedem Python-Client
    in dessen Dateisystem gelesen. Mounten Sie sie auf Scheduler, Worker, API und UI unter demselben
    Pfad. Die BunkerWeb-Instanzen erhalten das kombinierte Bundle und brauchen keinen Mount.
    Ein fehlendes, unlesbares oder ungültiges PEM-Bundle in `REDIS_SSL_CA` lässt die
    **Konfigurationsgenerierung bewusst scheitern**: Eine ungültige Datei für
    `lua_ssl_trusted_certificate` würde NGINX am Start hindern. Es wird nichts übertragen;
    die Flotte bedient weiterhin ihre bisherige Konfiguration.

    Ein ausdrücklich gesetztes `CELERY_BROKER_URL` hat weiterhin Vorrang vor einem abgeleiteten
    Wert. Ergänzen Sie darin selbst `ssl_cert_reqs=required&ssl_ca_certs=/path/to/ca.pem`.

!!! tip "Hochverfügbarkeit"
    Konfigurieren Sie Redis Sentinel für ein automatisches Failover in der Produktion.

!!! warning "Sicherheit"

- Verwenden Sie starke Passwörter für Redis und Sentinel.
- Erwägen Sie die Verwendung von SSL/TLS.
- Setzen Sie Redis nicht dem Internet aus.
- Beschränken Sie den Zugriff auf den Redis-Port (Firewall, Segmentierung).

!!! info "Cluster-Anforderungen"
    Bei der Bereitstellung von BunkerWeb in einem Cluster:

    - Alle BunkerWeb-Instanzen sollten sich mit demselben Redis- oder Valkey-Server oder Sentinel-Cluster verbinden
    - Konfigurieren Sie dieselbe Datenbanknummer auf allen Instanzen
    - Stellen Sie die Netzwerkkonnektivität zwischen allen BunkerWeb-Instanzen und den Redis-/Valkey-Servern sicher

### Redis Cluster

Setzen Sie `USE_REDIS=yes` und `REDIS_CLUSTER_NODES="redis1:7000 redis2:7001 redis3:7002"`. Jeder Startknoten benötigt einen expliziten Port von 1 bis 65535. Leer ist der Standard und behält den Einzelserver- oder Sentinel-Modus bei. Cluster erfordert den numerischen Wert `REDIS_DATABASE=0`; Sentinel, ungültige Startknoten oder eine andere Datenbank führen zu einer Fehlermeldung und zum bestehenden lokalen Rückfall. Authentifizierung und geprüftes TLS verwenden die bisherigen Redis-Einstellungen.

Sperren und Bad-Behavior-Zähler teilen einen Slot je Client-IP; Berichte blockierter Anfragen und ihre Facetten teilen einen Slot. Zur Auflistung von Sperren und verteilten Metriken werden alle Primaries durchsucht. Der Cluster muss erreichbare IPv4-Adressen oder Hostnamen ankündigen; IPv6-Ankündigungen und -Weiterleitungen werden nicht unterstützt.

Ein Moduswechsel ändert die Redis-Schlüssel: Sitzungen und Berichte werden nicht migriert. Dauerhafte Sperren bleiben in der Datenbank; der Scheduler projiziert aktive Sperren in den neuen Redis-Speicher. Der Celery-Broker bleibt unabhängig; konfigurieren Sie einen separaten Einzelserver- oder Sentinel-Broker (oder eine explizite `CELERY_BROKER_URL`).

### Beispiele

=== "Basiskonfiguration"

    Eine einfache Konfiguration für die Verbindung zu einem Redis- oder Valkey-Server auf dem lokalen Computer:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "localhost"
    REDIS_PORT: "6379"
    ```

=== "Sichere Konfiguration"

    Konfiguration mit Passwortauthentifizierung und aktiviertem SSL:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_SSL: "yes"
    REDIS_SSL_VERIFY: "yes"
    ```

=== "Redis Sentinel"

    Konfiguration für Hochverfügbarkeit mit Redis Sentinel:

    ```yaml
    USE_REDIS: "yes"
    # REDIS_HOST ist nicht erforderlich: Der Master wird über die Sentinels aufgelöst
    REDIS_SENTINEL_HOSTS: "sentinel1:26379 sentinel2:26379 sentinel3:26379"
    REDIS_SENTINEL_MASTER: "mymaster"
    REDIS_SENTINEL_PASSWORD: "sentinel-password"
    REDIS_PASSWORD: "redis-password"
    ```

=== "Erweitertes Tuning"

    Konfiguration mit erweiterten Verbindungsparametern zur Leistungsoptimierung:

    ```yaml
    USE_REDIS: "yes"
    REDIS_HOST: "redis.example.com"
    REDIS_PORT: "6379"
    REDIS_PASSWORD: "your-strong-password"
    REDIS_DATABASE: "3"
    REDIS_TIMEOUT: "3000"
    REDIS_KEEPALIVE_IDLE: "60000"
    REDIS_KEEPALIVE_POOL: "5"
    ```

!!! info "Redis auf Kubernetes (vom Scheduler gesteuerte Konfiguration)"
    Auf Kubernetes liest der **Scheduler** die Einstellungen und überträgt die generierte
    Konfiguration an die BunkerWeb-Instanzen — die Instanzen lesen diese Redis-Einstellungen nicht aus
    ihrer eigenen Pod-Umgebung. Konfigurieren Sie Redis mit dem offiziellen Helm-Chart unter
    `settings.redis`, einschließlich Sentinel über `settings.redis.redisSentinelHosts` und
    `settings.redis.redisSentinelMaster` (Chart ≥ v1.0.21). Für jede Einstellung ohne dedizierten
    Chart-Schlüssel verwenden Sie `scheduler.extraEnvs`. Werden sie nur auf `bunkerweb.extraEnvs`
    gesetzt, hat dies **keine Wirkung**.

### Redis Best Practices

Berücksichtigen Sie bei der Verwendung von Redis oder Valkey mit BunkerWeb diese Best Practices, um optimale Leistung, Sicherheit und Zuverlässigkeit zu gewährleisten:

#### Speicherverwaltung
- **Speichernutzung überwachen:** Konfigurieren Sie Redis mit geeigneten `maxmemory`-Einstellungen, um Fehler wegen unzureichendem Speicher zu vermeiden
- **Verdrängungsrichtlinie festlegen:** Verwenden Sie eine für Ihren Anwendungsfall geeignete `maxmemory-policy` (z. B. `volatile-lru` für den allgemeinen Einsatz oder `allkeys-lru` für stark cache-lastige Workloads)
- **All-in-One-Standards:** Das AIO-Docker-Image liefert Redis bereits mit `maxmemory=256mb` und `maxmemory-policy=volatile-lru` aus; überschreiben Sie dies über die Umgebungsvariablen `REDIS_MAXMEMORY` und `REDIS_MAXMEMORY_POLICY`. Mit `volatile-lru` werden temporäre Zähler (Rate-Limit, Bad-Behavior) vor Schlüsseln mit für Sessions und befristete Sperren wichtigen TTLs verdrängt, und Schlüssel ohne Ablaufzeit (dauerhafte Sperren) bleiben unangetastet. Dieselbe Richtlinie wird auch für externe Redis- oder Valkey-Server empfohlen.
- **Halten Sie die Sicherheitsberichte aus dem Eviction-Pool heraus:** Mit dem Standardwert von `METRICS_REDIS_TTL` tragen die Berichte zu blockierten Anfragen ein Ablaufdatum, und genau dieses Ablaufdatum macht sie unter `volatile-lru` überhaupt erst zu Eviction-Kandidaten. Die Liste ist ein einziger Schlüssel, der das gesamte gespeicherte Fenster enthält: Eine Eviction entfernt alles auf einmal, nicht die ältesten Berichte. Setzen Sie `METRICS_REDIS_TTL=0` auf jeder Instanz, die denselben Server nutzt, sonst setzt eine Instanz mit dem Standardwert das Ablaufdatum innerhalb von Sekunden neu. Unter `allkeys-lru` ändert das nichts, dort ist kein Schlüssel immun, und der Speicherdruck sinkt dadurch nicht, er verlagert sich auf die Schlüssel, die weiterhin ablaufen, darunter zeitlich begrenzte Sperren, Sitzungen und zwischengespeicherte Urteile. Dimensionieren Sie `maxmemory` für die aufbewahrten Berichte, statt sich auf Eviction zu verlassen: `METRICS_MAX_BLOCKED_REQUESTS_REDIS` legt diese Obergrenze fest.
- **Große Schlüssel vermeiden:** Stellen Sie sicher, dass einzelne Redis-Schlüssel eine angemessene Größe behalten, um Leistungseinbußen zu vermeiden

#### Datenpersistenz
- **RDB-Snapshots aktivieren:** Konfigurieren Sie regelmäßige Snapshots für die Datenpersistenz ohne signifikante Leistungseinbußen
- **AOF in Betracht ziehen:** Aktivieren Sie für kritische Daten die AOF-Persistenz (Append-Only File) mit einer geeigneten fsync-Richtlinie
- **Backup-Strategie:** Implementieren Sie regelmäßige Redis-Backups als Teil Ihres Disaster-Recovery-Plans

#### Leistungsoptimierung
- **Connection Pooling:** BunkerWeb implementiert dies bereits, aber stellen Sie sicher, dass andere Anwendungen dieser Praxis folgen. `REDIS_KEEPALIVE_POOL` gilt pro NGINX-Worker: im Dauerbetrieb liegt die Zahl der Verbindungen bei etwa `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x Instanzen`. Setzen Sie das `maxclients`-Limit von Redis/Valkey darüber an, denn eine abgewiesene Verbindung verhindert für diese Anfrage die Prüfung der nur in Redis gehaltenen Sperren
- **Pipelining:** Verwenden Sie, wenn möglich, Pipelining für Massenoperationen, um den Netzwerk-Overhead zu reduzieren
- **Teure Operationen vermeiden:** Seien Sie vorsichtig mit Befehlen wie KEYS in Produktionsumgebungen
- **Benchmarken Sie Ihre Arbeitslast:** Verwenden Sie redis-benchmark, um Ihre spezifischen Arbeitslastmuster zu testen

### Weitere Ressourcen

- [Redis-Dokumentation](https://redis.io/documentation)
- [Redis-Sicherheitsleitfaden](https://redis.io/topics/security)
- [Redis-Hochverfügbarkeit](https://redis.io/topics/sentinel)
- [Redis-Persistenz](https://redis.io/topics/persistence)

## Reporting <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


STREAM-Unterstützung :x:

Regular reporting of important data from BunkerWeb (global, attacks, bans, requests, reasons, AS...). Monitoring pro plugin needed to work.

| Einstellung                    | Standardwert       | Kontext | Mehrfach | Beschreibung                                                                                                                                                                           |
| ------------------------------ | ------------------ | ------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_REPORTING_SMTP`           | `no`               | global  | nein     | Enable sending the report via email.                                                                                                                                                   |
| `USE_REPORTING_WEBHOOK`        | `no`               | global  | nein     | Enable sending the report via webhook.                                                                                                                                                 |
| `REPORTING_SCHEDULE`           | `weekly`           | global  | nein     | The frequency at which reports are sent.                                                                                                                                               |
| `REPORTING_TOP_N`              | `3`                | global  | nein     | Number of entries shown in 'Top' tables (IPs, AS, reasons, countries, URIs and offenders). Range: 1-50. Values are clamped at runtime; the upstream metric caps at rank 50 per server. |
| `REPORTING_WEBHOOK_URLS`       |                    | global  | nein     | List of webhook URLs to receive the report in Markdown (separated by spaces).                                                                                                          |
| `REPORTING_SMTP_EMAILS`        |                    | global  | nein     | List of email addresses to receive the report in HTML format (separated by spaces).                                                                                                    |
| `REPORTING_SMTP_HOST`          |                    | global  | nein     | The host server used for SMTP sending.                                                                                                                                                 |
| `REPORTING_SMTP_PORT`          | `465`              | global  | nein     | The port used for SMTP. Please note that there are different standards depending on the type of connection (SSL = 465, TLS = 587).                                                     |
| `REPORTING_SMTP_FROM_EMAIL`    |                    | global  | nein     | The email address used as the sender. Note that 2FA must be disabled for this email address.                                                                                           |
| `REPORTING_SMTP_FROM_USER`     |                    | global  | nein     | The user authentication value for sending via the from email address.                                                                                                                  |
| `REPORTING_SMTP_FROM_PASSWORD` |                    | global  | nein     | The password authentication value for sending via the from email address.                                                                                                              |
| `REPORTING_SMTP_SSL`           | `SSL`              | global  | nein     | Determine whether or not to use a secure connection for SMTP.                                                                                                                          |
| `REPORTING_SMTP_SUBJECT`       | `BunkerWeb Report` | global  | nein     | The subject line of the email.                                                                                                                                                         |

## Reverse proxy

STREAM-Unterstützung :warning:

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

## Reverse scan

STREAM-Unterstützung :white_check_mark:

Das Reverse Scan-Plugin schützt robust vor Proxy-Umgehungsversuchen, indem es die Ports der Clients scannt, um festzustellen, ob sie Proxyserver oder andere Netzwerkdienste betreiben. Diese Funktion hilft dabei, potenzielle Bedrohungen von Clients zu identifizieren und zu blockieren, die möglicherweise versuchen, ihre wahre Identität oder Herkunft zu verbergen, und verbessert so die Sicherheitslage Ihrer Website.

**So funktioniert es:**

1.  Wenn ein Client eine Verbindung zu Ihrem Server herstellt, versucht BunkerWeb, bestimmte Ports auf der IP-Adresse des Clients zu scannen.
2.  Das Plugin prüft, ob gängige Proxy-Ports (wie 80, 443, 8080 usw.) auf der Client-Seite geöffnet sind.
3.  Wenn offene Ports erkannt werden, was darauf hindeutet, dass der Client möglicherweise einen Proxyserver betreibt, wird die Verbindung verweigert.
4.  Dies fügt eine zusätzliche Sicherheitsebene gegen automatisierte Tools, Bots und böswillige Benutzer hinzu, die versuchen, ihre Identität zu verschleiern.

!!! success "Wichtige Vorteile"

      1. **Erhöhte Sicherheit:** Identifiziert Clients, die potenziell Proxyserver betreiben, die für bösartige Zwecke verwendet werden könnten.
      2. **Proxy-Erkennung:** Hilft bei der Erkennung und Blockierung von Clients, die versuchen, ihre wahre Identität zu verbergen.
      3. **Konfigurierbare Einstellungen:** Passen Sie an, welche Ports basierend auf Ihren spezifischen Sicherheitsanforderungen gescannt werden sollen.
      4. **Leistungsoptimiert:** Intelligentes Scannen mit konfigurierbaren Zeitüberschreitungen, um die Auswirkungen auf legitime Benutzer zu minimieren.
      5. **Nahtlose Integration:** Arbeitet transparent mit Ihren bestehenden Sicherheitsebenen zusammen.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Reverse-Scan-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `USE_REVERSE_SCAN` auf `yes`, um das Scannen von Client-Ports zu aktivieren.
2.  **Zu scannende Ports konfigurieren:** Passen Sie die Einstellung `REVERSE_SCAN_PORTS` an, um anzugeben, welche Client-Ports überprüft werden sollen.
3.  **Scan-Timeout festlegen:** Passen Sie den `REVERSE_SCAN_TIMEOUT` an, um ein Gleichgewicht zwischen gründlichem Scannen und Leistung zu finden.
4.  **Scan-Aktivität überwachen:** Überprüfen Sie die Protokolle und die [Web-Benutzeroberfläche](web-ui.md), um die Scan-Ergebnisse und potenzielle Sicherheitsvorfälle zu überprüfen.

### Konfigurationseinstellungen

| Einstellung            | Standard                   | Kontext   | Mehrfach | Beschreibung                                                                                        |
| ---------------------- | -------------------------- | --------- | -------- | --------------------------------------------------------------------------------------------------- |
| `USE_REVERSE_SCAN`     | `no`                       | multisite | nein     | **Reverse-Scan aktivieren:** Auf `yes` setzen, um das Scannen von Client-Ports zu aktivieren.       |
| `REVERSE_SCAN_PORTS`   | `22 80 443 3128 8000 8080` | multisite | nein     | **Zu scannende Ports:** Leerzeichengetrennte Liste der zu überprüfenden Ports auf der Client-Seite. |
| `REVERSE_SCAN_TIMEOUT` | `500ms`                    | multisite | nein     | **Scan-Timeout:** Maximale Zeit in Millisekunden, die für das Scannen eines Ports zulässig ist. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Millisekunden. |

!!! warning "Leistungsüberlegungen"
    Das Scannen mehrerer Ports kann die Latenz bei Client-Verbindungen erhöhen. Verwenden Sie einen angemessenen Zeitüberschreitungswert und begrenzen Sie die Anzahl der gescannten Ports, um eine gute Leistung aufrechtzuerhalten.

!!! info "Gängige Proxy-Ports"
    Die Standardkonfiguration umfasst gängige Ports, die von Proxyservern (80, 443, 8080, 3128) und SSH (22) verwendet werden. Sie können diese Liste basierend auf Ihrem Bedrohungsmodell anpassen.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration zum Aktivieren des Client-Port-Scannens:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "500"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "Umfassendes Scannen"

    Eine gründlichere Konfiguration, die zusätzliche Ports überprüft:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1000"
    REVERSE_SCAN_PORTS: "22 80 443 3128 8080 8000 8888 1080 3333 8081"
    ```

=== "Leistungsoptimierte Konfiguration"

    Konfiguration, die auf eine bessere Leistung abgestimmt ist, indem weniger Ports mit einer geringeren Zeitüberschreitung überprüft werden:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "250"
    REVERSE_SCAN_PORTS: "80 443 8080"
    ```

=== "Hochsicherheitskonfiguration"

    Konfiguration mit Fokus auf maximale Sicherheit mit erweitertem Scannen:

    ```yaml
    USE_REVERSE_SCAN: "yes"
    REVERSE_SCAN_TIMEOUT: "1500"
    REVERSE_SCAN_PORTS: "22 25 80 443 1080 3128 3333 4444 5555 6588 6666 7777 8000 8080 8081 8800 8888 9999"
    ```

## Robots.txt

STREAM-Unterstützung :white_check_mark:

Das Robots.txt-Plugin verwaltet die Datei [robots.txt](https://www.robotstxt.org/) für Ihre Website. Diese Datei teilt Web-Crawlern und Robotern mit, auf welche Teile Ihrer Website sie zugreifen dürfen und auf welche nicht.

**So funktioniert es:**

Wenn aktiviert, generiert BunkerWeb dynamisch die `/robots.txt`-Datei im Stammverzeichnis Ihrer Website. Die Regeln in dieser Datei werden in der folgenden Reihenfolge aus mehreren Quellen zusammengefasst:

1.  **DarkVisitors-API:** Wenn `ROBOTSTXT_DARKVISITORS_TOKEN` angegeben ist, werden Regeln von der [DarkVisitors](https://darkvisitors.com/)-API abgerufen, was eine dynamische Blockierung bösartiger Bots und KI-Crawler basierend auf konfigurierten Agententypen und nicht zugelassenen Benutzeragenten ermöglicht.
2.  **Community-Listen:** Regeln aus vordefinierten, von der Community gepflegten `robots.txt`-Listen (angegeben durch `ROBOTSTXT_COMMUNITY_LISTS`) werden einbezogen.
3.  **Benutzerdefinierte URLs:** Regeln werden von vom Benutzer bereitgestellten URLs abgerufen (angegeben durch `ROBOTSTXT_URLS`).
4.  **Manuelle Regeln:** Regeln, die direkt über `ROBOTSTXT_RULE`-Umgebungsvariablen definiert werden, werden hinzugefügt.

Alle Regeln aus diesen Quellen werden kombiniert. Nach der Aggregation werden `ROBOTSTXT_IGNORE_RULE` angewendet, um unerwünschte Regeln mit PCRE-Regex-Mustern herauszufiltern. Wenn nach diesem gesamten Prozess keine Regeln mehr übrig sind, wird automatisch eine Standardregel `User-agent: *` und `Disallow: /` angewendet, um einen grundlegenden Schutz zu gewährleisten. Optionale Sitemap-URLs (angegeben durch `ROBOTSTXT_SITEMAP`) werden ebenfalls in die endgültige `robots.txt`-Ausgabe aufgenommen.

### Dynamische Bot-Umgehung mit der DarkVisitors-API

[DarkVisitors](https://darkvisitors.com/) ist ein Dienst, der eine dynamische `robots.txt`-Datei bereitstellt, um bekannte bösartige Bots und KI-Crawler zu blockieren. Durch die Integration mit DarkVisitors kann BunkerWeb automatisch eine aktuelle `robots.txt` abrufen und bereitstellen, die Ihre Website vor unerwünschtem automatisiertem Datenverkehr schützt.

Um dies zu aktivieren, müssen Sie sich bei [darkvisitors.com](https://darkvisitors.com/docs/robots-txt) anmelden und ein Bearer-Token erhalten.

### Wie man es benutzt

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `USE_ROBOTSTXT` auf `yes`.
2.  **Regeln konfigurieren:** Wählen Sie eine oder mehrere Methoden, um Ihre `robots.txt`-Regeln zu definieren:
    - **DarkVisitors-API:** Geben Sie `ROBOTSTXT_DARKVISITORS_TOKEN` und optional `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` und `ROBOTSTXT_DARKVISITORS_DISALLOW` an.
    - **Community-Listen:** Geben Sie `ROBOTSTXT_COMMUNITY_LISTS` an (durch Leerzeichen getrennte IDs).
    - **Benutzerdefinierte URLs:** Geben Sie `ROBOTSTXT_URLS` an (durch Leerzeichen getrennte URLs).
    - **Manuelle Regeln:** Verwenden Sie `ROBOTSTXT_RULE` für einzelne Regeln (mehrere Regeln können mit `ROBOTSTXT_RULE_N` angegeben werden).
3.  **Regeln filtern (optional):** Verwenden Sie `ROBOTSTXT_IGNORE_RULE_N`, um bestimmte Regeln nach Regex-Muster auszuschließen.
4.  **Sitemaps hinzufügen (optional):** Verwenden Sie `ROBOTSTXT_SITEMAP_N` für Sitemap-URLs.
5.  **Die generierte robots.txt-Datei abrufen:** Sobald BunkerWeb mit den obigen Einstellungen läuft, können Sie auf die dynamisch generierte `robots.txt`-Datei zugreifen, indem Sie eine HTTP-GET-Anfrage an `http(s)://your-domain.com/robots.txt` senden.

### Konfigurationseinstellungen

| Einstellung                          | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                     |
| ------------------------------------ | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_ROBOTSTXT`                      | `no`     | multisite | Nein     | Aktiviert oder deaktiviert die `robots.txt`-Funktion.                                                                                            |
| `ROBOTSTXT_DARKVISITORS_TOKEN`       |          | multisite | Nein     | Bearer-Token für die DarkVisitors-API.                                                                                                           |
| `ROBOTSTXT_DARKVISITORS_AGENT_TYPES` |          | multisite | Nein     | Kommagetrennte Liste von Agententypen (z. B. `AI Data Scraper`), die von DarkVisitors einbezogen werden sollen.                                  |
| `ROBOTSTXT_DARKVISITORS_DISALLOW`    | `/`      | multisite | Nein     | Ein String, der angibt, welche URLs nicht erlaubt sind. Dieser Wert wird als Disallow-Feld gesendet, wenn die DarkVisitors-API kontaktiert wird. |
| `ROBOTSTXT_COMMUNITY_LISTS`          |          | multisite | Nein     | Leerzeichengetrennte Liste von von der Community gepflegten Regelsatz-IDs, die einbezogen werden sollen.                                         |
| `ROBOTSTXT_URLS`                     |          | multisite | Nein     | Leerzeichengetrennte Liste von URLs, von denen zusätzliche `robots.txt`-Regeln abgerufen werden sollen. Unterstützt `file://` und Basic-Auth.    |
| `ROBOTSTXT_RULE`                     |          | multisite | Ja       | Eine einzelne Regel für `robots.txt`.                                                                                                            |
| `ROBOTSTXT_HEADER`                   |          | multisite | Ja       | Kopfzeile für die `robots.txt`-Datei (vor den Regeln). Kann Base64-kodiert sein.                                                                 |
| `ROBOTSTXT_FOOTER`                   |          | multisite | Ja       | Fußzeile für die `robots.txt`-Datei (nach den Regeln). Kann Base64-kodiert sein.                                                                 |
| `ROBOTSTXT_IGNORE_RULE`              |          | multisite | Ja       | Ein einzelnes PCRE-Regex-Muster zum Ignorieren von Regeln.                                                                                       |
| `ROBOTSTXT_SITEMAP`                  |          | multisite | Ja       | Eine einzelne Sitemap-URL.                                                                                                                       |

### Beispielkonfigurationen

**Grundlegende manuelle Regeln**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**Verwendung dynamischer Quellen (DarkVisitors & Community-Liste)**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "ihr-darkvisitors-token-hier"
ROBOTSTXT_DARKVISITORS_AGENT_TYPES: "AI Data Scraper"
ROBOTSTXT_COMMUNITY_LISTS: "robots-disallowed"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
```

**Kombinierte Konfiguration**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_DARKVISITORS_TOKEN: "ihr-darkvisitors-token-hier"
ROBOTSTXT_COMMUNITY_LISTS: "ai-robots-txt"
ROBOTSTXT_URLS: "https://example.com/my-custom-rules.txt"
ROBOTSTXT_RULE: "User-agent: MyOwnBot"
ROBOTSTXT_RULE_1: "Disallow: /admin"
ROBOTSTXT_IGNORE_RULE: "User-agent: Googlebot-Image"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

**Mit Kopf- und Fußzeile**

```yaml
USE_ROBOTSTXT: "yes"
ROBOTSTXT_HEADER: "# Dies ist eine benutzerdefinierte Kopfzeile"
ROBOTSTXT_RULE: "User-agent: *"
ROBOTSTXT_RULE_1: "Disallow: /private"
ROBOTSTXT_FOOTER: "# Dies ist eine benutzerdefinierte Fußzeile"
ROBOTSTXT_SITEMAP: "https://example.com/sitemap.xml"
```

---

Weitere Informationen finden Sie in der [robots.txt-Dokumentation](https://www.robotstxt.org/robotstxt.html).

## SAML <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#saml-pro).

STREAM-Unterstützung :x:

SAML 2.0 authentication, identity forwarding and attribute-based access control.

| Einstellung                     | Standardwert     | Kontext   | Mehrfach | Beschreibung                                                                                                                                               |
| -------------------------------- | ---------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_SAML`                      | `no`             | multisite | nein     | Enable SAML authentication                                                                                                                                 |
| `SAML_SP_ENTITY_ID`             |                  | multisite | nein     | Service provider entity ID                                                                                                                                 |
| `SAML_SP_BASE_URL`              |                  | multisite | nein     | Public HTTPS origin of this service                                                                                                                        |
| `SAML_IDP_ENTITY_ID`            |                  | multisite | nein     | Identity provider entity ID                                                                                                                                |
| `SAML_IDP_SSO_URL`              |                  | multisite | nein     | Identity provider HTTPS SSO URL                                                                                                                            |
| `SAML_IDP_SLO_URL`              |                  | multisite | nein     | Identity provider HTTPS logout URL (empty uses SSO URL)                                                                                                    |
| `SAML_SP_CERT`                  |                  | multisite | nein     | Service provider certificate (PEM)                                                                                                                         |
| `SAML_SP_PRIVATE_KEY`           |                  | multisite | nein     | Service provider private key (PEM, unencrypted)                                                                                                            |
| `SAML_IDP_CERT`                 |                  | multisite | nein     | Trusted identity provider signing certificate (PEM)                                                                                                        |
| `SAML_ACS_PATH`                 | `/saml/acs`      | multisite | nein     | Assertion consumer path                                                                                                                                    |
| `SAML_LOGOUT_PATH`              | `/saml/logout`   | multisite | nein     | Local logout path                                                                                                                                          |
| `SAML_SLS_PATH`                 | `/saml/sls`      | multisite | nein     | Single logout callback path                                                                                                                                |
| `SAML_METADATA_PATH`            | `/saml/metadata` | multisite | nein     | SP metadata path                                                                                                                                           |
| `SAML_LOGOUT_REDIRECT`          | `/`              | multisite | nein     | Local path after logout                                                                                                                                    |
| `SAML_CLOCK_SKEW`               | `60`             | multisite | nein     | Allowed clock skew (seconds)                                                                                                                               |
| `SAML_SESSION_IDLE_TIMEOUT`     | `900`            | multisite | nein     | Session idle timeout (seconds)                                                                                                                             |
| `SAML_SESSION_ABSOLUTE_TIMEOUT` | `3600`           | multisite | nein     | Absolute session timeout (seconds)                                                                                                                         |
| `SAML_USER_HEADER`              | `X-User`         | multisite | nein     | User identity header (empty disables)                                                                                                                      |
| `SAML_USER_ATTRIBUTE`           | `NameID`         | multisite | nein     | SAML attribute for user (NameID uses the subject identifier)                                                                                               |
| `SAML_EMAIL_HEADER`             |                  | multisite | nein     | Email identity header (empty disables)                                                                                                                     |
| `SAML_EMAIL_ATTRIBUTE`          | `email`          | multisite | nein     | SAML attribute for email (NameID uses the subject identifier)                                                                                              |
| `SAML_GROUPS_HEADER`            |                  | multisite | nein     | Groups identity header (empty disables)                                                                                                                    |
| `SAML_GROUPS_ATTRIBUTE`         | `groups`         | multisite | nein     | SAML attribute for groups (NameID uses the subject identifier)                                                                                             |
| `SAML_NAME_HEADER`              |                  | multisite | nein     | Name identity header (empty disables)                                                                                                                      |
| `SAML_NAME_ATTRIBUTE`           | `name`           | multisite | nein     | SAML attribute for name (NameID uses the subject identifier)                                                                                               |
| `SAML_GROUPS_SEPARATOR`         | `,`              | multisite | nein     | Separator for multivalued identity attributes                                                                                                              |
| `SAML_ACL_RULE_COUNT`           |                  | multisite | nein     | Number of rules in an explicit ACL list (0 clears the list). Leave empty to discover numbered rules. Managed automatically by the SAML configuration page. |
| `SAML_USE_ACL`                  | `no`             | multisite | nein     | Enable attribute-based access control                                                                                                                      |
| `SAML_ACL_MATCH_MODE`           | `all`            | multisite | nein     | How access-control rules are combined                                                                                                                      |
| `SAML_ACL_DENIED_URL`           |                  | multisite | nein     | Redirect after ACL denial (empty returns the deny status)                                                                                                  |
| `SAML_ACL_ATTRIBUTE`            |                  | multisite | ja       | Attribute name to check (NameID uses the subject identifier)                                                                                               |
| `SAML_ACL_VALUE`                |                  | multisite | ja       | Required attribute value                                                                                                                                   |
| `SAML_REPLAY_DICT_SIZE`         | `10m`            | global    | nein     | Shared-memory capacity for single-instance replay protection                                                                                               |

## Sicherheits-Workflows

STREAM-Unterstützung :x:

Das Workflows-Plugin ergänzt eine Richtlinienebene zwischen einzelnen Einstellungen und Lua-Schutzfunktionen:
wiederverwendbare, geordnete Regeln, die Sie Diensten zuweisen. Jede verbindet einen Bedingungsbaum
mit genau einer Aktion.

Eine Regel beantwortet Fragen, die einzelne Einstellungen allein nicht ausdrücken können:

> **Wenn** eine Anfrage aus Frankreich kommt **und** `/login` aufruft **und** 10 Anfragen pro Minute
> überschreitet, **dann** eine hCaptcha-Challenge anzeigen.

Workflows **koordinieren** bestehende Schutzfunktionen. `challenge` übergibt die Anfrage an Antibot;
ein Ratenschwellwert verwendet denselben Zählmechanismus wie Limit. Bestehende Einstellungen bleiben wirksam.

### Auswertung einer Regel

Für jeden Dienst werden Workflows in Zuordnungsreihenfolge ausgewertet, ihre Regeln in der von Ihnen
festgelegten Reihenfolge. **Die erste tatsächlich zutreffende Regel gewinnt**, führt ihre einzelne
Aktion aus und beendet die Auswertung.

Bedingungen bilden einen Baum aus `ALL` / `ANY` / `NOT` über:

| Bedingung | Prüft |
| --------- | ----- |
| IP / CIDR | Effektive Client-IP nach Real-IP-Auflösung |
| Land | ISO-Land aus der GeoIP-Datenbank |
| ASN | Nummer des autonomen Systems der Client-IP |
| URI | Normalisierten Pfad: exakt, Präfix oder regulärer Ausdruck |
| HTTP-Methode | Methode der Anfrage |
| Ressourcengruppe | Anderswo gepflegte IP-, Länder- oder ASN-Gruppe, per ID referenziert |
| CrowdSec-Urteil | Entscheidung über die Anfrage: Quelle (`appsec` oder `lapi`) und verlangte Maßnahme (`ban` oder `captcha`) |

Bedingungen sind **dreiwertig**: wahr, falsch oder *unbekannt*, wenn benötigte Informationen fehlen,
etwa eine GeoIP-Datenbank. Eine Regel trifft nur bei einem insgesamt wahren Baum zu. Ein Datenbankfehler
lässt sie damit nicht mehr zutreffen, statt sie versehentlich passend zu machen.

Eine **CrowdSec-Urteil**-Bedingung ist unentschieden, wenn CrowdSec den Dienst nicht bewertet hat,
und falsch, wenn CrowdSec die Anfrage bewertet und nichts beanstandet hat. Das sind unterschiedliche
Fälle; keiner trifft zu. Damit ein Workflow *anstelle* von CrowdSec antwortet, setzen Sie
`CROWDSEC_DEFER_TO_WORKFLOWS=yes` auf dem Dienst. CrowdSec übergibt dann sein Urteil, statt es selbst
anzuwenden; trifft keine Regel zu, wird es unverändert durchgesetzt.

### Ratenschwellwerte entscheiden über den Treffer

Eine Regel kann einen Schwellwert tragen. Dieser ist keine Aktion „Rate begrenzen“, sondern entscheidet,
**ob die Regel überhaupt zutrifft**. Unterhalb des Schwellwerts wird die nächste Regel geprüft.

Damit lässt sich „über 10 Anfragen pro Minute mit 429 antworten, sonst eine Challenge anzeigen“
als zwei geordnete Regeln mit gleichen Bedingungen ausdrücken: zuerst mit Schwellwert und Blockierung,
danach ohne Schwellwert.

Der Zähler gilt je Dienst + Regel + Client-IP und beeinflusst die `LIMIT_REQ_*`-Zähler nicht.

### Aktionen

- **challenge** — einen bestimmten Antibot-Provider anzeigen (`captcha`, `hcaptcha`, `turnstile`, …).
  Dies funktioniert auch bei `USE_ANTIBOT=no` und übergeht Antibots Ignorierlisten. Gewünschte
  Ausnahmen gehören in die Regelbedingungen. Die Zugangsdaten des Providers müssen bereits im Dienst vorliegen.
- **block** — mit dem Ablehnungsstatus der Instanz antworten, beziehungsweise `429` bei einer Regel zur Ratenbegrenzung.
- **redirect** — den Client mit 301/302/303/307/308 an eine feste URL weiterleiten.

### Erkennungsmodus

`SECURITY_MODE=detect` verwendet dieselben Bäume, dieselbe Reihenfolge und dieselben Ratenzähler,
setzt jedoch nichts durch. Die Aktion, die erfolgt *wäre*, wird in den Berichten gespeichert,
sodass Sie eine Richtlinie vor der Aktivierung mit echtem Verkehr prüfen können.

### Fehlerverhalten

Hat eine Instanz noch keine kompilierte Richtlinie erhalten — beim ersten Start oder nach einem
fehlgeschlagenen Push —, protokolliert sie einen Fehler und bedient den Verkehr mit ihren üblichen
Schutzfunktionen. Eine auf der Control Plane nicht kompilierbare Richtlinie wird dagegen überhaupt
nicht verteilt: Der Push wird abgebrochen und alle Instanzen behalten ihre bisherige Richtlinie.
Das Löschen einer referenzierten Ressourcengruppe wird abgelehnt, solange die Regel existiert.

### Regex-Budget

| Einstellung | Standard | Kontext | Mehrfach | Beschreibung |
| ----------- | -------- | ------- | -------- | ------------ |
| `WORKFLOWS_REGEX_BUDGET` | `512` | global | nein | **Regex-Budget:** Maximale Anzahl verschiedener kompilierter regulärer Ausdrücke über alle Workflow-Regeln. NGINX teilt einen Regex-Cache zwischen allen Plugins. Regeln oberhalb dieses Budgets werden deaktiviert, statt unbemerkt die gesamte Instanz zu verlangsamen. |

Die Kompilierung verarbeitet Workflows nach ID sortiert und verbraucht das Budget schrittweise.
Wird es innerhalb eines Artefakts erschöpft, deaktiviert die Instanz die restlichen Regeln, nicht
sich selbst. Durch die feste Reihenfolge deaktivieren zwei Instanzen mit demselben Artefakt dieselben Regeln.

### Workflows verwalten

Die Verwaltung erfolgt auf der **Workflows**-Seite der Web-UI oder über die API-Endpunkte `/workflows`.
Regeln werden zentral gespeichert, in ein gemeinsames Artefakt kompiliert und mit dem üblichen
Konfigurations-Push an alle Instanzen verteilt.

## Security.txt

STREAM-Unterstützung :white_check_mark:

Das Security.txt-Plugin implementiert den [Security.txt](https://securitytxt.org/)-Standard ([RFC 9116](https://www.rfc-editor.org/rfc/rfc9116)) für Ihre Website. Diese Funktion erleichtert Sicherheitsforschern den Zugriff auf Ihre Sicherheitsrichtlinien und bietet eine standardisierte Möglichkeit, Sicherheitslücken zu melden, die sie in Ihren Systemen entdecken.

**So funktioniert es:**

1.  Nach der Aktivierung erstellt BunkerWeb eine `/.well-known/security.txt`-Datei im Stammverzeichnis Ihrer Website.
2.  Diese Datei enthält Informationen zu Ihren Sicherheitsrichtlinien, Kontakten und anderen relevanten Details.
3.  Sicherheitsforscher und automatisierte Tools können diese Datei leicht am Standardort finden.
4.  Der Inhalt wird über einfache Einstellungen konfiguriert, mit denen Sie Kontaktinformationen, Verschlüsselungsschlüssel, Richtlinien und Danksagungen angeben können.
5.  BunkerWeb formatiert die Datei automatisch gemäß RFC 9116.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Security.txt-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Setzen Sie die Einstellung `USE_SECURITYTXT` auf `yes`, um die security.txt-Datei zu aktivieren.
2.  **Kontaktinformationen konfigurieren:** Geben Sie mindestens eine Kontaktmethode mit der Einstellung `SECURITYTXT_CONTACT` an.
3.  **Zusätzliche Informationen festlegen:** Konfigurieren Sie optionale Felder wie Ablaufdatum, Verschlüsselung, Danksagungen und Richtlinien-URLs.
4.  **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration erstellt und stellt BunkerWeb die security.txt-Datei automatisch am Standardort bereit.

### Konfigurationseinstellungen

| Einstellung                    | Standard                    | Kontext   | Mehrfach | Beschreibung                                                                                                                    |
| ------------------------------ | --------------------------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `USE_SECURITYTXT`              | `no`                        | multisite | nein     | **Security.txt aktivieren:** Auf `yes` setzen, um die security.txt-Datei zu aktivieren.                                         |
| `SECURITYTXT_URI`              | `/.well-known/security.txt` | multisite | nein     | **Security.txt-URI:** Gibt die URI an, unter der die security.txt-Datei zugänglich sein wird.                                   |
| `SECURITYTXT_CONTACT`          |                             | multisite | ja       | **Kontaktinformationen:** Wie Sicherheitsforscher Sie kontaktieren können (z. B. `mailto:security@example.com`).                |
| `SECURITYTXT_EXPIRES`          |                             | multisite | nein     | **Ablaufdatum:** Wann diese security.txt-Datei als abgelaufen betrachtet werden soll (ISO 8601-Format).                         |
| `SECURITYTXT_ENCRYPTION`       |                             | multisite | ja       | **Verschlüsselung:** URL, die auf Verschlüsselungsschlüssel für die sichere Kommunikation verweist.                             |
| `SECURITYTXT_ACKNOWLEDGEMENTS` |                             | multisite | ja       | **Danksagungen:** URL, unter der Sicherheitsforscher für ihre Berichte anerkannt werden.                                        |
| `SECURITYTXT_POLICY`           |                             | multisite | ja       | **Sicherheitsrichtlinie:** URL, die auf die Sicherheitsrichtlinie verweist, die beschreibt, wie Schwachstellen gemeldet werden. |
| `SECURITYTXT_HIRING`           |                             | multisite | ja       | **Sicherheitsjobs:** URL, die auf sicherheitsrelevante Stellenangebote verweist.                                                |
| `SECURITYTXT_CANONICAL`        |                             | multisite | ja       | **Kanonische URL:** Die kanonische(n) URI(s) für diese security.txt-Datei.                                                      |
| `SECURITYTXT_PREFERRED_LANG`   | `en`                        | multisite | nein     | **Bevorzugte Sprache:** Die in der Kommunikation verwendete(n) Sprache(n). Angegeben als ISO 639-1-Sprachcode.                  |
| `SECURITYTXT_CSAF`             |                             | multisite | ja       | **CSAF:** Link zur provider-metadata.json Ihres Common Security Advisory Framework-Anbieters.                                   |

!!! warning "Ablaufdatum erforderlich"
    Gemäß RFC 9116 ist das Feld `Expires` erforderlich. Wenn Sie keinen Wert für `SECURITYTXT_EXPIRES` angeben, setzt BunkerWeb das Ablaufdatum automatisch auf ein Jahr ab dem aktuellen Datum.

!!! info "Kontaktinformationen sind unerlässlich"
    Das Feld `Contact` ist der wichtigste Teil der security.txt-Datei. Sie sollten mindestens eine Möglichkeit für Sicherheitsforscher angeben, Sie zu kontaktieren. Dies kann eine E-Mail-Adresse, ein Webformular, eine Telefonnummer oder eine andere Methode sein, die für Ihre Organisation funktioniert.

!!! warning "URLs müssen HTTPS verwenden"
    Gemäß RFC 9116 MÜSSEN alle URLs in der security.txt-Datei (außer `mailto:`- und `tel:`-Links) HTTPS verwenden. Nicht-HTTPS-URLs werden von BunkerWeb automatisch in HTTPS konvertiert, um die Einhaltung des Standards zu gewährleisten.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine minimale Konfiguration mit nur Kontaktinformationen:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    ```

=== "Umfassende Konfiguration"

    Eine vollständigere Konfiguration mit allen Feldern:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "https://example.com/security-contact-form"
    SECURITYTXT_EXPIRES: "2023-12-31T23:59:59+00:00"
    SECURITYTXT_ENCRYPTION: "https://example.com/pgp-key.txt"
    SECURITYTXT_ACKNOWLEDGEMENTS: "https://example.com/hall-of-fame"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_HIRING: "https://example.com/jobs/security"
    SECURITYTXT_CANONICAL: "https://example.com/.well-known/security.txt"
    SECURITYTXT_PREFERRED_LANG: "en"
    SECURITYTXT_CSAF: "https://example.com/provider-metadata.json"
    ```

=== "Konfiguration mit mehreren Kontakten"

    Konfiguration mit mehreren Kontaktmethoden:

    ```yaml
    USE_SECURITYTXT: "yes"
    SECURITYTXT_CONTACT: "mailto:security@example.com"
    SECURITYTXT_CONTACT_2: "tel:+1-201-555-0123"
    SECURITYTXT_CONTACT_3: "https://example.com/security-form"
    SECURITYTXT_POLICY: "https://example.com/security-policy"
    SECURITYTXT_EXPIRES: "2024-06-30T23:59:59+00:00"
    ```

## Self-signed certificate

STREAM-Unterstützung :white_check_mark:

Das Plugin "Selbstsigniertes Zertifikat" generiert und verwaltet automatisch SSL/TLS-Zertifikate direkt in BunkerWeb, um HTTPS ohne externe Zertifizierungsstelle zu aktivieren. Ideal für die Entwicklung, interne Netzwerke oder schnelle HTTPS-Bereitstellungen.

So funktioniert's:

1.  Nach der Aktivierung generiert BunkerWeb ein selbstsigniertes Zertifikat für Ihre konfigurierten Domains.
2.  Das Zertifikat enthält alle definierten Servernamen, um eine korrekte Validierung zu gewährleisten.
3.  Die Zertifikate werden sicher gespeichert und verschlüsseln den gesamten HTTPS-Verkehr.
4.  Die Verlängerung erfolgt automatisch vor dem Ablaufdatum.

!!! warning "Browser-Warnungen"
    Browser zeigen Sicherheitswarnungen an, da ein selbstsigniertes Zertifikat nicht von einer vertrauenswürdigen CA ausgestellt wurde. Verwenden Sie in der Produktion vorzugsweise [Let's Encrypt](#lets-encrypt).

### Verwendung

1.  Aktivieren: Setzen Sie den Parameter `GENERATE_SELF_SIGNED_SSL` auf `yes`.
2.  Algorithmus: Wählen Sie über `SELF_SIGNED_SSL_ALGORITHM`.
3.  Gültigkeit: Dauer in Tagen über `SELF_SIGNED_SSL_EXPIRY`.
4.  Betreff: Betrefffeld über `SELF_SIGNED_SSL_SUBJ`.
5.  BunkerWeb den Rest erledigen lassen: Nach der Konfiguration werden Zertifikate automatisch generiert und auf Ihre Domains angewendet.

!!! tip "Stream-Modus"
    Im Stream-Modus konfigurieren Sie `LISTEN_STREAM_PORT_SSL`, um den SSL/TLS-Listening-Port zu definieren.

### Parameter

| Parameter                   | Standard               | Kontext   | Mehrfach | Beschreibung                                                          |
| :-------------------------- | :--------------------- | :-------- | :------- | :-------------------------------------------------------------------- |
| `GENERATE_SELF_SIGNED_SSL`  | `no`                   | Multisite | nein     | Aktiviert die automatische Generierung selbstsignierter Zertifikate.  |
| `SELF_SIGNED_SSL_ALGORITHM` | `ec-prime256v1`        | Multisite | nein     | Algorithmus: `ec-prime256v1`, `ec-secp384r1`, `rsa-2048`, `rsa-4096`. |
| `SELF_SIGNED_SSL_EXPIRY`    | `1y`                   | Multisite | nein     | Gültigkeit (Tage). Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Tagen. |
| `SELF_SIGNED_SSL_SUBJ`      | `/CN=www.example.com/` | Multisite | nein     | Betreff des Zertifikats (identifiziert die Domain).                   |

!!! tip "Entwicklungsumgebungen"
    Selbstsignierte Zertifikate eignen sich für Entwicklungs- und Testumgebungen, in denen Sie die vertrauenswürdigen Zertifikate der Clients kontrollieren können. Für öffentliche Produktionsumgebungen sollten Sie eine anerkannte Zertifizierungsstelle verwenden.

!!! info "Zertifikatsinformationen"
    Das generierte Zertifikat enthält die konfigurierten Servernamen und verwendet den konfigurierten Algorithmus. Passen Sie den Zertifikatsbetreff an, damit er die Hauptdomain widerspiegelt.

### Beispiele

=== "Standard"

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=mysite.local/"
    ```

=== "Kurzzeit-Zertifikate"

    ```yaml
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "ec-prime256v1"
    SELF_SIGNED_SSL_EXPIRY: "90"
    SELF_SIGNED_SSL_SUBJ: "/CN=dev.example.com/"
    ```

=== "Test in RSA"

    ```yaml
    SERVER_NAME: "test.example.com"
    GENERATE_SELF_SIGNED_SSL: "yes"
    SELF_SIGNED_SSL_ALGORITHM: "rsa-4096"
    SELF_SIGNED_SSL_EXPIRY: "365"
    SELF_SIGNED_SSL_SUBJ: "/CN=test.example.com/"
    ```

## Sessions

STREAM-Unterstützung :white_check_mark:

Das Sessions-Plugin bietet eine robuste HTTP-Sitzungsverwaltung für BunkerWeb und ermöglicht eine sichere und zuverlässige Verfolgung von Benutzersitzungen über Anfragen hinweg. Diese Kernfunktion ist unerlässlich für die Aufrechterhaltung des Benutzerstatus, die Persistenz der Authentifizierung und die Unterstützung anderer Funktionen, die eine Kontinuität der Identität erfordern, wie z. B. der [Anti-Bot-Schutz](#antibot) und Benutzerauthentifizierungssysteme.

**So funktioniert es:**

1. Wenn ein Benutzer zum ersten Mal mit Ihrer Website interagiert, erstellt BunkerWeb eine eindeutige Sitzungs-ID.
2. Diese ID wird sicher in einem Cookie im Browser des Benutzers gespeichert.
3. Bei nachfolgenden Anfragen ruft BunkerWeb die Sitzungs-ID aus dem Cookie ab und verwendet sie, um auf die Sitzungsdaten des Benutzers zuzugreifen.
4. Sitzungsdaten können lokal oder in [Redis](#redis) für verteilte Umgebungen mit mehreren BunkerWeb-Instanzen gespeichert werden.
5. Sitzungen werden automatisch mit konfigurierbaren Zeitüberschreitungen verwaltet, um die Sicherheit bei gleichzeitiger Benutzerfreundlichkeit zu gewährleisten.
6. Die kryptografische Sicherheit von Sitzungen wird durch einen geheimen Schlüssel gewährleistet, der zum Signieren von Sitzungs-Cookies verwendet wird.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Sessions-Funktion zu konfigurieren und zu verwenden:

1. **Sitzungssicherheit konfigurieren:** Legen Sie einen starken, eindeutigen `SESSIONS_SECRET` fest, um sicherzustellen, dass Sitzungs-Cookies nicht gefälscht werden können. (Der Standardwert ist "random", wodurch BunkerWeb einen zufälligen geheimen Schlüssel generiert.)
2. **Sitzungsnamen wählen:** Passen Sie optional den `SESSIONS_NAME` an, um zu definieren, wie Ihr Sitzungs-Cookie im Browser heißen soll. (Der Standardwert ist "random", wodurch BunkerWeb einen zufälligen Namen generiert.)
3. **Sitzungs-Timeouts festlegen:** Konfigurieren Sie mit den Timeout-Einstellungen (`SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT`, `SESSIONS_ABSOLUTE_TIMEOUT`), wie lange Sitzungen gültig bleiben.
4. **Cookie über Subdomains teilen (optional, pro Server):** Standardmäßig ist das Sitzungs-Cookie hostgebunden. Wenn ein bestimmter Server mehrere Subdomains derselben registrierbaren Domain hostet (zum Beispiel `a.example.com` und `b.example.com`) und Sie möchten, dass Anti-Bot-/Challenge-Zustände übernommen werden, setzen Sie `SESSIONS_DOMAIN` **nur auf diesem Server** auf die Parent-Domain (`example.com`). `SESSIONS_DOMAIN` ist eine Multisite-Einstellung, daher erhalten nicht verwandte Mandanten auf derselben BunkerWeb-Instanz niemals ein mandantenübergreifendes `Domain`-Attribut.
5. **Redis-Integration konfigurieren:** Setzen Sie für verteilte Umgebungen `USE_REDIS` auf "yes" und konfigurieren Sie Ihre [Redis-Verbindung](#redis), um Sitzungsdaten über mehrere BunkerWeb-Knoten hinweg zu teilen.
6. **Lassen Sie BunkerWeb den Rest erledigen:** Nach der Konfiguration erfolgt die Sitzungsverwaltung für Ihre Website automatisch.

### Konfigurationseinstellungen

| Einstellung                 | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                                             |
| --------------------------- | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SESSIONS_SECRET`           | `random` | global    | nein     | **Sitzungsgeheimnis:** Kryptografischer Schlüssel zum Signieren von Sitzungs-Cookies. Sollte eine starke, zufällige Zeichenfolge sein, die für Ihre Website eindeutig ist.                                                                             |
| `SESSIONS_NAME`             | `random` | global    | nein     | **Cookie-Name:** Der Name des Cookies, in dem die Sitzungs-ID gespeichert wird.                                                                                                                                                                          |
| `SESSIONS_DOMAIN`           |          | multisite | nein     | **Cookie-Domain:** Optionales `Domain`-Attribut für das Sitzungs-Cookie (zum Beispiel `example.com`). Leer lassen, um das Cookie hostgebunden zu halten. Pro Server setzen, um Sitzungszustände (Anti-Bot, Challenges, …) zwischen gleichrangigen Subdomains derselben registrierbaren Domain zu teilen. |
| `SESSIONS_IDLING_TIMEOUT`   | `30m`    | global    | nein     | **Leerlauf-Timeout:** Maximale Zeit (in Sekunden) der Inaktivität, bevor die Sitzung ungültig wird. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                         |
| `SESSIONS_ROLLING_TIMEOUT`  | `1h`     | global    | nein     | **Rollierendes Timeout:** Maximale Zeit (in Sekunden), bevor eine Sitzung erneuert werden muss. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                                             |
| `SESSIONS_ABSOLUTE_TIMEOUT` | `1d`     | global    | nein     | **Absolutes Timeout:** Maximale Zeit (in Sekunden), bevor eine Sitzung unabhängig von der Aktivität zerstört wird. Akzeptiert ein Zeitsuffix (ms, s, m, h, d, w, M, y); eine Zahl ohne Suffix gilt in Sekunden.                                          |
| `SESSIONS_CHECK_IP`         | `yes`    | global    | nein     | **IP prüfen:** Wenn auf `yes` gesetzt, wird die Sitzung zerstört, wenn sich die IP-Adresse des Clients ändert.                                                                                                                                          |
| `SESSIONS_CHECK_USER_AGENT` | `yes`    | global    | nein     | **User-Agent prüfen:** Wenn auf `yes` gesetzt, wird die Sitzung zerstört, wenn sich der User-Agent des Clients ändert.                                                                                                                                  |

!!! warning "Sicherheitshinweise"
    Die Einstellung `SESSIONS_SECRET` ist für die Sicherheit von entscheidender Bedeutung. In Produktionsumgebungen:

    1. Verwenden Sie einen starken, zufälligen Wert (mindestens 32 Zeichen)
    2. Halten Sie diesen Wert vertraulich
    3. Verwenden Sie denselben Wert für alle BunkerWeb-Instanzen in einem Cluster
    4. Erwägen Sie die Verwendung von Umgebungsvariablen oder Geheimnisverwaltung, um die Speicherung im Klartext zu vermeiden

    Ein von Hand gesetzter `SESSIONS_SECRET` sollte mindestens 16 Zeichen lang sein oder auf `random` bleiben. Ein kürzerer Wert wird akzeptiert, beim Start wird eine Warnung protokolliert.

!!! tip "Cluster-Umgebungen"
    Wenn Sie mehrere BunkerWeb-Instanzen hinter einem Load Balancer betreiben:

    1. Setzen Sie `USE_REDIS` auf `yes` und konfigurieren Sie Ihre Redis-Verbindung
    2. Stellen Sie sicher, dass alle Instanzen genau denselben `SESSIONS_SECRET` und `SESSIONS_NAME` verwenden
    3. Dies stellt sicher, dass Benutzer ihre Sitzung beibehalten, unabhängig davon, welche BunkerWeb-Instanz ihre Anfragen bearbeitet

!!! info "Sitzungswiderruf"
    Ohne Redis liegen die Sitzungsdaten im Cookie selbst. Das Zerstören einer Sitzung löschte sie deshalb nur im Browser, und das signierte Cookie blieb bis zum Zeitablauf gültig. BunkerWeb führt eine Sperrliste der zerstörten Sitzungskennungen im gemeinsamen Speicher, sodass ein zerstörtes Cookie bei der nächsten Verwendung abgelehnt wird.

    - Gilt nur, wenn die Sitzungsdaten im Cookie gespeichert sind. Mit `USE_REDIS` auf `yes` liegen die Daten serverseitig und werden beim Zerstören bereits entfernt.
    - Die Sperrliste ist lokal zu jeder BunkerWeb-Instanz. Verwenden Sie Redis, um Sitzungen clusterweit zu widerrufen.
    - Die Größe steuert `SESSIONS_REVOCATION_MEMORY_SIZE`. Ist der Speicher voll oder nicht verfügbar, gilt die Sitzung als gültig und es wird eine Warnung protokolliert.

### Beispielkonfigurationen

=== "Grundlegende Konfiguration"

    Eine einfache Konfiguration für eine einzelne BunkerWeb-Instanz:

    ```yaml
    SESSIONS_SECRET: "ihr-starker-zufälliger-geheimschlüssel-hier"
    SESSIONS_NAME: "meineappsitzung"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    ```

=== "Erhöhte Sicherheit"

    Konfiguration mit erhöhten Sicherheitseinstellungen:

    ```yaml
    SESSIONS_SECRET: "ihr-sehr-starker-zufälliger-geheimschlüssel-hier"
    SESSIONS_NAME: "sicheresitzung"
    SESSIONS_IDLING_TIMEOUT: "900"  # 15 Minuten
    SESSIONS_ROLLING_TIMEOUT: "1800"  # 30 Minuten
    SESSIONS_ABSOLUTE_TIMEOUT: "43200"  # 12 Stunden
    SESSIONS_CHECK_IP: "yes"
    SESSIONS_CHECK_USER_AGENT: "yes"
    ```

=== "Cluster-Umgebung mit Redis"

    Konfiguration für mehrere BunkerWeb-Instanzen, die Sitzungsdaten gemeinsam nutzen:

    ```yaml
    SESSIONS_SECRET: "ihr-starker-zufälliger-geheimschlüssel-hier"
    SESSIONS_NAME: "clustersitzung"
    SESSIONS_IDLING_TIMEOUT: "1800"
    SESSIONS_ROLLING_TIMEOUT: "3600"
    SESSIONS_ABSOLUTE_TIMEOUT: "86400"
    USE_REDIS: "yes"
    # Stellen Sie sicher, dass die Redis-Verbindung korrekt konfiguriert ist
    ```

=== "Langlebige Sitzungen"

    Konfiguration für Anwendungen, die eine erweiterte Sitzungspersistenz erfordern:

    ```yaml
    SESSIONS_SECRET: "ihr-starker-zufälliger-geheimschlüssel-hier"
    SESSIONS_NAME: "persistentesitzung"
    SESSIONS_IDLING_TIMEOUT: "86400"  # 1 Tag
    SESSIONS_ROLLING_TIMEOUT: "172800"  # 2 Tage
    SESSIONS_ABSOLUTE_TIMEOUT: "604800"  # 7 Tage
    ```

=== "Subdomain-übergreifende Sitzungen (ein Mandant)"

    Teilen Sie das Sitzungs-Cookie über alle Subdomains von `example.com`, damit der Anti-Bot-/Challenge-Zustand einmal für die gesamte Website gelöst wird:

    ```yaml
    SERVER_NAME: "app.example.com api.example.com shop.example.com"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "crossdomainsession"
    # SESSIONS_DOMAIN ist eine Multisite-Einstellung: Präfix mit dem Servernamen, damit sie nur für passende Hosts gilt
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    shop.example.com_SESSIONS_DOMAIN: "example.com"
    USE_ANTIBOT: "turnstile"
    ```

=== "Subdomain-übergreifende Sitzungen (gemischte Mandanten)"

    Wenn dieselbe BunkerWeb-Instanz mehrere nicht verwandte registrierbare Domains hostet, begrenzen Sie `SESSIONS_DOMAIN` auf die Server, die das Cookie tatsächlich teilen sollen. Server ohne diese Einstellung behalten das standardmäßige hostgebundene Cookie, sodass Mandanten isoliert bleiben:

    ```yaml
    SERVER_NAME: "app.example.com api.example.com billing.acme.org www.unrelated.io"
    SESSIONS_SECRET: "your-strong-random-secret-key-here"
    SESSIONS_NAME: "tenantsession"
    # Teilen Sie das Cookie nur über example.com-Subdomains
    app.example.com_SESSIONS_DOMAIN: "example.com"
    api.example.com_SESSIONS_DOMAIN: "example.com"
    # billing.acme.org und www.unrelated.io bleiben absichtlich hostgebunden
    USE_ANTIBOT: "turnstile"
    ```

    !!! note
        `SESSIONS_DOMAIN` muss immer eine Parent-Domain des Servers sein, auf den es angewendet wird. Zum Beispiel ist `example.com` sowohl für `example.com` als auch für jeden `*.example.com`-Host gültig, und ein führender Punkt (`.example.com`) wird aus Kompatibilitätsgründen weiterhin toleriert. Wenn Sie eine nicht verwandte registrierbare Domain setzen, lehnen Browser das Cookie ab.

## SSL

STREAM-Unterstützung :white_check_mark:

Das SSL-Plugin bietet eine robuste SSL/TLS-Verschlüsselung für Ihre durch BunkerWeb geschützten Websites. Es ermöglicht sichere HTTPS-Verbindungen durch die Konfiguration von Protokollen, kryptografischen Suiten und zugehörigen Parametern.

So funktioniert's:

1.  Bei einer HTTPS-Verbindung verwaltet BunkerWeb die SSL/TLS-Aushandlung gemäß Ihren Einstellungen.
2.  Das Plugin erzwingt moderne Protokolle und starke Suiten und deaktiviert anfällige Optionen.
3.  Optimierte Sitzungsparameter verbessern die Leistung, ohne die Sicherheit zu beeinträchtigen.
4.  Die Präsentation der Zertifikate folgt Best Practices für Kompatibilität und Sicherheit.

!!! success "Sicherheitsvorteile"
    - **Datenschutz:** Verschlüsselt Daten während der Übertragung und verhindert Abhören sowie Man-in-the-Middle-Angriffe.
    - **Authentifizierung:** Bestätigt Clients die Identität Ihres Servers.
    - **Integrität:** Stellt sicher, dass Daten während der Übertragung nicht manipuliert wurden.
    - **Moderne Standards:** Auf bewährte Verfahren und Sicherheitsstandards der Branche ausgerichtet.

### Verwendung

1.  **Protokolle**: Wählen Sie die Versionen über `SSL_PROTOCOLS`.
2.  **Suiten**: Wählen Sie ein Niveau über `SSL_CIPHERS_LEVEL` oder benutzerdefinierte Suiten über `SSL_CIPHERS_CUSTOM`.
3.  **Weiterleitungen**: Konfigurieren Sie die HTTP→HTTPS-Weiterleitung mit `AUTO_REDIRECT_HTTP_TO_HTTPS` und/oder `REDIRECT_HTTP_TO_HTTPS`.

### Parameter

| Parameter                     | Standard          | Kontext   | Mehrfach | Beschreibung                                                                                      |
| :---------------------------- | :---------------- | :-------- | :------- | :------------------------------------------------------------------------------------------------ |
| `REDIRECT_HTTP_TO_HTTPS`      | `no`              | Multisite | nein     | Leitet alle HTTP-Anfragen zu HTTPS um.                                                            |
| `AUTO_REDIRECT_HTTP_TO_HTTPS` | `yes`             | Multisite | nein     | Automatische Weiterleitung, wenn HTTPS erkannt wird.                                              |
| `SSL_PROTOCOLS`               | `TLSv1.2 TLSv1.3` | Multisite | nein     | Unterstützte SSL/TLS-Protokolle (durch Leerzeichen getrennt).                                     |
| `SSL_CIPHERS_LEVEL`           | `modern`          | Multisite | nein     | Sicherheitsniveau der Suiten (`modern`, `intermediate`, `old`).                                   |
| `SSL_CIPHERS_CUSTOM`          |                   | Multisite | nein     | Benutzerdefinierte Suiten (durch `:` getrennte Liste), die das Niveau ersetzen.                   |
| `SSL_ECDH_CURVE`              | `auto`            | Multisite | nein     | **SSL-ECDH-Kurven:** Durch `:` getrennte Liste von ECDH-Kurven (TLS-Gruppen) oder `auto` fuer intelligente Auswahl (PQC mit OpenSSL 3.5+). |
| `SSL_SESSION_CACHE_SIZE`      | `10m`             | Multisite | nein     | Größe des SSL-Sitzungscaches (z.B. `10m`, `512k`). Auf `off` oder `none` setzen zum Deaktivieren. |

!!! tip "SSL Labs Test"
    Testen Sie Ihre Konfiguration über [Qualys SSL Labs](https://www.ssllabs.com/ssltest/). Eine gut eingestellte BunkerWeb-Konfiguration erreicht in der Regel A+.

!!! warning "Veraltete Protokolle"
    SSLv3, TLSv1.0 und TLSv1.1 sind standardmäßig deaktiviert (bekannte Schwachstellen). Aktivieren Sie diese nur bei Bedarf für ältere Clients.

### Post-Quanten-Schlüsselaustausch

Mit dem Standardwert `SSL_ECDH_CURVE=auto` bietet BunkerWeb die Hybridgruppe `X25519MLKEM768` (X25519 plus ML-KEM-768) vor den klassischen Gruppen an, sofern das OpenSSL, das die Konfiguration erzeugt, sie akzeptiert. Ein hybrider Austausch behält den Schutz von X25519 und fügt einen Post-Quanten-Anteil hinzu, sodass aufgezeichneter Datenverkehr auch gegen einen künftigen Quantencomputer geschützt bleibt. Er wird nur über TLS 1.3 und nur mit Clients ausgehandelt, die ihn anbieten; alle anderen Clients weichen auf eine klassische Gruppe aus.

So wählt `auto` aus:

- Beim Erzeugen der Konfiguration fragt BunkerWeb das lokale OpenSSL mit demselben Aufruf, den NGINX für `ssl_ecdh_curve` verwendet, welche der Gruppen `X25519MLKEM768`, `X25519`, `prime256v1`, `secp384r1`, `secp521r1` und `X448` es akzeptiert, und schreibt die akzeptierten Gruppen in dieser Reihenfolge. Ein FIPS-OpenSSL, das X25519 und X448 ablehnt, liefert nur die NIST-Gruppen.
- Wird keine Gruppe akzeptiert, wird `prime256v1:secp384r1` geschrieben und eine Warnung protokolliert.
- Jeder andere Wert als `auto` wird unverändert geschrieben.

Die Prüfung läuft auf dem Host, der die Konfiguration erzeugt (der Scheduler), nicht auf dem Host, der den Datenverkehr ausliefert, und der erzeugte Wert geht an alle Instanzen. In den Docker-Images läuft beides mit OpenSSL 3.5. Bei den Linux-Paketen kann ein Scheduler auf einer neueren Distribution eine Gruppe erzeugen, die eine Instanz auf einer älteren Distribution nicht kennt; NGINX lehnt die Konfiguration dann ab. Halten Sie Scheduler und Instanzen auf derselben OpenSSL-Generation oder setzen Sie `SSL_ECDH_CURVE` selbst.

| Ziel | OpenSSL | `X25519MLKEM768` von `auto` angeboten |
| --- | --- | --- |
| BunkerWeb-, Scheduler- und All-in-One-Images (Debian-13-Basis) | 3.5.x | Ja |
| Debian 13 | 3.5.x | Ja |
| Debian 12 | 3.0.x | Nein |
| Ubuntu 26.04 | 3.5.x | Ja |
| Ubuntu 24.04 | 3.0.x | Nein |
| Ubuntu 22.04 | 3.0.x | Nein |
| Fedora 44 | 3.5.x | Ja |
| RHEL 10 | 3.5.x | Ja |
| RHEL 9 | 3.5.x | Prüfen |
| RHEL 8 | 1.1.1 | Nein |

RHEL 9 liefert seit 9.7 OpenSSL 3.5, aber Red Hat hält die Hybridgruppen in der systemweiten Crypto-Policy optional (`update-crypto-policies --set DEFAULT:PQ`). Prüfen Sie die ausgehandelte Gruppe wie unten gezeigt. Linux-Pakete verwenden das OpenSSL des Hosts.

!!! warning "Ein fester Wert entfernt die Hybridgruppe"
    Ein Wert wie `SSL_ECDH_CURVE=X25519:prime256v1:secp384r1`, wie er in Härtungsleitfäden üblich ist, wird unverändert geschrieben, daher wird `X25519MLKEM768` nicht mehr angeboten. Um eine eigene Liste festzulegen und die Hybridgruppe zu behalten, beginnen Sie sie mit `X25519MLKEM768`, und zwar nur auf Hosts, deren OpenSSL sie akzeptiert.

Um zu prüfen, was ein Server aushandelt, führen Sie dies auf einem Rechner mit OpenSSL 3.5 oder neuer aus. Die Zeile `Negotiated TLS1.3 group: X25519MLKEM768` bestätigt den hybriden Austausch:

```bash
openssl s_client -connect example.com:443 -tls1_3 -groups X25519MLKEM768 </dev/null 2>&1 | grep 'Negotiated TLS1.3 group'
```

### Beispiele

=== "Moderne Sicherheit (Standard)"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Maximale Sicherheit"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.3"
    SSL_CIPHERS_LEVEL: "modern"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

=== "Legacy-Kompatibilität"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_LEVEL: "old"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "no"
    ```

=== "Benutzerdefinierte Suiten"

    ```yaml
    LISTEN_HTTPS: "yes"
    SSL_PROTOCOLS: "TLSv1.2 TLSv1.3"
    SSL_CIPHERS_CUSTOM: "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305"
    AUTO_REDIRECT_HTTP_TO_HTTPS: "yes"
    ```

## Templates

STREAM-Unterstützung :white_check_mark:

Das Templates-Plugin installiert wiederverwendbare Dienstvorlagen — ein Bündel aus Settings, benutzerdefinierten Konfigurationen und Standardwerten, das sich in einem Schritt auf einen Dienst anwenden lässt. Vorlagen werden mit BunkerWeb ausgeliefert, stammen aus dem Community-Katalog, oder lassen sich über die Web-UI und die API exportieren und importieren; das einzige Setting dieses Plugins lädt Vorlagen beim Start direkt von einer URL herunter.

Die Vorlage `low` setzt `CROSS_ORIGIN_EMBEDDER_POLICY` auf `unsafe-none`, um ursprungsübergreifende Ressourcen ohne ausdrückliche Zustimmung zu erlauben.

### Konfigurationseinstellungen

| Setting                  | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                                                                                                                                                                                       |
| ------------------------- | -------- | ------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `EXTERNAL_TEMPLATE_URLS`  |          | global  | Nein     | Leerzeichengetrennte Liste von Dienstvorlagen-URLs zum Herunterladen und Installieren. Jede URL ist eine Vorlage: ein `bunkerweb-template/1`-JSON-Paket, oder eine `.zip`/`.tar.gz`-Datei mit `<id>/template.json` und ihren Konfigurationen. Nur `https://` und `file:///` werden akzeptiert, höchstens 1 MiB pro URL. `#sha256=<digest>` an eine URL anhängen, um ihren Inhalt zu pinnen. Eine Vorlage, deren URL entfernt wird, wird gelöscht, außer ein Dienst nutzt sie noch. |

## UI

STREAM-Unterstützung :x:

Integrate easily the BunkerWeb UI.

|Einstellung|Standardwert| Kontext |Mehrfach|                Beschreibung                |
|-----------|------------|---------|--------|--------------------------------------------|
|`USE_UI`   |`no`        |multisite|nein    |Use UI                                      |
|`UI_HOST`  |            |global   |nein    |Address of the web UI used for initial setup|

## UI Single Sign-On <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#ui-single-sign-on-pro).

STREAM-Unterstützung :x:

Enable SSO authentication for the BunkerWeb web interface by reading headers set by upstream authentication proxies (Authentik, Authelia, Keycloak, Traefik Forward Auth, etc.)

| Einstellung                       | Standardwert        | Kontext | Mehrfach | Beschreibung                                                                                                                                |
| --------------------------------- | ------------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `USE_UI_SSO`                      | `no`                | global  | nein     | Enable or disable UI Single Sign-On authentication for the web interface                                                                    |
| `UI_SSO_PROVIDER`                 | `custom`            | global  | nein     | Select your SSO provider to auto-configure headers and group parsing. Use 'Custom' for manual header configuration.                         |
| `UI_SSO_HEADER_USERNAME`          | `X-User`            | global  | nein     | HTTP header containing the authenticated username                                                                                           |
| `UI_SSO_HEADER_EMAIL`             | `X-Email`           | global  | nein     | HTTP header containing the user's email address                                                                                             |
| `UI_SSO_HEADER_GROUPS`            | `X-Groups`          | global  | nein     | HTTP header containing the user's groups (comma or space separated)                                                                         |
| `UI_SSO_HEADER_NAME`              | `X-Name`            | global  | nein     | HTTP header containing the user's display name                                                                                              |
| `UI_SSO_TRUSTED_IPS`              | `127.0.0.1,::1`     | global  | nein     | Comma-separated list of trusted IP addresses or CIDR ranges that are allowed to send SSO headers                                            |
| `UI_SSO_AUTO_CREATE_USERS`        | `yes`               | global  | nein     | Automatically create new users when they authenticate via SSO for the first time                                                            |
| `UI_SSO_DEFAULT_ROLE`             | `reader`            | global  | nein     | Default role assigned to new SSO users when no group mapping matches                                                                        |
| `UI_SSO_GROUP_ADMIN`              |                     | global  | nein     | Group name that grants admin role (highest priority)                                                                                        |
| `UI_SSO_GROUP_WRITER`             |                     | global  | nein     | Group name that grants writer role                                                                                                          |
| `UI_SSO_GROUP_READER`             |                     | global  | nein     | Group name that grants reader role                                                                                                          |
| `UI_SSO_FALLBACK_TO_LOGIN`        | `yes`               | global  | nein     | Allow users to fall back to normal login when SSO headers are not present                                                                   |
| `UI_SSO_UPDATE_USER_ON_LOGIN`     | `yes`               | global  | nein     | Update user information (email) from SSO headers on each login                                                                              |
| `UI_SSO_SYNC_ROLES`               | `no`                | global  | nein     | Synchronize user roles from SSO group mappings on each login when the groups header is present and at least one group mapping is configured |
| `UI_SSO_SYNC_ROLES_PROTECT_ADMIN` | `yes`               | global  | nein     | Prevent SSO role sync from downgrading users who currently have the admin role                                                              |
| `UI_SSO_ACCOUNT_LINKING`          | `username_or_email` | global  | nein     | How to match incoming SSO users to local accounts                                                                                           |
| `UI_SSO_LOGOUT_REDIRECT_URL`      |                     | global  | nein     | URL to redirect users to after logout (e.g., SSO provider logout endpoint)                                                                  |

## User Manager <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


<p align='center'><iframe style='display: block;' width='560' height='315' data-src='https://www.youtube-nocookie.com/embed/EIohiUf9Fg4' title='User Manager' frameborder='0' allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture' allowfullscreen></iframe></p>

Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#user-manager-pro).

STREAM-Unterstützung :x:

Add the possibility to manage users on the web interface

| Einstellung         | Standardwert | Kontext | Mehrfach | Beschreibung                                    |
| ------------------- | ------------ | ------- | -------- | ----------------------------------------------- |
| `USERS_REQUIRE_2FA` | `no`         | global  | nein     | Require two-factor authentication for all users |

## Whitelist

STREAM-Unterstützung :warning:

Das Whitelist-Plugin ermöglicht es Ihnen, eine Liste vertrauenswürdiger IP-Adressen zu definieren, die andere Sicherheitsfilter umgehen.
Um stattdessen unerwünschte Clients zu blockieren, lesen Sie das [Blacklist-Plugin](#blacklist).

Das Whitelist-Plugin bietet einen umfassenden Ansatz, um den Zugriff auf Ihre Website basierend auf verschiedenen Client-Attributen explizit zu erlauben. Diese Funktion bietet einen Sicherheitsmechanismus: Besuchern, die bestimmte Kriterien erfüllen, wird sofortiger Zugriff gewährt, während alle anderen reguläre Sicherheitsprüfungen durchlaufen müssen.

**So funktioniert es:**

1.  Sie definieren Kriterien für Besucher, die auf die "Whitelist" gesetzt werden sollen (_IP-Adressen, Netzwerke, rDNS, ASN, User-Agent oder URI-Muster_).
2.  Wenn ein Besucher versucht, auf Ihre Website zuzugreifen, prüft BunkerWeb, ob er einem dieser Whitelist-Kriterien entspricht.
3.  Wenn ein Besucher einer Whitelist-Regel entspricht (und keiner Ignorier-Regel), wird ihm der Zugriff auf Ihre Website gewährt und er **umgeht alle anderen Sicherheitsprüfungen**. [mTLS](#mutual-tls) verlangt weiterhin das Client-Zertifikat. Ein Besucher auf der Whitelist wird bei HTTP nicht von den [Verbindungslimits](#limit) gezählt; TCP/UDP-Dienste zählen ihn weiterhin, und ein nur per Reverse DNS erkannter Besucher wird bei seiner ersten Anfrage gezählt (bei jeder Anfrage bei einer zusammengesetzten Regel mit einem `rdns:`-Term). Die Größenlimits für den Anfragekörper (`MAX_CLIENT_SIZE`) gelten für alle.
4.  Wenn ein Besucher keinem Whitelist-Kriterium entspricht, durchläuft er wie gewohnt alle normalen Sicherheitsprüfungen.
5.  Whitelists können in regelmäßigen Abständen automatisch aus externen Quellen aktualisiert werden.

### Wie man es benutzt

Führen Sie die folgenden Schritte aus, um die Whitelist-Funktion zu konfigurieren und zu verwenden:

1.  **Aktivieren Sie die Funktion:** Die Whitelist-Funktion ist standardmäßig deaktiviert. Setzen Sie die Einstellung `USE_WHITELIST` auf `yes`, um sie zu aktivieren.
2.  **Erlaubnisregeln konfigurieren:** Definieren Sie, welche IPs, Netzwerke, rDNS-Muster, ASNs, User-Agents oder URIs auf die Whitelist gesetzt werden sollen.
3.  **Ignorierregeln einrichten:** Geben Sie alle Ausnahmen an, die die Whitelist-Prüfungen umgehen sollen.
4.  **Externe Quellen hinzufügen:** Konfigurieren Sie URLs zum automatischen Herunterladen und Aktualisieren von Whitelist-Daten.
5.  **Zugriff überwachen:** Überprüfen Sie die [Web-Benutzeroberfläche](web-ui.md), um zu sehen, welchen Besuchern der Zugriff gewährt oder verweigert wird.

!!! info "Stream-Modus"
    Im Stream-Modus werden nur IP-, rDNS- und ASN-Prüfungen durchgeführt.

!!! info "rDNS und die erste Anfrage"
    Ein rDNS-Treffer wird erst in der Access-Phase angewendet, daher kann bei leerem Whitelist-Cache (nach einem Reload, nach einer ohne Reload übernommenen Änderung oder nach Ablauf eines Eintrags) die erste Anfrage eines per rDNS auf die Whitelist gesetzten Clients noch von ModSecurity blockiert werden.

### Konfigurationseinstellungen

**Allgemein**

| Einstellung     | Standard | Kontext   | Mehrfach | Beschreibung                                                                         |
| --------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------ |
| `USE_WHITELIST` | `no`     | multisite | nein     | **Whitelist aktivieren:** Auf `yes` setzen, um die Whitelist-Funktion zu aktivieren. |
| `WHITELIST_URLS_REFRESH_INTERVAL` | `1h` | multisite | nein | **URL-Aktualisierungsintervall:** Mindestalter des Caches vor einem erneuten Download. Akzeptiert Sekunden ohne Einheit oder Zeitsuffixe (`ms`, `s`, `m`, `h`, `d`, `w`, `M`, `y`). |

=== "IP-Adresse"
    **Was dies bewirkt:** Setzt Besucher basierend auf ihrer IP-Adresse oder ihrem Netzwerk auf die Whitelist. Diese Besucher umgehen alle Sicherheitsprüfungen.

    | Einstellung                | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                              |
    | -------------------------- | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_IP`             |          | multisite | nein     | **IP-Whitelist:** Liste von IP-Adressen oder Netzwerken (CIDR-Notation), die erlaubt werden sollen, getrennt durch Leerzeichen.                           |
    | `WHITELIST_IGNORE_IP`      |          | multisite | nein     | **IP-Ignorierliste:** Liste von IP-Adressen oder Netzwerken, die IP-Whitelist-Prüfungen umgehen sollen.                                                   |
    | `WHITELIST_IP_URLS`        |          | multisite | nein     | **IP-Whitelist-URLs:** Liste von URLs, die IP-Adressen oder Netzwerke enthalten, die auf die Whitelist gesetzt werden sollen, getrennt durch Leerzeichen. |
    | `WHITELIST_IGNORE_IP_URLS` |          | multisite | nein     | **IP-Ignorierlisten-URLs:** Liste von URLs, die IP-Adressen oder Netzwerke enthalten, die ignoriert werden sollen.                                        |
    !!! info "Listenformate"
        URL-Listen können einen Eintrag pro Zeile enthalten (Zeilen, die mit `#` oder `;` beginnen, sind Kommentare; von jeder Zeile wird nur das erste Wort gelesen), CSV, ein JSON-Dokument oder JSON Lines. In IP-Listen trennen Kommas ebenfalls Felder, und JSON-Listen behalten jede Zeichenfolge bei, die eine IP-Adresse oder ein Netzwerk darstellt. Fügen Sie ein Fragment hinzu, um nur einen Teil einer JSON-Liste zu behalten: `#key` behält die Werte unter `key`, `#key=value` behält Objekte, bei denen `key` gleich `value` ist oder `value` enthält, und `&` verbindet die Bedingungen. Beispiel: `https://ip-ranges.amazonaws.com/ip-ranges.json#service=CLOUDFRONT`. Eine URL mit Fragment behält nur die ausgewählten Einträge; ist die Liste kein JSON, bleibt sie leer.


=== "Reverse DNS"
    **Was dies bewirkt:** Setzt Besucher basierend auf ihrem Domainnamen (in umgekehrter Reihenfolge) auf die Whitelist. Dies ist nützlich, um Besuchern von bestimmten Organisationen oder Netzwerken den Zugriff nach ihrer Domain zu ermöglichen.

    | Einstellung                  | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                         |
    | ---------------------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_RDNS`             |          | multisite | nein     | **rDNS-Whitelist:** Liste von Reverse-DNS-Suffixen, die erlaubt werden sollen, getrennt durch Leerzeichen.                                           |
    | `WHITELIST_RDNS_GLOBAL`      | `yes`    | multisite | nein     | **Nur globales rDNS:** Führt rDNS-Whitelist-Prüfungen nur für globale IP-Adressen durch, wenn auf `yes` gesetzt.                                     |
    | `WHITELIST_IGNORE_RDNS`      |          | multisite | nein     | **rDNS-Ignorierliste:** Liste von Reverse-DNS-Suffixen, die rDNS-Whitelist-Prüfungen umgehen sollen.                                                 |
    | `WHITELIST_RDNS_URLS`        |          | multisite | nein     | **rDNS-Whitelist-URLs:** Liste von URLs, die Reverse-DNS-Suffixe enthalten, die auf die Whitelist gesetzt werden sollen, getrennt durch Leerzeichen. |
    | `WHITELIST_IGNORE_RDNS_URLS` |          | multisite | nein     | **rDNS-Ignorierlisten-URLs:** Liste von URLs, die Reverse-DNS-Suffixe enthalten, die ignoriert werden sollen.                                        |

=== "ASN"
    **Was dies bewirkt:** Setzt Besucher von bestimmten Netzwerkanbietern mithilfe von Autonomen Systemnummern auf die Whitelist. ASNs identifizieren, zu welchem Anbieter oder welcher Organisation eine IP gehört.

    | Einstellung                 | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                         |
    | --------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------ |
    | `WHITELIST_ASN`             |          | multisite | nein     | **ASN-Whitelist:** Liste von Autonomen Systemnummern, die erlaubt werden sollen, getrennt durch Leerzeichen.                         |
    | `WHITELIST_IGNORE_ASN`      |          | multisite | nein     | **ASN-Ignorierliste:** Liste von ASNs, die ASN-Whitelist-Prüfungen umgehen sollen.                                                   |
    | `WHITELIST_ASN_URLS`        |          | multisite | nein     | **ASN-Whitelist-URLs:** Liste von URLs, die ASNs enthalten, die auf die Whitelist gesetzt werden sollen, getrennt durch Leerzeichen. |
    | `WHITELIST_IGNORE_ASN_URLS` |          | multisite | nein     | **ASN-Ignorierlisten-URLs:** Liste von URLs, die ASNs enthalten, die ignoriert werden sollen.                                        |

=== "User-Agent"
    **Was dies bewirkt:** Setzt Besucher basierend darauf auf die Whitelist, welchen Browser oder welches Tool sie angeben zu verwenden. Dies ist effektiv, um den Zugriff auf bestimmte bekannte Tools oder Dienste zu ermöglichen.

    | Einstellung                        | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                 |
    | ---------------------------------- | -------- | --------- | -------- | ---------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_USER_AGENT`             |          | multisite | nein     | **User-Agent-Whitelist:** Liste von User-Agent-Mustern (PCRE-Regex), die erlaubt werden sollen, getrennt durch Leerzeichen.  |
    | `WHITELIST_IGNORE_USER_AGENT`      |          | multisite | nein     | **User-Agent-Ignorierliste:** Liste von User-Agent-Mustern, die User-Agent-Whitelist-Prüfungen umgehen sollen.               |
    | `WHITELIST_USER_AGENT_URLS`        |          | multisite | nein     | **User-Agent-Whitelist-URLs:** Liste von URLs, die User-Agent-Muster enthalten, die auf die Whitelist gesetzt werden sollen. |
    | `WHITELIST_IGNORE_USER_AGENT_URLS` |          | multisite | nein     | **User-Agent-Ignorierlisten-URLs:** Liste von URLs, die User-Agent-Muster enthalten, die ignoriert werden sollen.            |

=== "URI"
    **Was dies bewirkt:** Setzt Anfragen an bestimmte URLs auf Ihrer Website auf die Whitelist. Dies ist hilfreich, um den Zugriff auf bestimmte Endpunkte unabhängig von anderen Faktoren zu ermöglichen.

    | Einstellung                 | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                               |
    | --------------------------- | -------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
    | `WHITELIST_URI`             |          | multisite | nein     | **URI-Whitelist:** Liste von URI-Mustern (PCRE-Regex), die erlaubt werden sollen, getrennt durch Leerzeichen.                              |
    | `WHITELIST_IGNORE_URI`      |          | multisite | nein     | **URI-Ignorierliste:** Liste von URI-Mustern, die URI-Whitelist-Prüfungen umgehen sollen.                                                  |
    | `WHITELIST_URI_URLS`        |          | multisite | nein     | **URI-Whitelist-URLs:** Liste von URLs, die URI-Muster enthalten, die auf die Whitelist gesetzt werden sollen, getrennt durch Leerzeichen. |
    | `WHITELIST_IGNORE_URI_URLS` |          | multisite | nein     | **URI-Ignorierlisten-URLs:** Liste von URLs, die URI-Muster enthalten, die ignoriert werden sollen.                                        |

=== "Zusammengesetzte Regeln (AND)"
    **Funktion:** Mehrere Kriterien müssen *gleichzeitig* zutreffen. Die flachen Listen sind mit
    OR verknüpft: Schon ein Treffer genügt. Eine Regel ist ein AND: Nur Besucher, auf die alle
    Terme zutreffen, werden auf die Whitelist gesetzt. Dadurch umgehen Besucher alle späteren Sicherheitsprüfungen; mehrere Bedingungen grenzen diese weitreichende Ausnahme ein.

    | Einstellung | Standard | Kontext | Mehrfach | Beschreibung |
    | ----------- | -------- | ------- | -------- | ------------ |
    | `WHITELIST_RULE` | | multisite | ja | **Whitelist-Regel:** Mit ` AND ` verknüpfte Terme; alle müssen zutreffen. |

    Eine Regel besteht aus Termen, getrennt durch das wörtliche ` AND `: Großbuchstaben mit
    genau einem Leerzeichen auf jeder Seite. Jeder Term muss zutreffen:

    ```
    <rule> := <term> ( " AND " <term> )*
    <term> := [ "NOT " ] <kind> ":" <value>
    <kind> := ip | country | asn | rdns | ua | uri
    ```

    `user_agent` ist ein Alias für `ua`. `<value>` kann ein Ressourcengruppen-Token wie `@office`
    sein, das anhand des Termtyps aufgelöst wird. Verwenden Sie die üblichen numerischen Suffixe:
    `WHITELIST_RULE_1`, `WHITELIST_RULE_2` und so weiter.

    ```yaml
    USE_WHITELIST: "yes"
    # Monitoring-Probe nur aus dem Monitoring-Netz
    WHITELIST_RULE_1: "ip:10.20.0.0/16 AND ua:^HealthCheck/"
    # Büronetz außer der ASN des Gäste-VLANs
    WHITELIST_RULE_2: "ip:@office AND NOT asn:64500"
    ```

    !!! warning "OR zwischen Regeln, AND innerhalb einer Regel"
        **Regeln sind mit OR verknüpft**, untereinander und mit den flachen Listen: Ein Besucher,
        auf den `WHITELIST_IP` oder eine einzelne Regel zutrifft, wird auf die Whitelist gesetzt.
        **Terme innerhalb einer Regel sind mit AND verknüpft**: Die Regel trifft nur zu, wenn
        alle ihre Terme zutreffen. Zwei Kriterien als zwei Regeln ergeben OR; dieselben Kriterien
        als zwei Terme einer Regel ergeben AND.

    !!! info "Grenzen"
        * Kann die Anfrage die benötigte Information nicht liefern, ist ein Term **unbekannt**.
          Eine Regel mit unbekanntem Term trifft nie zu, auch nicht durch `NOT`. Im Stream-Modus
          sind `ua:` und `uri:` immer unbekannt, `ua:` auch bei fehlendem `User-Agent`-Header.
          Fehlgeschlagene Abfragen (fehlende GeoIP-Datenbank, Resolver-Fehler) sind ebenfalls
          unbekannt. Eine private Client-IP ist dagegen **nicht** unbekannt: Sie hat definitiv
          keine ASN und gehört zum Land `local`; `NOT asn:…` kann daher berechtigt zutreffen.
        * Eine Regel mit `ua:` oder `uri:` kann im Stream-Dienst folglich nie treffen. Sie wird
          nicht abgelehnt, weil dieselbe Dienstkonfiguration auch HTTP bedienen kann; beim Laden
          erscheint jedoch eine Warnung mit ihrem Namen. Sie bleibt nicht unbemerkt wirkungslos.
        * Regeln ausschließlich aus `NOT`-Termen sind gültig, treffen jedoch auf fast jede Anfrage
          zu. Auch dafür wird eine Warnung ausgegeben.
        * Es gibt keine Escape-Syntax. Wegen des Trenners ` AND ` darf ein `ua:`- oder `uri:`-Regex
          kein „ and “ in beliebiger Groß-/Kleinschreibung enthalten. Solche Regeln werden beim
          Speichern abgelehnt.
        * Ein `rdns:`-Term wird wie `WHITELIST_RDNS` vorwärtsbestätigt: Der passende PTR-Hostname
          wird zurück aufgelöst; nur wenn er zur Client-IP führt, ist der Term wahr.

    !!! warning "Ein Regeltreffer überspringt spätere Prüfungen — ModSecurity bleibt aktiv"
        Ein Whitelist-Regeltreffer überspringt wie ein Listentreffer jede **spätere** Prüfung
        von BunkerWeb. Er deaktiviert ModSecurity **nicht**.

        ModSecurity erfährt über `is_whitelisted` von der Whitelist; seine Phase-1-Regel
        `ctl:ruleEngine=Off` liest diese Variable. Sie wird in der Phase `set` vor ModSecurity
        ausschließlich aus dem **Cache** je Besucher befüllt. Diese Phase wertet selbst nichts
        aus, weil sie nicht unterbrechen darf und `rdns:` eine Auflösung benötigt. Ein flacher
        Listentreffer füllt den Cache und erreicht ModSecurity ab der zweiten Anfrage.
        Regelurteile werden dagegen nie gecacht, nur die Wahrheit jedes Terms im eigenen
        Namensraum. Für eine **nur** per Regel erlaubte Anfrage laufen ModSecurity und OWASP
        CRS deshalb bei jeder Anfrage vollständig.

        Meist ist dies erwünscht: Eine eng gefasste Regel lässt Verkehr durch und erhält die WAF.
        Benötigen Sie das Verhalten einer flachen Liste, verwenden Sie eine flache Liste.

=== "Header"
    **Was dies bewirkt:** Setzt Anfragen mit einem bestimmten Request-Header auf die Whitelist, geprüft über den Namen und optional über eine PCRE-Regex auf den Wert. Nützlich für eine vertrauenswürdige Sonde oder ein Gateway, das ein gemeinsames Geheimnis senden kann.

    | Einstellung              | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                             |
    | ------------------------ | -------- | --------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WHITELIST_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, auf die Whitelist zu setzen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`. |
    | `WHITELIST_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                      |

    !!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
        Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts. Sie hebt außerdem keine bestehende Sperre auf: eine gesperrte IP wird abgewiesen, bevor die Whitelist läuft.

!!! info "Unterstützung von URL-Formaten"
    Alle `*_URLS`-Einstellungen unterstützen HTTP/HTTPS-URLs sowie lokale Dateipfade mit dem Präfix `file:///`. Die Basisauthentifizierung wird im Format `http://user:pass@url` unterstützt.

!!! tip "Regelmäßige Aktualisierungen"
    Der Job läuft stündlich. `WHITELIST_URLS_REFRESH_INTERVAL` legt das Mindestalter einer zwischengespeicherten URL vor einem erneuten Download fest (Standard: `1h`). Verwenden Sie `24h` für Anbieter, die höchstens einen Download pro Tag erlauben, oder `0` für einen Download bei jedem Joblauf. Bei frischen Caches oder fehlgeschlagenen Downloads bleiben die letzten gültigen Einträge erhalten. Innerhalb dieses Plugins teilen sich Dienste die URL-Caches: Das kürzeste Intervall kann einen Download auslösen. Verwenden Sie daher für eine URL mit Anbieterlimit bei allen Diensten dasselbe Intervall.

!!! warning "Sicherheitsumgehung"
    Auf der Whitelist stehende Besucher **umgehen vollständig alle anderen Sicherheitsprüfungen** in BunkerWeb, einschließlich WAF-Regeln, Ratenbegrenzung, Erkennung bösartiger Bots und aller anderen Sicherheitsmechanismen. Verwenden Sie die Whitelist nur für vertrauenswürdige Quellen, bei denen Sie absolut sicher sind.

### Beispielkonfigurationen

=== "Grundlegender Organisationszugriff"

    Eine einfache Konfiguration, die die IP-Adressen des Unternehmensbüros auf die Whitelist setzt:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP: "192.168.1.0/24 10.0.0.0/8 203.0.113.42"
    ```

=== "Erweiterte Konfiguration"

    Eine umfassendere Konfiguration mit mehreren Whitelist-Kriterien:

    ```yaml
    USE_WHITELIST: "yes"

    # Unternehmens- und vertrauenswürdige Partner-Assets
    WHITELIST_IP: "192.168.1.0/24 203.0.113.0/24"
    WHITELIST_RDNS: ".company.com .partner-company.org"
    WHITELIST_ASN: "12345 67890"  # ASNs von Unternehmen und Partnern
    WHITELIST_USER_AGENT: "(?:\b)CompanyBot(?:\b) (?:\b)PartnerCrawler(?:\b)"

    # Externe vertrauenswürdige Quellen
    WHITELIST_IP_URLS: "https://example.com/trusted-networks.txt"
    WHITELIST_USER_AGENT_URLS: "https://example.com/trusted-crawlers.txt"
    ```

=== "Verwendung lokaler Dateien"

    Konfiguration mit lokalen Dateien für Whitelists:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_IP_URLS: "file:///path/to/ip-whitelist.txt"
    WHITELIST_RDNS_URLS: "file:///path/to/rdns-whitelist.txt"
    WHITELIST_ASN_URLS: "file:///path/to/asn-whitelist.txt"
    WHITELIST_USER_AGENT_URLS: "file:///path/to/user-agent-whitelist.txt"
    WHITELIST_URI_URLS: "file:///path/to/uri-whitelist.txt"
    ```

=== "API-Zugriffsmuster"

    Eine Konfiguration, die sich darauf konzentriert, den Zugriff nur auf bestimmte API-Endpunkte zu ermöglichen:

    ```yaml
    USE_WHITELIST: "yes"
    WHITELIST_URI: "^/api/v1/public/ ^/api/v1/status"
    WHITELIST_IP: "192.168.1.0/24"  # Internes Netzwerk für alle Endpunkte
    ```

=== "Bekannte Crawler"

    Eine Konfiguration, die gängige Suchmaschinen- und Social-Media-Crawler auf die Whitelist setzt:

    ```yaml
    USE_WHITELIST: "yes"

    # Verifizierung mit Reverse DNS für zusätzliche Sicherheit
    WHITELIST_RDNS: ".googlebot.com .search.msn.com .crawl.yahoo.net .yandex.com .baidu.com .facebook.com"
    WHITELIST_RDNS_GLOBAL: "yes"  # Nur globale IPs prüfen
    ```

    Diese Konfiguration ermöglicht es legitimen Crawlern, Ihre Website zu indizieren, ohne Ratenbegrenzungen oder anderen Sicherheitsmaßnahmen unterworfen zu sein, die sie blockieren könnten. Die rDNS-Prüfungen helfen zu überprüfen, ob die Crawler tatsächlich von den von ihnen angegebenen Unternehmen stammen.

### Arbeiten mit lokalen Listendateien

Die `*_URLS`-Einstellungen der Whitelist-, Greylist- und Blacklist-Plugins verwenden denselben Downloader. Wenn Sie eine `file:///`-URL angeben:

- Der Pfad wird innerhalb des **Scheduler**-Containers aufgelöst (bei Docker-Bereitstellungen in der Regel `bunkerweb-scheduler`). Binden Sie die Dateien dort ein und stellen Sie sicher, dass der Scheduler-Benutzer Lesezugriff hat.
- Jede Datei ist eine UTF-8-codierte Textdatei mit einem Eintrag pro Zeile. Leere Zeilen werden ignoriert und Kommentarzeilen müssen mit `#` oder `;` beginnen. `//`-Kommentare werden nicht unterstützt.
- Erwartete Werte je Listentyp:
  - **IP-Listen** akzeptieren IPv4/IPv6-Adressen oder CIDR-Netzwerke (z. B. `192.0.2.10` oder `2001:db8::/48`).
  - **rDNS-Listen** erwarten ein Suffix ohne Leerzeichen (z. B. `.search.msn.com`). Werte werden automatisch in Kleinbuchstaben umgewandelt.
  - **ASN-Listen** können nur die Nummer (`32934`) oder die mit `AS` vorangestellte Nummer (`AS15169`) enthalten.
  - **User-Agent-Listen** werden als PCRE-Muster behandelt und die vollständige Zeile bleibt erhalten (einschließlich Leerzeichen). Schreiben Sie Kommentare in eine eigene Zeile, damit sie nicht als Muster interpretiert werden.
  - **URI-Listen** müssen mit `/` beginnen und dürfen PCRE-Tokens wie `^` oder `$` verwenden.

Beispieldateien im erwarteten Format:

```text
# /etc/bunkerweb/lists/ip-whitelist.txt
192.0.2.10
198.51.100.0/24

# /etc/bunkerweb/lists/ua-whitelist.txt
(?:^|\s)FriendlyScanner(?:\s|$)
TrustedMonitor/\d+\.\d+
```

## Wildcard <img src='../../assets/img/pro-icon.svg' alt='crown pro icon' height='24px' width='24px' style='transform : translateY(3px);'> (PRO)


Eine ausführlichere Anleitung finden Sie in der Dokumentation zur [erweiterten Nutzung](advanced.md#wildcard-pro).

STREAM-Unterstützung :x:

Adds wildcard server_name support (*.domain) for services, and serves the matching certificate to all sub-domains.

| Einstellung    | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                                      |
| -------------- | ------------ | --------- | -------- | ------------------------------------------------------------------------------------------------- |
| `USE_WILDCARD` | `no`         | multisite | nein     | Enable wildcard server_name for this service (adds *.domain for the first domain in SERVER_NAME). |
