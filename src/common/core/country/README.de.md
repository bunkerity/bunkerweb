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
