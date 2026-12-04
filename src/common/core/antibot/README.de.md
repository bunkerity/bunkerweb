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

| Parameter                     | Standard | Kontext   | Mehrfach | Beschreibung                                                                                                                                                                                                                              |
| ----------------------------- | -------- | --------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ANTIBOT_IGNORE_URI`          |          | Multisite | nein     | Ausgeschlossene URLs: Eine durch Leerzeichen getrennte Liste von URI-Regulären Ausdrücken, die die Herausforderung umgehen sollen. Muster werden gegen den normalisierten Pfad geprüft, allein oder gefolgt von `?` und dem Query-String. |
| `ANTIBOT_INCLUDE_URI`          |          | Multisite | nein     | Eingeschlossene URLs: Durch Leerzeichen getrennte PCRE-Muster für die einzigen URIs mit Herausforderung. Leer bedeutet alle URIs. Geprüft wird der normalisierte Pfad, allein oder mit `?` und Query-String. `ANTIBOT_IGNORE_URI` hat Vorrang. |
| `ANTIBOT_IGNORE_IP`           |          | Multisite | nein     | Ausgeschlossene IPs: Eine durch Leerzeichen getrennte Liste von IP-Adressen oder CIDR-Bereichen, die die Herausforderung umgehen sollen.                                                                                                  |
| `ANTIBOT_IGNORE_RDNS`         |          | Multisite | nein     | Ausgeschlossene rDNS: Eine durch Leerzeichen getrennte Liste von Reverse-DNS-Suffixen, die die Herausforderung umgehen sollen.                                                                                                            |
| `ANTIBOT_RDNS_GLOBAL`         | `yes`    | Multisite | nein     | Nur öffentliche IPs: Wenn `yes`, werden rDNS-Prüfungen nur für öffentliche IPs durchgeführt.                                                                                                                                              |
| `ANTIBOT_IGNORE_ASN`          |          | Multisite | nein     | Ausgeschlossene ASNs: Eine durch Leerzeichen getrennte Liste von ASN-Nummern, die die Herausforderung umgehen sollen.                                                                                                                     |
| `ANTIBOT_IGNORE_USER_AGENT`   |          | Multisite | nein     | Ausgeschlossene User-Agents: Eine durch Leerzeichen getrennte Liste von User-Agent-Regex-Mustern, die die Herausforderung umgehen sollen.                                                                                                 |
| `ANTIBOT_IGNORE_HEADER_NAME`  |          | multisite | ja       | **Header-Name:** Name eines Request-Headers, der es der Anfrage erlaubt, die Antibot-Challenge zu umgehen. Nummerierte Paare: `_NAME_1` gehört zu `_VALUE_1`.                                                                             |
| `ANTIBOT_IGNORE_HEADER_VALUE` |          | multisite | ja       | **Header-Wert:** PCRE-Regex, dem der Header-Wert entsprechen muss. Leer lassen, um nur auf das Vorhandensein des Headers zu prüfen.                                                                                                       |
| `ANTIBOT_IGNORE_COUNTRY`      |          | Multisite | nein     | Ausgeschlossene Länder: Eine durch Leerzeichen getrennte Liste von ISO-3166-1-Alpha-2-Ländercodes, die die Herausforderung umgehen sollen.                                                                                                |
| `ANTIBOT_ONLY_COUNTRY`        |          | Multisite | nein     | Nur Herausforderungs-Länder: Eine durch Leerzeichen getrennte Liste von ISO-3166-1-Alpha-2-Ländercodes, die die Herausforderung erhalten müssen. Alle anderen Länder werden übersprungen.                                                 |

!!! warning "Eine Header-Regel ist ein gemeinsames Geheimnis"
    Jeder Client kann einen Header senden, eine Header-Regel ist daher ein Bearer-Token und keine Netzwerkkontrolle. Nur über HTTPS ausliefern, die Regex mit `^` und `$` verankern (die Suche ist standardmäßig nicht verankert, `abc` passt also auch auf `xabcx`) und den Wert rotieren. Steht BunkerWeb hinter einem Proxy, muss dieser jede vom Client gesendete Kopie des Headers überschreiben. Diese Regeln gelten nur für HTTP: ein Stream-Dienst überträgt keine Request-Header, dort greift also nichts.

!!! note "Verhalten der länderspezifischen Einstellungen"
      - Wenn sowohl `ANTIBOT_IGNORE_COUNTRY` als auch `ANTIBOT_ONLY_COUNTRY` gesetzt sind, hat die Ignore-Liste Vorrang – Länder, die in beiden Listen stehen, umgehen die Herausforderung.
      - Private oder unbekannte IP-Adressen umgehen die Herausforderung, wenn `ANTIBOT_ONLY_COUNTRY` gesetzt ist, da kein Ländercode ermittelt werden kann.

!!! tip "Challenge-Zustand über Subdomains hinweg teilen"
    Der Antibot-Zustand (einschließlich `turnstile`, `hcaptcha`, `recaptcha`, `mcaptcha`, `captcha`, `javascript` und `cookie`) wird im BunkerWeb-[Sitzungs-Cookie](#sessions) gespeichert. Standardmäßig ist dieses Cookie auf genau den Host beschränkt, der es gesetzt hat. Das bedeutet: Wenn ein Benutzer die Herausforderung auf `a.example.com` löst, muss er sie auf `b.example.com` erneut lösen. Damit die Herausforderung einmal für alle gleichrangigen Subdomains derselben registrierbaren Domain gelöst werden kann, setzen Sie [`SESSIONS_DOMAIN`](#sessions) **für jeden relevanten Server** auf die Parent-Domain (zum Beispiel `example.com`). `SESSIONS_DOMAIN` ist eine Multisite-Einstellung – konfigurieren Sie sie pro Server, damit nicht verwandte Mandanten auf derselben BunkerWeb-Instanz niemals ein mandantenübergreifendes `Domain`-Attribut erhalten.

!!! warning "Ignorier-Muster am Pfadanfang verankern"
    `ANTIBOT_IGNORE_URI` wird zweimal geprüft: gegen den normalisierten Pfad und dann gegen diesen Pfad, verbunden mit `?` und der vom Client gesendeten Query-String. Ein Muster ohne Anker am Anfang, etwa `\.css$` oder `/static/`, kann daher in einer manipulierten Query treffen (`/login?a=x.css`, `/login?next=/static/`) und die Challenge umgehen. Beginnen Sie das Muster mit `^` und verhindern Sie mit `[^?]*`, dass es über den Pfad hinausreicht: `^/static/` oder `^[^?]*\.css$`.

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

    | Parameter                        | Standard | Kontext   | Mehrfach | Beschreibung                                                                      |
    | :-------------------------------- | :------- | :-------- | :------- | :-------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                     | `no`     | Multisite | nein     | Antibot aktivieren: Auf `javascript` setzen, um diesen Mechanismus zu aktivieren. |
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
        - Cap.js-**Instrumentierungs-Challenges** (standardmäßig aktiv) führen vom Server geliefertes JavaScript über `eval` aus, das ein Nonce nicht autorisieren kann. BunkerWeb führt das Widget in einem isolierten, gleichdomänigen iframe aus, das das nötige `'unsafe-eval'` trägt, sodass die Haupt-Challenge-Seite eine strikte, eval-freie CSP behält — keine Konfiguration erforderlich.

    Weitere Optionen finden Sie in den [Allgemeinen Parametern](#allgemeine-parameter).

=== "ALTCHA"

    ALTCHA bietet eine Proof-of-Work-Challenge. Betreiben Sie das Browser-Widget und den Challenge-Endpunkt auf einem eigenen HTTPS-Origin wie `https://altcha.example.com` und verwenden Sie einen eigenen Verifizierungsdienst. Stellen Sie `dist/altcha.js` aus dem [offiziellen npm-Paket `altcha@2.2.4`](https://www.npmjs.com/package/altcha/v/2.2.4) unverändert als JavaScript-Modul unter `/assets/altcha.min.js` bereit. Der Frame prüft die Integrität der Datei. Stellen Sie Standard-SHA-Challenges nach v1 unter `GET /v1/challenge?apiKey=<sitekey>` bereit und verzichten Sie auf `X-Altcha-Config`-Überschreibungen. Erlauben Sie den HTTPS-Origin der geschützten Website per CORS sowohl für das Modul als auch für den Challenge-Endpunkt. Nehmen Sie Challenges und Challenge-Seiten vom gemeinsamen Caching durch Reverse-Proxy oder CDN aus.

    Verwenden Sie für den HTTPS-Ursprung des Widgets und für jeden HTTPS-Verifizierungsdienst einen DNS-Hostnamen. Lassen Sie `ANTIBOT_ALTCHA_BACKEND_URL` leer, um das Frontend zur Verifizierung zu nutzen. Ein interner HTTP-Verifizierungsdienst kann eine IP-Adresse verwenden.

    | Parameter                     | Standardwert | Kontext   | Mehrfach | Beschreibung                                                                    |
    | ----------------------------- | ------------ | --------- | -------- | ------------------------------------------------------------------------------- |
    | `USE_ANTIBOT`                 | `no`         | Multisite | nein     | Mit `altcha` diese Challenge auswählen.                                         |
    | `ANTIBOT_ALTCHA_FRONTEND_URL` |              | Multisite | nein     | HTTPS-Origin für Widget und Challenge-Endpunkt.                                 |
    | `ANTIBOT_ALTCHA_BACKEND_URL`  |              | Multisite | nein     | Interner Origin des Verifizierungsdienstes. Leer verwendet den Frontend-Origin. |
    | `ANTIBOT_ALTCHA_SITEKEY`      |              | Multisite | nein     | Öffentlicher Sitekey für den Challenge-Endpunkt.                                |
    | `ANTIBOT_ALTCHA_SECRET`       |              | Multisite | nein     | Erforderlicher serverseitiger Schlüssel für die Verifizierungsanfrage.          |

    Beide URLs müssen Origins sein, also aus Schema, Host und optionalem Port bestehen. Erlauben Sie nur BunkerWeb den Zugriff auf den Verifizierungsendpunkt, auch wenn er den Frontend-Origin nutzt. Das Widget läuft in einem isolierten Frame auf der geschützten Website.

    Das Formular sendet `altcha` und `next` an BunkerWeb. BunkerWeb sendet `POST /v1/verify/signature` mit den JSON-Feldern `"payload"` (dem Formularwert `altcha`) und `"secret"`. BunkerWeb akzeptiert ausschließlich HTTP 200 mit einem JSON-Objekt, das `"verified": true` und als `"apiKey"` den konfigurierten Sitekey als Zeichenkette enthält. Der Verifizierungsdienst muss den Nachweis und dessen Bindung an die Website prüfen, den Ablaufzeitpunkt durchsetzen und jeden Nachweis über alle Replikate hinweg atomar genau einmal einlösen.

    Das kostenlose Open-Source-Widget und SDK von ALTCHA lassen sich mit einem eigenen Verifizierungsdienst verwenden, der diesen v1-Vertrag implementiert. Sentinel ist ein separates, kostenpflichtiges Self-Hosting-Produkt. Prüfen Sie die konkrete Sentinel-Version vor dem Einsatz gegen diesen Vertrag. [ALTCHA-Lizenzen und Produktvergleich](https://altcha.org/docs/open-source-vs-paid/)

    **Helm mit Kubernetes Ingress**

    Richten Sie für einen vorhandenen, von BunkerWeb bereits erkannten Dienst `app.example.com` zuerst den geheimen Schlüssel ein. Legen Sie im Namespace des Schedulers ein Secret namens `altcha-app` mit dem Schlüssel `secret` an. Referenzieren Sie es in den folgenden Helm-Werten. Das Präfix `app.example.com_` beschränkt die Einstellung auf diesen Dienst.

    ```yaml
    scheduler:
      extraEnvs:
        - name: app.example.com_ANTIBOT_ALTCHA_SECRET
          valueFrom:
            secretKeyRef:
              name: altcha-app
              key: secret
    ```

    Ergänzen Sie den vorhandenen Ingress um diese Annotationen. Verwenden Sie pro Dienst einen eigenen Sitekey und den dazugehörigen geheimen Schlüssel. Tragen Sie hier die Origins und den Sitekey ein. Der geheime Schlüssel bleibt in der zuvor gezeigten Secret-Referenz.

    ```yaml
    metadata:
      annotations:
        bunkerweb.io/USE_ANTIBOT: "altcha"
        bunkerweb.io/ANTIBOT_ALTCHA_FRONTEND_URL: "https://altcha.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_BACKEND_URL: "https://altcha-verifier.example.com"
        bunkerweb.io/ANTIBOT_ALTCHA_SITEKEY: "app-site-key"
    ```

    Stellen Sie zur Rückkehr den vorherigen Wert von `USE_ANTIBOT` mitsamt den zugehörigen Einstellungen im Ingress wieder her. Warten Sie, bis BunkerWeb die Änderung übernommen hat, und testen Sie eine Challenge des vorherigen Anbieters. Entfernen Sie anschließend die ungenutzten ALTCHA-Einstellungen und die Secret-Referenz.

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
