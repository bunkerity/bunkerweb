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

- Globale Phasen: `PLUGINS_ORDER_INIT`, `PLUGINS_ORDER_INIT_WORKER`, `PLUGINS_ORDER_INIT_WORKERS`, `PLUGINS_ORDER_SSL_CLIENT_HELLO`, `PLUGINS_ORDER_TIMER`.
- Seitenspezifische Phasen: `PLUGINS_ORDER_SET`, `PLUGINS_ORDER_ACCESS`, `PLUGINS_ORDER_SSL_CERTIFICATE`, `PLUGINS_ORDER_HEADER`, `PLUGINS_ORDER_LOG`, `PLUGINS_ORDER_PREREAD`, `PLUGINS_ORDER_LOG_STREAM`, `PLUGINS_ORDER_LOG_DEFAULT`.
- Semantik: aufgelistete Plugins laufen zuerst in der Phase; alle übrigen laufen danach in ihrer normalen Reihenfolge. IDs nur mit Leerzeichen trennen.

| Einstellung                      | Standard                                                                                                                                                 | Kontext   | Mehrfach | Beschreibung                                                                                          |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------- |
| `PLUGINS_ORDER_INIT`             | `sessions whitelist blacklist greylist bunkernet limit authbasic securitytxt robotstxt crowdsec dnsbl headers customcert letsencrypt selfsigned`         | global    | Nein     | Plugins, die in der Phase `init` zuerst in der angegebenen Reihenfolge ausgeführt werden.             |
| `PLUGINS_ORDER_INIT_WORKER`      | `redis bunkernet dnsbl`                                                                                                                                  | global    | Nein     | Plugins, die in der Phase `init_worker` zuerst in der angegebenen Reihenfolge ausgeführt werden.      |
| `PLUGINS_ORDER_SET`              | `sessions whitelist letsencrypt customcert selfsigned ui`                                                                                                | multisite | Nein     | Plugins, die in der Phase `set` zuerst in der angegebenen Reihenfolge ausgeführt werden.              |
| `PLUGINS_ORDER_ACCESS`           | `ssl mtls whitelist letsencrypt blacklist greylist country dnsbl bunkernet crowdsec reversescan limit authbasic misc cors securitytxt robotstxt antibot` | multisite | Nein     | Plugins, die in der Phase `access` zuerst in der angegebenen Reihenfolge ausgeführt werden.           |
| `PLUGINS_ORDER_SSL_CLIENT_HELLO` |                                                                                                                                                          | global    | Nein     | Plugins, die in der Phase `ssl_client_hello` zuerst in der angegebenen Reihenfolge ausgeführt werden. |
| `PLUGINS_ORDER_SSL_CERTIFICATE`  | `customcert letsencrypt selfsigned`                                                                                                                      | multisite | Nein     | Plugins, die in der Phase `ssl_certificate` zuerst in der angegebenen Reihenfolge ausgeführt werden.  |
| `PLUGINS_ORDER_HEADER`           | `headers cors antibot misc`                                                                                                                              | multisite | Nein     | Plugins, die in der Phase `header` zuerst in der angegebenen Reihenfolge ausgeführt werden.           |
| `PLUGINS_ORDER_LOG`              | `badbehavior bunkernet errors metrics`                                                                                                                   | multisite | Nein     | Plugins, die in der Phase `log` zuerst in der angegebenen Reihenfolge ausgeführt werden.              |
| `PLUGINS_ORDER_PREREAD`          | `whitelist blacklist greylist country dnsbl reversescan`                                                                                                 | multisite | Nein     | Plugins, die in der Phase `preread` zuerst in der angegebenen Reihenfolge ausgeführt werden.          |
| `PLUGINS_ORDER_LOG_STREAM`       | `badbehavior bunkernet`                                                                                                                                  | multisite | Nein     | Plugins, die in der Phase `log_stream` zuerst in der angegebenen Reihenfolge ausgeführt werden.       |
| `PLUGINS_ORDER_LOG_DEFAULT`      | `badbehavior bunkernet misc metrics`                                                                                                                     | multisite | Nein     | Plugins, die in der Phase `log_default` zuerst in der angegebenen Reihenfolge ausgeführt werden.      |
| `PLUGINS_ORDER_TIMER`            | `metrics badbehavior sessions`                                                                                                                           | global    | Nein     | Plugins, die in der Phase `timer` zuerst in der angegebenen Reihenfolge ausgeführt werden.            |
| `PLUGINS_ORDER_INIT_WORKERS`     |                                                                                                                                                          | global    | Nein     | Plugins, die in der Phase `init_workers` zuerst in der angegebenen Reihenfolge ausgeführt werden.     |

### Sicherheitsmodi {#security-modes}

Die Einstellung `SECURITY_MODE` bestimmt, wie BunkerWeb erkannte Bedrohungen behandelt. Diese flexible Funktion ermöglicht es Ihnen, je nach Ihren spezifischen Bedürfnissen zwischen der Überwachung oder dem aktiven Blockieren verdächtiger Aktivitäten zu wählen:

- **`detect`**: Protokolliert potenzielle Bedrohungen, ohne den Zugriff zu blockieren. Dieser Modus ist nützlich, um Falsch-Positive auf sichere und unterbrechungsfreie Weise zu identifizieren und zu analysieren.
- **`block`** (Standard): Blockiert aktiv erkannte Bedrohungen und protokolliert Vorfälle, um unbefugten Zugriff zu verhindern und Ihre Anwendung zu schützen.

Das Umschalten in den `detect`-Modus kann Ihnen helfen, potenzielle Falsch-Positive zu identifizieren und zu beheben, ohne legitime Clients zu stören. Sobald diese Probleme behoben sind, können Sie für vollen Schutz getrost in den `block`-Modus zurückwechseln.

### Sperren beim TLS-Handshake verwerfen {#bans-tls-drop}

Ein gesperrter Client schließt normalerweise den TLS-Handshake ab und erhält dann die Sperrseite (403). `BANS_TLS_DROP_REASONS` listet die Sperrgründe auf, für die BunkerWeb die Verbindung stattdessen gleich zu Beginn des Handshakes schließt, noch vor jeder Zertifikats- oder Schlüsselaustauscharbeit. Der Client sieht einen TLS-Fehler, keine Seite. Das spart CPU, wenn gesperrte Adressen sich immer wieder verbinden.

Der Wert ist eine durch Leerzeichen getrennte Liste von Gründen aus `crowdsec`, `bad_behavior`, `manual`, `ui` und `api`. Der Standardwert ist leer, wodurch jede Sperre die 403-Seite behält. Wir empfehlen `crowdsec`.

- Nur der Grund der tatsächlich geltenden Sperre zählt. Hat eine IP eine `manual`-Sperre und eine CrowdSec-Sperre, verwirft die alleinige Angabe von `crowdsec` nichts, und der Client erhält die 403-Seite.
- Das Verwerfen entfällt, und die 403-Seite bleibt, wenn `USE_REAL_IP` auf `yes` steht mit einer headerbasierten Quelle oder wenn `USE_PROXY_PROTOCOL` auf `yes` steht, ohne dass `USE_REAL_IP` auf `yes` und `REAL_IP_HEADER` auf `proxy_protocol` gesetzt sind, da die Client-Adresse zu diesem Zeitpunkt nicht bekannt ist. Sind alle drei gesetzt, verwendet das Verwerfen die Adresse aus dem PROXY-Protokoll, wenn der verbundene Peer in `REAL_IP_FROM` steht, sonst die Adresse des Peers. Es entfällt auch für IPs, die eine lokale Whitelist zulässt.
- Bei aktiviertem Redis wird ein Handshake erst verworfen, nachdem eine Anfrage der gesperrten IP die reguläre Sperrprüfung durchlaufen hat; die erste Anfrage erhält also weiterhin die 403-Seite.
- Steht `SECURITY_MODE` auf `detect`, wird der Handshake fortgesetzt und eine Warnung protokolliert.
- HTTP/3-Verbindungen (QUIC) werden nie verworfen. Sie erhalten die 403-Seite.
- Jedes Verwerfen wird pro Grund in den Metriken gezählt.
- Der Zustand dieser Funktion und der CrowdSec-Sperren liegt in der Shared-Memory-Zone `bans_meta`. Sie ist immer mit 10 MiB deklariert, ihr Speicher wird aber erst belegt, wenn `BANS_TLS_DROP_REASONS` oder `CROWDSEC_BAN_REFRESH` gesetzt ist.

### Konfigurationseinstellungen

=== "Kerneinstellungen"

    | Einstellung           | Standard          | Kontext   | Mehrfach | Beschreibung                                                                                                                  |
    | --------------------- | ----------------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------- |
    | `SERVER_NAME`         | `www.example.com` | multisite | Nein     | **Primäre Domain:** Der Hauptdomainname (oder die IP-Adresse) für diese Website. Im Multisite-Modus erforderlich.             |
    | `BUNKERWEB_INSTANCES` | `127.0.0.1`       | global    | Nein     | **BunkerWeb-Instanzen:** Liste der BunkerWeb-Instanzen, durch Leerzeichen getrennt.                                           |
    | `MULTISITE`           | `no`              | global    | Nein     | **Mehrere Websites:** Auf `yes` setzen, um das Hosten mehrerer Websites mit unterschiedlichen Konfigurationen zu ermöglichen. |
    | `SECURITY_MODE`       | `block`           | multisite | Nein     | **Sicherheitsstufe:** Steuert die Stufe der Sicherheitsdurchsetzung. Optionen: `detect` oder `block`.                         |
    | `BANS_TLS_DROP_REASONS` | | multisite | Nein | **Beim TLS verworfene Sperren:** Sperrgründe (`crowdsec`, `bad_behavior`, `manual`, `ui`, `api`, durch Leerzeichen getrennt), deren gesperrte IPs beim TLS-Handshake verworfen werden, statt die 403-Seite zu erhalten. Entfällt bei headerbasierter echter IP und hinter dem PROXY-Protokoll, außer `REAL_IP_HEADER` steht auf `proxy_protocol`. Gilt nie für HTTP/3. |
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

    | Einstellung              | Standard     | Kontext   | Mehrfach | Beschreibung                                                                                                                                  |
    | ------------------------ | ------------ | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
    | `HTTP_PORT`              | `8080`       | global    | Ja       | **HTTP-Port:** Portnummer für HTTP-Verkehr. Leer lassen, um HTTP-Listening zu deaktivieren.                                                   |
    | `HTTPS_PORT`             | `8443`       | global    | Ja       | **HTTPS-Port:** Portnummer für HTTPS-Verkehr. Leer lassen, um HTTPS-Listening zu deaktivieren.                                                |
    | `USE_IPV6`               | `no`         | global    | Nein     | **IPv6-Unterstützung:** IPv6-Konnektivität aktivieren.                                                                                        |
    | `DNS_RESOLVERS`          | `127.0.0.11` | global    | Nein     | **DNS-Resolver:** DNS-Adressen der zu verwendenden Resolver.                                                                                  |
    | `DNS_FAILURE_CACHE_TIME` | `60`         | global    | Nein     | **Cache-Dauer für DNS-Fehler:** Sekunden, für die eine fehlgeschlagene DNS-Abfrage gemerkt wird, bevor sie erneut gesendet wird (1 bis 3600). |
    | `CLIENT_BODY_TIMEOUT`    | `10s`        | multisite | Nein     | **Client-Body-Timeout:** Timeout zum Lesen des Request-Bodys vom Client.                                                                      |
    | `CLIENT_HEADER_TIMEOUT`  | `10s`        | multisite | Nein     | **Client-Header-Timeout:** Timeout zum Lesen der Request-Header vom Client.                                                                   |
    | `KEEPALIVE_TIMEOUT`      | `15s`        | global    | Nein     | **Keepalive-Timeout:** Timeout für Keepalive-Clientverbindungen.                                                                              |
    | `SEND_TIMEOUT`           | `10s`        | global    | Nein     | **Sende-Timeout:** Timeout für das Übertragen einer Antwort an den Client.                                                                    |

    Setzen Sie `CLIENT_HEADER_TIMEOUT` und `CLIENT_BODY_TIMEOUT` pro Dienst für lang laufende gRPC-Streams (zum Beispiel `netbird.example.com_CLIENT_HEADER_TIMEOUT=1d`). Halten Sie den globalen Wert von `CLIENT_HEADER_TIMEOUT` kurz: Er begrenzt auch TLS-Handshakes auf dem Standardserver und wie lange unvollständige Handshakes alte Worker nach einem Reload am Leben halten können. Vorhandene Direktiven `client_header_timeout` oder `client_body_timeout` in benutzerdefinierten `server-http`-Konfigurationen funktionieren weiterhin, wenn der Dienst den globalen Wert erbt. Entfernen Sie die passende benutzerdefinierte Direktive, wenn Sie einen abweichenden Timeout pro Dienst setzen, um doppelte Direktiven zu vermeiden.

    Eine fehlgeschlagene DNS-Abfrage (Timeout, SERVFAIL, REFUSED) wird `DNS_FAILURE_CACHE_TIME` Sekunden lang gemerkt, sodass ein Ausfall des Resolvers nicht mehr bei jeder Anfrage Reverse-DNS- und DNSBL-Abfragen auslöst. Ein gemerkter Fehler wird nie wie ein fehlender Eintrag behandelt.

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
    | `WORKER_SHUTDOWN_TIMEOUT` | `30s`    | global  | Nein     | **Worker-Shutdown-Timeout:** Zeitlimit für das ordnungsgemäße Herunterfahren der Worker-Prozesse. Alte Worker werden nach diesem Zeitlimit bei einem Reload erzwungen beendet. |

=== "Speichereinstellungen"

    | Einstellung                       | Standard | Kontext | Mehrfach | Beschreibung                                                                                                                                               |
    | --------------------------------- | -------- | ------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `WORKERLOCK_MEMORY_SIZE`          | `48k`    | global  | Nein     | **Workerlock-Speichergröße:** Größe des lua_shared_dict für Initialisierungs-Worker (z. B. `8192`, `48k`, `16m`).                                          |
    | `INTERNALSTORE_MEMORY_SIZE`       | `64m`    | global  | Nein     | Für den internen Speicher reservierter Arbeitsspeicher.                                                                                                    |
    | `DATASTORE_MEMORY_SIZE`           | `64m`    | global  | Nein     | **Datastore-Speichergröße:** Größe des internen Datastores (z. B. `8192`, `64k`, `64m`).                                                                   |
    | `DATASTORE_LRU_SIZE`              | `10k`    | global  | Nein     | **Datastore-LRU-Größe:** Anzahl der Slots im geteilten per-Worker-Datastore-LRU. Akzeptiert eine Ganzzahl oder `k`/`m`-Kurzform (z. B. `1k`, `10k`, `1m`). |
    | `CACHESTORE_MEMORY_SIZE`          | `64m`    | global  | Nein     | **Cachestore-Speichergröße:** Größe des internen Cachestores (z. B. `8192`, `64k`, `64m`).                                                                 |
    | `CACHESTORE_IPC_MEMORY_SIZE`      | `16m`    | global  | Nein     | **Cachestore-IPC-Speichergröße:** Größe des internen Cachestores (ipc) (z. B. `8192`, `16k`, `16m`).                                                       |
    | `CACHESTORE_MISS_MEMORY_SIZE`     | `16m`    | global  | Nein     | **Cachestore-Miss-Speichergröße:** Größe des internen Cachestores (miss) (z. B. `8192`, `16k`, `16m`).                                                     |
    | `CACHESTORE_LOCKS_MEMORY_SIZE`    | `16m`    | global  | Nein     | **Cachestore-Locks-Speichergröße:** Größe des internen Cachestores (locks) (z. B. `8192`, `16k`, `16m`).                                                   |
    | `SESSIONS_REVOCATION_MEMORY_SIZE` | `16m`    | global  | Nein     | **Sitzungswiderruf-Speichergröße:** Größe des Speichers für widerrufene Cookie-Sitzungskennungen (z. B. `8192`, `16k`, `16m`).                             |

=== "Protokollierungseinstellungen"

    | Einstellung        | Standard                                                                                                                             | Kontext | Mehrfach | Beschreibung                                                                                                                                                              |
    | ------------------ | ------------------------------------------------------------------------------------------------------------------------------------ | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `LOG_FORMAT`       | `$host $remote_addr - $request_id $bw_log_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"` | global  | Ja       | **Protokollformat:** Das Format, das für Zugriffsprotokolle verwendet werden soll.                                                                                        |
    | `ACCESS_LOG`       | `/var/log/bunkerweb/access.log`                                                                                                      | global  | Ja       | **Pfad Zugriff-Log:** Datei, `syslog:server=Adresse[:Port][,Parameter=Wert]` oder Shared-Memory `memory:Name:Größe`; setze `off`, um die Protokollierung zu deaktivieren. |
    | `ERROR_LOG`        | `/var/log/bunkerweb/error.log`                                                                                                       | global  | Ja       | **Pfad Fehler-Log:** Datei, `stderr`, `syslog:server=Adresse[:Port][,Parameter=Wert]` oder `memory:Größe`.                                                                |
    | `LOG_LEVEL`        | `notice`                                                                                                                             | global  | Ja       | **Protokollstufe:** Ausführlichkeitsstufe für Fehlerprotokolle. Optionen: `debug`, `info`, `notice`, `warn`, `error`, `crit`, `alert`, `emerg`.                           |
    | `TIMERS_LOG_LEVEL` | `debug`                                                                                                                              | global  | Nein     | **Timer-Protokollstufe:** Protokollstufe für Timer. Optionen: `debug`, `info`, `notice`, `warn`, `err`, `crit`, `alert`, `emerg`.                                         |

    !!! tip "Bewährte Praktiken bei der Protokollierung"

    - Verwenden Sie für Produktionsumgebungen die Protokollstufen `notice`, `warn` oder `error`, um das Protokollvolumen zu minimieren.
    - Setzen Sie zur Fehlersuche vorübergehend die Protokollstufe auf `debug`, um detailliertere Informationen zu erhalten.

=== "Integrationseinstellungen"

    | Einstellung              | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                          |
    | ------------------------ | -------- | --------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
    | `AUTOCONF_MODE`          | `no`     | global    | Nein     | **Autoconf-Modus:** Autoconf-Docker-Integration aktivieren.                                                                                                           |
    | `SWARM_MODE`             | `no`     | global    | Nein     | **Swarm-Modus:** Docker-Swarm-Integration aktivieren.                                                                                                                 |
    | `KUBERNETES_MODE`        | `no`     | global    | Nein     | **Kubernetes-Modus:** Kubernetes-Integration aktivieren.                                                                                                              |
    | `USE_TEMPLATE`           |          | multisite | Nein     | **Vorlage verwenden:** Konfigurationsvorlage, die die Standardwerte bestimmter Einstellungen überschreibt; ein am Dienst gesetzter Wert überschreibt die Vorlage.                                                            |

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
