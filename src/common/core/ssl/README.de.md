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
