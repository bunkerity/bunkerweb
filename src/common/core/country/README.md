The Country plugin enables geo-blocking functionality for your website, allowing you to restrict access based on the geographic location of your visitors. This feature helps you comply with regional regulations, prevent fraudulent activities often associated with high-risk regions, and implement content restrictions based on geographic boundaries.

**How it works:**

1. When a visitor accesses your website, BunkerWeb determines their country based on their IP address.
2. Your configuration specifies either a whitelist (allowed countries) or a blacklist (blocked countries).
3. If you've set up a whitelist, only visitors from countries on that list will be granted access.
4. If you've set up a blacklist, visitors from countries on that list will be denied access.
5. The result is cached to improve performance for repeat visitors from the same IP address.

### How to Use

Follow these steps to configure and use the Country feature:

1. **Define your strategy:** Decide whether you want to use a whitelist approach (allow only specific countries) or a blacklist approach (block specific countries).
2. **Configure countries or groups:** Add ISO 3166-1 alpha-2 country codes (two-letter codes like US, GB, FR) and/or supported group tokens (like `@EU`, `@SCHENGEN`) to either the `WHITELIST_COUNTRY` or `BLACKLIST_COUNTRY` setting.
3. **Apply settings:** Once configured, the country-based restrictions will apply to all visitors to your site.
4. **Monitor effectiveness:** Check the [web UI](web-ui.md) to see statistics on blocked requests by country.

### Configuration Settings

| Setting                       | Default | Context   | Multiple | Description                                                                                                                                                                          |
| ----------------------------- | ------- | --------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `WHITELIST_COUNTRY`           |         | multisite | no       | **Country Whitelist:** List of country codes and/or country-group tokens separated by spaces. Only these countries are allowed.                                                      |
| `BLACKLIST_COUNTRY`           |         | multisite | no       | **Country Blacklist:** List of country codes and/or country-group tokens separated by spaces. These countries are blocked.                                                           |
| `COUNTRY_IGNORE_URI`          |         | multisite | no       | **Ignored URI:** List of URI regex patterns separated by spaces that should bypass country checks. Patterns are matched against the normalized path, alone or followed by `?` and the query string. |
| `COUNTRY_IGNORE_HEADER_NAME`  |         | multisite | yes      | **Header name:** Name of a request header that makes the request bypass the country check. Numbered pairs: `_NAME_1` goes with `_VALUE_1`.                                           |
| `COUNTRY_IGNORE_HEADER_VALUE` |         | multisite | yes      | **Header value:** PCRE regex the header value must match. Leave empty to match on the header being present, whatever it carries.                                                     |

!!! warning "Anchor ignore patterns at the start of the path"
    `COUNTRY_IGNORE_URI` is matched twice: against the normalized path, then against that path joined with `?` and the query string the client sent. A pattern that is not anchored at the start, such as `\.css$` or `/static/`, can therefore match inside a crafted query (`/login?a=x.css`, `/login?next=/static/`) and bypass the country check. Start the pattern with `^`, and keep it from reaching past the path with `[^?]*`: `^/static/` or `^[^?]*\.css$`.

!!! warning "A header rule is a shared secret"
    Any client can send a header, so a header rule is a bearer token, not a network control. Serve it over HTTPS only, anchor the regex with `^` and `$` (the match is not anchored by default, so `abc` also matches `xabcx`), and rotate the value. When BunkerWeb sits behind a proxy, that proxy must overwrite any client-supplied copy of the header. These rules are HTTP only: a stream service carries no request headers, so nothing matches there.

### Supported Country Groups

You can use group tokens prefixed with `@`. They are expanded server-side into their member countries:

- `@EU`: European Union member states.
- `@SCHENGEN`: Schengen Area countries.
- `@EEA`: European Economic Area (`@EU` + Iceland, Liechtenstein, Norway).
- `@BENELUX`: Belgium, Netherlands, Luxembourg.
- `@DACH`: German-speaking core region (Germany, Austria, Switzerland).
- `@NORDICS`: Nordic countries (Denmark, Finland, Iceland, Norway, Sweden).
- `@USMCA`: North American USMCA trade area (United States, Canada, Mexico).
- `@FIVE_EYES`: Five Eyes intelligence alliance countries.
- `@ASEAN`: ASEAN member states in Southeast Asia.
- `@GCC`: Gulf Cooperation Council member states.
- `@G7`: Group of Seven major advanced economies.
- `@LATAM`: Latin America set used by this plugin.

!!! tip "Whitelist vs. Blacklist"
    Choose the approach that best fits your needs:

    - Use the whitelist when you want to restrict access to a small number of countries.
    - Use the blacklist when you want to block access from specific problematic regions while allowing everyone else.

!!! warning "Precedence Rule"
    If both whitelist and blacklist are configured, the whitelist takes precedence. This means the system first checks if a country is whitelisted; if not, access is denied regardless of the blacklist configuration.

!!! warning "An allowlist denies when the lookup fails"
    With `WHITELIST_COUNTRY` set, a request whose country cannot be resolved (unreadable GeoIP database, address not in the database) is denied, because an allowlist admits only a listed country. The denial is not cached, so the next request looks the address up again. A service that only uses `BLACKLIST_COUNTRY` lets such a request through.

!!! info "Country Detection"
    The country of origin comes from the database managed by the [GeoIP](#geoip) plugin. By default that is the free [DB-IP Lite](https://db-ip.com/db/download/ip-to-country-lite) database, refreshed daily; you can switch it to MaxMind or to your own database without touching this plugin.

### Example Configurations

=== "Whitelist Only"

    Allow access only from the United States, Canada, and the United Kingdom:

    ```yaml
    WHITELIST_COUNTRY: "US CA GB"
    ```

=== "Blacklist Only"

    Block access from specific countries while allowing all others:

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP"
    ```

=== "EU Access Only"

    Allow access only from European Union member states:

    ```yaml
    WHITELIST_COUNTRY: "@EU"
    ```

=== "Group + Explicit Countries"

    Allow Schengen countries plus the United Kingdom:

    ```yaml
    WHITELIST_COUNTRY: "@SCHENGEN GB"
    ```

=== "High-Risk Countries Blocked"

    Block access from countries often associated with certain cyber threats:

    ```yaml
    BLACKLIST_COUNTRY: "RU CN KP IR SY"
    ```
