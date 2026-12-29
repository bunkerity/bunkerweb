# lua-resty-session

**lua-resty-session** is a secure and flexible session library for OpenResty.

## TL;DR;

- Sessions are immutable (each save generates a new session), and lockless.
- Session data is AES-256-GCM encrypted with a key derived using HKDF-SHA256
  (in FIPS mode, it uses PBKDF2 with SHA-256 instead).
- The session has a fixed-size header that is protected with an HMAC-SHA256 MAC
  with a key derived using HKDF-SHA256 (in FIPS mode, it uses PBKDF2 with
  SHA-256 instead).
- Session data can be stored in a stateless cookie or in various backend storages.
- A single session cookie can maintain multiple sessions across different audiences
  (an audience namespaces the sessions of a cookie; it is not the `aud` claim of a token).

*Note:* Version 4.0.0 was a rewrite of this library with a lot of lessons learned
during the years. If you still use an older version, please refer to the
[old documentation](https://github.com/bungle/lua-resty-session/tree/v3.10).


## Status

This library is considered production ready.


## Synopsis

```nginx
worker_processes  1;

events {
  worker_connections 1024;
}

http {
  init_by_lua_block {
    require "resty.session".init({
      remember = true,
      audience = "demo",
      secret   = "RaJKp8UQW1",
      storage  = "cookie",
    })
  }

  server {
    listen       8080;
    server_name  localhost;
    default_type text/html;

    location / {
      content_by_lua_block {
        ngx.say([[
          <html>
          <body>
            <a href=/start>Start the test</a>
          </body>
          </html>
        ]])
      }
    }

    location /start {
      content_by_lua_block {
        local session = require "resty.session".new()
        session:set_subject("OpenResty Fan")
        session:set("quote", "The quick brown fox jumps over the lazy dog")
        local ok, err = session:save()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session started (%s)</p>
            <p><a href=/started>Check if it really was</a></p>
          </body>
          </html>
        ]], err or "no error"))
      }
    }

    location /started {
      content_by_lua_block {
        local session, err = require "resty.session".start()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session was started by %s (%s)</p>
            <p><blockquote>%s</blockquote></p>
            <p><a href=/modify>Modify the session</a></p>
          </body>
          </html>
        ]],
          session:get_subject() or "Anonymous",
          err or "no error",
          session:get("quote") or "no quote"
        ))
      }
    }

    location /modify {
      content_by_lua_block {
        local session, err = require "resty.session".start()
        session:set_subject("Lua Fan")
        session:set("quote", "Lorem ipsum dolor sit amet")
        local _, err_save = session:save()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session was modified (%s)</p>
            <p><a href=/modified>Check if it is modified</a></p>
          </body>
          </html>
        ]], err or err_save or "no error"))
      }
    }

    location /modified {
      content_by_lua_block {
        local session, err = require "resty.session".start()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session was started by %s (%s)</p>
            <p><blockquote>%s</blockquote></p>
            <p><a href=/destroy>Destroy the session</a></p>
          </body>
          </html>
        ]],
          session:get_subject() or "Anonymous",
          err or "no error",
          session:get("quote")  or "no quote"
        ))
      }
    }

    location /destroy {
      content_by_lua_block {
        local ok, err = require "resty.session".destroy()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session was destroyed (%s)</p>
            <p><a href=/destroyed>Check that it really was?</a></p>
          </body>
          </html>
        ]], err or "no error"))
      }
    }

    location /destroyed {
      content_by_lua_block {
        local session, err = require "resty.session".open()

        ngx.say(string.format([[
          <html>
          <body>
            <p>Session was really destroyed, you are known as %s (%s)</p>
            <p><a href=/>Start again</a></p>
          </body>
          </html>
        ]],
          session:get_subject() or "Anonymous",
          err or "no error"
        ))
      }
    }
  }
}
```


# Table of Contents

* [Installation](#installation)
    * [Using OpenResty Package Manager (opm)](#using-openresty-package-manager-opm)
    * [Using LuaRocks](#using-luarocks)
* [Configuration](#configuration)
    * [Session Configuration](#session-configuration)
    * [Choosing the Storage](#choosing-the-storage)
    * [Cookie Storage Configuration](#cookie-storage-configuration)
    * [Session Revocation Configuration](#session-revocation-configuration)
    * [Session Exchange Configuration](#session-exchange-configuration)
    * [Session Revocation by Sid or Subject](#session-revocation-by-sid-or-subject)
    * [Reused Sessions](#reused-sessions)
    * [Running on Several Servers](#running-on-several-servers)
    * [Session Storage Cache](#session-storage-cache)
    * [DSHM Storage Configuration](#dshm-storage-configuration)
    * [File Storage Configuration](#file-storage-configuration)
    * [Memcached Storage Configuration](#memcached-storage-configuration)
    * [MySQL / MariaDB Storage Configuration](#mysql--mariadb-storage-configuration)
    * [Postgres Configuration](#postgres-configuration)
    * [Redis Configuration](#redis-configuration)
        * [Single Redis Configuration](#single-redis-configuration)
        * [Redis Sentinels Configuration](#redis-sentinels-configuration)
        * [Redis Cluster Configuration](#redis-cluster-configuration)
    * [SHM Configuration](#shm-configuration)
* [API](#api)
    * [Initialization](#initialization)
        * [session.init](#sessioninit)
    * [Constructors](#constructors)
        * [session.new](#sessionnew)
    * [Helpers](#helpers)
        * [session.open](#sessionopen)
        * [session.start](#sessionstart)
        * [session.logout](#sessionlogout)
        * [session.destroy](#sessiondestroy)
        * [session.revoke](#sessionrevoke)
    * [Instance Methods](#instance-methods)
        * [session:open](#sessionopen-1)
        * [session:save](#sessionsave)
        * [session:touch](#sessiontouch)
        * [session:refresh](#sessionrefresh)
        * [session:logout](#sessionlogout-1)
        * [session:destroy](#sessiondestroy-1)
        * [session:close](#sessionclose)
        * [session:set_data](#sessionset_data)
        * [session:get_data](#sessionget_data)
        * [session:set](#sessionset)
        * [session:get](#sessionget)
        * [session:set_audience](#sessionset_audience)
        * [session:get_audience](#sessionget_audience)
        * [session:set_subject](#sessionset_subject)
        * [session:get_subject](#sessionget_subject)
        * [session:set_sid](#sessionset_sid)
        * [session:get_sid](#sessionget_sid)
        * [session:set_issuer](#sessionset_issuer)
        * [session:get_issuer](#sessionget_issuer)
        * [session:get_property](#sessionget_property)
        * [session:set_remember](#sessionset_remember)
        * [session:get_remember](#sessionget_remember)
        * [session:is_existing](#sessionis_existing)
        * [session:is_stale](#sessionis_stale)
        * [session:is_reused](#sessionis_reused)
        * [session:get_reused](#sessionget_reused)
        * [session:is_closed](#sessionis_closed)
        * [session:clear_request_cookie](#sessionclear_request_cookie)
        * [session:set_headers](#sessionset_headers)
        * [session:set_request_headers](#sessionset_request_headers)
        * [session:set_response_headers](#sessionset_response_headers)
        * [session.info:set](#sessioninfoset)
        * [session.info:get](#sessioninfoget)
        * [session.info:save](#sessioninfosave)
* [Cookie Format](#cookie-format)
* [Data Encryption](#data-encryption)
* [Cookie Header Authentication](#cookie-header-authentication)
* [Custom Storage Interface](#custom-storage-interface)
* [License](#license)


# Installation

## Using OpenResty Package Manager (opm)

```bash
❯ opm get bungle/lua-resty-session
```

The OPM repository for `lua-resty-session` is located at https://opm.openresty.org/package/bungle/lua-resty-session/.

Also check the dependencies for each storage (there may be additional dependencies).

## Using LuaRocks

```bash
❯ luarocks install lua-resty-session
```

The LuaRocks repository for `lua-resty-session` is located at https://luarocks.org/modules/bungle/lua-resty-session.

Also check the dependencies for each storage (there may be additional dependencies).


# Configuration

The configuration can be divided into the generic session configuration and
the server side storage configuration.

Here is an example:

```lua
init_by_lua_block {
  require "resty.session".init({
    remember = true,
    store_metadata = true,
    secret = "RaJKp8UQW1",
    secret_fallbacks = {
      "X88FuG1AkY",
      "fxWNymIpbb",
    },
    storage = "postgres",
    postgres = {
      username = "my-service",
      password = "kVgIXCE5Hg",
      database = "sessions",
    },
  })
}
```


## Session Configuration

Session configuration can be passed to [initialization](#initialization), [constructor](#constructors),
and [helper](#helpers) functions.

Here are the possible session configuration options:

| Option                       |   Default    | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
|------------------------------|:------------:|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `secret`                     |    `nil`     | The secret used for the key derivation. The secret is hashed with SHA-256 before using it. E.g. `"RaJKp8UQW1"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `secret_fallbacks`           |    `nil`     | An array of secrets that can be used as alternative secrets (when doing key rotation), e.g. `{ "6RfrAYYzYq", "MkbTkkyF9C" }`.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ikm`                        |   (random)   | Initial keying material (or ikm) can be specified directly (without using a secret) with exactly 32 bytes of data. E.g. `"5ixIW4QVMk0dPtoIhn41Eh1I9enP2060"`.                                                                                                                                                                                                                                                                                                                                                                                                           |
| `ikm_fallbacks`              |    `nil`     | An array of initial keying materials that can be used as alternative keys (when doing key rotation), e.g. `{ "QvPtlPKxOKdP5MCu1oI3lOEXIVuDckp7" }`.                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `cookie_prefix`              |    `nil`     | The cookie prefix, use `nil`, `"__Host-"` or `"__Secure-"`. Both prefixes set `cookie_secure` to `true`, and `"__Host-"` also sets `cookie_path` to `"/"` and removes `cookie_domain`.                                                                                                                                                                                                                                                                                                                                                                                  |
| `cookie_name`                | `"session"`  | The session cookie name, e.g. `"session"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `cookie_path`                |    `"/"`     | The cookie path, e.g. `"/"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `cookie_domain`              |    `nil`     | The cookie domain, e.g. `"example.com"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `cookie_http_only`           |    `true`    | Mark the cookie as HTTP only, use `true` or `false`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `cookie_secure`              |    `nil`     | Mark the cookie as secure, use `nil`, `true` or `false`. It is always `true` when `cookie_prefix` is `"__Host-"` or `"__Secure-"`, when `cookie_same_site` is `"None"`, or when `cookie_same_party` is `true`.                                                                                                                                                                                                                                                                                                                                                          |
| `cookie_priority`            |    `nil`     | The cookie priority, use `nil`, `"Low"`, `"Medium"`, or `"High"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `cookie_same_site`           |   `"Lax"`    | The cookie same-site policy, use `nil`, `"Lax"`, `"Strict"`, `"None"`, or `"Default"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `cookie_same_party`          |    `nil`     | Mark the cookie with the same party flag, use `nil`, `true`, or `false`. When `true`, `cookie_secure` is set to `true`, and `cookie_same_site` cannot be `"Strict"` (an error is raised).                                                                                                                                                                                                                                                                                                                                                                               |
| `cookie_partitioned`         |    `nil`     | Mark the cookie with the partitioned flag, use `nil`, `true`, or `false`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `remember`                   |   `false`    | Enable or disable persistent sessions, use `nil`, `true`, or `false`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `remember_safety`            |  `"Medium"`  | The remember cookie key derivation complexity, use `nil`, `"None"` (fast), `"Low"`, `"Medium"`, `"High"` or `"Very High"` (slow).                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `remember_cookie_name`       | `"remember"` | The persistent session cookie name, e.g. `"remember"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `audience`                   | `"default"`  | The session audience, e.g. `"my-application"`: the namespace of the session within the cookie, not the `aud` claim of a token.                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `subject`                    |    `nil`     | The session subject, e.g. `"john.doe@example.com"`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `enforce_same_subject`       |   `false`    | When set to `true`, audiences need to share the same subject. The library removes non-subject matching audience data on save.                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `stale_ttl`                  |     `10`     | When the session is saved, a new session with a new session id is created. With server-side storage, the stale ttl specifies how long the data of the old session is kept in the storage after the save, e.g. `10` (in seconds). It also specifies how long the old session can still be read with `exchange_once`, and it is added to the lifetime of the exchange records and of the revocation marks. Without `exchange_once`, an old cookie session stays valid until its own timeouts pass.                                                                        |
| `exchange_once`              |   `false`    | When set to `true`, a session can be saved (exchanged for a new session id) only once: the first save wins, and the old session can only be read until `stale_ttl` passes. See [Session Exchange Configuration](#session-exchange-configuration).                                                                                                                                                                                                                                                                                                                       |
| `revoke`                     |    `nil`     | The kinds of revocations that the sessions are checked against when they are opened, use `"sid"` and `"subject"`, e.g. `{ "sid" }`. See [Session Revocation by Sid or Subject](#session-revocation-by-sid-or-subject).                                                                                                                                                                                                                                                                                                                                                  |
| `revoke_reuse`               |   `false`    | When set to `true`, a reused cookie session revokes the sessions that it was exchanged for (and its sids with `revoke` of `"sid"`). Also turns on `exchange_once`. Requires cookie sessions: an error is raised when `storage` is set. See [Reused Sessions](#reused-sessions).                                                                                                                                                                                                                                                                                         |
| `idling_timeout`             |    `900`     | The idling timeout specifies how long the session can be inactive until it is considered invalid, e.g. `900` (15 minutes) (in seconds), `0` disables the checks and touching.                                                                                                                                                                                                                                                                                                                                                                                           |
| `rolling_timeout`            |    `3600`    | The rolling timeout specifies how long the session can be used until it needs to be renewed, e.g. `3600` (an hour) (in seconds), `0` disables the checks and rolling.                                                                                                                                                                                                                                                                                                                                                                                                   |
| `absolute_timeout`           |   `86400`    | The absolute timeout limits how long the session can be renewed, until re-authentication is required, e.g. `86400` (a day) (in seconds), `0` disables the checks.                                                                                                                                                                                                                                                                                                                                                                                                       |
| `remember_rolling_timeout`   |   `604800`   | The remember rolling timeout specifies how long the persistent session can be used until it needs to be renewed, e.g. `604800` (a week) (in seconds), `0` disables the checks and rolling.                                                                                                                                                                                                                                                                                                                                                                              |
| `remember_absolute_timeout`  |  `2592000`   | The remember absolute timeout limits how long the persistent session can be renewed, until re-authentication is required, e.g. `2592000` (30 days) (in seconds), `0` disables the checks.                                                                                                                                                                                                                                                                                                                                                                               |
| `hash_storage_key`           |   `false`    | Whether to hash or not the storage key. With the storage key hashed, it is impossible to decrypt the data on the server side without having a cookie too, use `nil`, `true` or `false`.                                                                                                                                                                                                                                                                                                                                                                                 |
| `hash_subject`               |   `false`    | Whether to hash or not the subject when `store_metadata` is enabled, e.g. for PII reasons.                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `store_metadata`             |   `false`    | Whether to also store metadata of sessions, such as collecting data of sessions for a specific audience belonging to a specific subject.                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `touch_threshold`            |     `60`     | The touch threshold controls how frequently or infrequently the `session:refresh` touches the cookie, e.g. `60` (a minute) (in seconds).                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `compression_threshold`      |    `1024`    | The compression threshold controls when the data is deflated, e.g. `1024` (a kilobyte) (in bytes), `0` disables compression.                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `bind`                       |    `nil`     | Bind the session to data acquired from the HTTP request or connection, use `ip`, `scheme`, `user-agent`. E.g. `{ "scheme", "user-agent" }` will calculate the MAC utilizing also the HTTP request `Scheme` and `User-Agent` header. An empty table (`{}`) means no binding. See [Cookie Header Authentication](#cookie-header-authentication).                                                                                                                                                                                                                          |
| `request_headers`            |    `nil`     | A set of headers to send to the upstream, use `id`, `audience`, `subject`, `timeout`, `idling-timeout`, `rolling-timeout`, `absolute-timeout`. E.g. `{ "id", "timeout" }` will set `Session-Id` and `Session-Timeout` request headers when `set_headers` is called.                                                                                                                                                                                                                                                                                                     |
| `response_headers`           |    `nil`     | A set of headers to send to the downstream, use `id`, `audience`, `subject`, `timeout`, `idling-timeout`, `rolling-timeout`, `absolute-timeout`. E.g. `{ "id", "timeout" }` will set `Session-Id` and `Session-Timeout` response headers when `set_headers` is called.                                                                                                                                                                                                                                                                                                  |
| `storage`                    |    `nil`     | The storage is responsible for storing the session data, use `nil`, `false`, or `"cookie"` (data is stored in the cookie), `"dshm"`, `"file"`, `"memcached"` (or `"memcache"`), `"mysql"` (or `"mariadb"`), `"postgres"` (or `"postgresql"`), `"redis"`, or `"shm"`, or a name of a custom module (`"custom-storage"`), or a `table` that implements the session storage interface. Both in `session.init` and per call: `false` or `"cookie"` passed to e.g. `session.new` or `session.open` overrides a storage configured with `session.init`, while `nil` keeps it. |
| `storage_cache_ttl`          |     `0`      | The worker-local cache TTL for the session data of server-side storage sessions (in seconds), `0` disables it. See [Session Storage Cache](#session-storage-cache).                                                                                                                                                                                                                                                                                                                                                                                                     |
| `storage_cache_size`         |    `1024`    | The worker-local cache size for the session data of server-side storage sessions. The cache is shared by all the configurations of a worker, and its size is set by the first configuration that enables it.                                                                                                                                                                                                                                                                                                                                                            |
| `revocation`                 |    `nil`     | The storage used for the cookie session revocation records. Use `nil` or `false` to disable, a storage name such as `"shm"`, `"redis"`, `"mysql"`, or `"postgres"`, a custom storage module name, or a storage `table` with `set`/`get` methods. Both in `session.init` and per call: `false` passed to e.g. `session.new` or `session.open` overrides a revocation configured with `session.init`, while `nil` keeps it.                                                                                                                                               |
| `revocation_fail_mode`       |   `"open"`   | Whether a session is trusted when the revocation store cannot be read, use `"open"` (treat as not revoked) or `"closed"` (reject the session). Writes return their errors in both modes.                                                                                                                                                                                                                                                                                                                                                                                |
| `revocation_cache_ttl`       |     `5`      | The worker-local cache TTL for successful revocation lookups (`true`/`false`) (in seconds). Set to `0` to disable. This is the maximum stale window before a worker observes a revocation written elsewhere.                                                                                                                                                                                                                                                                                                                                                            |
| `revocation_error_cache_ttl` |     `5`      | The worker-local cache TTL for revocation store errors (in seconds). Set to `0` to disable. `"open"` caches not-revoked; `"closed"` caches the error.                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `revocation_cache_size`      |    `1024`    | The worker-local cache size for the revocation lookups, and for the revocation store errors (a cache of its own). The caches are shared by all the configurations of a worker, and the size of each is set by the first configuration that enables it.                                                                                                                                                                                                                                                                                                                  |
| `dshm`                       |    `nil`     | The configuration for the dshm storage, e.g. `{ prefix = "sessions" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `file`                       |    `nil`     | The configuration for the file storage, e.g. `{ path = "/tmp", suffix = "session" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `memcached`                  |    `nil`     | The configuration for the memcached storage (or `memcache`), e.g. `{ prefix = "sessions" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `mysql`                      |    `nil`     | The configuration for the MySQL / MariaDB storage (or `mariadb`), e.g. `{ database = "sessions" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `postgres`                   |    `nil`     | The configuration for the Postgres storage (or `postgresql`), e.g. `{ database = "sessions" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `redis`                      |    `nil`     | The configuration for the Redis / Redis Sentinel / Redis Cluster storages, e.g. `{ prefix = "sessions" }` (see below).                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `shm`                        |    `nil`     | The configuration for the shared memory storage, e.g. `{ zone = "sessions" }`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `["custom-storage"]`         |    `nil`     | The custom storage (loaded with `require "custom-storage"`) configuration.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |


## Choosing the Storage

The session data can be kept in the cookie (`storage = "cookie"`, the
default), in the cookie with a revocation storage (`revocation`), or in a
server-side storage (`storage`, e.g. `"redis"`):

|                                         | Cookie                                  | Cookie + `revocation`                                                                                 | Server-side storage                                                                                                |
|-----------------------------------------|-----------------------------------------|-------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| **Infrastructure**                      | none                                    | a storage for small records that expire                                                               | a storage for all the session data                                                                                 |
| **I/O per request**                     | none                                    | 1 lookup on `open` (cached), and 1 per `revoke` kind                                                  | 1 read on `open` (can be cached), and 1 per `revoke` kind, 1 write per save                                        |
| **Cookie size**                         | grows with the data (split into chunks) | grows with the data (split into chunks)                                                               | small, whatever the data                                                                                           |
| **Large data (e.g. OIDC tokens)**       | poor                                    | poor                                                                                                  | good                                                                                                               |
| **Logout ends copies of the cookie**    | no, they stay valid until they time out | yes, at once on the worker, elsewhere within `revocation_cache_ttl`                                   | yes, at once on the worker, elsewhere within `storage_cache_ttl` (off by default)                                  |
| **Revocation by sid or subject**        | no                                      | yes                                                                                                   | yes                                                                                                                |
| **`exchange_once`**                     | no                                      | yes                                                                                                   | yes                                                                                                                |
| **Reuse detection**                     | no                                      | yes                                                                                                   | no: the old session is deleted after `stale_ttl`, so a reused cookie is missing                                    |
| **Storage outage**                      | not affected                            | `revocation_fail_mode` decides whether the sessions are trusted (lookups still cached are used first) | the sessions do not open, except those in the storage cache (`storage_cache_ttl`), which can be read but not saved |
| **Kept on the server**                  | nothing                                 | revocation and exchange records                                                                       | the encrypted session data                                                                                         |
| **Records lost (e.g. evicted)**         | -                                       | a revoked cookie is valid again                                                                       | the session is gone (logged out)                                                                                   |
| **`session.info`**                      | in the cookie, `info:save` is a `save`  | in the cookie, `info:save` is a `save`                                                                | in the storage, `info:save` sends no cookie                                                                        |
| **Listing sessions (`store_metadata`)** | no                                      | no                                                                                                    | yes                                                                                                                |
| **Best for**                            | small data, short timeouts              | data that fits in a cookie, when a logout has to end the session                                      | large data, `session.info` without new cookies, listing sessions                                                   |

- With cookie sessions, a logout only clears the cookie of that browser, and
  a copy of the cookie (e.g. from a log, or stolen) stays valid until its
  idling, rolling, or absolute timeout passes. Keep the timeouts short, or use
  a revocation storage.
- A revocation storage must not drop records before they expire (see
  [Running on Several Servers](#running-on-several-servers)), and
  `revocation_fail_mode` decides whether the sessions are trusted (`"open"`)
  or rejected (`"closed"`) when it cannot be read (see
  [Session Revocation Configuration](#session-revocation-configuration)).
- With server-side storage, the session is deleted on logout, so a revocation
  storage is not used (`revocation` is ignored).

See also [Session Exchange Configuration](#session-exchange-configuration),
[Session Revocation by Sid or Subject](#session-revocation-by-sid-or-subject),
[Reused Sessions](#reused-sessions), and
[Session Storage Cache](#session-storage-cache).


## Cookie Storage Configuration

When storing data in the cookie, there is no additional configuration required,
just set the `storage` to `nil`, `false`, or `"cookie"`. A `false` or `"cookie"`
passed to a constructor or a helper (e.g. `session.open`) also overrides a
storage configured with `session.init`.


## Session Revocation Configuration

Cookie (stateless) sessions are self-contained: once issued, a cookie remains
valid until it expires according to the configured timeouts. Revocation adds
an optional storage-backed denylist so that destroyed sessions are rejected
immediately, without waiting for the cookie to expire.

Revocation is only available when the session data is stored in the cookie
(`storage` is `nil`, `false`, or `"cookie"`). Select the backend explicitly with
`revocation = "dshm"`, `"file"`, `"memcached"`, `"mysql"`, `"postgres"`,
`"redis"`, or `"shm"`. The backend uses its normal configuration section and
the same storage `set`/`get` contract used for session data. Custom storage
module names and pre-built storage tables are also supported. Setting
`revocation = false` or leaving it unset disables revocation. A `false` passed to
a constructor or a helper (e.g. `session.open`) also overrides a revocation
configured with `session.init`.

On every `session:open`, the library checks a worker-local LRU cache for
the storage key of the session identifier (the base64url encoded session
identifier, or its hash with `hash_storage_key`). On a cache miss, it checks the
configured store.
A successful lookup (`true`/`false`) is cached for `revocation_cache_ttl`
seconds. Store unavailability is cached for `revocation_error_cache_ttl`
seconds: `"open"` caches not-revoked, and `"closed"` caches the error, so a
burst of requests does not retry the store on every lookup. The errors are
cached apart from the lookups, so that the errors of an outage do not evict the
lookups that are still cached. Each cache holds `revocation_cache_size` entries.

The caches are shared by the configurations of a worker, and each is created by
the first configuration that enables it, so its size is set by that
configuration. Their entries are keyed by the cookie name and the storage key
of the session identifier. Configurations that use
different revocation storages should use different cookie names, so that the
state of a session cached from one storage is not used with the other.

A session revoked on another worker or server can still be read and touched
until the cached lookup expires, but when a session that was opened with a
cached lookup is saved, the store is checked first, so that the save cannot
exchange a revoked session for a new one.

`session:destroy` (including a last-audience `session:logout`) does not read the
store before it revokes. A cached `true` means the identifier is already revoked
and no store write is made. Otherwise the identifier is written to the selected
storage with a TTL equal to the remaining session lifetime (rolling and absolute
timeouts), and the local cache is updated immediately. When the write fails, the
failure is cached for the same identifier under `revocation_error_cache_ttl`, so
the next lookup sees it instead of the store. The revocation mark is a
lightweight sentinel; no session payload is stored.

With `exchange_once`, the destroy instead revokes the exchange chain: it adds
the revocation mark to the exchange record of the session (with the atomic add,
without the cache shortcut), and when the session was already exchanged, it
follows the records and revokes the sessions that it was exchanged for too.
These records are kept for a whole rolling timeout (at most the remaining
absolute timeout), plus `stale_ttl`, so that they also cover the sessions that
the session was exchanged for.

Use `revocation_fail_mode` to control whether a session is trusted when the
revocation storage cannot be read:

- `"open"` (default): log a warning and treat the session as not revoked.
- `"closed"`: reject the session (`session:open` fails).

The fail mode only applies to reading the revocation storage. When a write
fails, the result is the same in both modes: `session:destroy` (and
`session:logout` of the last audience) still clears the cookies and closes the
session, but returns `nil` and the error, as a copy of the cookie is not
revoked.

Revocation applies to `session:destroy` (and `session:logout` when it destroys
the last audience). It does not revoke the previous session identifier on
`session:save` (session rotation) or partial `session:logout` (multiple
audiences). After rotation or partial logout, the previous cookie remains
usable until its timeout elapses, unless `exchange_once` is enabled (see
[Session Exchange Configuration](#session-exchange-configuration)).

Examples:

```lua
-- Redis denylist
require("resty.session").init({
  storage = "cookie",
  revocation = "redis",
  redis = {
    host = "127.0.0.1",
    password = "secret",
    prefix = "sessions",
  },
})

-- Shared memory denylist
require("resty.session").init({
  storage = "cookie",
  revocation = "shm",
  shm = {
    zone = "sessions",
    prefix = "revocations",
  },
})

-- MySQL denylist
require("resty.session").init({
  storage = "cookie",
  revocation = "mysql",
  mysql = {
    host = "127.0.0.1",
    database = "sessions",
    username = "session",
    password = "secret",
  },
})
```

The same pattern works for `"dshm"`, `"file"`, `"memcached"`, and `"postgres"`.


## Session Exchange Configuration

Every `session:save` exchanges the session for a new one with a new session id.
By default, the old session can still be used, and saved again, until it times
out (server-side storage removes it after `stale_ttl`). Two requests that save
the same session at the same time, or someone who replays an old cookie, can
each get a new session of their own.

With `exchange_once = true`, a session can be exchanged only once:

- The first save of a session wins. A later save of the same session returns
  `nil, "session is stale"` and sends no cookie (the response of the winning
  request carries the new cookie).
- The old session can still be read until `stale_ttl` passes, so that requests
  that were sent with the old cookie at the same time keep working, but it
  cannot be saved anymore. `session:refresh` and `session:touch` of such a
  session return `true` without sending a cookie. `session:is_stale` tells
  whether the session is known to be stale.
- `session.info:save` of such a session returns `nil, "session is stale"`
  (with server-side storage it checks the storage first, as saving the info of
  the old session would keep it for its whole lifetime).
- After `stale_ttl`, the old session is rejected.
- A session that was revoked (destroyed or logged out) by another request after
  it was opened is not stale: `session:save`, `session:refresh`,
  `session:touch`, and `session.info:save` return `nil, "session revoked"`.
- `session:destroy` (and `session:logout` when it destroys the last audience)
  also revokes the sessions that the destroyed session was exchanged for, so a
  save that raced with a logout cannot keep the user logged in.
- `session:logout` of one audience of a session that has several audiences
  saves the session, so it can also return `nil, "session is stale"`. The
  audience is then not logged out, but the response of the other request
  carries the new cookie, and retrying the logout works.

Each save writes one record for the old session id with an atomic add (only if
it does not exist yet). The record stores the time from which the old session
is revoked and the key of the session it was exchanged for:

- Server-side storage sessions keep the record in the session storage, next to
  the session data, under a key derived from the session key. It lives
  `stale_ttl` plus a few seconds.
- Cookie sessions keep the record in the revocation storage under the revocation
  key of the session, so `revocation` must be configured. As a cookie cannot be
  expired on the server, the record lives as long as the old cookie could still
  be used: the remaining rolling and absolute timeouts, but at most
  `idling_timeout` (the `remember_*` timeouts for the remember cookie), plus
  `stale_ttl`. When the record cannot be written, the save fails (in both
  revocation fail modes), as without the record the session could be exchanged
  again.

The revocation storage then holds the keys of live sessions too (the sessions
that a session was exchanged for). With the default `hash_storage_key = false`,
these keys are base64url encoded session ids. Set `hash_storage_key = true` to
store hashes of the session ids instead.

All the built-in storages implement the atomic add. With a custom storage that
does not (see [Custom Storage Interface](#custom-storage-interface)), enabling
`exchange_once` raises an error.

Things to be aware of:

- A request that is sent with the old cookie, but arrives after `stale_ttl` has
  passed (e.g. a slow upload, or a retry), is rejected. Applications that send
  many requests at the same time (e.g. single-page applications) may want a
  longer `stale_ttl`, such as `30` to `60` seconds. The old session can only be
  read during that time.
- `session:touch` (and so `session:refresh`) checks the storage before it sends
  the session cookie again, so that it does not send the old cookie of a session
  that another request has exchanged (or returns `"session revoked"` for a
  session revoked elsewhere). This costs one storage lookup per touch, and
  touches are limited by `touch_threshold`.
- With cookie sessions, a worker may see an exchange (or a revocation) made by
  another worker or server up to `revocation_cache_ttl` seconds late. The save
  itself always checks the storage.
- The record stores absolute times, so the clocks of the servers need to be
  roughly in sync.
- `exchange_once` does not protect against a stolen cookie. If someone saves a
  stolen cookie first, the cookie of the user becomes stale. A logout with it
  revokes the sessions that it was exchanged for only until `stale_ttl` passes,
  as after that the old session cannot be opened anymore. The sessions of the
  stolen cookie then stay valid until they time out, unless the application
  reacts to the reuse of the old cookie (see [Reused Sessions](#reused-sessions)).

```lua
require("resty.session").init({
  storage = "redis",
  exchange_once = true,
})

-- or with cookie sessions
require("resty.session").init({
  storage = "cookie",
  revocation = "redis",
  exchange_once = true,
})
```


## Reused Sessions

With `exchange_once` and cookie sessions, an exchanged session that is used
again after `stale_ttl` is rejected: `session:open` returns `nil` and
`"session reused"`, and `session:is_reused` returns `true`. Either the browser
did not get the new cookie (e.g. a lost response, or a client that was offline
for longer than `stale_ttl`), or someone else has a copy of the cookie. The
library cannot tell these apart.

The session is then a new session, as after any session that does not open, so
for example a new login replaces the reused cookie. `session:get_reused` gives
the identity of the reused session (`aud` for its audience, and `sub`, `sid`,
and `iss`, the names of the claims, so it can be passed to `session.revoke`), so
that the application can react to it:

```lua
local session = require("resty.session").open()
local reused = session:get_reused()
if reused then
  ngx.log(ngx.WARN, "reused session of ", reused.sub)

  -- e.g. end the login of the identity provider (with revoke = { "sid" }),
  -- which ends every copy of the session
  require("resty.session").revoke(reused)
end
```

The library does not act on it by default. With `revoke_reuse = true`, it
revokes the sessions that the reused session was exchanged for, and with
`revoke = { "sid" }` also the sids of its audiences. It turns on
`exchange_once`, and it requires cookie sessions (an error is raised when
`storage` is set).

Things to be aware of:

- Any response to a reuse can be triggered by anyone that has an old copy of the
  cookie, e.g. from logs or a backup: revoking logs the user out, so it can be
  used to log the user out until the old cookie times out. A lost response logs
  the user out too.
- Only cookie sessions report a reuse. The old sessions and the exchange records
  of server-side storage sessions are removed soon after `stale_ttl`, so a reused
  storage session is not found (`"unable to load session"`).
- Before 4.5.0, a reused session was reported as `"session revoked"`.


## Session Revocation by Sid or Subject

A session can be revoked without its cookie, e.g. when an OpenID Connect
provider sends a [back-channel logout](https://openid.net/specs/openid-connect-backchannel-1_0.html),
or when a user is to be logged out everywhere. On login, store the values that
identify the session on the session (for the current audience):

```lua
session:set_subject(id_token.sub)
session:set_sid(id_token.sid)       -- the session id of the identity provider
session:set_issuer(id_token.iss)    -- needed when revoking with an iss (e.g. a logout token)
```

Enable the kinds of revocations that are checked, and revoke with the values
of the logout:

```lua
require("resty.session").init({
  storage = "redis",
  revoke = { "sid", "subject" },
})

-- e.g. on a back-channel logout (after validating the logout token)
local ok, err = require("resty.session").revoke(logout_token)

-- or e.g. to log a user out everywhere
local ok, err = require("resty.session").revoke({ iss = issuer, sub = subject })
```

How it works:

- `session.revoke` writes a mark with the current time. A session that has the
  sid (or the subject) of the mark, and that was authenticated at or before
  that time, is not opened anymore: `session:open` returns `nil` and
  `"session revoked"`. The sessions authenticated later are not affected, so
  the user can log in again.
- A session is authenticated when an audience is saved with a subject or a sid
  for the first time, or after `session:set_subject`, `session:set_sid`, or
  `session:set_issuer` changes the value. Sessions saved before `revoke` was
  enabled count as authenticated when they were created. The times are in
  seconds, so a login in the same second as a revocation of the same subject
  (or sid) is revoked too.
- The time of a login that creates the session is the creation time of the
  session, so it does not grow the cookie. A login to an existing session (a
  new audience, or a new subject) stores its time (a few bytes).
- The mark applies to every audience that has the sid (or the subject), and
  only to them: the other audiences of the session stay logged in, and a new
  login to the revoked audience keeps them.
- The issuer is part of the mark: a mark with an issuer revokes only the
  sessions of that issuer, and a mark without an issuer only the sessions
  without one.
- Server-side storage sessions keep the marks in the session storage. Cookie
  sessions keep them in the revocation storage, so `revocation` must be
  configured. The marks are stored under a hash of the issuer and the value, so
  they do not reveal the subjects, and they fit the storages that limit the key
  size (e.g. MySQL).
- The mark is kept as long as the revoked sessions could live: the longer of
  `absolute_timeout` and `remember_absolute_timeout`, plus `stale_ttl`. When
  either absolute timeout is `0`, give the time with `ttl`. The time the marks
  are kept is what decides how much they take in the storage: an application
  that does not use remember cookies can give `ttl = absolute_timeout`.
- A request checks only its own audience, so before the audiences of a session
  are copied to a new remember cookie, the other audiences are checked too (one
  lookup for each, when a remember cookie is created), and the revoked ones are
  dropped.

Costs and things to be aware of:

- Each enabled kind costs one storage lookup when a session that has that value
  is opened. Enable only the kinds that you use.
- The lookups of cookie sessions are cached like revocation records
  (`revocation_cache_ttl`, and the errors follow `revocation_fail_mode`), and
  the lookups of storage sessions like the session data (`storage_cache_ttl`).
  The worker that revokes sees the revocation right away, the other workers
  and servers within the cache ttl.
- The times of the marks come from the server that writes them, so the clocks
  of the servers need to be in sync.
- Older versions of this library do not check the marks, so during a rolling
  upgrade the servers that are not upgraded yet still accept revoked sessions.

To log out all the sessions of an audience, change the `audience` (the sessions
of the old audience are not opened anymore), and to log out all the sessions,
change the `secret` without keeping the old one in `secret_fallbacks`. Neither
needs `revoke`.


## Running on Several Servers

With several servers (or a web farm), the storage of the sessions, of the
revocation records, and of the exchange records (`exchange_once`) needs to be
shared by all the servers:

- Use a shared storage, such as Redis, Memcached, MySQL, Postgres, or DSHM. The
  `shm` storage and the `file` storage (on a local disk) are local to a server,
  so they only work when every client always reaches the same server. With them,
  revocations and exchanges are not seen by the other servers, and two servers
  can each exchange the same session.
- For revocation and `exchange_once`, use a storage that does not drop records
  before they expire. A missing revocation or exchange record of a cookie
  session means that the cookie is valid. Memcached drops records when it runs
  out of memory, and so does Redis with an `allkeys-*` eviction policy. Prefer
  Redis with the `noeviction` policy (or a `volatile-*` policy with enough
  memory), or MySQL or Postgres.
- With Redis replication (e.g. Redis Sentinel), a write that was confirmed by the
  primary can be lost when the primary fails before the write was replicated.
- With MySQL or Postgres, connect to the primary. With replicas (or a proxy that
  sends reads to replicas), a record that was just written may not be read yet.
- Keep the clocks of the servers in sync (e.g. with NTP), as the timeouts and
  the exchange records use absolute times.
- The worker-local revocation cache delays the changes made by the other workers
  and servers by at most `revocation_cache_ttl` seconds (`0` disables it), and so
  does the session storage cache by at most `storage_cache_ttl` seconds.


## Session Storage Cache

With server-side storage, every request reads the session data from the
storage, which is usually a network round trip. With `storage_cache_ttl`, each
worker keeps the session data it has read or written in a cache (an LRU of
`storage_cache_size` entries) for that many seconds, so most requests do not
need the storage anymore. The cookie is still authenticated, and its timeouts
are still checked, on every request. The cache is shared by all the
configurations of a worker, and it is created by the first configuration that
enables it, so its size is set by that configuration.

The data of a session does not change, as a save creates a new session with a
new session id. The cache of the worker that saves, destroys, or saves the info
of a session is updated right away, but the other workers and servers may use
their cached data until `storage_cache_ttl` passes:

- a session destroyed elsewhere can still be read and touched there
- `session.info` saved elsewhere is seen there later
- a session exchanged elsewhere can still be read there after `stale_ttl` has
  passed

Writes do not trust the cache: when a session that was read from the cache is
saved, the storage is checked first, so that a session destroyed (or expired)
elsewhere is not exchanged for a new session. This costs one storage read per
save, and saves are rare compared to reads (by default, a refreshed session is
saved after 45 minutes). `session.info:save` replaces the session in the
storage only if it still exists, so it does not bring back a destroyed session
(with the built-in storages this needs no extra read).

Use a `storage_cache_ttl` that is short compared to how quickly a logout needs
to take effect everywhere, e.g. `5` seconds. The cache is disabled by default.

```lua
require("resty.session").init({
  storage = "redis",
  storage_cache_ttl = 5,
})
```


## DSHM Storage Configuration

With the DSHM storage, you can use the following settings (set the `storage` to `"dshm"`):

| Option              |    Default    | Description                                                                                      |
|---------------------|:-------------:|--------------------------------------------------------------------------------------------------|
| `prefix`            |     `nil`     | The prefix for the keys stored in DSHM.                                                          |
| `suffix`            |     `nil`     | The suffix for the keys stored in DSHM.                                                          |
| `host`              | `"127.0.0.1"` | The host to connect to.                                                                          |
| `port`              |    `4321`     | The port to connect to.                                                                          |
| `connect_timeout`   |     `nil`     | Controls the default timeout value used in the TCP/unix-domain socket object's `connect` method. |
| `send_timeout`      |     `nil`     | Controls the default timeout value used in the TCP/unix-domain socket object's `send` method.    |
| `read_timeout`      |     `nil`     | Controls the default timeout value used in the TCP/unix-domain socket object's `receive` method. |
| `keepalive_timeout` |     `nil`     | Controls the default maximal idle time of the connections in the connection pool.                |
| `pool`              |     `nil`     | A custom name for the connection pool being used.                                                |
| `pool_size`         |     `nil`     | The size of the connection pool.                                                                 |
| `backlog`           |     `nil`     | A queue size to use when the connection pool is full (configured with pool_size).                |
| `ssl`               |     `nil`     | Enable SSL.                                                                                      |
| `ssl_verify`        |     `nil`     | Verify the server certificate.                                                                   |
| `server_name`       |     `nil`     | The server name for the new TLS extension Server Name Indication (SNI).                          |

Please refer to [ngx-distributed-shm](https://github.com/grrolland/ngx-distributed-shm) to get the necessary
dependencies installed.


## File Storage Configuration

With the file storage, you can use the following settings (set the `storage` to `"file"`):

| Option   |     Default     | Description                                                                             |
|----------|:---------------:|-----------------------------------------------------------------------------------------|
| `prefix` |      `nil`      | The file prefix for the session file.                                                   |
| `suffix` |      `nil`      | The file suffix (or extension without `.`) for the session file.                        |
| `pool`   |   `"default"`   | The name of the thread pool in which the file operations run (available on Linux only). |
| `path`   | (tmp directory) | The path (or directory) under which the session files are created.                      |


The implementation requires `LuaFileSystem`, which you can install with LuaRocks:
```sh
❯ luarocks install LuaFileSystem
```


## Memcached Storage Configuration

With the Memcached storage, you can use the following settings (set the `storage` to `"memcached"`,
or to its alias `"memcache"`, and the settings in `memcached`, or in `memcache`):

| Option              |   Default   | Description                                                                                      |
|---------------------|:-----------:|--------------------------------------------------------------------------------------------------|
| `prefix`            |    `nil`    | The prefix for the keys stored in memcached.                                                     |
| `suffix`            |    `nil`    | The suffix for the keys stored in memcached.                                                     |
| `host`              | `127.0.0.1` | The host to connect to.                                                                          |
| `port`              |   `11211`   | The port to connect to.                                                                          |
| `socket`            |    `nil`    | The socket file to connect to.                                                                   |
| `connect_timeout`   |    `nil`    | Controls the default timeout value used in the TCP/unix-domain socket object's `connect` method. |
| `send_timeout`      |    `nil`    | Controls the default timeout value used in the TCP/unix-domain socket object's `send` method.    |
| `read_timeout`      |    `nil`    | Controls the default timeout value used in the TCP/unix-domain socket object's `receive` method. |
| `keepalive_timeout` |    `nil`    | Controls the default maximal idle time of the connections in the connection pool.                |
| `pool`              |    `nil`    | A custom name for the connection pool being used.                                                |
| `pool_size`         |    `nil`    | The size of the connection pool.                                                                 |
| `backlog`           |    `nil`    | A queue size to use when the connection pool is full (configured with pool_size).                |
| `ssl`               |   `false`   | Enable SSL.                                                                                      |
| `ssl_verify`        |    `nil`    | Verify the server certificate.                                                                   |
| `server_name`       |    `nil`    | The server name for the new TLS extension Server Name Indication (SNI).                          |


## MySQL / MariaDB Storage Configuration

With the MySQL / MariaDB storage, you can use the following settings (set the `storage` to `"mysql"`,
or to its alias `"mariadb"`, and the settings in `mysql`, or in `mariadb`):

| Option              |     Default      | Description                                                                                                                                                  |
|---------------------|:----------------:|--------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `host`              |  `"127.0.0.1"`   | The host to connect to.                                                                                                                                      |
| `port`              |      `3306`      | The port to connect to.                                                                                                                                      |
| `socket`            |      `nil`       | The socket file to connect to.                                                                                                                               |
| `username`          |      `nil`       | The database username to authenticate with.                                                                                                                  |
| `password`          |      `nil`       | The password for authentication, which may be required depending on the server configuration.                                                                |
| `charset`           |    `"ascii"`     | The character set used on the MySQL connection.                                                                                                              |
| `database`          |      `nil`       | The database name to connect to.                                                                                                                             |
| `table`             |   `"sessions"`   | The name of the database table in which to store the session data.                                                                                           |
| `table_meta`        | `"<table>_meta"` | The name of the database meta data table in which to store the session meta data (defaults to the `table` name followed by `_meta`, e.g. `"sessions_meta"`). |
| `max_packet_size`   |    `1048576`     | The upper limit for the reply packets sent from the MySQL server (in bytes).                                                                                 |
| `connect_timeout`   |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `connect` method.                                                             |
| `send_timeout`      |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `send` method.                                                                |
| `read_timeout`      |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `receive` method.                                                             |
| `keepalive_timeout` |      `nil`       | Controls the default maximal idle time of the connections in the connection pool.                                                                            |
| `pool`              |      `nil`       | A custom name for the connection pool being used.                                                                                                            |
| `pool_size`         |      `nil`       | The size of the connection pool.                                                                                                                             |
| `backlog`           |      `nil`       | A queue size to use when the connection pool is full (configured with pool_size).                                                                            |
| `ssl`               |     `false`      | Enable SSL.                                                                                                                                                  |
| `ssl_verify`        |      `nil`       | Verify the server certificate.                                                                                                                               |

You also need to create the following tables in your database:

```sql
--
-- Database table that stores session data.
--
CREATE TABLE IF NOT EXISTS sessions (
  sid  CHAR(43) PRIMARY KEY,
  name VARCHAR(255),
  data MEDIUMTEXT,
  exp  DATETIME,
  INDEX (exp)
) CHARACTER SET ascii;

--
-- Sessions metadata table.
--
-- This is only needed if you want to store session metadata.
--
CREATE TABLE IF NOT EXISTS sessions_meta (
  aud VARCHAR(255),
  sub VARCHAR(255),
  sid CHAR(43),
  PRIMARY KEY (aud, sub, sid),
  CONSTRAINT FOREIGN KEY (sid) REFERENCES sessions(sid) ON DELETE CASCADE ON UPDATE CASCADE
) CHARACTER SET ascii;
```


## Postgres Configuration

With the Postgres storage, you can use the following settings (set the `storage` to `"postgres"`,
or to its alias `"postgresql"`, and the settings in `postgres`, or in `postgresql`):

| Option              |     Default      | Description                                                                                                                                                                                     |
|---------------------|:----------------:|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `host`              |  `"127.0.0.1"`   | The host to connect to.                                                                                                                                                                         |
| `port`              |      `5432`      | The port to connect to.                                                                                                                                                                         |
| `application`       |    `"pgmoon"`    | Set the name of the connection as displayed in pg_stat_activity (defaults to `"pgmoon"`).                                                                                                       |
| `username`          |   `"postgres"`   | The database username to authenticate with.                                                                                                                                                     |
| `password`          |      `nil`       | The password for authentication, which may be required depending on the server configuration.                                                                                                   |
| `database`          |      `nil`       | The database name to connect to.                                                                                                                                                                |
| `table`             |   `"sessions"`   | The name of the database table in which to store the session data (can be `database schema` prefixed).                                                                                          |
| `table_meta`        | `"<table>_meta"` | The name of the database meta data table in which to store the session meta data (can be `database schema` prefixed), defaults to the `table` name followed by `_meta`, e.g. `"sessions_meta"`. |
| `connect_timeout`   |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `connect` method.                                                                                                |
| `send_timeout`      |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `send` method.                                                                                                   |
| `read_timeout`      |      `nil`       | Controls the default timeout value used in the TCP/unix-domain socket object's `receive` method.                                                                                                |
| `keepalive_timeout` |      `nil`       | Controls the default maximal idle time of the connections in the connection pool.                                                                                                               |
| `pool`              |      `nil`       | A custom name for the connection pool being used.                                                                                                                                               |
| `pool_size`         |      `nil`       | The size of the connection pool.                                                                                                                                                                |
| `backlog`           |      `nil`       | A queue size to use when the connection pool is full (configured with pool_size).                                                                                                               |
| `ssl`               |     `false`      | Enable SSL.                                                                                                                                                                                     |
| `ssl_verify`        |      `nil`       | Verify the server certificate.                                                                                                                                                                  |
| `ssl_required`      |      `nil`       | Abort the connection if the server does not support SSL connections.                                                                                                                            |

You also need to create the following tables in your database:

```sql
--
-- Database table that stores session data.
--
CREATE TABLE IF NOT EXISTS sessions (
  sid  TEXT PRIMARY KEY,
  name TEXT,
  data TEXT,
  exp  TIMESTAMP WITH TIME ZONE
);
CREATE INDEX ON sessions (exp);

--
-- Sessions metadata table.
--
-- This is only needed if you want to store session metadata.
--
CREATE TABLE IF NOT EXISTS sessions_meta (
  aud TEXT,
  sub TEXT,
  sid TEXT REFERENCES sessions (sid) ON DELETE CASCADE ON UPDATE CASCADE,
  PRIMARY KEY (aud, sub, sid)
);
```

The implementation requires `pgmoon`, which you can install with LuaRocks:
```sh
❯ luarocks install pgmoon
```


## Redis Configuration

The session library supports single Redis, Redis Sentinel, and Redis Cluster
connections. The common configuration settings among them all:

| Option              | Default | Description                                                                                      |
|---------------------|:-------:|--------------------------------------------------------------------------------------------------|
| `prefix`            |  `nil`  | The prefix for the keys stored in Redis.                                                         |
| `suffix`            |  `nil`  | The suffix for the keys stored in Redis.                                                         |
| `username`          |  `nil`  | The database username to authenticate with.                                                      |
| `password`          |  `nil`  | The password for authentication.                                                                 |
| `connect_timeout`   |  `nil`  | Controls the default timeout value used in the TCP/unix-domain socket object's `connect` method. |
| `send_timeout`      |  `nil`  | Controls the default timeout value used in the TCP/unix-domain socket object's `send` method.    |
| `read_timeout`      |  `nil`  | Controls the default timeout value used in the TCP/unix-domain socket object's `receive` method. |
| `keepalive_timeout` |  `nil`  | Controls the default maximal idle time of the connections in the connection pool.                |
| `pool`              |  `nil`  | A custom name for the connection pool being used.                                                |
| `pool_size`         |  `nil`  | The size of the connection pool.                                                                 |
| `backlog`           |  `nil`  | A queue size to use when the connection pool is full (configured with pool_size).                |
| `ssl`               | `false` | Enable SSL.                                                                                      |
| `ssl_verify`        |  `nil`  | Verify the server certificate.                                                                   |
| `server_name`       |  `nil`  | The server name for the new TLS extension Server Name Indication (SNI).                          |

The `single redis` implementation is selected when you don't pass either `sentinels` or `nodes`,
which would lead to selecting the `sentinel` or `cluster` implementation.

### Single Redis Configuration

Single Redis has the following additional configuration options (set the `storage` to `"redis"`):

| Option       |    Default    | Description                                                                                                                                                          |
|--------------|:-------------:|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `host`       | `"127.0.0.1"` | The host to connect to.                                                                                                                                              |
| `port`       |     `6379`    | The port to connect to.                                                                                                                                              |
| `socket`     |     `nil`     | The socket file to connect to.                                                                                                                                       |
| `database`   |     `nil`     | The database to connect to.                                                                                                                                          |
| `force_auth` |     `nil`     | When `true`, the `AUTH` command is sent on every connection, also on the connections reused from the connection pool. Otherwise, it is sent only on new connections. |


### Redis Sentinels Configuration

Redis Sentinel has the following additional configuration options (set the `storage` to `"redis"`
and configure the `sentinels`):

| Option              | Default | Description                    |
|---------------------|:-------:|--------------------------------|
| `master`            |  `nil`  | The name of the master.        |
| `role`              |  `nil`  | `"master"` or `"slave"`.       |
| `sentinels`         |  `nil`  | Redis Sentinels.               |
| `sentinel_username` |  `nil`  | An optional sentinel username. |
| `sentinel_password` |  `nil`  | An optional sentinel password. |
| `database`          |  `nil`  | The database to connect to.    |

The `sentinels` is an array of Sentinel records:

| Option | Default | Description             |
|--------|:-------:|-------------------------|
| `host` |  `nil`  | The host to connect to. |
| `port` |  `nil`  | The port to connect to. |

The `sentinel` implementation is selected when you pass `sentinels` as part of the
`redis` configuration (and do not pass `nodes`, which would select the `cluster`
implementation).

The implementation requires `lua-resty-redis-connector`, which you can install with LuaRocks:
```sh
❯ luarocks install lua-resty-redis-connector
```


### Redis Cluster Configuration

Redis Cluster has the following additional configuration options (set the `storage` to `"redis"`
and configure the `nodes`):

| Option                    | Default | Description                                                                                                                                                    |
|---------------------------|:-------:|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `name`                    |  `nil`  | The Redis cluster name.                                                                                                                                        |
| `nodes`                   |  `nil`  | The Redis cluster nodes.                                                                                                                                       |
| `lock_zone`               |  `nil`  | The shared dictionary name for locks.                                                                                                                          |
| `lock_prefix`             |  `nil`  | The shared dictionary name prefix for the lock.                                                                                                                |
| `max_redirections`        |  `nil`  | The maximum retry attempts for redirection.                                                                                                                    |
| `max_connection_attempts` |  `nil`  | The maximum retry attempts for connection.                                                                                                                     |
| `max_connection_timeout`  |  `nil`  | The maximum connection timeout in total among the retries.                                                                                                     |
| `force_auth`              |  `nil`  | Passed to `resty-redis-cluster` as its `force_auth` option: when `true`, the connections are authenticated also when they are reused from the connection pool. |

The `nodes` is an array of Cluster node records:

| Option | Default | Description                              |
|--------|:-------:|------------------------------------------|
| `ip`   |  `nil`  | The IP address to connect to (required). |
| `port` |  `nil`  | The port to connect to (required).       |

The `cluster` implementation is selected when you pass `nodes` as part of the
`redis` configuration.

For `cluster` to work properly, you need to configure `lock_zone`, so also add this
to your Nginx configuration:

```nginx
lua_shared_dict redis_cluster_locks 100k;
```

And set the `lock_zone` to `"redis_cluster_locks"`.

The implementation requires `resty-redis-cluster` or `kong-redis-cluster`, which you can install with LuaRocks:
```sh
❯ luarocks install resty-redis-cluster
# or
❯ luarocks install kong-redis-cluster
```


## SHM Configuration

With the SHM storage, you can use the following settings (set the `storage` to `"shm"`):

| Option   |   Default    | Description                            |
|----------|:------------:|----------------------------------------|
| `prefix` |    `nil`     | The prefix for the keys stored in SHM. |
| `suffix` |    `nil`     | The suffix for the keys stored in SHM. |
| `zone`   | `"sessions"` | The name of the shared memory zone.    |

You will also need to create a shared dictionary `zone` in Nginx:

```nginx
lua_shared_dict sessions 10m;
```

*Note:* you may need to adjust the size of the shared memory zone according to your needs.


# API

The LDoc generated API docs can also be viewed at [bungle.github.io/lua-resty-session](https://bungle.github.io/lua-resty-session/).


## Initialization

### session.init

**syntax:** *session.init(configuration)*

Initialize the session library.

This function can be called in the `init` or `init_worker` phases of OpenResty
to set the global default configuration for all session instances created by
this library.

```lua
require "resty.session".init({
  audience = "my-application",
  storage = "redis",
  redis = {
    username = "session",
    password = "storage",
  },
})
```

See [configuration](#configuration) for the possible configuration settings.


## Constructors

### session.new

**syntax:** *session = session.new(configuration)*

Creates a new session instance.

```lua
local session = require "resty.session".new()
-- OR
local session = require "resty.session".new({
  audience = "my-application",
})
```

See [configuration](#configuration) for the possible configuration settings.


## Helpers

### session.open

**syntax:** *session, err, exists = session.open(configuration)*

This can be used to open a session, and it will either return an existing
session or a new session. The `exists` (a boolean) return parameter tells whether
it was an existing or a new session that was returned. The `err` (a string) contains
a message of why opening might have failed (the function will still return
`session` too).

```lua
local session = require "resty.session".open()
-- OR
local session, err, exists = require "resty.session".open({
  audience = "my-application",
})
```

See [configuration](#configuration) for the possible configuration settings.


### session.start

**syntax:** *session, err, exists, refreshed = session.start(configuration)*

This can be used to start a session, and it will either return an existing
session or a new session. In case there is an existing session, the
session will be refreshed as well (as needed). The `exists` (a boolean)
return parameter tells whether it was an existing or a new session that was
returned. The `refreshed` (a boolean) tells whether the call to `refresh`
was successful. The `err` (a string) contains a message of why opening or
refreshing might have failed (the function will still return `session` too).

```lua
local session = require "resty.session".start()
-- OR
local session, err, exists, refreshed = require "resty.session".start({
  audience = "my-application",
})
```

See [configuration](#configuration) for the possible configuration settings.


### session.logout

**syntax:** *ok, err, exists, logged_out = session.logout(configuration)*

It logs out from a specific audience.

A single session cookie may be shared between multiple audiences
(or applications), thus there is a need to be able to log out from
just a single audience while keeping the session for the other
audiences. The `exists` (a boolean) return parameter tells whether
the session existed. The `logged_out` (a boolean) return parameter signals
if the session existed and was also logged out. The `err` (a string)
contains a reason why the session didn't exist or why the logout failed.
The `ok` (truthy) will be `true` when the session existed and was
successfully logged out.

When there is only a single audience, then this can be considered
equal to `session.destroy`.

When the last audience is logged out, the cookie will be destroyed
as well and invalidated on the client.

```lua
require "resty.session".logout()
-- OR
local ok, err, exists, logged_out = require "resty.session".logout({
  audience = "my-application",
})
```


See [configuration](#configuration) for the possible configuration settings.


### session.destroy

**syntax:** *ok, err, exists, destroyed = session.destroy(configuration)*

It destroys the whole session (all of its audiences) and clears the cookies.
To log out from just a single audience, use `session.logout` instead.

The `exists` (a boolean) return parameter tells whether the session existed.
The `destroyed` (a boolean) return parameter signals if the session existed
and was also destroyed. The `err` (a string) contains a reason why the
session didn't exist or why destroying it failed. The `ok` (truthy) will be
`true` when the session existed and was successfully destroyed.

```lua
require "resty.session".destroy()
-- OR
local ok, err, exists, destroyed = require "resty.session".destroy({
  cookie_name = "auth",
})
```


### session.revoke

**syntax:** *ok, err = session.revoke(options, configuration)*

Revokes the sessions of a sid or of a subject that were authenticated at or
before now, without a session cookie. The `options` table has `sid` and/or
`sub`, and optionally `iss` and `ttl` (in seconds). These are the names of the
claims of an OpenID Connect logout token, so a logout token can be passed as it
is, and so can the identity of a reused session (`session:get_reused`). The
other claims, e.g. `aud`, are ignored: the revocation applies to every audience
that has the sid or the subject (the audience of a session namespaces the
sessions of a cookie, and is not compared to the `aud` claim). The library does
not validate the token, so validate it first, including that its `aud` is the
client id of the application. When both `sid` and `sub` are given, the sessions
of the sid are revoked, or with only `"subject"` revocations enabled, the
sessions of the subject. When neither is given (e.g. a reused session without
them), it returns `nil, "revoke requires a sid or a sub"`. A numeric `sub` is
the same as its string form, as `session:set_subject` also takes numbers. The
kind must be enabled with the `revoke` configuration.

The revocation is kept for `ttl` seconds, which defaults to the longer of
`absolute_timeout` and `remember_absolute_timeout`, plus `stale_ttl`. When
either absolute timeout is `0`, the `ttl` is required, and without it, it
returns
`nil, "revocation ttl is required when sessions have no absolute timeout"`.
An invalid `sid` or `sub` (not a non-empty string, or for `sub` a
number), `iss` (not a string), or `ttl` (not a positive number) raises an
error. See
[Session Revocation by Sid or Subject](#session-revocation-by-sid-or-subject).

```lua
-- after validating the logout token
local ok, err = require "resty.session".revoke(logout_token)
```

See [configuration](#configuration) for the possible configuration settings.


## Instance Methods

### session:open

**syntax:** *ok, err = session:open()*

This can be used to open a session. It returns `true` when
the session was opened and validated. Otherwise, it returns `nil` and
an error message.

Some of the error messages:

- `"missing session cookie"`: the request has no session cookie.
- `"session revoked"`: the session was destroyed or logged out (cookie sessions
  with a revocation storage), or revoked with [`session.revoke`](#sessionrevoke).
  A server-side storage session that was destroyed is not found
  (`"unable to load session"`).
- `"session reused"`: an exchanged session was used again after `stale_ttl`
  (see [Reused Sessions](#reused-sessions)). Instead of comparing the message,
  [`session:is_reused`](#sessionis_reused) tells the same, and
  [`session:get_reused`](#sessionget_reused) gives the identity of the reused
  session. With `revoke_reuse`, an error while revoking the sessions it was
  exchanged for is only logged.
- `"unable to check session revocation"` (followed by the error): the revocation
  storage could not be read, and `revocation_fail_mode` is `"closed"`.

```lua
local session = require "resty.session".new()
local ok, err = session:open()
if ok then
  -- session exists

else
  -- session did not exist or was invalid
end
```


### session:save

**syntax:** *ok, err = session:save()*

Saves the session data and issues a new session cookie with a new session id.
When `remember` is enabled, it will also issue a new persistent cookie and
possibly save the data in the backend store. It returns `true` when the session
was saved. Otherwise, it returns `nil` and an error message. With
`exchange_once` enabled,
the error message is `"session is stale"` when another request has already
saved (exchanged) the session (see [session:is_stale](#sessionis_stale)), and
`"session revoked"` when another request has destroyed (or logged out) the
session after it was opened.

```lua
local session = require "resty.session".new()
session:set_subject("john")
local ok, err = session:save()
if not ok then
  -- error when saving session
end
```


### session:touch

**syntax:** *ok, err = session:touch()*

Updates the idling offset of the session by sending an updated session cookie.
It only sends the client cookie and does not write to the storage (with
`exchange_once`, it reads the exchange record of the session from the storage
first). Normally, the `session:refresh` is used to call this indirectly. In
case of an error, it returns `nil` and an error message, otherwise `true`. With
`exchange_once` enabled, a session that another request has already saved
(exchanged) is not touched, and `true` is returned, and a session that was
revoked (destroyed or logged out) after it was opened returns `nil` and
`"session revoked"`.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  ok, err = session:touch()
end
```


### session:refresh

**syntax:** *ok, err = session:refresh()*

Either saves the session (creating a new session id) or touches the session,
depending on whether the rolling timeout is getting closer, which means, by
default, when 3/4 of the rolling timeout is spent, that is 45 minutes with the
default rolling timeout of an hour. The touch has a threshold, by default one minute,
so it may be skipped in some cases (you can call `session:touch()` to force it).
In case of an error, it returns `nil` and an error message, otherwise `true`. With
`exchange_once` enabled, a session that another request has already saved
(exchanged) is not refreshed, and `true` is returned.

Unlike `session:save`, the save of `session:refresh` does not check the other
audiences of the session for revocations, and it does not issue (or refresh)
the remember cookie.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local ok, err = session:refresh()
end
```

The above code looks a bit like the `session.start()` helper.


### session:logout

**syntax:** *ok, err = session:logout()*

Logout either destroys the session or just clears the data for the current audience,
and saves it (logging out from the current audience). In case of an error, it
returns `nil` and an error message, otherwise `true`.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local ok, err = session:logout()
end
```


### session:destroy

**syntax:** *ok, err = session:destroy()*

Destroy the session and clear the cookies. In case of an error, it returns `nil`
and an error message, otherwise `true`. The cookies are cleared and the session
closed also when the session cannot be revoked (or deleted from the storage),
and then the error is returned.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local ok, err = session:destroy()
end
```


### session:close

**syntax:** *session:close()*

Just closes the session instance so that it cannot be used anymore.

```lua
local session = require "resty.session".new()
session:set_subject("john")
local ok, err = session:save()
if not ok then
  -- error when saving session
end
session:close()
```


### session:set_data

**syntax:** *session:set_data(data)*

Set the session data. The `data` needs to be a `table`.

```lua
local session, err, exists = require "resty.session".open()
if not exists then
   session:set_data({
     cart = {},
   })
  session:save()
end
```


### session:get_data

**syntax:** *data = session:get_data()*

Get the session data.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local data = session:get_data()
  ngx.req.set_header("Authorization", "Bearer " .. data.access_token)
end
```


### session:set

**syntax:** *session:set(key, value)*

Set a value in the session.

```lua
local session, err, exists = require "resty.session".open()
if not exists then
  session:set("access-token", "eyJ...")
  session:save()
end
```


### session:get

**syntax:** *value = session:get(key)*

Get a value from the session.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local access_token = session:get("access-token")
  ngx.req.set_header("Authorization", "Bearer " .. access_token)
end
```

### session:set_audience

**syntax:** *session:set_audience(audience)*

Set the session audience.

The audience namespaces the sessions of a cookie: a single cookie can hold
several sessions, one for each audience, each with its own data, subject,
sid, and issuer, and each logged out on its own. It is a name that the
application chooses, e.g. one for each application or service that shares
the cookie. It is not the `aud` claim of a token (e.g. of OpenID Connect),
and the library does not compare it to one.

It renames the audience of the current session, and it does not switch to
another audience of the cookie. When the cookie already has an audience with
the new name, that audience is removed and replaced by the current session. To
work with another audience of the cookie, open the session with that
`audience` in the configuration.

```lua
local session = require "resty.session".new()
session:set_audience("my-service")
```


### session:get_audience

**syntax:** *audience = session:get_audience()*

Get the session audience (see [session:set_audience](#sessionset_audience)).


### session:set_subject

**syntax:** *session:set_subject(subject)*

Set the session subject.

```lua
local session = require "resty.session".new()
session:set_subject("john@doe.com")
```


### session:get_subject

**syntax:** *subject = session:get_subject()*

Get the session subject.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local subject = session:get_subject()
end
```


### session:set_sid

**syntax:** *session:set_sid(sid)*

Set the session id given by an identity provider for the current audience,
such as the `sid` claim of OpenID Connect or the `SessionIndex` of SAML (`nil`
removes it). It is not the id of this session, which is the `id` property of
[session:get_property](#sessionget_property).

```lua
local session = require "resty.session".new()
session:set_sid(id_token.sid)
```


### session:get_sid

**syntax:** *sid = session:get_sid()*

Get the session id given by an identity provider for the current audience.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local sid = session:get_sid()
end
```


### session:set_issuer

**syntax:** *session:set_issuer(issuer)*

Set the issuer that authenticated the subject of the current audience, such as
the `iss` claim of OpenID Connect (`nil` removes it). Subjects and sids are
unique only within their issuer. A revocation with an `iss` (e.g. a logout
token passed to [`session.revoke`](#sessionrevoke)) only matches the sessions
that have the same issuer, and a revocation without one only the sessions that
have none, so set it when the sessions are revoked with an `iss`, or when they
can be authenticated by more than one issuer.

```lua
local session = require "resty.session".new()
session:set_issuer(id_token.iss)
```


### session:get_issuer

**syntax:** *issuer = session:get_issuer()*

Get the issuer of the current audience.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local issuer = session:get_issuer()
end
```


### session:get_property

**syntax:** *value = session:get_property(name)*

Get a session property. The possible property names:

- `"id"`: A 43-byte session id (the same as the nonce, but base64 url-encoded).
- `"nonce"`: A 32-byte nonce (the same as the session id, but in raw bytes).
- `"audience"`: The current session audience.
- `"subject"`: The current session subject.
- `"timeout"`: The closest timeout (in seconds) (what's left of it).
- `"idling-timeout"`: The session idling timeout (in seconds) (what's left of it).
- `"rolling-timeout"`: The session rolling timeout (in seconds) (what's left of it).
- `"absolute-timeout"`: The session absolute timeout (in seconds) (what's left of it).

The timeouts can also be given with underscores, e.g. `"idling_timeout"`. Other
names return the field of the raw session metadata with that name, e.g.
`"sid"` returns the same raw 32 bytes as `"nonce"`, and not the session id of
the identity provider (see [session:get_sid](#sessionget_sid)).

*Note:* the returned value may be `nil`.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local timeout = session:get_property("timeout")
end
```


### session:set_remember

**syntax:** *session:set_remember(value)*

Set persistent sessions on/off.

In many login forms, a user is given an option for "remember me".
You can call this function based on what the user selected.

`session:set_remember(false)` is stored in the session, and it is carried to
the new cookies when the session is saved. After a session was saved with it,
`session:set_remember(true)` does not turn persistent sessions back on for that
session (`session:get_remember` keeps returning `false`), but a new session
does.

```lua
local session = require "resty.session".new()
local args = ngx.req.get_uri_args()
if args.remember then
  session:set_remember(true)
end
session:set_subject(args.username)
session:save()
```


### session:get_remember

**syntax:** *remember = session:get_remember()*

Get the state of persistent sessions.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local remember = session:get_remember()
end
```


### session:is_existing

**syntax:** *existing = session:is_existing()*

Returns `true` when the request carried an existing session, that is, when
`session:open` succeeded (the same as the `exists` value returned by
`session.open` and `session.start`), otherwise `false`. It keeps returning
`true` after the session is saved, logged out, or destroyed, and stays `false`
when a new session is saved.

```lua
local session = require "resty.session".start()
if not session:is_existing() then
  -- the user did not have a session before this request
end
```


### session:is_stale

**syntax:** *stale = session:is_stale()*

Returns `true` when the session is known to be stale, that is, when another
request has already exchanged (saved) it with `exchange_once` enabled,
otherwise `false`. A stale session can still be read and destroyed, and logged
out when it has a single audience, but `session:save` returns
`nil, "session is stale"`, and `session:touch` and `session:refresh` return
`true` without sending a cookie. Logging out one of several audiences saves the
session, so it also returns `nil, "session is stale"`.

With server-side storage, a session is only known to be stale after it is
saved, touched, or refreshed, so `false` does not mean that no other request
has exchanged it.

```lua
local session = require "resty.session".start()
if session:is_stale() then
  -- another request has the new session cookie
end
```


### session:is_reused

**syntax:** *reused = session:is_reused()*

Returns `true` when `session:open` rejected the session as reused (an exchanged
cookie session used again after `stale_ttl`), otherwise `false`. The session is
then a new session. See [Reused Sessions](#reused-sessions).

```lua
local session = require "resty.session".open()
if session:is_reused() then
  ngx.log(ngx.WARN, "reused session of ", session:get_reused().sub)
end
```


### session:get_reused

**syntax:** *reused = session:get_reused()*

Returns the identity of the reused session (`{ aud, sub, sid, iss }`, the names
of the claims, so it can be passed to [`session.revoke`](#sessionrevoke)) when
`session:is_reused` returns `true`, otherwise `nil`. The `aud` field is the
audience of the session (its namespace within the cookie, see
[session:set_audience](#sessionset_audience)), not an `aud` claim of a token.

```lua
local session = require "resty.session".open()
local reused = session:get_reused()
if reused then
  require "resty.session".revoke(reused)
end
```


### session:is_closed

**syntax:** *closed = session:is_closed()*

Returns `true` when the session is closed (destroyed, logged out, or closed),
otherwise `false`. A successful `session:logout` closes the session instance
also when other audiences remain in the cookie. Most methods raise an error
when they are called on a closed session.

```lua
local session, err, exists = require "resty.session".open()
if exists and session:logout() then
  -- true, also when the cookie still has other audiences
  local closed = session:is_closed()
end
```


### session:clear_request_cookie

**syntax:** *ok, err = session:clear_request_cookie()*

Modifies the request headers by removing the session related
cookies. This is useful when you use the session library on
a proxy server and don't want the session cookies to be forwarded
to the upstream service. In case of an error, it returns `nil` and an
error message, otherwise `true` (which can be ignored).

```lua
local session, err, exists = require "resty.session".open()
if exists then
  session:clear_request_cookie()
end
```


### session:set_headers

**syntax:** *ok, err = session:set_headers(arg1, arg2, ...)*

Sets the request and response headers based on the configuration.
In case of an error, it returns `nil` and an error message,
otherwise `true` (that can be ignored).

```lua
local session, err, exists = require "resty.session".open({
  request_headers = { "audience", "subject", "id" },
  response_headers = { "timeout", "idling-timeout", "rolling-timeout", "absolute-timeout" },
})
if exists then
  session:set_headers()
end
```

When called without arguments, it will set the request headers configured with
`request_headers` and the response headers configured with `response_headers`.

See [configuration](#configuration) for the possible header names.


### session:set_request_headers

**syntax:** *ok, err = session:set_request_headers(arg1, arg2, ...)*

Set the request headers. In case of an error, it returns `nil` and an error
message, otherwise `true` (that can be ignored).

```lua
local session, err, exists = require "resty.session".open()
if exists then
  session:set_request_headers("audience", "subject", "id")
end
```

When called without arguments, it will set the request headers configured with
`request_headers`.

See [configuration](#configuration) for the possible header names.


### session:set_response_headers

**syntax:** *ok, err = session:set_response_headers(arg1, arg2, ...)*

Set the response headers. In case of an error, it returns `nil` and an error
message, otherwise `true` (that can be ignored).

```lua
local session, err, exists = require "resty.session".open()
if exists then
  session:set_response_headers("timeout", "idling-timeout", "rolling-timeout", "absolute-timeout")
end
```

When called without arguments, it will set the response headers configured with
`response_headers`.

See [configuration](#configuration) for the possible header names.


### session.info:set

**syntax:** *session.info:set(key, value)*

Set a value in the session information store. The session information
store may be used in scenarios when you want to store data on the server
side storage, but do not want to create a new session and send a new
session cookie. The information store data is not considered when
checking the authentication tag or the message authentication code. Thus,
if you want to use this for data that needs to be encrypted, you need
to encrypt the value before passing it to this function.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  session.info:set("last-access", ngx.now())
  session.info:save()
end
```

With the cookie storage, this still works, but it is then almost the same as
`session:set`.


### session.info:get

**syntax:** *value = session.info:get(key)*

Get a value from the session information store.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  local last_access = session.info:get("last-access")
end
```


### session.info:save

**syntax:** *ok, err = session.info:save()*

Save the information. Only updates the backend storage. Does not send a new
session cookie, except with the cookie storage, where it is the same as
`session:save`. When persistent sessions are enabled (see
[session:set_remember](#sessionset_remember)), it saves the information of the
remember session too, and when the request has no remember cookie (or it cannot
be opened), it issues a new remember cookie instead. It returns
`nil, "unable to save session info on nonexistent session"` when the session
was not opened.

The session is only replaced in the storage if it still exists, so saving the
information of a session that was destroyed elsewhere (e.g. a logout on another
server) returns `nil, "unable to load session"` instead of bringing the session
back. This is atomic with all the built-in storages except `file` and `dshm`,
which check that the session exists just before they write it.

When another request has already saved (exchanged) the session, its old session
is kept only for `stale_ttl`, but saving its information keeps it for its whole
lifetime. With `exchange_once`, `session.info:save` checks this first (one
storage read), and returns `nil, "session is stale"`.

```lua
local session, err, exists = require "resty.session".open()
if exists then
  session.info:set("last-access", ngx.now())
  local ok, err = session.info:save()
end
```


# Cookie Format

```
[ HEADER -------------------------------------------------------------------------------------]
[ Type || Flags || SID || Created at || Rolling Offset || Size || Tag || Idling Offset || Mac ]
[ 1B   || 2B    || 32B || 5B         || 4B             || 3B   || 16B || 3B            || 16B ]
```

and

```
[ PAYLOAD --]
[ Data  *B  ]
```

Both the `HEADER` and `PAYLOAD` are base64 url-encoded before putting them in a
`Set-Cookie` header. When using a server side storage, the `PAYLOAD` is not put
in the cookie. With the cookie storage, the base64 url-encoded header is
concatenated with the base64 url-encoded payload.

The `HEADER` has a fixed size of 82 bytes in binary, or 110 bytes in the base64
url-encoded form.

The header fields explained:

- Type: the number `1` binary packed in a single little endian byte (currently the only supported `type`).
- Flags: binary packed flags (short) in a two byte little endian form.
- SID: `32` bytes of crypto random data (Session ID).
- Created at: binary packed secs from the epoch in a little endian form, truncated to 5 bytes.
- Rolling Offset: binary packed secs from the creation time in a little endian form (integer).
- Size: binary packed data size in a three byte little endian form.
- Tag: `16` bytes of the authentication tag from the AES-256-GCM encryption of the data.
- Idling Offset: binary packed secs from the creation time + rolling offset in a little endian form, truncated to 3 bytes.
- Mac: `16` bytes of the message authentication code of the header.


# Data Encryption

1. Initial keying material (IKM):
   1. derive IKM from `secret` by hashing `secret` with SHA-256, or
   2. use a 32-byte IKM when passed to the library with `ikm`.
2. Generate a 32-byte crypto random session id (`sid`).
3. Derive a 32-byte encryption key and a 12-byte initialization vector with HKDF using SHA-256 (in FIPS mode, it uses PBKDF2 with SHA-256 and 1 iteration instead, see below):
   1. Use HKDF extract to derive a new key from `ikm` to get `key` (this step can be done just once per `ikm`):
      - output length: `32`
      - digest: `"sha256"`
      - key: `<ikm>`
      - mode: `extract only`
      - info: `""`
      - salt: `""`
   2. Use HKDF expand to derive `44` bytes of `output`:
      - output length: `44`
      - digest: `"sha256"`
      - key: `<key>`
      - mode: `expand only`
      - info: `"encryption:<sid>"`
      - salt: `""`
   3. The first 32 bytes of `output` are the encryption key (`aes-key`), and the last 12 bytes are the initialization vector (`iv`).
4. Encrypt the `plaintext` (JSON encoded and optionally deflated) using AES-256-GCM to get the `ciphertext` and the `tag`:
   1. cipher: `"aes-256-gcm"`
   2. key: `<aes-key>`
   3. iv: `<iv>`
   4. plaintext: `<plaintext>`
   5. aad: use the first 47 bytes of `header` as `aad`, that includes:
      1. Type
      2. Flags
      3. Session ID
      4. Creation Time
      5. Rolling Offset
      6. Data Size

There is a variation for `remember` cookies in step 3, where we may use `PBKDF2`
instead of `HKDF`, depending on the `remember_safety` setting (we also use it in
FIPS mode).
The `PBKDF2` settings:

- output length: `44`
- digest: `"sha256"`
- password: `<ikm>`
- salt: `"encryption:<sid>"`
- iterations: `<1|1000|10000|100000|1000000>`
- pkcs5: `1` (FIPS compliant in our use case, but is needed to disable `SP800-132` based verifications, such as iteration count, see: https://docs.openssl.org/master/man7/provider-kdf/#kdf-parameters)

The iteration counts are based on the `remember_safety` setting (`"Low"`,
`"Medium"`, `"High"`, `"Very High"`). If `remember_safety` is set to `"None"`
(and for the session cookies, which do not use `remember_safety`), we will use
the HKDF as above, except that in FIPS mode we use the PBKDF2 with 1 iteration.

*Note:* For backwards compatibility, we disabled the SP800-132 compliance checks in FIPS mode. These check that the salt length is at least 128 bits, the derived key length is at least 112 bits, and that the iteration count is at least 1000. These checks are disabled by default in OpenSSL's default provider, but are enabled by default in the FIPS provider.


# Cookie Header Authentication

1. Derive a 32-byte authentication key (`mac-key`) with HKDF using SHA-256 (in FIPS mode, it uses PBKDF2 with SHA-256 instead, see below):
    1. Use HKDF extract to derive a new key from `ikm` to get `key` (this step can be done just once per `ikm` and reused with the encryption key generation):
        - output length: `32`
        - digest: `"sha256"`
        - key: `<ikm>`
        - mode: `extract only`
        - info: `""`
        - salt: `""`
    2. Use HKDF expand to derive `32` bytes of `mac-key`:
        - output length: `32`
        - digest: `"sha256"`
        - key: `<key>`
        - mode: `expand only`
        - info: `"authentication:<sid>"`
        - salt: `""`
    3. In FIPS mode, use PBKDF2 instead of the above to derive `32` bytes of `mac-key`:
        - output length: `32`
        - digest: `"sha256"`
        - password: `<ikm>`
        - salt: `"authentication:<sid>"`
        - iterations: `1`
2. Calculate the message authentication code using HMAC-SHA256:
   -  digest: `"sha256"`
   -  key: `<mac-key>`
   -  message: use the first 66 bytes of `header`, that includes:
      1. Type
      2. Flags
      3. Session ID
      4. Creation Time
      5. Rolling Offset
      6. Data Size
      7. Tag
      8. Idling Offset

   When `bind` is configured, the message is followed by `"#"` and the SHA-256
   hash (32 raw bytes) of the bound values that the request has, in the order
   remote address, scheme, and user agent, joined with `"|"` (empty or missing
   values are skipped). When the request has none of the bound values, the
   message is the header alone.


# Custom Storage Interface

If you want to implement a custom storage, you need to implement the following interface:

```lua
---
-- <custom> backend for session library
--
-- @module <custom>


---
-- Storage
-- @section instance


local metatable = {}


metatable.__index = metatable


function metatable.__newindex()
  error("attempt to update a read-only table", 2)
end


---
-- Store session data.
--
-- When the session is saved, `old_key` is the storage key of the old session,
-- which is to expire in `stale_ttl` seconds (it can be read until then). The
-- revocation marks, the exchange records, and the session info are stored with
-- only `name`, `key`, `value`, `ttl`, and `current_time`.
--
-- @function instance:set
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @tparam[opt] string old_key storage key of the old session
-- @tparam[opt] number stale_ttl stale ttl
-- @tparam[opt] table metadata table of metadata
-- @treturn true|nil ok
-- @treturn string error message
function metatable:set(name, key, value, ttl, current_time, old_key, stale_ttl, metadata)
  -- NYI
end


---
-- Store session data only if the key does not exist (atomically). Only
-- needed with `exchange_once`.
--
-- @function instance:add
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @treturn true|false|nil `true` when added, `false` when the key already exists
-- @treturn string error message
function metatable:add(name, key, value, ttl, current_time)
  -- NYI
end


---
-- Store session data only if the key exists (atomically when the storage
-- supports it). Optional: used by `session.info:save`, so that it does not
-- bring back a session that was destroyed (or that expired) elsewhere. Without
-- it, `session.info:save` checks that the session exists before it sets it, when
-- the session was read from the storage cache.
--
-- @function instance:replace
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @treturn true|false|nil `true` when replaced, `false` when the key does not exist
-- @treturn string error message
function metatable:replace(name, key, value, ttl, current_time)
  -- NYI
end


---
-- Retrieve session data.
--
-- @function instance:get
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam number current_time current time
-- @treturn string|nil session data
-- @treturn string error message
function metatable:get(name, key, current_time)
  -- NYI
end


---
-- Delete session data.
--
-- @function instance:delete
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam number current_time current time
-- @tparam[opt] table metadata  session meta data
-- @treturn boolean|nil a truthy value when deleted
-- @treturn string error message
function metatable:delete(name, key, current_time, metadata)
  -- NYI
end


local storage = {}


---
-- Constructors
-- @section constructors


---
-- Configuration
-- @section configuration


---
-- <custom> storage backend configuration
-- @field <field-name> TBD
-- @table configuration


---
-- Create a <custom> storage.
--
-- This creates a new <custom> storage instance.
--
-- @function module.new
-- @tparam[opt]  table   configuration  <custom> storage @{configuration}
-- @treturn      table                  <custom> storage instance
function storage.new(configuration)
  -- NYI
  -- return setmetatable({}, metatable)
end


return storage
```

Please check the existing implementations for the details. And please
make a pull-request so that we can integrate it directly into the library
for other users as well.


# License

`lua-resty-session` uses the two-clause BSD license.

```
Copyright (c) 2014 – 2026 Aapo Talvensaari, 2022 – 2026 Samuele Illuminati
All rights reserved.

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice, this
  list of conditions and the following disclaimer in the documentation and/or
  other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR
ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
```
