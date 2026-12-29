# Changelog

All notable changes to `lua-resty-session` will be documented in this file.

## [4.5.1] - 2026-12-15
### Fixed
- fix(session): `storage = "cookie"` (or `false`) and `revocation = false` passed to `session.new`
  (or to the other constructors and helpers) did not override the `storage` and `revocation`
  configured with `session.init`, so the session still used them; now they do
- fix(session): `bind = {}` kept the empty table as the binding flags; now it binds nothing
- fix(utils): `utils.load_storage` of `"memcached"`, `"mysql"`, and `"postgres"` (and their
  aliases) raised an error without a configuration
- fix(utils): `utils.table_is_empty` returned `true` for a non-empty table when
  `table.isempty` is not available
- docs: fixed the documentation where it contradicted the code, e.g. the MySQL and Postgres
  table options are `table` and `table_meta` (not `table_name` and `table_name_meta`), the
  Redis Sentinel `socket` option does not exist, the storage `get` and `delete` methods are
  also given the current time, and PBKDF2 derives the keys from the IKM


## [4.5.0] - 2026-12-07
### Added
- feat(session): `session:set_sid` and `session:get_sid` to keep the session id of an
  identity provider (e.g. the OpenID Connect `sid` claim) for each audience
- feat(session): `session:set_issuer` and `session:get_issuer` to keep the issuer for each
  audience
- feat(session): `revoke` option and `session.revoke` to revoke sessions by sid or by
  subject (of an issuer) without the session cookie, e.g. on an OpenID Connect back-channel
  logout, for server-side storage sessions and for cookie sessions with a revocation storage.
  `session.revoke` takes the claims of a logout token (`iss`, `sub`, and `sid`), so a validated
  logout token can be passed as it is (with both `sid` and `sub`, the sid is revoked, and the
  other claims, e.g. `aud`, are ignored).
  Each enabled kind costs one storage lookup when a session that has that value is opened.
  Servers that are not upgraded yet do not check the revocations.
- feat(session): `session:is_reused` tells that `session:open` rejected an exchanged cookie
  session (with `exchange_once`) that was used again after `stale_ttl`, and
  `session:get_reused` gives its identity (`aud`, `sub`, `sid`, and `iss`, so that it can be
  passed to `session.revoke`), so that the application can react to it
- feat(session): `revoke_reuse` option to revoke the sessions that a reused session was
  exchanged for, and its sids
- feat(session): `revocation_cache_size` option for the size of the worker-local revocation
  cache (it was fixed to 1024 entries)

### Changed
- feat(session): `session:open` of a reused session returns `"session reused"` instead of
  `"session revoked"`
- fix(session): `session:logout` of one audience no longer creates a remember cookie when the
  session does not have one (it still rewrites an existing remember cookie without the audience)
- fix(session): `revocation_fail_mode` only decides whether a session is trusted when the
  revocation storage cannot be read. With `"open"`, a failed revocation write on
  `session:destroy` (and `session:logout` of the last audience) is now returned as an error,
  and with `exchange_once` a save fails when the exchange record cannot be written (it was
  saved without the record)
- perf(session): `session:destroy` authenticates the remember cookie from its header, and no
  longer reads the revocation storage or the session storage before revoking (or deleting)
  it, and a revocation mark is written without reading the revocation storage first (unless
  the revocation cache knows that the session is revoked). A destroy with a remember cookie
  that was already revoked no longer returns `"session revoked"`

### Fixed
- fix(session): the revocation storage errors were cached in the same worker-local cache as the
  revocation lookups, so during an outage the errors evicted the lookups that were still cached;
  now the errors have a cache of their own (thanks to @Hockenba)
- fix(session): `session:destroy` with `revocation_fail_mode = "closed"` did not clear the
  cookies when the session could not be revoked, so the user stayed logged in; now the
  cookies are cleared and the session closed, and the error is returned (also with `"open"`).
  The remember cookie is cleared also when it cannot be read
- fix(session): with `exchange_once`, `session:save`, `session:refresh`, `session:touch`, and
  `session.info:save` took a session that was revoked (destroyed or logged out) after it was
  opened for one that another request had exchanged: they returned `"session is stale"` (or
  `true`) and marked the session stale; now they return `"session revoked"`
- fix(session): `session:touch` of a storage session with `exchange_once` sent the cookie when
  the exchange could not be checked; now it returns the error
- fix(session): a session whose data could not be decrypted (or decoded) kept the metadata
  of the cookie after `session:open` failed, so a save continued the old session (its creation
  time, and with `exchange_once` its exchange) instead of starting a new one
- fix(session): when the save of `session:logout` of one audience failed, the audience was
  already removed from the session, so a retry logged out another audience
- fix(session): `session:logout` of the last audience of a session that has several audiences
  raised an error with remember enabled ("attempt to index a nil value"), unless the session
  was restored from the remember cookie on the same request, or with `enforce_same_subject`
- fix(session): when `session:logout` of one audience could not rewrite the remember cookie, the
  old remember cookie was kept, and a restore from it brought back the audience; now the remember
  cookie is cleared
- fix(session): `session:destroy` (with `exchange_once`) revoked the session first and then
  the sessions it was exchanged for, so when a write failed part of the way, a retry with the
  same cookie did not reach the rest of the chain, which stayed valid; now the session is
  revoked last (thanks to @Hockenba)
- fix(session): with `exchange_once`, the key of the session that a session was exchanged for
  was read back from the exchange record and used as a storage key without validation, so a
  tampered record could inject into the SQL queries of the MySQL and Postgres storages, or into
  the paths of the file storage; now a record whose successor is not a storage key is invalid
- fix(session): a session cookie that was changed in one character could still open as the same
  session: the unused bits of the last character of the header (and of the data) were not
  checked, the cookie of a storage session could have anything after the header, and a cookie
  session anything between the header and the data; now any change of a cookie rejects it
- fix(mysql, postgres): the values were put into the SQL queries in quotes, but without escaping,
  so e.g. a quote in an audience or a subject given to `read_metadata`, or in the cookie name,
  broke the query (an SQL injection); now the values are quoted with `ngx.quote_sql_str` (MySQL)
  and the `escape_literal` of pgmoon (Postgres)
- fix(session): `store_metadata` raised an error on save when the subject was a number (e.g. a
  numeric user id set with `session:set_subject`); now it is stored in its string form (as are
  the revocations by subject), and an empty subject is not stored

## [4.4.0] - 2026-12-01
### Added
- feat(session): `exchange_once` option to save (exchange) a session only once, for
  server-side storage sessions and for cookie sessions with a revocation storage
- feat(storage): atomic `add` in all the built-in storages
- feat(storage): `replace` in all the built-in storages (atomic except with file and dshm),
  used by `session.info:save` so that it does not bring back a destroyed session
- feat(session): `session:is_existing`, `session:is_stale`, and `session:is_closed`
- feat(session): `storage_cache_ttl` (and `storage_cache_size`) option for a worker-local cache
  of the session data of server-side storage sessions (disabled by default)
- perf(utils): derive keys (HKDF-Expand) with a reused HMAC instance instead of the KDF of
  resty.openssl, which makes opening and saving a session about 5 times faster (the derived
  keys stay the same)

### Fixed
- fix(session): with several audiences, session metadata stored the subjects as they are,
  without encoding or hashing them, which allowed SQL injection with the mysql and postgres
  storages (and broke saves with subjects that have quotes) when `store_metadata` was enabled
- fix(session): `session.info:save` returned `nil` on success and did not save the info
  of the remember session (since 4.0.0)
- fix(session): stored sessions were not limited to the absolute timeout (since 4.1.0)
- fix(mysql): connections were closed instead of reused after multi-statement queries
- fix(memcached, dshm): saving a stale session again extended the stale session
- fix(postgres): with a database time zone other than UTC, the clean up deleted valid sessions
  (or kept expired ones), and session metadata was not found
- fix(postgres): the `pool` option was not used
- fix(memcached): sessions and revocation marks with a ttl over 30 days expired immediately
- fix(session): `session:refresh` renewed the session only after more than 75% of the rolling
  timeout was spent (rounded up), and never with rolling timeouts of 3 seconds or less
- fix(session): a cookie session that was revoked elsewhere, but was not revoked in the
  revocation cache, could be saved, which exchanged it for a new session that was not
  revoked (since 4.3.0)
- fix(session): a revocation storage error cached in `"open"` fail mode was used in `"closed"`
  fail mode, and the revocation cache was not created with only `revocation_error_cache_ttl`

## [4.3.0] - 2026-11-09
### Added
- perf(*): cache revocation lookups in a worker-local LRU (thanks @Hockenba)

## [4.2.0] - 2026-08-24
### Added
- feat(*): revocation store for stateless cookie sessions (thanks @Hockenba)

## [4.1.5] - 2025-11-24
### Changed
- fix(*): timeout remember cookies instead of deleting


## [4.1.4] - 2025-08-11
### Fixed
- fix(redis-cluster): correctly pass username and password


## [4.1.3] - 2025-07-29
### Fixed
- fix(utils): disable the SP800-132 compliance checks (on FIPS mode, but doesn't violate FIPS)


## [4.1.2] - 2025-06-11
### Fixed
- fix(sesssion): revert caching hmac instance (fix #194, #196)


## [4.1.1] - 2025-04-15
### Fixed
- fix(deps): bump minimum resty.openssl to 1.5.0 (fix #190)
- fix(session): fix a backward incompatible change in 4.1.0 where storage was given as `false`
  (the `false` is again a synonym to `"cookie"`)


## [4.1.0] - 2025-04-15
### Fixed
- fix(session): take absolute timeout in account when calculating storage ttl
- fix(session): remember function didn't store flags as expected

### Added
- feat(session): allow binding session to external data

### Changed
- chore(utils): safer utils.is_fips_mode (fix #176)
- chore(session): a bit more relaxed assertions (fix #175)
- chore(utils): better caching of crypto primitives and move to non-deprecated crypto


## [4.0.5] - 2023-08-16
### Fixed
- fix(dshm/memcached): add a missing return parameter as otherwise pool parameters are not respected, fix #171


## [4.0.4] - 2023-06-05
### Changed
- chore(utils): remove dependency for lua_pack, fix #158


## [4.0.3] - 2023-02-21
### Fixed
- fix(*): redis authorization


## [4.0.2] - 2023-02-15
### Fixed
- fix(*): hkdf is not approved by FIPS, use PBKDF2 instead on FIPS-mode


## [4.0.1] - 2023-02-05
### Fixed
- fix(session): clear_request cookie to check remember_meta correctly before using it

### Added
- feat(opm): add more dependencies in requires
- feat(opm): add right version number requirements
- docs(readme): add remark on dependencies on installation section


## [4.0.0] - 2023-02-01
- Full rewrite of the library, and is not backwards compatible. Refer new
  documentation on this new library.


## [3.10] - 2022-01-14
### Fixed
- 3.9 introduced an issue where calling session:regenerate with flush=true,
  didn't really flush if the session strategy was `regenerate`.


## [3.9] - 2022-01-14
### Fixed
- Fix #138 issue of chunked cookies are not expired when session shrinks,
  thanks @alexdowad.
- Fix #134 where regenerate strategy destroyed previous session when calling
  `session:regenerate`, it should just `ttl` the old session.

### Added
- AES GCM mode support was added to AES cipher.
  This is recommended, but for backward compatibility it was not set as default.
  It will be changed in 4.0 release.
- Redis ACL authentication is now available.
  - Add `session_redis_username`
  - Add `session_redis_password`
  - Deprecate `session_redis_auth`; use `session_redis_password`

### Changed
- Optimize Redis and Memcache storage adapters to not connect to database
  when not needed.
  

## [3.8] - 2021-01-04
### Added
- Connection options are now passed to `redis cluster client` as well.


## [3.7] - 2020-10-27
### Fixed
- Fix #107 where `session.start` could release a lock for a short period

### Added
- Add `keep_lock` argument to `session.open`
- Add pluggable compressors, and implement `none` and `zlib` compressor


## [3.6] - 2020-06-24
### Fixed
- Fix `session:hide()` to only send a single `Cookie` header at most as
  reported by @jharriman who also provided a fix with #103. Thank you!


## [3.5] - 2020-05-22
### Fixed
- Fix `session:hide()` to not clear non-session request cookies that it
  seemed to do in some cases as reported by @altexy who also provided
  initial fix with #100. Thank you!


## [3.4] - 2020-05-08
### Fixed
- Fix session_cookie_maxsize - error attempt to compare string with number,
  fixes #98, thank you @vavra5

### Changed
- More robust and uniform configuration parsing


## [3.3] - 2020-05-06
### Fixed
- Fix `set_timeouts` is only called if all parameters are available,
  should fix #96, thank you @notdodo.
### Added
- Add `$session_memcache_connect_timeout` configuration option
- Add `$session_memcache_read_timeout` configuration option
- Add `$session_memcache_send_timeout` configuration option
- Add `$session_memcache_pool_name` configuration option
- Add `$session_memcache_pool_backlog` configuration option
- Add `$session_dshm_connect_timeout` configuration option
- Add `$session_dshm_read_timeout` configuration option
- Add `$session_dshm_send_timeout` configuration option
- Add `$session_dshm_pool_name` configuration option
- Add `$session_dshm_pool_backlog` configuration option


## [3.2] - 2020-04-30
### Added
- Support for Redis clusters
- Add `$session_redis_connect_timeout` configuration option
- Add `$session_redis_read_timeout` configuration option
- Add `$session_redis_send_timeout` configuration option
- Add `$session_redis_pool_name` configuration option
- Add `$session_redis_pool_backlog` configuration option
- Add `$session_redis_cluster_name` configuration option
- Add `$session_redis_cluster_dict` configuration option
- Add `$session_redis_cluster_maxredirections` configuration option
- Add `$session_redis_cluster_nodes` configuration option


## [3.1] - 2020-03-28
### Added
- A more flexible way to specify custom implementations:
  `require "resty.session".new { storage = require "my.storage" }`


## [3.0] - 2020-03-27
### Fixed
- Lock releasing is a lot more robust now

### Added
- Add idletime setting (thanks @Tieske), see `session.cookie.idletime`
- Add support for Cookie prefixes `__Host-` and `__Secure-` on Cookie
  name (see: https://tools.ietf.org/html/draft-ietf-httpbis-rfc6265bis-05#section-4.1.3)

### Changed
- The whole codebase was refactored and simplified, especially implementing
  new storage adapters is now a lot easier
- Redis and Memcached `spinlockwait` was changed from microseconds to milliseconds and default
  is set to `150` milliseconds,
- Redis and Memcache will only release locks that current session instance holds
- DSHM `session_dshm_store` was renamed to `session_dshm_region`
- BASE64 encoding now strips the padding


## [2.26] - 2020-02-11
### Added
- Add support for `SameSite=None` (#83) (thanks @bodewig)
- Style changes (#77) (thanks @Tieske)


## [2.25] - 2019-11-06
### Added
- Add SSL support for the Redis storage option (#75) (thanks @tieske)
- DSHM storage adapter (a distributed SHM storage based on Hazelcast for Nginx)
  (thanks @grrolland)


## [2.24] - 2019-07-09
### Fixed
- Avoid use unix socket and redis password with empty string
- Provide session id when closing, otherwise the lock is not deleted

### Added
- Added a configuration for session cookie max size (`session.cookie.maxsize`)


## [2.23] - 2018-12-12
### Added
- Added pluggable strategies with `default` and a new `regenerate` strategy
- Added pluggable `hmac`s
- Added `session.close`
- Added `ttl` to `storages`
- Added `session.cookie.discard`, a `ttl` how long to keep old sessions when
  renewing (used by `regenerate` strategy


## [2.22] - 2018-03-17
### Fixed
- Only sets self.cookie.secure if not defined.


## [2.21] - 2018-03-16
### Screwed
- Forgot to bump version number.


## [2.20] - 2018-03-16
### Fixed
- Fixes issue where check addr and check scheme could be faked.
  See also: https://github.com/bungle/lua-resty-session/issues/47
  Thanks @nielsole


## [2.19] - 2017-09-19
### Fixed
- Fixes small bug where aes could generate invalid salt on invalid input
  that further crashes Lua with error: bad argument #2 to 'salt' (number
  expected, got no value)


## [2.18] - 2017-07-10
### Fixed
- Automatically creates exactly 64 bits salt as required by the latest
  lua-resty-string.
  See also: https://github.com/bungle/lua-resty-session/issues/40
  Thanks @peturorri


## [2.17] - 2017-06-12
### Added
- Added session.hide() function to hide session cookies from upstream
  on reverse proxy scenarios.


## [2.16] - 2017-05-31
### Changed
- Delays setting the defaults until needed, allowing users to safely
  require "resty.session" in different contexts.


## [2.15] - 2017-02-13
## Added
- Added a support for chunked cookies.
  See also: https://github.com/bungle/lua-resty-session/issues/35
  Thanks @zandbelt


## [2.14] - 2016-12-16
### Fixed
- Lua code configuration parsing corrections (especially on boolean
  options).

## Added
- Added a more natural way to pass config arguments to storage
  adapters and ciphers in Lua code.
  See also: https://github.com/bungle/lua-resty-session/issues/34
  Thanks @hanxi


## [2.13] - 2016-11-21
### Changed
- On start we do send cookie now also if the settings have changed
  and the cookie expiry time needs to be reduced.

### Fixed
- Memcache storage adapter had a missing ngx.null.


## [2.12] - 2016-11-21
### Added
- Implemented pluggable session identifier generators.
- Implemented random session idenfier generator.

### Changed
- Now checks if headers were already sent before trying to set the
  cookie headers.
- SSL session identifier is not checked by default anymore.
- Lua session.identifier.length changed to session.random.length.
- Nginx $session_identifier_length changed to $session_random_length.


## [2.11] - 2016-09-30
### Changed
- Just another OPM release to correct the name.


## [2.10] - 2016-09-29
### Added
- Support for the official OpenResty package manager (opm).

### Changed
- Changed the change log format to keep-a-changelog.


## [2.9] - 2016-09-01
### Fixed
- Bugfix: Weird bug where RAND_bytes was not working on Windows platform.
  Code changed to use resty.random. See Also:
  https://github.com/bungle/lua-resty-session/issues/31
  Thanks @gtuxyco


## [2.8] - 2016-07-05
### Fixed
- Bugfix: AES Cipher used a wrong table for cipher sizes.
  See Also: https://github.com/bungle/lua-resty-session/issues/30
  Thanks @pronan


## [2.7] - 2016-05-18
### Added
- Redis storage adapter now supports Redis authentication.
  See Also: https://github.com/bungle/lua-resty-session/pull/28
  Thanks @cheng5533062


## [2.6] - 2016-04-18
### Changed
- Just cleanups and changed _VERSION to point correct version.


## [2.5] - 2016-04-18
### Fixed
- session.save close argument was not defaulting to true.


## [2.4] - 2016-04-17
### Added
- Cookie will now have SameSite attribute set as "Lax" by default.
  You can turn it off or set to "Strict" by configuration.

### Changed
- Calling save will now also set session.id if the save was called
  without calling start first.
  See Also: https://github.com/bungle/lua-resty-session/issues/27
  Thanks @hcaihao


## [2.3] - 2015-10-16
### Fixed
- Fixes issue #19 where regenerating session would throw an error
  when using cookie storage.
  See Also: https://github.com/bungle/lua-resty-session/issues/19
  Thanks @hulu1522


## [2.2] - 2015-09-17
### Changed
- Removed all session_cipher_* deprecated settings (it was somewhat
  broken in 2.1).
- Changed session secret to be by default 32 bytes random data
  See Also: https://github.com/bungle/lua-resty-session/issues/18
  Thanks @iain-buclaw-sociomantic

### Added
- Added documentation about removed features and corrected about
  session secret size accordingly.


## [2.1] - 2015-09-07
### Added
- Added architecture for Cipher adapter plugins.
  See Also: https://github.com/bungle/lua-resty-session/issues/16
  Thanks @mingfang
- Implemented AES cipher adapter (just like it was before)
- Implemented None cipher adapter (no encryption)
- Added documentation about pluggable ciphers

### Changed
- Changed JSON serializer to use cjson.safe instead


## [2.0] - 2015-08-31
### Added
- Added architecture for Storage adapter plugins.
  See Also: https://github.com/bungle/lua-resty-session/issues/13
- Implemented Client Side Cookie storage adapter.
- Implemented Memcache storage adapter.
  See Also: https://github.com/bungle/lua-resty-session/pull/14
  Thanks @zandbelt
- Implemented Redis storage adapter.
- Implemented Shared Dictionary (shm) storage adapter.
- Added architecture for Encoder and Decoder plugins.
- Implemented Base 64 encoder / decoder.
- Implemented Base 16 (hex) encoder / decoder.
- Added architecture for Serializer plugins
- Implemented JSON serializer.
- Persistent cookies will now also contain Max-Age in addition to Expires.
- Cookie domain attribute is not set anymore if not specified.
- Added notes about using lua-resty-session with Lua code cache turned off.
  See also: https://github.com/bungle/lua-resty-session/issues/15
  Thanks @BizShuk


## [1.7] - 2015-08-03
### Added
- Added session.open() function that only opens a session but doesn't send
  the cookie (until start is called).
  See also: https://github.com/bungle/lua-resty-session/issues/12
  Thanks @junhanamaki

### Fixed
- Fixed cookie expiration time format on Firefox bug:
  https://github.com/bungle/lua-resty-session/pull/10
  Thanks @junhanamaki
- Bugfix: Fixed an issue of overwriting a variable:
  https://github.com/bungle/lua-resty-session/pull/11
  Thanks @junhanamaki


## [1.6] - 2015-05-05
### Fixed
- Fixed truncated cookie value bug:
  https://github.com/bungle/lua-resty-session/pull/8
  Thanks @kipras


## [1.5] - 2014-11-27
### Fixed
- Cookies are not always "secure":
  https://github.com/bungle/lua-resty-session/issues/5
  Thanks @vladimir-smirnov-sociomantic

### Added
- Added documentation about Nginx SSL/TLS configuration settings related
  to session lifetime and ssl session ids.


## [1.4] - 2014-11-26
### Fixed
- Bugfix: Fixed an issue where session configurations did get cached
  on a module level. This issue is discussed in pull-request #4:
  https://github.com/bungle/lua-resty-session/pull/4
  Thanks @kipras.

### Added
- Added session.new function.
- Added documentation about Nginx configuration used as defaults (not read
  on every request), and documented session.new.

### Changed
- session.start{ ... } (a call with config parameters) works now as expected.
- session.start now returns additional extra boolean parameter that can be
  used to check if the session is s new session (false) or a previously
  started one (true).


## [1.3] - 2014-11-14
### Added
- Added support for persistent sessions. See issue #2.
- Added session.check.ssi, session.cookie.persistent and the related Nginx
  configuration variables.
- Added Max-Age=0 to expiration code.


## [1.2] - 2014-10-12
### Fixed
- Changed encode and decode functions to operate with correct number of
  arguments. See issue #1.


## [1.1] - 2014-10-03
### Security
- There was a bug where additional user agent, scheme, and remote addr
  (disabled by default) was not checked.

### Added
- Added _VERSION field.

### Changed
- Simplied a code a lot (e.g. internal setcookie and getcookie functions are
  now cleaner). Removed a lot of unneccessary lines from session.start by
  adding configs directly to session prototype.


## [1.0] - 2014-09-24
### Added
- LuaRocks Support via MoonRocks.
