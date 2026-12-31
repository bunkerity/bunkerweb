# Aufrüsten

!!! warning "Ein Neuerstellen des Web-UI-Containers ohne persistentes `/data` kostet die 2FA"
    `docker compose down` und anschließend `up` ersetzt das Dateisystem des Containers `bw-ui`, und dort liegen die Schlüssel, die jedes gespeicherte TOTP-Geheimnis entschlüsseln. Ohne ein Volume auf `/data` wird die Admin-Registrierung verworfen und alle Benutzer müssen sich neu registrieren. Prüfen Sie **vor** dem Upgrade, dass Ihr `bw-ui`-Dienst eines hat — siehe [2FA ist nach dem Neuerstellen des Containers verloren](web-ui.md).

## Upgrade von 1.6.X

!!! info "Welche 1.6-Datenbanken aktualisiert werden können"

    Eine Datenbank, die von 1.6.16, einem seiner Release Candidates (1.6.16~rc1 bis 1.6.16~rc4), 1.6.17~rc1, 1.6.17~rc2, 1.6.17, 1.6.18~rc1 bis 1.6.18~rc5, 1.6.18, 1.6.19~rc1, 1.6.19~rc2, 1.6.19, 1.6.20 oder 1.6.21~rc1 geschrieben wurde, lässt sich wie jede andere 1.6-Datenbank auf 1.7 aktualisieren: Die Migrationskette enthält jede dieser Revisionen, und die Migrationen laufen beim ersten Start. 1.6.20 ist die neueste stabile Ausgangsversion.

### Wichtige Änderungen {#breaking-changes}

!!! warning "`REDIS_SSL_VERIFY` jetzt standardmäßig `yes`"

    Der Redis/Valkey-Client akzeptierte bisher **jedes** Zertifikat, wenn `REDIS_SSL` aktiviert war: Der dokumentierte Standardwert für `REDIS_SSL_VERIFY` war `yes`, der ausgelieferte Standardwert jedoch `no`, sodass TLS ausgehandelt wurde, ohne den Server jemals zu verifizieren. Der Code entspricht jetzt der Dokumentation.

    Dies betrifft Sie nur, wenn **alle** folgenden Bedingungen zutreffen: `REDIS_SSL: "yes"`, der Redis- oder Valkey-Server präsentiert ein selbstsigniertes oder anderweitig nicht vertrauenswürdiges Zertifikat, und Sie haben `REDIS_SSL_VERIFY` nie explizit gesetzt. In diesem Fall schlägt die Verbindung nach dem Upgrade fehl.

    Vertrauen Sie entweder der CA des Servers, oder stellen Sie das vorherige Verhalten explizit wieder her:

    ```yaml
    REDIS_SSL_VERIFY: "no"
    ```

!!! warning "`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES` funktioniert jetzt wie dokumentiert"

    1.6 wendete diese Einstellung umgekehrt an; Betreiber, die `no` für die Public-Suffix-List-Prüfung gesetzt haben, müssen `yes` (den Standardwert) setzen. Mit dem Standardwert `yes` wird die Prüfung nun tatsächlich ausgeführt, sodass ein Zertifikat, dessen Name selbst ein Public Suffix ist, nicht mehr angefordert wird.

!!! warning "Der Job-Broker ist jetzt eine separate Instanz vom WAF-Datastore"

    BunkerWeb verwendet Redis/Valkey für zwei voneinander unabhängige Aufgaben, die widersprüchliche Einstellungen benötigen:

    | Rolle | Einstellung | Warum |
    |------|---------|-----|
    | **Job-Broker** (`CELERY_BROKER_URL`) | `maxmemory-policy noeviction` | Er hält die Correctness-Leases, die verhindern, dass zwei Worker gleichzeitig Configs pushen. Es sind Schlüssel *mit* TTL, sodass jede `volatile-*`-Policy sie mitten im Flug verwerfen kann. |
    | **WAF-Datastore** (`USE_REDIS` / `REDIS_*`) | `maxmemory-policy volatile-lru` *(empfohlen)* | Begrenzen Sie den Speicher und erlauben Sie das Verwerfen von Schlüsseln: Flüchtige Zähler zu verlieren ist günstiger, als Schreibvorgänge abzulehnen. Das ist keine Pflicht — ein unbegrenztes Redis verwirft nichts und ist ebenfalls geeignet —, aber die übliche Form eines Datastores, die der Broker nicht haben darf. |

    `maxmemory-policy` ist eine Server-, nie eine Datenbank-Einstellung, daher kann eine Instanz nicht
    beides — die beiden Rollen auf unterschiedliche Datenbanknummern desselben Servers zu legen, trennt sie nicht.
    Die Stacks mit mehreren Containern betreiben einen dedizierten `bw-jobs-broker`; das AIO-Image
    überwacht einen separaten Loopback-Broker auf Port `6380`, und der Linux-Installer kann
    einen Dienst `bunkerweb-broker` ab Port `6380` bereitstellen.

    **Wenn Sie mit dem Installer aufrüsten, wird dies für Sie erledigt.** Er stellt den Broker bereit,
    schreibt `CELERY_BROKER_URL` in `/etc/bunkerweb/variables.env` und lässt ein unverändertes
    Distro-Redis unangetastet (ohne gesetztes `maxmemory` wird nie etwas verworfen, es war also nie kaputt).

    **Wenn Sie mit reinem `apt`/`dnf` aufrüsten und von Hand ein Redis-Passwort gesetzt haben**, sind Sie
    betroffen, und Hintergrund-Jobs schlagen bereits fehl — stillschweigend. Worker und API greifen
    standardmäßig auf ein unauthentifiziertes `redis://127.0.0.1:6379/0` zu, sodass ein passwortgeschützter
    Server mit `NOAUTH` antwortet: `POST /jobs/dispatch` liefert 502, und der Worker bleibt `active`, ohne
    etwas zu konsumieren. In diesem Zustand gibt es keine Zertifikatserneuerung, keine Sperrlisten-Aktualisierung
    und kein Backup. Prüfen Sie darauf mit:

    ```bash
    journalctl -u bunkerweb-worker | grep -i 'NOAUTH\|AuthenticationError'
    ```

    Dieselbe Diagnose, auch für Container, finden Sie unter
    [Hintergrundjobs laufen nie](troubleshooting.md#background-jobs).

    **Prüfen Sie vor der Authentifizierungskorrektur, dass dies ein dedizierter Job-Broker ohne Schlüsselverdrängung ist.**
    Dient Port `6379` einem WAF-Datastore mit Schlüsselverdrängung, stellen Sie über den
    [Linux-Installer](integrations.md#einfaches-installationsskript) einen separaten Broker bereit oder
    konfigurieren Sie selbst einen mit `maxmemory-policy noeviction`. Verwenden Sie dessen tatsächliche
    Adresse und Port. Das folgende Beispiel mit `6379` gilt nur für ein dediziertes Distributions-Redis,
    das für Jobs konfiguriert ist. Ein Passwort macht einen verdrängenden Datastore nicht zu einem
    sicheren Broker.

    Geben Sie dem Broker danach eigene Anmeldeinformationen in `/etc/bunkerweb/variables.env`
    — ein Schreibvorgang deckt beide Komponenten ab, da Worker und API beide diese Datei vor
    ihrer eigenen lesen:

    ```bash
    CELERY_BROKER_URL=redis://:<password>@127.0.0.1:6379/0
    ```

    ```bash
    systemctl restart bunkerweb-worker bunkerweb-api
    ```

    TLS wird über das Schema `rediss://` unterstützt. **Setzen Sie `ssl_cert_reqs` explizit** — eine
    bloße `rediss://`-URL handelt TLS aus, ohne das Zertifikat des Servers zu verifizieren:

    ```bash
    CELERY_BROKER_URL=rediss://:<password>@broker.example.com:6379/0?ssl_cert_reqs=required
    ```

!!! warning "Der Celery-Worker war bei manchen Installationen nicht aktiviert"

    `bunkerweb-worker` und `bunkerweb-worker-heavy` führen jeden vom Scheduler versendeten Job aus, auf
    den Queues `default` bzw. `heavy` — siehe
    [Worker-Queue-Isolierung](concepts.md#worker-queue-isolation). Bei Installationen, bei denen der
    Installer den Dienststart verzögerte — `--redis`, eine externe Datenbank, CrowdSec, benutzerdefinierte
    DNS-Resolver und jede `--manager`-Installation — wurden sie nie aktiviert, sodass der Stack gesund
    hochfuhr und überhaupt keine Hintergrund-Jobs ausführte. Der Installer aktiviert jetzt beide Units auf
    diesen Pfaden zusammen mit dem Scheduler, und beide müssen nach einem Upgrade, das ihre Konfiguration
    betrifft, neu gestartet werden. Prüfen Sie nach dem Upgrade:

    ```bash
    systemctl is-enabled bunkerweb-worker bunkerweb-worker-heavy
    systemctl is-active bunkerweb-worker bunkerweb-worker-heavy
    ```

    Falls einer der beiden fehlt oder untätig bleibt, siehe
    [Hintergrundjobs laufen nie](troubleshooting.md#background-jobs).

!!! warning "Die Docker-, Autoconf- und Kubernetes-Stacks benötigen drei neue Komponenten"

    Ein 1.6-Stack enthält `bunkerweb` und `bw-scheduler`. 1.7 benötigt außerdem eine **API**, einen
    **Worker** und einen **Job-Broker**: `bw-api`, `bw-worker` und `bw-jobs-broker` in Compose-Stacks,
    `bunkerweb-api`, `bunkerweb-worker` und `bunkerweb-jobs-broker` in Kubernetes-Stacks. Der Worker
    führt alle Jobs aus, die zuvor im Scheduler-Prozess liefen; der Broker überträgt die Aufträge.
    Jede BunkerWeb-Komponente erhält `API_URL`, `API_TOKEN` und `CELERY_BROKER_URL`, und die
    Instanz `bunkerweb` erhält ein Volume `bw-instance-data` auf `/data`.

    Nur die Image-Tags zu ändern hinterlässt einen Stack, der als gesund erscheint und **keinen
    einzigen Hintergrundjob** ausführt — keine Zertifikatserneuerung, keine Listenaktualisierung,
    kein Backup ([Diagnose](troubleshooting.md#background-jobs)). Setzen Sie ihn anhand des
    1.7-Referenzstacks Ihrer Integration neu auf:
    [Docker](integrations.md#docker), [Docker autoconf](integrations.md#docker-autoconf),
    [Kubernetes](integrations.md#kubernetes) oder [Swarm](integrations.md#swarm). Alle Stacks liegen
    im Repository unter
    [`misc/integrations`](https://github.com/bunkerity/bunkerweb/tree/v1.7.0-alpha/misc/integrations),
    mit einer Datei pro Datenbank-Engine.

    **Das All-In-One-Image ist nicht betroffen**: Es überwacht API und Worker im selben Container
    und vermittelt deren Jobs über ein dediziertes eingebettetes Redis. Der Austausch des Containers
    unter Beibehaltung von `/data` reicht für das Upgrade aus; weitere Komponenten sind nicht nötig.

!!! danger "Location-Werte mit Leerraum, `;`, `{` oder `}` werden jetzt abgelehnt — mit Rückfall auf `/`"

    `REVERSE_PROXY_URL`, `GRPC_URL` und `REDIRECT_FROM` akzeptierten bis 1.6.14 beliebige Werte; 1.6.15 und neuer lehnen dieselben Werte bereits ab. Sie
    lehnen Zeichen ab, mit denen ein Wert aus dem gerenderten `location`-Block ausbrechen könnte.
    Ein führendes `~ `, `~* `, `^~ ` oder `= ` bleibt als NGINX-Location-Modifikator zulässig.
    Dieses eine Leerzeichen ist jedoch der einzige erlaubte Leerraum, auch am Ende des Werts;
    `;`, `{` und `}` sind immer verboten.

    Ein abgelehnter Wert bricht das Rendern nicht ab. BunkerWeb protokolliert eine Warnung
    (`Ignoring variable REVERSE_PROXY_URL_1 : ...`) und behält den Standardwert der Einstellung bei:
    bei allen drei `/`. Die Regel gilt damit für die Wurzel der Website statt für den konfigurierten
    Pfad. Ein häufiger Fall ist eine Regex-Location mit einem Quantifizierer wie `^/v[0-9]{1,3}/`.

    Suchen Sie vor dem Upgrade in Ihren Compose-Dateien, `variables.env`, Container-Labels und
    Kubernetes-Annotationen:

    ```bash
    grep -rInE '(REVERSE_PROXY_URL|GRPC_URL|REDIRECT_FROM)[A-Z_0-9]*[:=].*[;{}]' .
    ```

    Das findet Werte mit `;`, `{` und `}`, die typischen Stolperstellen einer 1.6-Konfiguration.
    Leerzeichen sind ebenfalls verboten, außer dem einen zwischen einem führenden `~`, `~*`, `^~`
    oder `=` und dem Pfad. Prüfen Sie diese wenigen Fälle von Hand.

    Die Suche ist bewusst auf Dateien begrenzt. Werte aus Web-UI oder API liegen in der Datenbank
    und werden weder beim Rendern noch beim Speichern einer anderen Einstellung erneut validiert.
    Sie funktionieren deshalb nach dem Upgrade weiter, **ohne jeden Hinweis**. Sobald Sie diesen
    Dienst bearbeiten, unterscheiden sich drei Fälle:

    - **JSON-Nutzdaten mit Einstellungen werden vollständig validiert.** `POST`/`PATCH /services`
      und `PATCH /global_settings` prüfen **jeden** übergebenen Schlüssel, auch unveränderte. Ein
      Lesen-Ändern-Zurückschreiben, das den gespeicherten Wert erneut sendet, wird daher mit `400`
      und dem Schlüsselnamen abgelehnt. Die Schlüssel tragen hier kein Dienstpräfix:
      `REVERSE_PROXY_URL_1`, nicht `www.example.com_REVERSE_PROXY_URL_1`. Bei `MULTISITE=no` sind
      diese drei Einstellungen global; betroffen ist dann `PATCH /global_settings`.
    - **Beim Speichern der gesamten Konfiguration werden unveränderte Schlüssel übersprungen**:
      auf den Dienst- und globalen Einstellungsseiten der Web-UI, in Autoconf, beim Umgebungsabgleich
      des Schedulers und bei `PUT /global_settings/config`. Ein unveränderter gespeicherter Wert wird
      nicht geprüft; bloßes Öffnen und Speichern der Dienstseite deckt das Problem **nicht** auf.
      Werte aus *Labels* oder `variables.env` sind anders: Autoconf und Configurator lesen ihre
      Quelle bei jedem Durchlauf vollständig neu. Ungültige Werte werden mit einer Logmeldung
      verworfen und fallen auf den Standard zurück — deshalb ist die obige Suche wichtig.
    - **Wenn die UI das Feld prüft**, weil Sie es bearbeitet haben, lehnt sie das Speichern nicht ab.
      Sie setzt dieses Feld auf den gespeicherten Wert zurück, zeigt `Variable <key> is not valid.`,
      speichert den Rest und meldet das Speichern jetzt selbst mit einer passenden orangefarbenen
      Meldung, die die Anzahl der abgelehnten Werte nennt, statt einer bedingungslosen
      Erfolgsmeldung.

    Keiner dieser Schritte findet gespeicherte Werte automatisch. Prüfen Sie `REVERSE_PROXY_URL`,
    `GRPC_URL` und `REDIRECT_FROM` Ihrer UI-verwalteten Dienste von Hand.

!!! warning "`GET /bans` antwortet jetzt aus der Datenbank"

    Sperren werden in 1.7 in der Datenbank gespeichert und überstehen Neustarts. `GET /bans` der
    Control Plane liefert daher diese dauerhafte Liste. Die bisherige Antwort — die aktuell im
    gemeinsamen Speicher jeder Instanz durchgesetzten Sperren — ist unverändert unter
    `GET /bans/instances` verfügbar. Eine 1.6-Automatisierung mit `GET /bans` erhält keinen Fehler,
    aber eine Antwort mit anderer Bedeutung. Passen Sie den Endpunkt bewusst an.

!!! info "`HTTP_PORT` und `HTTPS_PORT` gelten jetzt pro Dienst"

    Ihr Kontext wechselt von `global` zu `multisite`: `www.example.com_HTTPS_PORT=9443` wird jetzt
    akzeptiert, während 1.6 „context of ... isn't multisite“ meldete. Bestehende Konfigurationen
    werden unverändert gerendert: Ein globaler Wert bleibt der Standard für alle Dienste. Neu ist,
    dass ein Dienst eine eigene Liste angeben kann. Sie **ersetzt** dessen globale Liste, statt sie
    zu erweitern.

!!! warning "Swarm: `NAMESPACES` filtert jetzt auch Custom Configs"

    Vor 1.7 filterte `NAMESPACES` den Ereignispfad und die Service-Erkennung des Swarm-Controllers,
    aber **nicht** die Config-Erkennung: Ein globales `docker config`-Objekt wurde von jedem
    Autoconf auf dem Daemon erfasst, unabhängig vom Namespace. 1.7 wendet den Filter nun auch auf
    Configs an, was der Docker-Integration schon immer entsprach. Wenn Sie `NAMESPACES` setzen und
    Ihre Config-Objekte kein `bunkerweb.NAMESPACE`-Label tragen, werden diese Configs **nach dem
    Upgrade nicht mehr angewendet, ohne Fehlermeldung** — ein Custom-Snippet mit einem
    Allow-/Deny-Block verschwindet einfach aus der generierten Konfiguration.

    Versehen Sie jedes Config-Objekt, das angewendet werden soll, mit einem Label. Swarm-Configs
    sind unveränderlich — `docker config` kennt kein `update` — daher muss jedes unter einem neuen
    Namen neu erstellt und mit `docker service update --config-rm/--config-add` neu zugewiesen
    werden. Ermitteln Sie vor dem Upgrade die betroffenen Objekte mit:

    ```bash
    docker config ls -q | xargs -r docker config inspect --format '{{.Spec.Name}} {{.Spec.Labels}}'
    ```

!!! info "Docker Swarm wird in 1.7 wieder unterstützt"

    Die Swarm-Integration wurde in 1.6 als veraltet markiert und wird in 1.7 wieder unterstützt.
    Der für 1.6 veröffentlichte Stack startet unter 1.7 **nicht**: Er enthält weder `bw-api` noch
    `bw-worker`, sodass `bw-autoconf` endlos auf eine nie gestartete API wartet und kein
    Hintergrundjob jemals läuft. Setzen Sie den [1.7-Referenzstack](integrations.md#swarm) neu auf,
    statt den alten zu bearbeiten, und beachten Sie die drei neuen Anforderungen: ein
    `bw-state=true`-Node-Label für die Dienste, die Volumes besitzen, `mode: global` beim
    `bunkerweb`-Dienst und `mode: host` bei der Portveröffentlichung.

!!! warning "HTTP-Basic-Zugangsdaten bei jedem API-Aufruf zählen jetzt auf `API_RATE_LIMIT_AUTH`"

    Eine Anfrage mit HTTP-Basic-Zugangsdaten wird jetzt auf jeder Route auf `API_RATE_LIMIT_AUTH` (Standard `10r/m`) angerechnet, mit einem gemeinsamen Kontingent pro Client, zusätzlich zum Limit der Route. Ein Skript, das bei jedem Aufruf Basic-Zugangsdaten sendet, ist damit auf `10r/m` statt `100r/m` begrenzt und erhält `429`.

    Erhöhen Sie entweder `API_RATE_LIMIT_AUTH`, oder rufen Sie einmal `POST /auth` auf und senden Sie das zurückgegebene Biscuit-Token bei den folgenden Aufrufen als `Bearer`-Token. Anfragen mit dem Admin-`API_TOKEN` sind ausgenommen, daher sind die Web-UI, der Scheduler und der Worker nicht betroffen. Siehe [Ratenbegrenzung](api.md#ratenbegrenzung).

!!! warning "Eine Anmeldung ohne \"Remember me\" endet mit dem Browser"

    Das Session-Cookie der Web-UI trägt bei einer Anmeldung mit nicht angehaktem „Angemeldet bleiben“ (und `ALWAYS_REMEMBER` auf `no`) kein Ablaufdatum mehr: Der Browser verwirft es beim Schließen, und der Benutzer meldet sich erneut an. Die serverseitige Lebensdauer (`SESSION_LIFETIME_HOURS`, `SESSION_ABSOLUTE_HOURS`) bleibt unverändert. Vor dem Upgrade gespeicherte Sessions und PRO-SSO-Anmeldungen behalten ihr Cookie. Die Session-ID wird außerdem erneuert, sobald der TOTP-Code oder der Sicherheitsschlüssel akzeptiert wurde.

!!! warning "Gelöste Antibot-Challenges werden erneut verlangt, Whitelist-Urteile neu aufgebaut"

    Eine gelöste Antibot-Challenge ist jetzt an den Dienst, den Provider und die Verifier-Einstellungen gebunden (JavaScript-Schwierigkeit oder Zugangsdaten und URLs des Providers), die sie ausgestellt haben. Eine vor dem Upgrade gelöste Session trägt keine davon, sodass jeder Besucher die Challenge noch einmal löst. Dasselbe geschieht, nachdem Sie eine dieser Einstellungen geändert haben oder wenn ein Besucher die Session bei einem anderen Dienst vorlegt.

    Die Ignore-Caches von Whitelist und Antibot verwenden jetzt Dienstname, Art der Prüfung und Wert getrennt als Schlüssel. Vor dem Upgrade zwischengespeicherte Urteile werden nicht wiederverwendet: Jeder Client wird noch einmal mit den Listen abgeglichen.

!!! warning "`WHITELIST_COUNTRY` verweigert, wenn die Länderabfrage fehlschlägt"

    Ist `WHITELIST_COUNTRY` gesetzt, wird eine Anfrage, deren Land sich nicht ermitteln lässt (unlesbare GeoIP-Datenbank, unbekannte Adresse), jetzt verweigert, statt die Allowlist zu passieren, und die Antwort wird nicht zwischengespeichert. Ein Dienst, der nur `BLACKLIST_COUNTRY` verwendet, bleibt unverändert. Prüfen Sie, dass die GeoIP-Datenbanken geladen werden (siehe das Plugin [GeoIP](features.md#geoip)), bevor Sie sich auf eine Allowlist verlassen.

!!! warning "ModSecurity wechselt auf v3.0.19 und prüft in der Access-Phase"

    BunkerWeb liefert ModSecurity v3.0.19 mit dem Connector ModSecurity-nginx v1.0.6 aus, beides Sicherheitsversionen der Ursprungsprojekte. Der Connector prüft eine Anfrage in der Access-Phase, nach den Lua-Plugins, statt in der Rewrite-Phase. Prüfen Sie diese Änderungen, bevor Sie sich auf eigene Regeln oder Locations verlassen:

    - Ein `return` in der Rewrite-Phase, das direkt antwortet, wird nicht geprüft. Eine Anfrage, die NGINX vor der Access-Phase ablehnt, wird geprüft, wenn NGINX dafür eine `error_page` ausliefert.
    - Eine interne Weiterleitung (`try_files`, `index`, `X-Accel-Redirect`) wird in einer neuen Transaktion mit den Regeln ihrer Ziel-Location erneut geprüft. Regeln, die beide Locations erben, laufen zweimal: Zähler in persistenten Collections werden doppelt aktualisiert, und das Audit-Log erhält zwei Einträge.
    - Die statischen Dateien und zwischengespeicherten Antworten, die BunkerWeb ausliefert, ignorieren `Range` und `If-Range` und verlieren `Accept-Ranges`: Der Client erhält die ganze Antwort (200 statt 206). Eine nicht zwischengespeicherte Proxy-Anfrage leitet `Range` weiterhin an das Backend weiter. Für einen Pfad, der Byte-Bereiche braucht, siehe [Range-Anfragen](features.md#modsecurity).
    - Ein Multipart-Upload mit fehlerhaftem oder doppeltem Part-Header wird mit 400 abgelehnt (`REQBODY_ERROR`, Regel 200002); kein Teil eines solchen Bodys gelangt in `ARGS`, `ARGS_POST` oder `FILES`.
    - In eigenen Regeln entfernt eine Regex-Ausnahme (`!ARGS:/re/`) nur Ziele der Collection, die sie nennt, und Phase-2-Regeln laufen auch bei `SecRequestBodyAccess Off`: Ein Dienst, der den Body-Zugriff abgeschaltet hatte, sieht erstmals das Anomaly-Blocking des CRS (Regel 949110).

    Diese beiden Versionen ändern außerdem, was durchgelassen wird und was ein Client erhält:

    - Mit 400 abgelehnt (Grund `modsecurity-body` in den Berichten; im Detect-Modus nur protokolliert und durchgelassen):
        - XML mit einer internen `DOCTYPE`-Teilmenge, einer anderen Version als `1.0` oder einer nicht ASCII-kompatiblen Kodierung (Shift_JIS, Big5, GBK, UTF-7).
        - Ein `multipart/form-data`-Body mit einer Boundary ohne Anführungszeichen, die Zeichen wie `=`, `:` oder `/` enthält (die JavaMail-Form `----=_Part_...`, in Anführungszeichen schon bisher abgelehnt), ein Teil, der selbst multipart ist (eine `.mht`-Datei), die Boundary mitten in einer Zeile eines Teils, ein `;` nach dem Dateinamen, ein Backslash in einem Feldnamen oder `filename=` in einem Feldnamen in Anführungszeichen (Regel `9800205`).
        - JSON, dessen Argumentnamen mehr als 64 KiB und mehr als das Achtfache des Bodys belegen, sowie Multipart-Formulare mit vielen langen Feldnamen: Die Namen zählen jetzt zu `MODSECURITY_REQ_BODY_NO_FILES_LIMIT`.
    - Eine eigene `error_page`, die auf eine benannte Location (`@name`) ohne `modsecurity off;` zeigt, wird bei einer Ablehnung durch ModSecurity durch die Seite von NGINX ersetzt. Liefert diese Location die Seite selbst aus, ergänzen Sie darin `modsecurity off;`. Ergänzen Sie die Zeile nicht in einer Location, die die Anfrage an ein Backend weitergibt (`proxy_pass`): Abgelehnte Anfragen würden dieses Backend erreichen. Eine `post_action`-Location ohne `modsecurity off;` erhält keine abgelehnten Anfragen mehr. Die mit `ERRORS` gesetzten Seiten sind nicht betroffen.
    - Manche Anfragen erzielen einen höheren Score als bisher (HTML-Entitäten ohne `;`, `multiMatch`-Regeln).
    - Eigene Regeln: `SERVER_NAME` ist kleingeschrieben ohne abschließenden Punkt, `REQUEST_URI` und `REQUEST_FILENAME` lassen Schema und Host eines absoluten Ziels weg, `FULL_REQUEST` beginnt mit der Anfragezeile, und `FILES_TMPNAMES` ist nach dem Namen des Formularfelds indiziert. Manche Operator-, `SecArgumentSeparator`- und Selektorformen werden anders oder gar nicht mehr geladen.
    - Ein externes `@inspectFile`-Prüfprogramm, das kein Urteil liefert (es startet nicht, seine Ausgabe ist nicht lesbar oder es gibt nichts aus), gilt jetzt als Treffer: Eine `deny`-Regel blockiert die Anfrage.
    - Mit `SecParseXmlIntoArgs` werden XML-Attribute jetzt zu Argumenten, und ein Body, der eine benannte Entität aus einer externen DTD verwendet (etwa `&nbsp;` in XHTML), wird mit 400 abgelehnt.
    - Unter den Direktiven `modsecurity_rules` und `modsecurity_rules_file` eines Blocks gewinnt jetzt das spätere `SecRuleEngine`, `SecDefaultAction` oder Limit. ModSecurity 3.0.17 und 3.0.18 behielten das erste `SecRuleEngine` und das erste Limit. Prüfen Sie Ihre eigenen Direktiven:
        - In einer benutzerdefinierten Konfiguration vom Typ `server-http` wird Ihre Direktive vor den Regeln von BunkerWeb gelesen. Ein dort gesetztes `SecRuleEngine` oder `SecRequestBodyLimit` hat keinen Vorrang mehr vor dem Wert, den BunkerWeb setzt: `modsecurity_rules 'SecRuleEngine Off';` schaltet die Prüfung nicht mehr ab, sodass Anfragen, die dort durchkamen, jetzt blockiert werden können. Verwenden Sie für das Body-Limit die Einstellung `MODSECURITY_SEC_REQUEST_BODY_LIMIT`. Sie können auch jede der beiden Direktiven in eine benutzerdefinierte Konfiguration vom Typ `modsec` setzen.
        - In einer benutzerdefinierten Konfiguration vom Typ `http` mit dem globalen CRS wird Ihre Direktive nach den Regeln von BunkerWeb gelesen. Ein `modsecurity_rules 'SecRuleEngine Off';` dort wurde ignoriert. Es schaltet die Prüfung jetzt auf dem Standardserver ab: Anfragen, die dort blockiert wurden, kommen durch.

!!! warning "OWASP CRS 4.32.0 ändert die Listen der Methoden und HTTP-Versionen"

    OWASP CRS 4.32.0 erwartet jeden Eintrag von `tx.allowed_methods` und `tx.allowed_http_versions` zwischen senkrechten Strichen (`|GET| |POST|`). BunkerWeb schreibt die Methodenliste aus `ALLOWED_METHODS`, betroffen sind also nur Ihre eigenen benutzerdefinierten Konfigurationen vom Typ `modsec-crs` und `crs-plugins-before`. Eine durch Leerzeichen getrennte Liste wird weiterhin gelesen, Sie müssen Ihre Liste also nicht umschreiben. Solange die Komponenten unterschiedliche Versionen haben, werden Anfragen weiterhin mit der Konfiguration geprüft, die BunkerWeb vor dem Upgrade erzeugt hat. Wenn Sie eigene ModSecurity-Konfigurationen haben, aktualisieren Sie den Scheduler und die Instanzen gemeinsam. CRS-Version 3 behält das alte Format.

    - `ALLOWED_METHODS` hat jetzt Vorrang vor einem eigenen `tx.allowed_methods`, auch mit `USE_MODSECURITY_GLOBAL_CRS=yes`, wie bisher schon pro Dienst. Das gilt auch für eine Regel, die die Liste für einen einzelnen Pfad ändert. Löschen Sie Ihre Einstellung und verwenden Sie `ALLOWED_METHODS`. Die Regel von BunkerWeb hat jetzt die ID `9800400`, ein vorhandenes `SecRuleRemoveById 900200` wirkt also nicht mehr darauf.
    - Wenn Sie Regel `942190` wegen eines Fehlalarms ausgeschlossen haben, schließen Sie auch `942570` aus: Ein Teil ihrer Prüfungen wurde dorthin verschoben.
    - Neu blockiert: URLs, die auf `.lock` enden (Regel `920440`), ein User-Agent, der genau `useragent` lautet (`913100`), eine Antwort mit der PHP-Meldung `Session object destruction failed` (`953100`), ein Pfad mit einem Unicode-Zeilenendezeichen (`921290`) und die von `phpinfo()` erzeugte Seite (`953130`). Um eine `.lock`-Datei auszuliefern, fügen Sie diese benutzerdefinierte Konfiguration vom Typ `modsec-crs` hinzu (`yarn.lock` und `composer.lock` wurden bereits von der Regel `930130` abgelehnt, die diese Konfiguration nicht entfernt):

        ```apache
        SecRule REQUEST_BASENAME "@streq flake.lock" "id:1000,phase:1,pass,t:none,nolog,ctl:ruleRemoveById=920440"
        ```

!!! info "PRO-SAML mit Redis-Sitzungen"

    Eine Anmeldung, die während des Upgrades läuft, schlägt einmal fehl und muss neu gestartet werden.

!!! warning "Mutual TLS: Der Worker liest das Client-CA-Bundle und die CRL"

    Der Worker liest jetzt `MTLS_CA_CERTIFICATE` und `MTLS_CRL`. Er validiert die Dateien und verteilt sie an jede Instanz. Was sich ändert, hängt von der Version ab, von der Sie aktualisieren:

    | Sie aktualisieren von | Die Dateien wurden gelesen von | Das ist für Sie neu                                                |
    | --------------------- | ------------------------------ | ------------------------------------------------------------------ |
    | 1.6.19 oder 1.6.20    | dem Scheduler                  | Eine Datei, die einen privaten Schlüssel enthält, wird abgelehnt.  |
    | 1.6.14 bis 1.6.18     | dem Scheduler                  | Dasselbe und die neuen Standardwerte unten.                        |
    | 1.6.13 oder älter     | jeder BunkerWeb-Instanz        | Dasselbe und die neuen Standardwerte unten.                        |

    Binden Sie die Dateien vor dem Upgrade in den Worker ein, oder übergeben Sie ihren Inhalt mit `MTLS_CA_CERTIFICATE_DATA` und `MTLS_CRL_DATA`. Sind ein Pfad und Daten gesetzt, entscheiden `MTLS_CA_CERTIFICATE_PRIORITY` und `MTLS_CRL_PRIORITY` (Standard `file`). Beim All-in-one-Image und bei den Linux-Paketen prüfen Sie, dass der Benutzer `nginx` die Dateien lesen kann.

    Solange kein gültiges Bundle verteilt wurde, lehnt ein Dienst mit `MTLS_VERIFY_CLIENT=on` jeden Client ab. Das Log des Jobs `client-cert` nennt eine Datei, die er nicht lesen konnte. Ein Bundle oder eine CRL mit einem privaten Schlüssel wird abgelehnt: Belassen Sie in diesen Dateien nur Zertifikate und CRLs.

    Neue Standardwerte:

    - Eine unverschlüsselte HTTP-Anfrage an einen Dienst oder Pfad, den mTLS schützt, wird auf HTTPS umgeleitet (`MTLS_HTTP_POLICY=redirect`). Hinter einem Proxy, der TLS terminiert und HTTP weiterleitet, entsteht so eine Umleitungsschleife: Setzen Sie `MTLS_HTTP_POLICY=allow` für diesen Dienst. BunkerWeb liefert diese Anfragen dann ohne Client-Zertifikat aus, der Proxy muss also die Zertifikate prüfen. Die `MTLS_URL`-Pfade bleiben über HTTP gesperrt.
    - `mtls` läuft vor `whitelist`: Ein Client auf der Whitelist braucht dort ein Zertifikat, wo mTLS eines verlangt. Wenn Sie `PLUGINS_ORDER_ACCESS` selbst setzen, stellen Sie `mtls` direkt hinter `ssl`.
    - Ein fehlendes oder ungültiges Client-Zertifikat zählt nicht mehr für Bad-Behavior-Sperren (`MTLS_COUNT_BAD_BEHAVIOR=no`).

!!! warning "Das Standard-Zugriffslog zeigt den akzeptierten Anmeldenamen, nicht den vom Client gesendeten"

    Das Standard-`LOG_FORMAT` gibt jetzt `$bw_log_user` aus, wo es `$remote_user` ausgab. Die Zeile behält dieselben Felder. Der Wert ist der Name, den ein Anmelde-Plugin von BunkerWeb akzeptiert hat (Auth Basic, PRO-Anmelde-Plugins), oder `-`. Eine fehlgeschlagene Anmeldung, ein Dienst ohne Authentifizierung sowie eine Authentifizierung durch Ihre Anwendung, durch ein eigenes `auth_basic` oder durch ein externes `auth_request` zeigen jetzt `-`. Die Namen von PRO-Anmeldungen landen nun in Ihren Zugriffslogs, Syslog-Zielen und SIEM-Pipelines. Ein eigenes `LOG_FORMAT` bleibt unverändert: Behalten Sie dort `$remote_user`, wenn Sie den vom Client gesendeten Text wollen. Bei Upgrades von 1.6.19 und 1.6.20 ändert sich hier nichts.

!!! info "Weitere Verhaltensänderungen der 1.7-Linie"

    - `USE_LIMIT_REQ=no` wird auch bei `USE_LIMIT_REQ_GLOBAL=yes` beachtet: Die globalen Standard-URL-Regeln begrenzen einen Dienst, der sie deaktiviert hat, nicht mehr. Nur die Gesamtobergrenze von `USE_LIMIT_REQ_GLOBAL` gilt weiterhin.
    - `COOKIE_AUTO_SECURE_FLAG` fügt `Secure` zu einem Cookie hinzu, das „secure“ nur in Name, Wert, `Path` oder `Domain` erwähnt, und verdoppelt ein großgeschriebenes `SECURE`-Attribut nicht mehr.
    - `LETS_ENCRYPT_PASSTHROUGH` nimmt nur eine exakte Anfrage `/.well-known/acme-challenge/<token>` ohne Query-String aus. Eine Anfrage mit Query-String durchläuft die üblichen Zugriffsprüfungen.
    - Ein Speichervorgang, dessen Konfiguration sich nach dem Lesen seines Tokens geändert hat, antwortet mit `409` und speichert nichts. Die Dienste-Routen der API (`POST`, `PATCH`, `DELETE`, `convert`) lesen das Token selbst und unternehmen zuvor bis zu drei Versuche (zwei Wiederholungen); `PUT /global_settings/config` prüft nur, wenn der Client `config_token` sendet, ein Client ohne Token ist also nicht geschützt. Das Dienstformular, die Sammelkonvertierung und das Sammellöschen der Web-UI lesen das Token zu Beginn der Speicheranfrage: Eine Seite, die vor einem anderen Speichervorgang geöffnet wurde, wird deshalb nicht abgelehnt. Wiederholen Sie den Aufruf oder das Speichern. Siehe [API](api.md#api-surface-capability-map).
    - Eine Dienst-ID, die ein Einstellungspräfix mit einer anderen teilt (`app` und `app_api`), wird beim Anlegen, beim Umbenennen eines Dienstes (`PATCH /services/{id}` oder die Web-UI) und beim Speichern einer Konfiguration, die sie hinzufügt (`PUT /global_settings/config`), abgelehnt. Autoconf protokolliert den Konflikt nur. Ein Paar, das bereits kollidiert, lässt sich weiter speichern.
    - In der Web-UI hochgeladene Plugins werden jetzt pro Administrator-Login aufbewahrt. Ein im alten gemeinsamen Upload-Ordner verbliebenes Archiv wird nicht übernommen: Laden Sie es erneut hoch. Das Öffnen von `/plugins` leert die ausstehenden Uploads nicht mehr.
    - Eine erzwungene Let's-Encrypt-Erneuerung liefert weiter das aktuelle Zertifikat aus, bis das neue installiert ist.
    - Im All-in-One-Image startet CrowdSec ohne AppSec, wenn `CROWDSEC_APPSEC_URL` leer ist oder nicht mit `http://127.0.0.1…` oder `http://localhost…` beginnt. Die mitgelieferte Acquisition wird als `/etc/crowdsec/acquis.d/appsec.yaml.bw-disabled` beiseitegelegt und wiederhergestellt, sobald wieder eine lokale URL gesetzt ist.
    - Der lokale Cache startet nach dem Upgrade einmal leer: lua-resty-mlcache 2.8.0 benennt seine Schlüssel im gemeinsamen Speicher anders, daher werden die von der vorherigen Version gespeicherten Einträge nicht gefunden und bei Bedarf neu aufgebaut.
    - Ein Dienst lässt sich nicht mehr mit gewähltem Challenge-Anbieter (reCAPTCHA, hCaptcha, Turnstile, mCaptcha oder Cap.js) und fehlenden Schlüsseln speichern: Die API lehnt das Speichern ab, die Web-UI zeigt ihre Meldung. Ein Dienst, dessen Antibot-Einstellungen sich nicht ändern, lässt sich weiter speichern, und eine Anfrage, die einen unvollständigen Anbieter erreicht, wird verweigert.
    - `IGNORE_FAIL_SENDING_CONFIG=yes` funktioniert in `push-configs` wieder, aber ein Lauf, der eine Instanz ausgelassen hat, markiert die Änderung nicht mehr als angewendet: Der nächste Push erreicht die verpasste Instanz, sobald sie wieder da ist, und nur ein Lauf, der jede Instanz erreicht, schließt die Änderung ab. Eine Instanz, die den Push erhalten hat und ihren Reload ablehnt, lässt den Lauf weiterhin fehlschlagen.
    - `CROWDSEC_USAGE_METRICS` ist standardmäßig `yes`: Jeder Dienst mit einer Local API sendet alle 15 Minuten Nutzungsmetriken an die CrowdSec-API. Setzen Sie `no`, um nichts zu senden.
    - Die `limit`-Zähler und die Urteils-Caches von `blacklist`, `greylist` und `country` verwenden neue Schlüssel: Nach dem Upgrade starten die Zähler bei null, und jeder Client wird erneut gegen die Listen abgeglichen.
    - Beim Start wartet der Scheduler bis zu 60 Sekunden darauf, dass die API sagt, ob die Datenbank schreibgeschützt ist, bevor er die Konfiguration speichert. Kommt keine Antwort, beendet er sich mit einem Fehler, sodass eine Neustart-Richtlinie ihn wieder startet, statt das Speichern zu überspringen.
    - `POST /jobs/dispatch` benötigt die Berechtigung `job_run` auf `*`. Ein API-Benutzer ohne Admin-Rolle und ohne diese Berechtigung erhält `403`.
    - Unter SQLite, MariaDB und MySQL werden Datumsangaben jetzt in UTC gespeichert. Bei allen vier Datenbanken tragen die Datumsangaben der API ihren UTC-Versatz: `+00:00`, außer dass eine API mit einer anderen `TZ` die Daten von Instanzen, Job-Verlauf, Cache-Dateien, Diensten, Benutzern und Registrierungscodes in ihrer eigenen Zeitzone zurückgibt (`+01:00` in Paris), für denselben Zeitpunkt. Ein vor dem Upgrade von einer Komponente mit einer anderen `TZ` als UTC gespeichertes Datum bleibt um diesen Versatz verschoben: Erstellungsdaten, Job-Verlauf, Sitzungen und offene Registrierungscodes behalten ihn, während erneut geschriebene Felder (zuletzt gesehen, letzte Änderung) nach dem nächsten Schreiben stimmen. Wo alle Komponenten in UTC liefen, verschiebt sich kein Datum. PostgreSQL hat schon bisher die richtige Zeit gespeichert und liest sie weiterhin richtig, unabhängig von der Zeitzone des Datenbankservers. Eine PostgreSQL-Datenbank, die vor 1.6 angelegt wurde, behält einige Zeitstempel ohne Zeitzone (PRO-Ablauf und letzte Prüfung sowie interne Änderungsmarken). Sie stehen in der Zeitzone des Datenbankservers; ändern Sie bei einer solchen Datenbank dessen Einstellung `timezone` nicht. Dort kann eine Zeit, die in der doppelten Stunde am Ende der Sommerzeit geschrieben wurde, eine Stunde zu spät gelesen werden.
    - Ein API-Aufruf, der an alle Instanzen geht (ping, reload, stop, ban, unban), antwortet jetzt mit einem Fehler, wenn die Instanzliste leer ist oder eine Instanz übersprungen wird, wo er bisher Erfolg meldete. Prüfen Sie Skripte, die diese Routen aufrufen, bevor eine Instanz registriert ist. Siehe [API](api.md#broadcasts-to-the-instances).

!!! info "`BISCUIT_PUBLIC_KEY` und `BISCUIT_PRIVATE_KEY` gelten auch in der Web-UI"

    Wie in der API ersetzt ein Paar `BISCUIT_PUBLIC_KEY` und `BISCUIT_PRIVATE_KEY` in der Umgebung die von der Web-UI gespeicherten Schlüsseldateien. Setzen Sie beide oder keinen: Ein einzelner oder zwei nicht zusammenpassende Schlüssel stoppen die Web-UI mit einem Fehler in ihrem Log. Sind beide nicht gesetzt, werden die vorhandenen Schlüsseldateien weiter verwendet. Um die Schlüssel zu rotieren, setzen Sie das neue Paar bei der API und bei der Web-UI und starten Sie beide neu. Jedes mit dem früheren Schlüssel signierte Token wird danach abgelehnt.

    Ein abgelehnter Wert von `TOTP_ENCRYPTION_KEYS` (kein Schlüssel mit 43 Zeichen) wird jetzt im Log der Web-UI gemeldet. Ein Zwei-Faktor-Geheimnis, das die aktuellen Schlüssel nicht lesen können, blockiert die Wiederherstellungscodes nicht mehr.

!!! warning "Fedora 43 wird nicht mehr unterstützt, und NGINX wechselt auf 1.30.9"

    BunkerWeb 1.7 liefert kein Paket für Fedora 43: Dessen Repositories bieten NGINX 1.30.8 oder neuer nicht an. Wechseln Sie vor dem Upgrade auf Fedora 44. NGINX ist 1.30.9 in den Images und in jedem Linux-Paket. Unter Fedora 44 verlangt das Paket das NGINX aus den Repositories von Fedora. Ein Upgrade von einer früheren Version ersetzt NGINX daher und startet es neu.

    | BunkerWeb-Version | NGINX | NGINX unter Fedora |
    | ----------------- | ----- | ------------------ |
    | 1.6.17            | 1.30.6 | 1.30.5            |
    | 1.6.18            | 1.30.7 | 1.30.6            |
    | 1.6.19            | 1.30.8 | 1.30.7            |
    | 1.6.20            | 1.30.9 | 1.30.8            |
    | 1.7.0             | 1.30.9 | 1.30.9            |

!!! warning "Linux-Pakete: Link-Prüfungen und verschobene Upgrade-Markierungen"

    Die Dienst-Skripte und die Paket-Skripte folgen symbolischen Links in `/etc/bunkerweb`, `/var/tmp/bunkerweb`, `/var/run/bunkerweb` und `/var/log/bunkerweb` nicht mehr. Ein Laufzeitverzeichnis darf weiterhin ein Link sein, aber der Link muss root gehören und auf ein Verzeichnis zeigen, das `nginx` gehört: Jeder andere Link veranlasst das Dienst-Skript, den Start zu verweigern und den Link zu nennen. `/var/tmp/bunkerweb/tmp.env` ist jetzt `nginx:nginx` mit Modus `660`.

    Während eines Upgrades werden eine Env-Datei oder `db.sqlite3`, die ein Link ist, im Snapshot mit einer Warnung übersprungen. Die Upgrade-Markierungen wurden aus `/var/tmp` (`/var/tmp/bunkerweb_upgrade`, `/var/tmp/bunkerweb_enable_scheduler`) in das nur für root zugängliche `/var/backups/bunkerweb` verschoben; Reste in `/var/tmp` werden entfernt und nie gelesen.

!!! info "Neuer Standardwert für `DNS_RESOLVERS` bei neuen Linux-Konfigurationen"

    Wenn die Paket-Skripte und der Installer eine Konfiguration erstmals schreiben, ist `DNS_RESOLVERS` jetzt `86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1` (DNS4EU und Cloudflare) statt `9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4` (Quad9 und Google). Eine vorhandene `variables.env` behält ihren Wert. Die Abfrage des Installers lässt Sie DNS4EU, Quad9, Cloudflare, Google oder eine eigene Liste wählen. Der Standardwert `127.0.0.11` der Container-Images bleibt unverändert.

!!! info "Verhaltensänderungen des Installers"

    - Ein nativer Upgrade installiert die NGINX-Version, die das neue Paket verlangt, auch wenn NGINX gehalten (held) oder per Versionlock fixiert ist, prüft, dass beide Pakete herunterladbar sind, bevor ein Dienst gestoppt wird, und lehnt eine ältere als die installierte Version ab.
    - Der Installer fragt nicht mehr nach einer Server-IP. Übergeben Sie `--server-ip` (eine IPv4-Adresse oder einen Hostnamen), um die in den URLs ausgegebene Adresse zu wählen; der Wert wird nicht aus der Umgebung gelesen.
    - Eine Docker-Installation ersetzt bei einem erneuten Lauf mit derselben Version ein `TOTP_ENCRYPTION_KEYS`, das die Web-UI nicht verwenden kann. Benutzer mit Zwei-Faktor-Authentifizierung melden sich einmal mit einem Wiederherstellungscode an und richten sie neu ein.
    - Die mitgelieferte `bw-db` eines Docker-Stacks erhält einen Healthcheck, und `bw-scheduler` wartet darauf. Der erste erneute Lauf bei einem früher erzeugten Stack erstellt `bw-db` auf ihrem Datenvolume neu.
    - `.env.bak` behält die vorherige `DATABASE_URI` und die Passwörter: Schützen Sie die Datei oder löschen Sie sie nach dem Upgrade.

### Nach dem Upgrade {#after-the-upgrade}

Die folgenden Änderungen verhindern das Upgrade nicht und verlangen keine Schritte zu seinem Abschluss. Sie ändern jedoch die Ansicht in 1.7.

!!! warning "Zu prüfende Verhaltensänderungen"

    - **`LETS_ENCRYPT_DISABLE_PUBLIC_SUFFIXES`**: Die Warnung oben beschreibt das Verhalten in 1.7 und die erforderliche Einstellung.
    - **`ALLOWED_METHODS`**: Der Standard ist seit 1.6.14 `GET|POST|HEAD|QUERY`, und in 1.7 erzwingt ihn auch der Standardserver: Ein unbekannter `Host` oder eine Anfrage per IP mit einer anderen Methode erhält 405. Setzen Sie die Einstellung ausdrücklich, wenn Sie von 1.6.13 oder älter kommen und die alte Methodenliste benötigen.
    - **`KEEP_CONFIG_ON_RESTART`**: Der Standard wechselte von `no` zu `yes`; dadurch bleibt die bestehende Konfiguration beim Neustart erhalten, statt jedes Mal eine temporäre Konfiguration zu erzeugen. Setzen Sie `no`, um das Zurücksetzverhalten von 1.6 beizubehalten.
    - **`ANTIBOT_IGNORE_URI` und `COUNTRY_IGNORE_URI`**: 1.6 verglich ein Muster mit dem normalisierten Pfad und mit der Anfrage-URI, wie der Client sie gesendet hatte. 1.7 vergleicht nur noch mit dem normalisierten Pfad, allein oder mit angehängtem Query-String. Prüfen Sie Muster, die für die Rohform geschrieben wurden.
    - **Namen hochgeladener Dateien in benutzerdefinierten ModSecurity-Regeln** (von 1.6.15 oder älter): Die Einträge in `MULTIPART_FILENAME` sind nach dem Namen des Formularfelds indiziert. Eine Regel, die eine Datei über einen anderen Schlüssel auswählt, muss sie über den Feldnamen auswählen (zum Beispiel `MULTIPART_FILENAME:upload`).
    - **Stream-Upstream-TLS**: Ein Stream-Dienst mit `REVERSE_PROXY_SSL_VERIFY: "yes"` oder einem nicht leeren `REVERSE_PROXY_SSL_PROTOCOLS`/`REVERSE_PROXY_SSL_CIPHERS` aktiviert jetzt TLS zum Backend (`proxy_ssl on`), auch ohne Client-Zertifikatspaar. Zuvor konnten diese Einstellungen akzeptiert werden, während die Verbindung im Klartext blieb. Prüfen Sie, ob der Upstream-Port TLS spricht, oder entfernen Sie die Einstellung, um ein Klartext-Backend beizubehalten.
    - **gRPC erhält eine eigene Upstream-Identität**: gRPC liest für gegenseitiges TLS nicht mehr `REVERSE_PROXY_SSL_CLIENT_*`; stattdessen verfügt es über eigene `GRPC_SSL_CLIENT_CERT` / `GRPC_SSL_CLIENT_KEY` (oder deren `_DATA`-Varianten), ausgewählt über `GRPC_SSL_CLIENT_CERT_PRIORITY`. Gespeicherte 1.6.15-Werte von `GRPC_SSL_CERT[_DATA/_PRIORITY]` und `GRPC_SSL_KEY[_DATA]` werden automatisch in diese Namen migriert (siehe den Hinweis zur Umbenennung weiter unten).
    - **Benutzerdefinierte Header ersetzen jetzt generierte Standardwerte (#3936)**: Ein `REVERSE_PROXY_HEADERS`- oder `GRPC_HEADERS`-Eintrag mit demselben Namen wie ein generierter Header (Host, weitergegebene Client-Informationen, weitergegebene mTLS-Header, gRPC-`TE`, Reverse-Proxy-`Upgrade`/`Connection`) ersetzt diesen ohne Berücksichtigung der Groß-/Kleinschreibung, statt ihn zu duplizieren; ein explizit leerer Wert unterdrückt diesen Header. Prüfen Sie Overrides, die den generierten Wert eigentlich ergänzen und nicht ersetzen sollten.
    - **`underscores_in_headers` wird nur noch einmal ausgegeben**: `REVERSE_PROXY_UNDERSCORES_IN_HEADERS` und `GRPC_UNDERSCORES_IN_HEADERS` teilen sich jetzt eine serverweite `underscores_in_headers`-Direktive, die vom misc-Plugin gerendert wird. Fordert eine der beiden Familien sie an, gilt sie für den gesamten Dienst; benutzerdefinierte Konfigurationen, die dieselbe Direktive ausgeben, sollten überprüft werden. Reverse-Proxy-Dienste erzwingen die Direktive außerdem nicht mehr ab, sodass eine benutzerdefinierte `http`-Konfiguration mit `underscores_in_headers on;` nun auch für sie gilt.
    - **Upstream-Client-Zertifikatseinstellungen wurden in beiden Familien umbenannt**: `REVERSE_PROXY_SSL_CERT[_DATA/_PRIORITY]` / `REVERSE_PROXY_SSL_KEY[_DATA]` heißen jetzt `REVERSE_PROXY_SSL_CLIENT_CERT*` / `REVERSE_PROXY_SSL_CLIENT_KEY*`, und `GRPC_SSL_CERT[_DATA/_PRIORITY]` / `GRPC_SSL_KEY[_DATA]` heißen jetzt `GRPC_SSL_CLIENT_CERT*` / `GRPC_SSL_CLIENT_KEY*`. Gespeicherte globale und dienstbezogene Werte werden automatisch migriert; die Umbenennung ist **einseitig** — kein kontrolliertes Downgrade hat eine Rückabbildung, sodass die `CLIENT_*`-Werte kaskadiert gelöscht werden.

      Werte, die anderswo gesetzt sind — in Compose-Dateien, `variables.env`, Container-Labels oder Kubernetes-Annotationen — werden **nicht** migriert: BunkerWeb ignoriert sie mit einer Warnung, und der Upstream erhält das Client-Zertifikat dann nicht mehr. Benennen Sie sie vor dem Upgrade um; die alten Namen finden Sie so:

      ```bash
      grep -rInE '(REVERSE_PROXY|GRPC)_SSL_(CERT|KEY)(_DATA|_PRIORITY)?[:=]' .
      ```
    - **Ein dedizierter Heavy-Worker-Prozess**: `WORKER_QUEUES` ist jetzt standardmäßig `default`; lange Jobs laufen in einem zweiten Prozess, der über die neuen `WORKER_HEAVY_*`-Einstellungen gesteuert wird. Ein explizites `WORKER_QUEUES=default,heavy`-Override behält das bisherige Einzelprozess-Layout bei — ändern Sie es auf `default`, um Isolation zu erhalten, oder setzen Sie `WORKER_HEAVY_QUEUES=`, um bewusst bei einem Prozess zu bleiben. Starten Sie nach diesen Änderungen den Worker-Container, den All-In-One-Container oder beide Linux-Units `bunkerweb-worker` und `bunkerweb-worker-heavy` neu.
    - **`EXTERNAL_PLUGIN_URLS` entfernt jetzt, was es installiert hat**: Über die Einstellung heruntergeladene Plugins tragen die neue Methode `download`, und das Entfernen einer URL deinstalliert die von ihr bereitgestellten Plugins samt ihren gespeicherten Einstellungen, sobald alle verbleibenden URLs heruntergeladen werden. Von Hand hinzugefügte oder in der Web-Oberfläche hochgeladene Plugins werden nie entfernt. Vor dem Upgrade installierte Plugins werden beim ersten Verarbeiten ihrer URL umgekennzeichnet; ein Plugin, dessen URL Sie vor dem Upgrade entfernt haben, wird nicht automatisch entfernt.
    - **Vorlagen behalten Ihre ModSecurity-Werte**: die Vorlagen `low`, `medium` und `high` ersetzen keinen CRS-Schwellenwert und kein Paranoia-Level mehr, das Sie gesetzt haben. Ein Wert in einer `modsec`-Konfiguration, den eine Vorlage bisher verdeckt hat, wird nun wirksam: prüfen Sie ihn. Eine Vorlage, die Sie aus einer Kopie von `low`, `medium` oder `high` erstellt haben, behält die kopierte Regel und überschreibt weiterhin. Wenn Sie die neuen Regeln einer Vorlage in eine andere Konfiguration kopieren, ändern Sie deren Regel-IDs. Die Vorlagenregeln `900110` und `900001` entfallen, die neuen IDs sind `9803000` bis `9803003` (`medium` hat keine Regel mehr): passen Sie jedes `SecRuleRemoveById` an, das die alten nennt.
    - **Vorlagen mit `MULTISITE=no`**: die benutzerdefinierten Konfigurationen von `USE_TEMPLATE` werden jetzt angewendet. `low` hebt die CRS-Anomalie-Schwellenwerte auf 6 und 5 an, `high` hebt das Detection-Paranoia-Level auf 2 an, und `api` fügt seine CRS-Ausnahmen hinzu.
    - **Eine am Dienst gewählte Vorlage**: ein Dienst mit eigenem `USE_TEMPLATE` läuft jetzt auch in NGINX mit den Werten der Vorlage, wo eine globale Einstellung abweicht (zum Beispiel `MAX_CLIENT_SIZE` oder `ALLOWED_METHODS`). Seine `variables.env` enthält diese Werte schon vor dem Upgrade. Um den globalen Wert zu behalten, setzen Sie ihn am Dienst. Mit einem globalen `USE_TEMPLATE` hat ein global gesetzter Wert jetzt bei jedem Dienst ohne eigene Vorlage Vorrang vor der Vorlage, wo immer Sie ihn setzen: prüfen Sie diese Werte vor dem Upgrade.
    - **Ungenutzte Vorlagendateien**: 1.6 kann die Dateien einer Vorlage, die ein Dienst nicht mehr verwendet, als `manual`-Konfigurationen speichern, und 1.7 importiert eine solche in `/etc/bunkerweb/configs` verbliebene Datei beim Upgrade noch. Löschen Sie diese Dateien und Konfigurationen von Hand.
    - **`SECURITY_MODE=detect` und Basic-Authentifizierung**: der Erkennungsmodus hebt die Basic-Authentifizierung nicht mehr auf. Eine Anfrage ohne gültige Zugangsdaten erhält weiterhin 401.
    - **`SEND_FILES_MIN_TIMEOUT` wird nicht mehr gelesen**: entfernen Sie die Variable. Der Worker sendet die Dateien mit festen Lese-Timeouts: 60 Sekunden für Konfiguration, benutzerdefinierte Konfigurationen und Plugins, und für den Cache 3 Sekunden pro Dienst, mindestens 30 Sekunden (60 bei einem vollständigen Push) und höchstens 120.
    - **`IGNORE_REGEX_CHECK` am Scheduler wirkt jetzt**: Werte, die die Regex einer Einstellung bisher abgelehnt hat, werden angenommen. Ein fehlerhafter Wert kann dann die Konfigurationsprüfung scheitern lassen, und die letzte funktionierende Konfiguration bleibt.
    - **CrowdSec**: im Stream-Modus wird eine Sperre jetzt aufgehoben, sobald jede Entscheidung zu ihrer IP oder ihrem Bereich gelöscht ist. Dienste mit unterschiedlichen Szenariofiltern (`CROWDSEC_SCENARIOS_CONTAINING`, `CROWDSEC_SCENARIOS_NOT_CONTAINING`) sollten jeweils einen eigenen `CROWDSEC_API_KEY` verwenden: bei einem gemeinsamen Schlüssel lädt jede Synchronisierung alle Entscheidungen herunter.
    - **Kubernetes mit `NAMESPACES`**: der Controller listet und beobachtet jetzt nur diese Namespaces. Ein aufgeführter Namespace, den sein ServiceAccount nicht lesen kann, macht den Controller unhealthy. Außerhalb von `NAMESPACES` wird nichts gelesen. Liegt ein Gateway-Zertifikat oder der BunkerWeb-Service (in `BUNKERWEB_NAMESPACE`) in einem nicht aufgeführten Namespace, wird das Zertifikat nicht mehr ausgeliefert (sein Listener zeigt `RefNotPermitted`) und keine Adresse veröffentlicht. Nehmen Sie diese Namespaces vor dem Upgrade in `NAMESPACES` auf und geben Sie dem ServiceAccount dort seine Role.

!!! info "Ein reservierter Dienst `default-server` erscheint bei Multisite-Installationen"

    Mit `MULTISITE=yes` ist der Block für Anfragen ohne passenden Dienst — unbekannter Hostname,
    direkte IP-Adresse oder nicht bedienter `Host` — jetzt ein permanenter reservierter Diensteintrag.
    Er erscheint in der Dienstliste der Web-UI und in `GET /services` mit `reserved: true`, kann
    weder gelöscht, umbenannt noch zum Entwurf gemacht werden und zählt nie zum PRO-Dienstkontingent.
    Er lässt sich nun mit eigenem Zertifikat, TLS-Einstellungen, Antwort-Headern und Fehlerseiten
    konfigurieren. Siehe [API-Referenz](api.md#api-surface-capability-map) und
    [Web-UI](web-ui.md#the-default-server-entry).

    Bei `MULTISITE=no` wird kein Eintrag angelegt; der Standardserver wird wie unter 1.6 gerendert.

!!! info "Die Instanzregistrierung ist verfügbar und optional"

    Eine Instanz kann einen einmaligen, zeitlich begrenzten Code gegen eigene Zugangsdaten zur
    Control Plane eintauschen, statt das globale `API_TOKEN` zu teilen. Ohne Registrierung bleibt
    alles wie unter 1.6. Danach akzeptiert sie nur noch die eigenen Zugangsdaten, ohne Rückfall auf
    das gemeinsame Token. Ein In-place-Downgrade zerstört gespeicherte Zugangsdaten. Stellen Sie
    die Instanz vor dem Rollback auf das gemeinsame `API_TOKEN` zurück oder registrieren Sie sie
    danach neu. Siehe [Instanzregistrierung](web-ui.md#instance-enrollment)
    und [Registrierte Instanz startet nicht](troubleshooting.md#lost-instance-credential): Fehlt die
    Zugangsdaten-Datei bei erhaltenem restlichem Zustand, verweigert sie bis zur erneuten Registrierung
    den Start.

!!! info "`REDIS_KEEPALIVE_POOL` hat jetzt den Standardwert 64 (bis 1.6.14: 10)"

    `REDIS_KEEPALIVE_POOL` gilt pro NGINX-Worker: Die Verbindungen im stationären Betrieb liegen
    etwa bei `WORKER_PROCESSES x REDIS_KEEPALIVE_POOL x Instanzen`; dieselbe Einstellung begrenzt
    auch den eigenen Redis-Pool des API-Rate-Limiters. Ein bereits explizit gesetzter Wert bleibt
    unverändert — prüfen Sie vor dem Upgrade einer größeren Flotte, dass `maxclients` Ihres
    Redis/Valkey über dieser Summe liegt.

!!! info "Neue Funktionen in 1.7 zum Ausprobieren"

    - **Zusammengesetzte AND-Regeln** für alle drei Zugriffslisten: `BLACKLIST_RULE_1`,
      `GREYLIST_RULE_1`, `WHITELIST_RULE_1` und weitere Regeln treffen nur zu, wenn jeder Term zutrifft
      (`country:FR AND NOT ua:GoodBot`).
    - **Ein eigenes GeoIP-Plugin.** Ohne Konfiguration stammen Länder- und ASN-Datenbanken weiterhin
      aus den kostenlosen DB-IP-Lite-Ausgaben. Neu sind eine MaxMind-Subscription
      (`MAXMIND_LICENSE_KEY`, `MAXMIND_ACCOUNT_ID`), eine Stadtdatenbank (`GEOIP_CITY`) und eigene
      `.mmdb`-Dateien. Siehe [GeoIP](features.md#geoip).
    - **`BACKUP_ROTATION_STRATEGY`** bestimmt, *welche* Sicherungen erhalten bleiben, nicht wie viele.
      Standard ist `hanoi`, das durch Ausdünnen neuerer Sicherungen ältere Wiederherstellungspunkte
      erhält. `fifo` behält die Auswahl von 1.6 bei. `BACKUP_ROTATION` ändert sich nicht.
    - **Mehrere Vorlagen pro Dienst**: `USE_TEMPLATE` ist eine geordnete, durch Leerzeichen getrennte
      Liste. Spätere Vorlagen überschreiben frühere.
    - **Eine serverseitig übersetzte Web-UI** mit Sprachauswahl. Siehe
      [Übersetzungen](web-ui.md#translations-i18n).

<!-- Der Anker bleibt auf #rolling-back-to-1614 fixiert: Er wird von dieser Seite, von den vier
     Übersetzungen und aus der veröffentlichten Doku verlinkt. Die Überschrift nennt keine
     Version mehr, damit sie den nächsten N-1-Wechsel übersteht. -->
### Zurückstufung auf eine 1.6-Version {#rolling-back-to-1614}

Eine Zurückstufung ist nicht die Umkehrung eines Upgrades. Es gibt zwei Wege, und BunkerWeb sagt
Ihnen, welcher für Ihre Installation gilt, statt Sie raten zu lassen.

**Wiederherstellung aus einer Sicherung** funktioniert überall und ist der unterstützte Weg. Sie
spielt eine Sicherung, die *vor* dem Upgrade erstellt wurde, über eine geleerte Datenbank ein,
sodass alles seit dem Upgrade Geschriebene verloren geht. Das manuelle Verfahren pro Datenbank
finden Sie weiter unten unter [Rollback](#rollback).

Bevor ein In-Place-Downgrade migriert, gibt es den Namen seiner Sicherheitssicherung und den passenden Befehl `bwcli plugin backup restore` aus. Bricht der Befehl ab, bevor er ein Ergebnis meldet, führen Sie diese Wiederherstellung aus, bevor Sie irgendetwas starten.

Schlägt eine Wiederherstellung unter MariaDB oder MySQL fehl, sagt der Befehl, ob die Datenbank zurückgesetzt wurde. Wurde sie es nicht, führen Sie den ausgegebenen Befehl `bwcli plugin backup restore` aus, bevor Sie BunkerWeb starten.

**Zurückstufung ohne Neuaufsetzen** wird nur für Versions-/Engine-Kombinationen angeboten, die
nachweislich verlustfrei sind, und nur unter **SQLite und PostgreSQL**. Bei MariaDB und MySQL
lässt sich die 1.7-Migration nicht rückwärts abspielen — sie bricht mittendrin ab und hinterlässt
ein Schema, das keiner der beiden Versionen entspricht — solche Installationen müssen aus einer
Sicherung wiederhergestellt werden, unabhängig vom gewählten Ziel.

Drei Ziele sind gemessen und werden angeboten:

| Ziel | Wann Sie es wählen |
| ---- | ------------------ |
| **1.6.16** | Das neueste gemessene Ziel und der kürzeste Weg. |
| **1.6.15** | Gemessen und angeboten, für Installationen, die dort landen müssen. |
| **1.6.14** | Weiterhin gemessen und weiterhin angeboten, für Installationen, die dort landen müssen. Vier Migrationsschritte mehr als bis 1.6.15, und einer davon **verweigert den Dienst vollständig**, wenn Sie unter 1.6.15~rc3 oder neuer Entwürfe einzelner Einstellungen angelegt haben: Diese Zeilen lassen sich in 1.6.14 nicht abbilden. Der Downgrade-Befehl erkennt das und bricht ab, bevor er etwas ändert. Aktivieren oder löschen Sie die Entwürfe im RAW-Editor und führen Sie ihn erneut aus, oder stufen Sie auf 1.6.16 oder 1.6.15 zurück, die sie behalten. |

Für Versionen vor 1.6.14 sowie für 1.6.17 und neuer gibt es keine gemessene Kombination; der Befehl kann dann nur zur
Wiederherstellung aus einer Sicherung raten.

Drei Befehle, in dieser Reihenfolge:

```bash
# 1. Kann diese Installation zurückgestuft werden? Nur lesend: legt keine Datenbank an, schreibt nichts.
bwcli plugin backup preflight 1.6.15

# 2. Schreiber anhalten. Bleibt im Vordergrund, bis Sie Strg-C drücken.
bwcli plugin backup quiesce 1.6.15

# 3. In einer zweiten Shell, während Schritt 2 noch hält:
bwcli plugin backup downgrade 1.6.15            # Bericht; ändert nichts
bwcli plugin backup downgrade 1.6.15 --execute  # fragt nach Bestätigung, migriert dann
```

Ersetzen Sie `1.6.15` in allen drei Befehlen durch `1.6.16` oder `1.6.14`, um eine andere Version anzusteuern;
die Version muss in jedem Schritt dieselbe sein, denn die Haltesperre aus Schritt 2 gilt genau
für dieses Ziel.

Schritt 3 verweigert die Ausführung, sofern nicht das Anhalten aus Schritt 2 für dieselbe Version
aktiv ist, der von ihm selbst erneut ausgeführte Preflight sauber durchläuft und das
Kompatibilitäts-Manifest das Paar als getestet ausweist. Er erstellt dann sofort vor der Migration
eine eigene Sicherung und stellt sie wieder her, falls etwas schiefgeht.

Stoppen oder blockieren Sie vor dem Start alles, was direkt in die API schreibt. Das Anhalten
lässt die API dem Rest der Flotte *melden*, sie sei schreibgeschützt — darauf reagieren Scheduler,
Autoconf und die UI; ein Schreibzugriff direkt über die API mit einem gültigen Token wird dadurch
nicht blockiert.

!!! danger "Was eine Zurückstufung ohne Neuaufsetzen zerstört"
    Jedes zentral gespeicherte Zertifikat, jede anhängbare Ressource (Redirects, Upstream-Pools,
    Workflows, Ressourcengruppen), alle Anfragemetriken und die Bedrohungskarte, jeder
    registrierte Passkey und jedes gespeicherte Instanz-Credential — enrollte Instanzen müssen
    danach erneut gegen das globale `API_TOKEN` registriert werden. Benutzerspezifische
    UI-Einstellungen bleiben erhalten, verlieren aber ihre Bedeutung: 1.6.x liest sie alle als
    Spaltenlayouts pro Tabelle. Bans sind der einzige weiche Verlust: Der `sync-bans`-Job lernt sie
    von den Instanzen neu, nur ihre verbleibende Dauer geht verloren.

    Der Preflight zählt, was Ihre Installation tatsächlich enthält, und verweigert eine
    Zurückstufung ohne Neuaufsetzen, solange noch etwas Unersetzliches vorhanden ist — die Antwort
    bezieht sich also auf Ihre Daten, nicht auf das Release im Abstrakten.

**Außerhalb der Datenbank.** Job-Caches und PRO-Plugins werden beim nächsten Lauf neu aufgebaut.
Custom Configs, `www`-Inhalte, Let's-Encrypt-Status und Backup-Archive bleiben zwischen den beiden
Versionen unverändert. Externe Plugins, die eine 1.7-API benötigen, sind unter 1.6.x unbrauchbar
und müssen entfernt oder ebenfalls zurückgestuft werden.

!!! warning "Wann der Weg zurück immer eine Wiederherstellung aus einem Backup ist"

    Unabhängig von der Datenbank-Engine antwortet die Vorabprüfung mit *aus einem Backup wiederherstellen*, statt eine Zurückstufung vor Ort anzubieten, solange eines dieser Elemente existiert, weil keine frühere Version sie lesen kann:

    - Plugins, die über `EXTERNAL_PLUGIN_URLS` installiert wurden und die neue Methode `download` tragen;
    - Plugin-Archive, Plugin-Seiten oder Job-Caches, die in Teilen gespeichert sind: bei MySQL und MariaDB, wenn sie größer als `max_allowed_packet` sind, und bei jeder Engine im seltenen Fall, dass ihr Inhalt mit den Bytes beginnt, mit denen BunkerWeb einen in Teile zerlegten Wert kennzeichnet.

    In beiden Fällen wird keine Konvertierung versucht.

### Vorgehensweise

=== "Docker"

    === "Einfaches Upgrade mit dem Installationsskript"

        Dasselbe Skript, das Docker-Installationen erstellt, führt auch das Upgrade
        eines von ihm erzeugten Stacks durch. Führen Sie es in dem Verzeichnis aus,
        das Ihre `docker-compose.yml` und `.env` enthält (oder geben Sie es mit
        `--compose-dir` an):

        ```bash
        LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

        # Skript und Prüfsumme herunterladen
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
        curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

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
                * Übernimmt Geheimnisse, Host-Ports, Worker-Liste und Compose-Projektnamen aus der `.env`. Ein Upgrade kann so weder das Datenbankpasswort rotieren noch gespeicherte 2FA-Geheimnisse ungültig machen oder Ihre veröffentlichten Ports verschieben.
                * Liest die tatsächlich laufende Version aus dem Container statt dem Image-Tag zu vertrauen. So werden ein gleitender Tag (`latest`, `testing`) und ein zuvor abgebrochenes Upgrade zuverlässig erkannt.
            2. Upgrade-Entscheidung
                * Gleiche Version läuft bereits: Der Status wird ausgegeben und das Skript beendet sich.
                * Ältere Zielversion: **Abbruch**. Das Installationsskript besitzt selbst keine Downgrade-Automatik, und ein Start des Schedulers gegen ein älteres Paket mit bereits migrierter Datenbank schlägt fehl und endet in einer Neustartschleife. Siehe [Zurückstufung auf eine 1.6-Version](#rolling-back-to-1614), um zunächst die Datenbank zurückzuholen, und führen Sie das Installationsskript danach erneut mit der älteren Version aus.
                * Sonst: Rückfrage zur Bestätigung (oder direkter Ablauf mit `-y`).
            3. Sicherung vor dem Upgrade
                * Führt `bwcli plugin backup save` im Scheduler-Container aus und kopiert das Archiv auf den Host.
                * Ziel: `--backup-dir` oder ein erzeugter Pfad wie `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Bricht das Upgrade ab, wenn die Sicherung fehlschlägt — es sei denn, Sie übergeben `--no-auto-backup`.
                * Entfällt bei `worker`-, `ui`- und `api`-Stacks, die keine eigene Datenbank besitzen.
            4. Dateiaktualisierung
                * Die `.env` wird mit dem neuen Image-Tag neu geschrieben; von Hand ergänzte Einträge werden übernommen.
                * Die `docker-compose.yml` wird nur neu erzeugt, wenn sie noch dem entspricht, was das Skript geschrieben hat — lokale Änderungen bleiben also erhalten. Mit `--overwrite-compose` wird sie trotzdem neu erzeugt. Eine Kopie `.bak.<Zeitstempel>` wird in beiden Fällen angelegt.
            5. Anwenden und Überprüfen
                * `docker compose pull`, danach `docker compose up -d` — nur Container mit geändertem Image werden neu erstellt, die Ausfallzeit ist also kürzer als bei einem vollständigen `down`/`up`.
                * Schlägt der Pull fehl, wird nichts neu erstellt, der vorherige Tag in der `.env` wiederhergestellt und der laufende Stack bleibt unberührt.
                * Anschließend liest das Skript die Version erneut aus dem Container und prüft, ob der Scheduler in eine Neustartschleife geraten ist — so zeigt sich eine fehlgeschlagene Datenbankmigration.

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
                1. **Aktualisieren Sie die Docker-Compose-Datei**: Von 1.6 aus genügt ein Tag-Wechsel
                   nicht. Ergänzt werden müssen `bw-api`, `bw-worker`, `bw-jobs-broker`, die Variablen
                   `API_URL`, `API_TOKEN`, `CELERY_BROKER_URL` auf jeder Komponente sowie das Volume
                   `bw-instance-data` auf `bunkerweb`. Siehe
                   [Drei neue Komponenten für Docker, Autoconf und Kubernetes](#breaking-changes).
                   Erstellen Sie Ihre `docker-compose.yml` anhand des 1.7-Referenzstacks Ihrer
                   Integration ([Docker](integrations.md#docker),
                   [Docker autoconf](integrations.md#docker-autoconf)) neu und übernehmen Sie Ihre
                   Einstellungen, Volumes und veröffentlichten Ports.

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

=== "All-In-One (AIO)"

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
                docker pull bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

            5. **Erstellen Sie den Container neu** mit denselben Optionen und verwenden Sie dasselbe `/data`-Volume, dieselben Ports und dieselben Umgebungsvariablen wie zuvor:
                ```bash
                docker run -d \
                --name bunkerweb-aio \
                -v bw-storage:/data \
                -p 80:8080/tcp \
                -p 443:8443/tcp \
                -p 443:8443/udp \
                bunkerity/bunkerweb-all-in-one:1.7.0-alpha
                ```

        === "Docker Compose"

            6. **Aktualisieren Sie die Docker Compose-Datei**: Aktualisieren Sie die Docker Compose-Datei, um die neue Version des All-In-One-Images zu verwenden.
                ```yaml
                services:
                    bunkerweb-aio:
                        image: bunkerity/bunkerweb-all-in-one:1.7.0-alpha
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
            LATEST_VERSION=$(curl -s https://api.github.com/repos/bunkerity/bunkerweb/releases/latest | grep -oP '"tag_name": "\K(.*)(?=")')

            # Skript und Prüfsumme herunterladen
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh
            curl -fsSL -O https://github.com/bunkerity/bunkerweb/releases/download/${LATEST_VERSION}/install-bunkerweb.sh.sha256

            # Prüfsumme prüfen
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
            2. Entscheidung über das Upgrade-Szenario
                * Wenn die angeforderte Version der installierten entspricht, wird abgebrochen (es sei denn, Sie führen explizit erneut für den Status aus).
                * Wenn sich die Versionen unterscheiden, wird ein Upgrade markiert.
            3. (Optional) Automatisches Pre-Upgrade-Backup
                * Wenn `bwcli` und der Scheduler verfügbar sind und die automatische Sicherung aktiviert ist, wird eine Sicherung über das integrierte Backup-Plugin erstellt.
                * Ziel: entweder das von Ihnen mit `--backup-dir` angegebene Verzeichnis oder ein generierter Pfad wie `/var/tmp/bunkerweb-backup-YYYYmmdd-HHMMSS`.
                * Sie können dies mit `--no-auto-backup` deaktivieren (die manuelle Sicherung liegt dann in Ihrer Verantwortung).
            4. Dienste stilllegen
                * Stoppt `bunkerweb`, `bunkerweb-ui` und `bunkerweb-scheduler`, um ein konsistentes Upgrade zu gewährleisten (entspricht den Empfehlungen für das manuelle Verfahren).
            5. Entfernen von Paketsperren
                * Entfernt vorübergehend `apt-mark hold` / `dnf versionlock` für `bunkerweb` und `nginx`, damit die Zielversion installiert werden kann.
            6. Upgrade-Ausführung
                * Installiert die neue BunkerWeb-Paketversion. NGINX wird nur dann neu installiert, wenn die Ziel-BunkerWeb-Version eine andere Version fixiert: 1.6.13 und 1.6.14 fixieren NGINX 1.30.4, 1.6.15 und 1.6.16 fixieren 1.30.5, 1.6.17 fixiert 1.30.6, 1.6.18 fixiert 1.30.7 und 1.6.19 fixiert 1.30.8, während 1.7.0 1.30.9 verlangt. Das Upgrade von jeder dieser Versionen hebt NGINX daher an und startet es neu.
                * Wendet Holds/Versionlocks erneut an, um die aktualisierten Versionen einzufrieren.
            7. Abschluss & Status
                * Zeigt den systemd-Status für Kerndienste und die nächsten Schritte an.
                * Ihre Konfiguration und Datenbank bleiben unberührt – nur der Anwendungscode und die verwalteten Dateien werden aktualisiert.

            Wichtige Verhaltensweisen / Hinweise:

            * Das Upgrade kann `API_TOKEN`, `API_URL` und die Adresse des Job-Brokers (`CELERY_BROKER_URL`) zu `/etc/bunkerweb/variables.env` hinzufügen. Auf einem Host, auf dem der Scheduler und seine API laufen, wird ein nur in `api.env` gesetztes Token dorthin kopiert, zusammen mit `API_URL`, wenn `api.env` eine eigene Listen-Adresse oder einen eigenen Port ohne TLS festlegt. Das Skript ändert den Datenbankinhalt nicht.
            * Wenn die automatische Sicherung fehlgeschlagen ist (oder deaktiviert war), können Sie immer noch eine manuelle Wiederherstellung mit dem Rollback-Abschnitt unten durchführen.
            * Der Upgrade-Modus stuft NGINX nie zurück und installiert nie eine andere Version als die, die das Ziel-BunkerWeb fixiert — gegen ein nicht passendes NGINX lassen sich die Module nicht laden.
            * Protokolle zur Fehlerbehebung bleiben in `/var/log/bunkerweb/`.

        * **Verhaltensweisen je nach Installationsmodus**:

            - Das Skript verwendet beim Upgrade dieselbe Logik zur Auswahl des Installationstyps: Im Manager-Modus bleibt der Setup-Assistent deaktiviert, die API wird an `0.0.0.0` gebunden und eine freizuschaltende IP ist weiterhin erforderlich (für unbeaufsichtigte Abläufe per `--manager-ip` angeben), während der Worker-Modus die Manager-IP-Liste strikt erzwingt.
            - Manager-Upgrades können festlegen, ob der Web-UI-Dienst gestartet wird. Der API-Dienst läuft immer dort, wo der Scheduler läuft, der über ihn arbeitet, außer Sie geben `--no-api` an, um eine API auf einem anderen Host zu verwenden.
            - CrowdSec-Optionen bleiben ausschließlich Full-Stack-Upgrades vorbehalten, und das Skript prüft weiterhin Betriebssystem und CPU-Architektur, bevor Pakete verändert werden; nicht unterstützte Kombinationen erfordern nach wie vor `--force`.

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
            # Interaktiv auf 1.7.0~alpha aktualisieren (fragt nach Sicherung)
            sudo ./install-bunkerweb.sh --version 1.7.0~alpha

            # Nicht-interaktives Upgrade mit automatischer Sicherung in ein benutzerdefiniertes Verzeichnis
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --backup-dir /var/backups/bw-2025-01 -y

            # Stilles unbeaufsichtigtes Upgrade (Protokolle unterdrückt) – verlässt sich auf die standardmäßige automatische Sicherung
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha -y -q

            # Einen Probelauf (Plan) durchführen, ohne Änderungen anzuwenden
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --dry-run

            # Upgrade unter Überspringen der automatischen Sicherung (NICHT empfohlen)
            sudo ./install-bunkerweb.sh -v 1.7.0~alpha --no-auto-backup -y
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
                    sudo systemctl stop bunkerweb-api
                    sudo systemctl stop bunkerweb-worker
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
                        sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                        sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                        sudo systemctl start bunkerweb-api
                        sudo systemctl start bunkerweb-worker
                        sudo systemctl start bunkerweb-scheduler
                        sudo systemctl start bunkerweb-ui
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

=== "All-In-One (AIO)"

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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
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
                        image: bunkerity/bunkerweb:1.7.0-alpha
                        ...
                    bw-scheduler:
                        image: bunkerity/bunkerweb-scheduler:1.7.0-alpha
                        ...
                    bw-autoconf:
                        image: bunkerity/bunkerweb-autoconf:1.7.0-alpha
                        ...
                    bw-ui:
                        image: bunkerity/bunkerweb-ui:1.7.0-alpha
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
                sudo systemctl stop bunkerweb-api
                sudo systemctl stop bunkerweb-worker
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
                    sudo apt install -y --allow-downgrades bunkerweb=1.7.0~alpha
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
                    sudo dnf install -y --allowerasing bunkerweb-1.7.0~alpha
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
                    sudo systemctl start bunkerweb-api
                    sudo systemctl start bunkerweb-worker
                    sudo systemctl start bunkerweb-scheduler
                    sudo systemctl start bunkerweb-ui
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
        sudo systemctl stop bunkerweb bunkerweb-ui bunkerweb-scheduler bunkerweb-api bunkerweb-worker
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
        sudo systemctl start bunkerweb bunkerweb-api bunkerweb-worker bunkerweb-scheduler bunkerweb-ui
        ```

    8. **Downgrade von BunkerWeb**.
        - Führen Sie ein Downgrade von BunkerWeb auf die vorherige Version durch, indem Sie die gleichen Schritte wie beim Upgrade von BunkerWeb auf der Seite [Integration Linux](integrations.md#linux) befolgen.

## Eine Version überprüfen

Versionierte 1.7-Releases liefern schlüssellose GitHub-Build-Provenienzattestierungen für Image-Indizes auf Docker Hub und GHCR, Linux-Pakete auf packagecloud sowie PDF, Installationsskript und dessen Prüfsumme im GitHub-Release. Für gleitende Docker-Tags besteht diese Garantie nicht. Melden Sie sich vor der Prüfung bei der Image-Registry an.

Prüfen Sie mit GitHub CLI die heruntergeladene Datei oder den Image-Index-Digest gegen den erwarteten Quell-Tag und Commit. Der signierende Workflow ist push-docker.yml für Images, push-packagecloud.yml für Pakete und release.yml für GitHub-Release-Dateien. Prüfen Sie den tatsächlich eingesetzten Digest; Dateiname und Prüfsumme allein beweisen keine Herkunft.

Die folgenden Befehle sind Beispiele: Ersetzen Sie vor der Verwendung Version, Digest, Dateiname und Quell-Commit.

```bash
gh attestation verify 'oci://docker.io/bunkerity/bunkerweb@sha256:<index-digest>' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-docker.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './bunkerweb_1.7.1_amd64.deb' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/push-packagecloud.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'

gh attestation verify './install-bunkerweb.sh' \
  --repo bunkerity/bunkerweb \
  --signer-workflow bunkerity/bunkerweb/.github/workflows/release.yml \
  --source-ref refs/tags/v1.7.1 --source-digest '<source-commit>'
```

Für GHCR ändern Sie nur die OCI-Registry in `ghcr.io`; behalten Sie `push-docker.yml` bei. Verwenden Sie für RPM-Dateien denselben Paketsignierer. Verwenden Sie für das PDF und die Prüfsumme des Installationsskripts den Signierer der Release-Dateien.
