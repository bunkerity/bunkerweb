# Konzepte

## Architektur

<figure markdown>
  ![Übersicht](assets/img/concepts.svg){ align=center, width="600" }
</figure>

Innerhalb Ihrer Infrastruktur agiert BunkerWeb als Reverse-Proxy vor Ihren Webdiensten. Die typische Architektur beinhaltet den Zugriff auf BunkerWeb aus dem Internet, das dann Anfragen an den entsprechenden Anwendungsdienst in einem sicheren Netzwerk weiterleitet.

Die Verwendung von BunkerWeb auf diese Weise (klassische Reverse-Proxy-Architektur) mit TLS-Offloading und zentralisierten Sicherheitsrichtlinien verbessert die Leistung durch Reduzierung des Verschlüsselungsaufwands auf den Backend-Servern und gewährleistet gleichzeitig eine konsistente Zugriffskontrolle, Bedrohungsabwehr und Einhaltung von Vorschriften für alle Dienste.

Eine Bereitstellung besteht aus fünf Komponenten sowie ihrer gemeinsamen Datenbank:

| Komponente | Aufgabe |
| ---------- | ------- |
| **BunkerWeb** (`bunkerweb`) | Die NGINX-Instanz terminiert TLS und bedient den Datenverkehr. Pro Knoten gibt es eine Instanz; sie verwaltet keine eigene Konfiguration, sondern erhält sie vom Scheduler. |
| **Scheduler** (`bw-scheduler`) | Verwaltet Einstellungen und benutzerdefinierte Konfigurationen, generiert die Konfiguration, überträgt sie an die Instanzen und bestimmt, *wann* jeder Job läuft. Er versendet den Job über die API, statt ihn selbst auszuführen. |
| **API** (`bw-api`) | Die Control Plane: Web-UI und Automatisierungen lesen und schreiben über sie; die UI greift nie selbst auf die Datenbank zu. `bwcli` kann über `BWCLI_API_URL` auf sie zeigen. Auch Jobs laufen über sie: Der Scheduler nutzt `POST /jobs/dispatch`, sodass ein API-Ausfall sämtliche Hintergrundjobs stoppt. |
| **Worker** (`bw-worker`) | Führt die vom Scheduler versendeten Jobs aus — Zertifikatserneuerung, Sperrlisten-Downloads, Backups — und schreibt Ergebnisse in die Datenbank zurück. |
| **Job-Broker** (`bw-jobs-broker`) | Eine dedizierte Redis-/Valkey-Instanz überträgt Aufträge zwischen Scheduler und Worker. Sie ist vom optionalen Datastore `USE_REDIS` getrennt: Ein Broker darf nie Schlüssel verdrängen, ein Datastore ist üblicherweise begrenzt und darf dies. `maxmemory-policy` gilt pro Server. Das All-In-One-Image betreibt seinen dedizierten Broker auf dem Container-Loopback-Port `6380`, neben dem unabhängig konfigurierten WAF-Redis. |

Worker und Job-Broker sind neu in 1.7. Die API gab es bereits in 1.6, dort war sie jedoch optional
und in keinem Referenzstack enthalten; in 1.7 verwendet sie jeder Stack. Hinzu kommen die optionale
Web-UI (`bw-ui`) und der Controller `bw-autoconf` der Integrationen
[autoconf](integrations.md#docker-autoconf), [Kubernetes](integrations.md#kubernetes) und
[Swarm](integrations.md#swarm).

## Integrationen

Das erste Konzept ist die Integration von BunkerWeb in die Zielumgebung. Wir bevorzugen das Wort "Integration" anstelle von "Installation", da eines der Ziele von BunkerWeb darin besteht, sich nahtlos in bestehende Umgebungen zu integrieren.

Die folgenden Integrationen werden offiziell unterstützt:

- [Docker](integrations.md#docker)
- [Linux](integrations.md#linux)
- [Docker Autoconf](integrations.md#docker-autoconf)
- [Kubernetes](integrations.md#kubernetes)
- [Swarm](integrations.md#swarm)

Wenn Sie der Meinung sind, dass eine neue Integration unterstützt werden sollte, zögern Sie nicht, ein [neues Issue](https://github.com/bunkerity/bunkerweb/issues) im GitHub-Repository zu eröffnen.

!!! info "Weiterführende Informationen"

    Die technischen Details aller BunkerWeb-Integrationen sind im [Integrations-Abschnitt](integrations.md) der Dokumentation verfügbar.

## Einstellungen

!!! tip "BunkerWeb PRO Einstellungen"
    Einige Plugins sind der **PRO-Version** vorbehalten. Starten Sie eine 30-tägige kostenlose Testversion von BunkerWeb PRO im [BunkerWeb Panel](https://panel.bunkerweb.io/store/bunkerweb-pro?language=german&utm_campaign=self&utm_source=doc): Bestellen Sie einen Tarif und lassen Sie beim Bestellabschluss **Free 30 Days Trial** als Zahlungsmethode ausgewählt ([Schritt-für-Schritt-Anleitung](index.md#pro-version)).

Sobald BunkerWeb in Ihre Umgebung integriert ist, müssen Sie es konfigurieren, um Ihre Webanwendungen bereitzustellen und zu schützen.

Die Konfiguration von BunkerWeb erfolgt über sogenannte "Einstellungen" oder "Variablen". Jede Einstellung wird durch einen Namen wie `AUTO_LETS_ENCRYPT` oder `USE_ANTIBOT` identifiziert. Sie können diesen Einstellungen Werte zuweisen, um BunkerWeb zu konfigurieren.

Hier ist ein Dummy-Beispiel für eine BunkerWeb-Konfiguration:

```conf
SERVER_NAME=www.example.com
AUTO_LETS_ENCRYPT=yes
USE_ANTIBOT=captcha
REFERRER_POLICY=no-referrer
USE_MODSECURITY=no
USE_GZIP=yes
USE_BROTLI=no
```

Bitte beachten Sie, dass bei Verwendung der Web-Benutzeroberfläche die Einstellungsnamen zusätzlich zu einem "menschenfreundlichen" Label angezeigt werden:

<figure markdown>
  ![Übersicht](assets/img/settings-ui1.png){ align=center, width="800" }
  <figcaption>Einstellungsname in der Web-UI</figcaption>
</figure>

Sie können auch die Suchleiste verwenden und direkt einen Einstellungsnamen angeben:

<figure markdown>
  ![Übersicht](assets/img/settings-ui2.png){ align=center, width="600" }
  <figcaption>Einstellungssuche in der Web-UI</figcaption>
</figure>

!!! info "Weiterführende Informationen"

    Die vollständige Liste der verfügbaren Einstellungen mit Beschreibungen und möglichen Werten ist im [Feature-Abschnitt](features.md) der Dokumentation verfügbar.

### Übernahme einer Änderung {#applying-a-change}

Wenn Sie eine Änderung speichern, sendet BunkerWeb die neue Konfiguration an jede Instanz und bittet sie, diese ohne Neuladen von NGINX zu übernehmen: Die Verbindungen der Clients bleiben offen. Eine Instanz, die die Änderung so nicht übernehmen kann, lädt in derselben Anfrage stattdessen neu. Dasselbe geschieht nach einem Job, der Dateien geändert hat, etwa dem Download einer Liste.

| Ohne Neuladen übernommen | Lädt NGINX neu |
| --- | --- |
| Einstellungen eines Plugins, das dies unterstützt, wenn sie keine erzeugte NGINX-Datei ändern, etwa die IP-Listen der Plugins blacklist und whitelist | Eine Einstellung, die in die NGINX-Konfiguration geschrieben wird |
| Neu heruntergeladene Dateien eines Plugins, das dies unterstützt | Ein hinzugefügter, entfernter oder umbenannter Dienst |
| Die Einstellungen von `modsecurity`, `SECURITY_MODE` und die benutzerdefinierten Konfigurationen `modsec`, `modsec-crs`, `crs-plugins-before`, `crs-plugins-after` ([Grenzen](features.md#modsecurity)) | Andere hinzugefügte, geänderte oder entfernte benutzerdefinierte Konfigurationen und Plugins sowie jede andere geänderte Datei |
| | Eine Einstellung eines Plugins, das dies nicht unterstützt, also auch externer und PRO-Plugins, sofern sie es nicht deklarieren |
| | Ein Neuladen, das Sie über die Weboberfläche oder die API anfordern |

Plugin für Plugin, für die mit BunkerWeb ausgelieferten Plugins. Eine Einstellung, die in eine erzeugte NGINX-Datei geschrieben wird, löst in jedem Fall ein Neuladen aus.

| Plugins | Änderung ihrer Einstellungen | Neue heruntergeladene oder erzeugte Dateien |
| --- | --- | --- |
| `blacklist`, `bunkernet`, `certificates`, `customcert`, `dnsbl`, `greylist`, `letsencrypt`, `robotstxt`, `selfsigned`, `whitelist`, `workflows` | Kein Neuladen | Kein Neuladen |
| `antibot`, `authbasic`, `badbehavior`, `clientcache`, `cors`, `country`, `errors`, `headers`, `limit`, `misc`, `mtls`, `redirect`, `reversescan`, `securitytxt`, `ssl`, `ui` | Kein Neuladen | Neuladen |
| `reverseproxy`, `grpc` | Kein Neuladen, außer bei den Einstellungen für vertrauenswürdiges Zertifikat, Client-Zertifikat, Client-Schlüssel und CRL | Neuladen |
| `metrics` | Kein Neuladen, außer bei `MAX_LRU_HISTORY`, `METRICS_COLLECT_TIMINGS`, `METRICS_SAVE_TO_REDIS` und `METRICS_REDIS_TTL` | Neuladen |
| `sessions` | Kein Neuladen, außer bei `SESSIONS_SECRET`, `SESSIONS_NAME`, `SESSIONS_IDLING_TIMEOUT`, `SESSIONS_ROLLING_TIMEOUT` und `SESSIONS_ABSOLUTE_TIMEOUT` | Neuladen |
| `backup`, `db`, `geoip`, `pro`, `templates` | Kein Neuladen | Neuladen |
| `modsecurity` | Kein Neuladen, außer bei `USE_MODSECURITY` und `USE_MODSECURITY_GLOBAL_CRS` | Kein Neuladen |
| `brotli`, `crowdsec`, `gzip`, `inject`, `php`, `realip`, `redis` | Neuladen | Neuladen |

Allgemeine Einstellungen lösen ein Neuladen aus, außer einigen wenigen, die pro Anfrage oder nur von Jobs und der Steuerungsebene gelesen werden, etwa `DNS_FAILURE_CACHE_TIME` oder `BUNKERWEB_INSTANCES`.

PRO-Plugins übernehmen Änderungen ohne Neuladen, wenn sie es deklarieren: `openidc`, `saml`, `ldap`, `ui_sso`, `acme`, `wildcard`, `antiddos`, `custom_pages`, `maintenance`, `monitoring`, `openapi_validator` und `prometheus_exporter` tun dies. `loadbalancer` lädt bei Änderungen an Upstreams und Health Checks neu, und `cache` lädt neu.

Das Worker-Log nennt jede Instanz, die die Änderung übernommen (`applied the change without a reload`) oder neu geladen hat (`reloaded:`), und das Log der Instanz nennt den Grund eines Neuladens (`reloading, settings not applied without it`). Eine Instanz einer älteren Version lädt immer neu.

Damit jede Änderung wieder ein Neuladen auslöst, setzen Sie `HOT_APPLY=no` beim Worker: im Container `bw-worker`, im All-in-One-Container oder unter Linux in `/etc/bunkerweb/worker.env`.

## Multisite-Modus {#multisite-mode}

Das Verständnis des Multisite-Modus ist bei der Nutzung von BunkerWeb unerlässlich. Da unser Hauptaugenmerk auf dem Schutz von Webanwendungen liegt, ist unsere Lösung eng mit dem Konzept der "virtuellen Hosts" oder "vhosts" verbunden (weitere Informationen [hier](https://en.wikipedia.org/wiki/Virtual_hosting)). Diese virtuellen Hosts ermöglichen die Bereitstellung mehrerer Webanwendungen von einer einzigen Instanz oder einem Cluster aus.

Standardmäßig ist der Multisite-Modus in BunkerWeb deaktiviert. Das bedeutet, dass nur eine Webanwendung bereitgestellt wird und alle Einstellungen darauf angewendet werden. Diese Einrichtung ist ideal, wenn Sie eine einzelne Anwendung zu schützen haben, da Sie sich nicht um Multisite-Konfigurationen kümmern müssen.

Wenn der Multisite-Modus jedoch aktiviert ist, kann BunkerWeb mehrere Webanwendungen bereitstellen und schützen. Jede Webanwendung wird durch einen eindeutigen Servernamen identifiziert und hat ihre eigenen Einstellungen. Dieser Modus ist vorteilhaft, wenn Sie mehrere Anwendungen zu sichern haben und eine einzige Instanz (oder einen Cluster) von BunkerWeb verwenden möchten.

Die Aktivierung des Multisite-Modus wird durch die Einstellung `MULTISITE` gesteuert, die auf `yes` gesetzt werden kann, um ihn zu aktivieren, oder auf `no`, um ihn deaktiviert zu lassen (Standardwert).

Jede Einstellung in BunkerWeb hat einen spezifischen Kontext, der bestimmt, wo sie angewendet werden kann. Wenn der Kontext auf "global" gesetzt ist, kann die Einstellung nicht pro Server oder Site angewendet werden, sondern wird auf die gesamte Konfiguration als Ganzes angewendet. Wenn der Kontext andererseits "multisite" ist, kann die Einstellung global und pro Server angewendet werden. Um eine Multisite-Einstellung für einen bestimmten Server zu definieren, fügen Sie einfach den Servernamen als Präfix zum Einstellungsnamen hinzu. Zum Beispiel sind `app1.example.com_AUTO_LETS_ENCRYPT` oder `app2.example.com_USE_ANTIBOT` Beispiele für Einstellungsnamen mit Servernamenpräfixen. Wenn eine Multisite-Einstellung global ohne Serverpräfix definiert ist, erben alle Server diese Einstellung. Einzelne Server können die Einstellung jedoch immer noch überschreiben, wenn dieselbe Einstellung mit einem Servernamenpräfix definiert ist.

Das Verständnis der Feinheiten des Multisite-Modus und der zugehörigen Einstellungen ermöglicht es Ihnen, das Verhalten von BunkerWeb an Ihre spezifischen Anforderungen anzupassen und einen optimalen Schutz für Ihre Webanwendungen zu gewährleisten.

Hier ist ein Dummy-Beispiel für eine Multisite-BunkerWeb-Konfiguration:

```conf
MULTISITE=yes
SERVER_NAME=app1.example.com app2.example.com app3.example.com
AUTO_LETS_ENCRYPT=yes
USE_GZIP=yes
USE_BROTLI=yes
app1.example.com_USE_ANTIBOT=javascript
app1.example.com_USE_MODSECURITY=no
app2.example.com_USE_ANTIBOT=cookie
app2.example.com_WHITELIST_COUNTRY=FR
app3.example.com_USE_BAD_BEHAVIOR=no
```

Bitte beachten Sie, dass der Multisite-Modus bei Verwendung der Web-Benutzeroberfläche implizit ist. Sie haben die Möglichkeit, Konfigurationen direkt auf Ihre Dienste anzuwenden oder globale Einstellungen festzulegen, die auf alle Ihre Dienste angewendet werden (Sie können immer noch Ausnahmen direkt auf bestimmte Dienste anwenden):

<figure markdown>
  ![Übersicht](assets/img/ui-multisite.png){ align=center, width="600" }
  <figcaption>Anwenden einer Einstellung auf alle Dienste über die Web-UI</figcaption>
</figure>

!!! info "Der reservierte Dienst `default-server`"

    Neben den von Ihnen erstellten Diensten führt der Multisite-Modus immer einen reservierten Dienst namens `default-server`. Er beantwortet Anfragen, die zu **keinem** konfigurierten Dienst passen — einen unbekannten Hostnamen, eine direkte IP-Adresse oder einen `Host`, den niemand bereitstellt — und wird als Dienst angezeigt, sodass sein Zertifikat, seine TLS-Einstellungen, Antwort-Header und Fehlerseiten wie bei jedem anderen Dienst konfiguriert werden können. In der Web-UI ist er oben in der Dienstliste fixiert; er kann weder erstellt, umbenannt, als Entwurf angelegt noch gelöscht werden und wird nie auf das PRO-Dienstkontingent angerechnet. Siehe [Configuring the Default Server](features.md#miscellaneous).

!!! info "Weiterführende Informationen"

    Konkrete Beispiele für den Multisite-Modus finden Sie in den [fortgeschrittenen Nutzungen](advanced.md) der Dokumentation und im [Beispiele](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples)-Verzeichnis des Repositorys.

## Benutzerdefinierte Konfigurationen {#custom-configurations}

Um einzigartige Herausforderungen zu bewältigen und spezifische Anwendungsfälle zu bedienen, bietet BunkerWeb die Flexibilität von benutzerdefinierten Konfigurationen. Während die bereitgestellten Einstellungen und [externen Plugins](plugins.md) eine breite Palette von Szenarien abdecken, kann es Situationen geben, die zusätzliche Anpassungen erfordern.

BunkerWeb basiert auf dem renommierten NGINX-Webserver, der ein leistungsstarkes Konfigurationssystem bietet. Das bedeutet, dass Sie die Konfigurationsmöglichkeiten von NGINX nutzen können, um Ihre spezifischen Anforderungen zu erfüllen. Benutzerdefinierte NGINX-Konfigurationen können in verschiedenen [Kontexten](https://docs.nginx.com/nginx/admin-guide/basic-functionality/managing-configuration-files/#contexts) wie HTTP oder Server eingebunden werden, sodass Sie das Verhalten von BunkerWeb entsprechend Ihren Anforderungen feinabstimmen können. Ob Sie globale Einstellungen anpassen oder Konfigurationen auf bestimmte Serverblöcke anwenden müssen, BunkerWeb ermöglicht es Ihnen, sein Verhalten zu optimieren, um es perfekt auf Ihren Anwendungsfall abzustimmen.

Ein weiterer integraler Bestandteil von BunkerWeb ist die ModSecurity Web Application Firewall. Mit benutzerdefinierten Konfigurationen haben Sie die Flexibilität, auf Fehlalarme zu reagieren oder benutzerdefinierte Regeln hinzuzufügen, um den von ModSecurity bereitgestellten Schutz weiter zu verbessern. Diese benutzerdefinierten Konfigurationen ermöglichen es Ihnen, das Verhalten der Firewall feinabzustimmen und sicherzustellen, dass es den spezifischen Anforderungen Ihrer Webanwendungen entspricht.

Durch die Nutzung benutzerdefinierter Konfigurationen erschließen Sie eine Welt von Möglichkeiten, um das Verhalten und die Sicherheitsmaßnahmen von BunkerWeb genau auf Ihre Bedürfnisse abzustimmen. Ob es sich um die Anpassung von NGINX-Konfigurationen oder die Feinabstimmung von ModSecurity handelt, BunkerWeb bietet die Flexibilität, um Ihre einzigartigen Herausforderungen effektiv zu meistern.

Die Verwaltung benutzerdefinierter Konfigurationen über die Web-Benutzeroberfläche erfolgt über das Menü **Konfigurationen**:

<figure markdown>
  ![Übersicht](assets/img/configs-ui.png){ align=center, width="800" }
  <figcaption>Benutzerdefinierte Konfigurationen über die Web-UI verwalten</figcaption>
</figure>

!!! info "Weiterführende Informationen"

    Konkrete Beispiele für benutzerdefinierte Konfigurationen finden Sie in den [fortgeschrittenen Nutzungen](advanced.md#custom-configurations) der Dokumentation und im [Beispiele](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/examples)-Verzeichnis des Repositorys.

## Datenbank

BunkerWeb speichert seine aktuelle Konfiguration sicher in einer Backend-Datenbank, die wesentliche Daten für einen reibungslosen Betrieb enthält. Die folgenden Informationen werden in der Datenbank gespeichert:

-   **Einstellungen für alle Dienste**: Die Datenbank enthält die definierten Einstellungen für alle von BunkerWeb bereitgestellten Dienste. Dadurch wird sichergestellt, dass Ihre Konfigurationen und Präferenzen erhalten bleiben und leicht zugänglich sind.

-   **Benutzerdefinierte Konfigurationen**: Alle von Ihnen erstellten benutzerdefinierten Konfigurationen werden ebenfalls in der Backend-Datenbank gespeichert. Dies umfasst personalisierte Einstellungen und Änderungen, die auf Ihre spezifischen Anforderungen zugeschnitten sind.

-   **BunkerWeb-Instanzen**: Informationen über BunkerWeb-Instanzen, einschließlich ihrer Einrichtung und relevanter Details, werden in der Datenbank gespeichert. Dies ermöglicht eine einfache Verwaltung und Überwachung mehrerer Instanzen, falls zutreffend.

-   **Metadaten zur Job-Ausführung**: Die Datenbank speichert Metadaten im Zusammenhang mit der Ausführung verschiedener Jobs in BunkerWeb. Dies umfasst Informationen zu geplanten Aufgaben, Wartungsprozessen und anderen automatisierten Aktivitäten.

-   **Gecachte Dateien**: BunkerWeb verwendet Caching-Mechanismen für eine verbesserte Leistung. Die Datenbank enthält gecachte Dateien, die ein effizientes Abrufen und Bereitstellen häufig aufgerufener Ressourcen gewährleisten.

Im Hintergrund speichert BunkerWeb bei jeder Bearbeitung einer Einstellung oder Hinzufügung einer neuen Konfiguration die Änderungen automatisch in der Datenbank und gewährleistet so Datenpersistenz und -konsistenz. BunkerWeb unterstützt mehrere Backend-Datenbankoptionen, darunter SQLite, MariaDB, MySQL und PostgreSQL.

!!! tip
    Wenn Sie die Weboberfläche für die tägliche Administration nutzen, empfehlen wir den Wechsel zu einer externen Datenbank-Engine (PostgreSQL oder MySQL/MariaDB) anstatt bei SQLite zu bleiben. Externe Engines verarbeiten gleichzeitige Anfragen und langfristiges Datenwachstum deutlich robuster, insbesondere in Mehrbenutzer-Umgebungen.

Die Konfiguration der Datenbank ist einfach über die Einstellung `DATABASE_URI` möglich, die den angegebenen Formaten für jede unterstützte Datenbank folgt:

!!! warning
    Bei Verwendung der Docker-Integration müssen Sie die Umgebungsvariable `DATABASE_URI` in allen BunkerWeb-Containern (außer dem BunkerWeb-Container selbst) festlegen, um sicherzustellen, dass alle Komponenten auf die Datenbank zugreifen können. Dies ist entscheidend für die Aufrechterhaltung der Integrität und Funktionalität des Systems.

    Stellen Sie in allen Fällen sicher, dass `DATABASE_URI` vor dem Start von BunkerWeb festgelegt ist, da es für den ordnungsgemäßen Betrieb erforderlich ist.

-   **SQLite**: `sqlite:///var/lib/bunkerweb/db.sqlite3`
-   **MariaDB**: `mariadb+pymysql://bunkerweb:changeme@bw-db:3306/db`
-   **MySQL**: `mysql+pymysql://bunkerweb:changeme@bw-db:3306/db`
-   **PostgreSQL**: `postgresql://bunkerweb:changeme@bw-db:5432/db`

Durch Angabe des entsprechenden Datenbank-URI in der Konfiguration können Sie BunkerWeb nahtlos in Ihr bevorzugtes Datenbank-Backend integrieren und so eine effiziente und zuverlässige Speicherung Ihrer Konfigurationsdaten gewährleisten.

### Datenbank-Kompatibilitätsmatrix

| Integration      | PostgreSQL                               | MariaDB              | MySQL                | SQLite        |
| :--------------- | :--------------------------------------- | :------------------- | :------------------- | :------------ |
| **Docker**       | ✅ `v18` und früher (64-Bit-Images; 32-Bit: `v17`) | ✅ `v11` und früher   | ✅ `v9` und früher    | ✅ Unterstützt |
| **Kubernetes**   | ✅ `v18` und früher (64-Bit-Images; 32-Bit: `v17`)                       | ✅ `v11` und früher   | ✅ `v9` und früher    | ✅ Unterstützt |
| **Autoconf**     | ✅ `v18` und früher (64-Bit-Images; 32-Bit: `v17`)                       | ✅ `v11` und früher   | ✅ `v9` und früher    | ✅ Unterstützt |
| **Linux-Pakete** | Siehe Hinweise unten                     | Siehe Hinweise unten | Siehe Hinweise unten | ✅ Unterstützt |

!!! info "Hinweise"
    - **PostgreSQL**: Die Container-Images enthalten den `v18`-Client, bezogen aus dem [eigenen apt-Repository des PostgreSQL-Projekts](https://www.postgresql.org/download/linux/) statt aus Debian (das bei `v17` endet). `pg_dump` verweigert einen Server, der neuer ist als es selbst, kommt mit älteren aber zurecht — derselbe Client sichert also Server von `v13` bis `v18`; für eine bestehende `v16`- oder `v17`-Installation ist nichts zu tun. **Das gilt nur für die 64-Bit-Images** (`linux/amd64`, `linux/arm64`): Das PostgreSQL-Projekt veröffentlicht keine 32-Bit-Pakete, daher behalten die Images für `linux/386` und `linux/arm/v7` den `v17`-Client aus Debian und können keinen `v18`-Server sichern. Setzen Sie auf eine 64-Bit-Installation, wenn Sie PostgreSQL 18 betreiben.
    - **Linux**: Die Unterstützung hängt von den Paketen Ihrer Distribution ab. Die `.deb`-Pakete fordern `postgresql-client-18` an und fallen auf das `postgresql-client` Ihrer Distribution zurück, wenn das PostgreSQL-Repository nicht eingerichtet ist — Debian und Ubuntu liefern je nach Release `v14` bis `v17`, und um einen `v18`-Server zu sichern, müssen Sie das [PostgreSQL-apt-Repository](https://www.postgresql.org/download/linux/) hinzufügen und `postgresql-client-18` auf dem Host installieren. Fedora liefert bereits einen `v18`-Client; unter RHEL wird der Client vom Paket überhaupt nicht installiert und muss von Hand ergänzt werden (siehe [PostgreSQL-yum-Repository](https://www.postgresql.org/download/linux/redhat/)). Dasselbe gilt für die MariaDB-/MySQL-Clients. Ist die Hauptversion des PostgreSQL-Servers neuer als die des Linux-Clients `pg_dump`, schlagen Sicherungen mit `server version mismatch` fehl; installieren Sie einen passenden Client aus dem [PGDG-Repository](integrations.md#debian-ubuntu-postgresql-backups).
    - **SQLite**: Wird mit den Paketen ausgeliefert und ist sofort einsatzbereit.

Hilfreiche externe Ressourcen zur Installation von Datenbankclients:

- [PostgreSQL Download- und Repository-Anleitung](https://www.postgresql.org/download/)
- [MariaDB Repository-Konfiguration](https://mariadb.org/download/?t=repo-config)
- [MySQL Repository-Setup](https://dev.mysql.com/doc/mysql-yum-repo-quick-guide/en/)
- [SQLite Download-Seite](https://www.sqlite.org/download.html)

<figure markdown>
  ![Übersicht](assets/img/bunkerweb_db.svg){ align=center, width="800" }
  <figcaption>Datenbankschema</figcaption>
</figure>

## Scheduler {#scheduler}

Für eine nahtlose Koordination und Automatisierung verwendet BunkerWeb einen spezialisierten Dienst, der als Scheduler bekannt ist. Der Scheduler spielt eine entscheidende Rolle bei der Gewährleistung eines reibungslosen Betriebs, indem er die folgenden Aufgaben ausführt:

-   **Speichern von Einstellungen und benutzerdefinierten Konfigurationen**: Der Scheduler ist für das Speichern aller Einstellungen und benutzerdefinierten Konfigurationen in der Backend-Datenbank verantwortlich. Dies zentralisiert die Konfigurationsdaten und macht sie leicht zugänglich und verwaltbar.

-   **Planen von Aufgaben (Jobs)**: Der Scheduler bestimmt den Zeitpunkt für Wartung, Updates sowie Listen- und Zertifikatserneuerungen und versendet die Jobs. Seit 1.7 führt er sie nicht selbst aus: Er sendet sie über die **API** an den **Job-Broker**, wo ein **Worker** sie übernimmt, ausführt und das Ergebnis in die gemeinsame Datenbank schreibt. Fehlen API, Worker oder Broker, werden Jobs geplant, die nie laufen, ohne deutlichen Fehler. Siehe [Hintergrundjobs laufen nie](troubleshooting.md#background-jobs).

-   **Generieren der BunkerWeb-Konfiguration**: Der Scheduler generiert eine Konfiguration, die von BunkerWeb leicht verstanden wird. Diese Konfiguration wird aus den gespeicherten Einstellungen und benutzerdefinierten Konfigurationen abgeleitet und gewährleistet, dass das gesamte System kohäsiv arbeitet.

-   **Fungieren als Vermittler für andere Dienste**: Der Scheduler fungiert als Vermittler und erleichtert die Kommunikation und Koordination zwischen verschiedenen Komponenten von BunkerWeb. Er interagiert mit Diensten wie der Web-UI oder Autoconf und sorgt für einen nahtlosen Informations- und Datenaustausch.

Im Wesentlichen dient der Scheduler als das Gehirn von BunkerWeb, das verschiedene Operationen orchestriert und das reibungslose Funktionieren des Systems gewährleistet.

Der Scheduler läuft immer als eigener Prozess. Bei containerbasierten Integrationen ist es ein dedizierter Container (`bw-scheduler`), außer beim [All-In-One-Image](integrations.md#all-in-one-aio-image), das ihn zusammen mit API und Worker in einem Container überwacht. Unter Linux ist er eine eigene systemd-Unit `bunkerweb-scheduler` neben `bunkerweb`, `bunkerweb-api` und `bunkerweb-worker`.

Durch den Einsatz des Schedulers optimiert BunkerWeb die Automatisierung und Koordination wesentlicher Aufgaben und ermöglicht einen effizienten und zuverlässigen Betrieb des gesamten Systems.

Wenn Sie die Web-Benutzeroberfläche verwenden, können Sie Scheduler-Jobs verwalten, indem Sie im Menü auf **Jobs** klicken:

<figure markdown>
  ![Übersicht](assets/img/jobs-ui.png){ align=center, width="800" }
  <figcaption>Jobs über die Web-UI verwalten</figcaption>
</figure>

### Worker-Queue-Isolierung {#worker-queue-isolation}

Der Docker-Worker, das All-In-One-Image und die Linux-Pakete starten separate Celery-Prozesse für die Queues `default` und `heavy`. Der Standardprozess hat zwei Ausführungs-Slots; der Heavy-Prozess hat einen, sodass lange, an `heavy` geroutete Jobs die Standard-Slots nicht belegen. Unter Linux laufen die Prozesse als `bunkerweb-worker` und `bunkerweb-worker-heavy` und teilen sich `/etc/bunkerweb/worker.env`.

| Umgebungsvariable | Standard | Zweck |
| --- | --- | --- |
| `WORKER_QUEUES` | `default` | Von dem ersten Prozess konsumierte Queues. |
| `WORKER_CONCURRENCY` | `2` | Ausführungs-Slots im ersten Prozess. |
| `WORKER_MAX_MEMORY_KB` | `300000` | Schwellenwert für das Speicher-Recycling pro Child in KiB. |
| `WORKER_HEAVY_QUEUES` | `heavy` | Von dem zweiten Prozess konsumierte Queues; ein explizit leerer Wert deaktiviert ihn. |
| `WORKER_HEAVY_CONCURRENCY` | `1` | Ausführungs-Slots im zweiten Prozess. |
| `WORKER_HEAVY_MAX_MEMORY_KB` | Wert von `WORKER_MAX_MEMORY_KB` | Schwellenwert für das Speicher-Recycling des zweiten Prozesses. |
| `WORKER_HEAVY_HOSTNAME` | `worker-heavy@%h` | Celery-Hostname des zweiten Prozesses. |
| `WORKER_FAILOVER_GRACE` | `30` | Docker: Sekunden, die dem überlebenden Prozess nach dem Ausfall eines Masters gegeben werden, bevor er zwangsweise beendet wird; ein normales Container-Shutdown bleibt warm. |

Halten Sie die beiden Queue-Listen disjunkt, um die Isolierung zu erhalten. Bestehende Deployments, die explizit `WORKER_QUEUES=default,heavy` gesetzt haben, behalten dieses Override: Ändern Sie es auf `default`, um Heavy-Jobs zu isolieren. Um das bisherige Einzelprozess-Layout beizubehalten, setzen Sie sowohl `WORKER_QUEUES=default,heavy` als auch `WORKER_HEAVY_QUEUES=`. Starten Sie nach dem Ändern dieser Werte den Worker-Container, den All-In-One-Container oder beide Linux-Worker-Dienste neu. Die Speicherschwellenwerte recyceln Children nach einem Task; es handelt sich nicht um harte Prozess-Speicherlimits.

### Zustandsprüfung der Instanzen

Seit Version 1.6.0 verfügt der Scheduler über ein integriertes System zur Zustandsprüfung, das den Zustand der Instanzen überwacht. Wenn eine Instanz ungesund wird, sendet der Scheduler die Konfiguration nicht mehr an sie. Wenn die Instanz wieder gesund wird, sendet der Scheduler die Konfiguration wieder.

Das Intervall für die Zustandsprüfung wird durch die Umgebungsvariable `HEALTHCHECK_INTERVAL` festgelegt, mit einem Standardwert von `30`, was bedeutet, dass der Scheduler den Zustand der Instanzen alle 30 Sekunden überprüft.

## Vorlagen {#templates}

BunkerWeb nutzt die Leistungsfähigkeit von Vorlagen, um den Konfigurationsprozess zu vereinfachen und die Flexibilität zu erhöhen. Vorlagen bieten einen strukturierten und standardisierten Ansatz zur Definition von Einstellungen und benutzerdefinierten Konfigurationen, der Konsistenz und Benutzerfreundlichkeit gewährleistet.

-   **Vordefinierte Vorlagen**: Die Community-Version bietet drei vordefinierte Vorlagen, die gängige benutzerdefinierte Konfigurationen und Einstellungen zusammenfassen. Diese Vorlagen dienen als Ausgangspunkt für die Konfiguration von BunkerWeb und ermöglichen eine schnelle Einrichtung und Bereitstellung. Die vordefinierten Vorlagen sind die folgenden:
    -   **low**: Eine grundlegende Vorlage, die wesentliche Einstellungen für den Schutz von Webanwendungen bietet.
    -   **medium**: Eine ausgewogene Vorlage, die eine Mischung aus Sicherheitsfunktionen und Leistungsoptimierungen bietet.
    -   **high**: Eine erweiterte Vorlage, die sich auf robuste Sicherheitsmaßnahmen und umfassenden Schutz konzentriert.

-   **Benutzerdefinierte Vorlagen**: Zusätzlich zu den vordefinierten Vorlagen ermöglicht BunkerWeb den Benutzern, benutzerdefinierte Vorlagen zu erstellen, die auf ihre spezifischen Anforderungen zugeschnitten sind. Benutzerdefinierte Vorlagen ermöglichen die Feinabstimmung von Einstellungen und benutzerdefinierten Konfigurationen und stellen sicher, dass BunkerWeb perfekt auf die Bedürfnisse des Benutzers abgestimmt ist.

!!! tip "Sofort einsatzbereite Community-Vorlagen"

    Durchsuchen Sie das [BunkerWeb-Vorlagen-Repository](https://github.com/bunkerity/bunkerweb-templates#installing-templates) und folgen Sie der Installationsanleitung. Die Web-UI-Methode wird für die meisten Benutzer empfohlen; für verwaltete Bereitstellungen ist außerdem eine Plugin-Struktur dokumentiert. Wählen Sie die Vorlage nach der Installation im Einfachmodus oder über die Einstellung `USE_TEMPLATE` aus.

Mit der Web-Benutzeroberfläche sind Vorlagen über den **Einfachmodus** verfügbar, wenn Sie einen Dienst hinzufügen oder bearbeiten:

<figure markdown>
  ![Übersicht](assets/img/templates-ui.png){ align=center, width="800" }
  <figcaption>Verwendung von Vorlagen über die Web-UI</figcaption>
</figure>

**Erstellen benutzerdefinierter Vorlagen**

Das Erstellen einer benutzerdefinierten Vorlage ist ein unkomplizierter Prozess, bei dem die gewünschten Einstellungen, benutzerdefinierten Konfigurationen und Schritte in einem strukturierten Format definiert werden.

*   **Vorlagenstruktur**: Eine benutzerdefinierte Vorlage besteht aus einem Namen, einer Reihe von Einstellungen, benutzerdefinierten Konfigurationen und optionalen Schritten. Die Vorlagenstruktur wird in einer JSON-Datei definiert, die dem angegebenen Format entspricht. Die Schlüsselkomponenten einer benutzerdefinierten Vorlage umfassen:
    *   **Einstellungen**: Eine Einstellung wird mit einem Namen und einem entsprechenden Wert definiert. Dieser Wert überschreibt den Standardwert der Einstellung. **Es werden nur Multisite-Einstellungen unterstützt.**
    *   **Konfigurationen**: Eine benutzerdefinierte Konfiguration ist ein Pfad zu einer NGINX-Konfigurationsdatei, die als benutzerdefinierte Konfiguration eingebunden wird. Um zu wissen, wo die benutzerdefinierte Konfigurationsdatei platziert werden muss, verweisen Sie auf das Beispiel eines Plugin-Baums unten. **Es werden nur Multisite-Konfigurationstypen unterstützt.**
    *   **Schritte**: Ein Schritt enthält einen Titel, einen Untertitel, Einstellungen und benutzerdefinierte Konfigurationen. Jeder Schritt stellt einen Konfigurationsschritt dar, dem der Benutzer folgen kann, um BunkerWeb gemäß der benutzerdefinierten Vorlage in der Web-UI einzurichten.

!!! info "Spezifikationen zu Schritten"

    Wenn Schritte deklariert sind, **ist es nicht zwingend erforderlich, alle Einstellungen und benutzerdefinierten Konfigurationen in den Abschnitten "Einstellungen" und "Konfigurationen" aufzunehmen**. Beachten Sie, dass, wenn eine Einstellung oder eine benutzerdefinierte Konfiguration in einem Schritt deklariert ist, der Benutzer sie in der Web-UI bearbeiten kann.

*   **Vorlagendatei**: Die benutzerdefinierte Vorlage wird in einer JSON-Datei in einem `templates`-Ordner im Plugin-Verzeichnis definiert, die der angegebenen Struktur entspricht. Die Vorlagendatei enthält einen Namen, die Einstellungen, benutzerdefinierten Konfigurationen und Schritte, die erforderlich sind, um BunkerWeb gemäß den Präferenzen des Benutzers zu konfigurieren.

*   **Auswählen einer Vorlage**: Sobald die benutzerdefinierte Vorlage definiert ist, können Benutzer sie während des Einfachmodus-Konfigurationsprozesses eines Dienstes in der Web-UI auswählen. Eine Vorlage kann auch mit der Einstellung `USE_TEMPLATE` in der Konfiguration ausgewählt werden. Der Name der Vorlagendatei (ohne die `.json`-Erweiterung) sollte als Wert der Einstellung `USE_TEMPLATE` angegeben werden.

!!! warning "Vorlagen und selbst konfigurierte Einstellungen"

    Deklariert eine Vorlage eine Einstellung, die Sie auch selbst konfigurieren, hat eine am Dienst gewählte Vorlage Vorrang vor dem globalen Wert, eine global gewählte Vorlage unterliegt dem globalen Wert, und ein am Dienst gesetzter Wert hat Vorrang vor beiden. Ein globaler Wert zählt, wo immer Sie ihn setzen: Umgebungsvariablen, API oder Web-UI.

    Eine Vorlage fügt nie eine zweite Location für eine URL hinzu, die Sie bereits bedienen: Deklarieren Sie einen Reverse-Proxy-Slot unter einer anderen Nummer (zum Beispiel `REVERSE_PROXY_URL_1=/`) oder eine gRPC-Location mit derselben URL, wird der Reverse-Proxy-Slot der Vorlage für diese URL ignoriert, und dasselbe gilt für einen gRPC-Slot einer Vorlage. Ein Vorlagen-Slot mit einer anderen URL bleibt erhalten.

    Bei einem Dienst, für den eine Vorlage gilt, bleibt ein Wert erhalten, den Sie in der Umgebung oder als Autoconf-Label oder -Annotation deklarieren, auch wenn er dem Wert entspricht, den der Dienst erben würde. Er bleibt gültig, wenn sich später eine Vorlage oder ein globaler Wert ändert. Wenn Sie eine Vorlage für einen Dienst in der Umgebung, in einem Label oder über die Dienst-Endpunkte der API angeben, wird sie an diesem Dienst gewählt, auch wenn sie zugleich die globale ist. Die Web-UI wählt die globale Vorlage nur dann an einem Dienst, wenn Sie sie im Vorlagenschritt der Seite zum Anlegen eines Dienstes auswählen oder den Dienst von einer anderen an ihm getroffenen Wahl auf sie umstellen.

    Ein über die API oder die Web-UI gesetzter Wert, der dem entspricht, den der Dienst bereits aus einer Vorlage erhält, wird nicht gespeichert und folgt daher einer späteren Änderung dieser Vorlage oder des globalen Werts. Um ihn festzuhalten, deklarieren Sie ihn in der Umgebung oder als Label.

    Die Vorlagen `low`, `medium` und `api` setzen `CONTENT_SECURITY_POLICY` auf einen leeren Wert, `low` und `api` ebenso `PERMISSIONS_POLICY`. Ein Dienst, der eine davon wählt, sendet diesen Header nicht, auch wenn Ihre globalen Einstellungen eine Richtlinie enthalten. Setzen Sie den Wert am Dienst, um ihn zu behalten.

Beispiel für eine benutzerdefinierte Vorlagendatei:
```json
{
    "name": "Vorlagenname",
	// optional
    "settings": {
        "SETTING_1": "Wert",
        "SETTING_2": "Wert"
    },
	// optional
    "configs": [
        "modsec/false_positives.conf",
        "modsec/non_editable.conf",
		"modsec-crs/custom_rules.conf"
    ],
	// optional
    "steps": [
        {
            "title": "Titel 1",
            "subtitle": "Untertitel 1",
            "settings": [
                "SETTING_1"
            ],
            "configs": [
                "modsec-crs/custom_rules.conf"
            ]
        },
        {
            "title": "Titel 2",
            "subtitle": "Untertitel 2",
            "settings": [
                "SETTING_2"
            ],
            "configs": [
                "modsec/false_positives.conf"
            ]
        }
    ]
}
```

Beispiel für einen Plugin-Baum mit benutzerdefinierten Vorlagen:
```tree
.
├── plugin.json
└── templates
    ├── meine_andere_vorlage.json
    ├── meine_vorlage
    │   └── configs
    │       ├── modsec
    │       │   ├── false_positives.conf
    │       │   └── non_editable.conf
    │       └── modsec-crs
    │           └── custom_rules.conf
    └── meine_vorlage.json
```
