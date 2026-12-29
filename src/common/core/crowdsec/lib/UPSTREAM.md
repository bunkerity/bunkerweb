# Vendored lua-cs-bouncer

This directory is [`crowdsecurity/lua-cs-bouncer`](https://github.com/crowdsecurity/lua-cs-bouncer) `lib/` plus the BunkerWeb
changes listed below. Read this file before touching a vendored file, and keep it true: a reviewer must be able to diff `lib/`
against the pristine upstream copy and find only what is listed here.

## 1. Pin

|              |                                                                                                         |
| ------------ | ------------------------------------------------------------------------------------------------------- |
| Repository   | <https://github.com/crowdsecurity/lua-cs-bouncer> (MIT, see `LICENSE`)                                  |
| Commit       | `26314ef0930c5128d75a914e318c1ec19729dc25` ("WAF: get all headers if more than 100 are present (#173)") |
| Commit date  | 2026-12-02                                                                                              |
| Vendored on  | 2026-12-15 (BunkerWeb 1.6.21~rc1)                                                                       |
| Previous pin | `175231e1` (#86, 2024-11-06), vendored in `cec171764` as the single file `lib/bouncer.lua`              |

Layout and names follow upstream: `lib/crowdsec.lua` and `lib/plugins/crowdsec/*.lua`. Upstream's module names
`plugins.crowdsec.<name>` are `crowdsec.lib.plugins.crowdsec.<name>` here (BW-02).

Checking the vendored files against the pristine copy: the repo's `trailing-whitespace` and `end-of-file-fixer` hooks run on `lib/`
(BW-03) and every file starts with a header (BW-01), so diff with
`git diff --no-index --ignore-space-at-eol --ignore-blank-lines <pristine file> <local file>`. A file that is not modified shows the
header lines and nothing else.

## 2. Files

"Header" is the licence header every vendored file starts with (BW-01). "Modified" means more than the header, the module name (BW-02)
and the whitespace normalisation (BW-03).

| Local path                       | Upstream path                        | Origin and licence                                                                                                                       | Modified                               |
| -------------------------------- | ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- |
| `LICENSE`                        | `LICENSE`                            | Crowdsec, MIT                                                                                                                            | no                                     |
| `crowdsec.lua`                   | `lib/crowdsec.lua`                   | Crowdsec, MIT                                                                                                                            | yes (BW-04 to BW-17, BW-32)            |
| `plugins/crowdsec/ban.lua`       | `lib/plugins/crowdsec/ban.lua`       | Crowdsec, MIT                                                                                                                            | no (module name only)                  |
| `plugins/crowdsec/captcha.lua`   | `lib/plugins/crowdsec/captcha.lua`   | Crowdsec, MIT                                                                                                                            | yes (BW-18, BW-19)                     |
| `plugins/crowdsec/challenge.lua` | `lib/plugins/crowdsec/challenge.lua` | Crowdsec, MIT                                                                                                                            | no (present, not wired, see section 4) |
| `plugins/crowdsec/config.lua`    | `lib/plugins/crowdsec/config.lua`    | Crowdsec, MIT                                                                                                                            | yes (BW-20 to BW-23)                   |
| `plugins/crowdsec/flag.lua`      | `lib/plugins/crowdsec/flag.lua`      | Crowdsec, MIT                                                                                                                            | no                                     |
| `plugins/crowdsec/iputils.lua`   | `lib/plugins/crowdsec/iputils.lua`   | Crowdsec, MIT, with functions of libmoon `lua/utils.lua` (MIT, Copyright (c) 2016 Paul Emmerich, `gh api repos/libmoon/libmoon/license`) | yes (BW-24, BW-31)                     |
| `plugins/crowdsec/live.lua`      | `lib/plugins/crowdsec/live.lua`      | Crowdsec, MIT                                                                                                                            | yes, replaced (BW-25)                  |
| `plugins/crowdsec/metrics.lua`   | `lib/plugins/crowdsec/metrics.lua`   | Crowdsec, MIT                                                                                                                            | yes (BW-26)                            |
| `plugins/crowdsec/osinfo.lua`    | `lib/plugins/crowdsec/osinfo.lua`    | Crowdsec, MIT                                                                                                                            | no                                     |
| `plugins/crowdsec/stream.lua`    | `lib/plugins/crowdsec/stream.lua`    | Crowdsec, MIT                                                                                                                            | yes, replaced (BW-27)                  |
| `plugins/crowdsec/template.lua`  | `lib/plugins/crowdsec/template.lua`  | Crowdsec, MIT                                                                                                                            | no                                     |
| `plugins/crowdsec/url.lua`       | `lib/plugins/crowdsec/url.lua`       | Crowdsec, MIT, from net.url (MIT, Bertrand Mansion, 2011-2021)                                                                           | no                                     |
| `plugins/crowdsec/utils.lua`     | `lib/plugins/crowdsec/utils.lua`     | Crowdsec, MIT                                                                                                                            | yes (BW-28, BW-29)                     |
| `decision_cache.lua`             | BunkerWeb-only                       | BunkerWeb                                                                                                                                | n/a                                    |
| `stream_lock.lua`                | BunkerWeb-only                       | BunkerWeb                                                                                                                                | n/a                                    |
| `sync.lua`                       | BunkerWeb-only                       | BunkerWeb                                                                                                                                | n/a                                    |
| `UPSTREAM.md`                    | BunkerWeb-only                       | BunkerWeb                                                                                                                                | n/a                                    |

Not vendored: upstream's `templates/`, `t/` (nginx test suite), `config_example.conf`, `README.md`, `.github/`. BunkerWeb renders its
own `crowdsec.conf` (`../misc/crowdsec.conf`), ships its own templates, and runs its own tests (`tests/unit`).

The BunkerWeb-only files hold what upstream has no equivalent for: `decision_cache.lua` (published generations of decisions),
`stream_lock.lua` (file lock between pollers), `sync.lua` (state and helpers shared by `crowdsec.lua`, `stream.lua` and `live.lua`).
The plugin-level files next to `lib/` (`../crowdsec.lua`, `../control.lua`, `../cache_partition.lua`, `../enforcement_state.lua`,
`../tls_client.lua`) are BunkerWeb's own and not part of this inventory.

## 3. Modifications

Header lines and the module name are one entry each (BW-01, BW-02), the hook whitespace is BW-03. Every other entry says what the
code does, where it came from, which tests prove it and whether upstream could make it obsolete. Tests are under `tests/unit/common`
unless a path says otherwise. "Plugin" files are the ones in `../`.

### Whole-tree entries

**BW-01. Licence and provenance headers.** Every vendored `.lua` file starts with SPDX line, copyright lines and the upstream path and
commit, plus "Modified by Bunkerity for BunkerWeb" when the file changed (see section 2). `LICENSE` is upstream's, unchanged.
Source: user request 2026-12-15. Tests: none (a diff shows them). Obsolete: never.

**BW-02. Module namespace.** `require "plugins.crowdsec.<name>"` is `require "crowdsec.lib.plugins.crowdsec.<name>"` in `ban`,
`captcha`, `iputils`, `metrics`, `utils`; upstream's `package.path` hack stays in `crowdsec.lua`. BunkerWeb loads Lua plugins as
`<plugin id>.<path>`. Source: `cec171764` (single-file form), nested here to keep upstream's layout. Tests: all `test_crowdsec_*`
(the fakes in `tests/unit/lua_crowdsec_fakes.lua` stub these names). Obsolete: never.

**BW-03. Whitespace and end of file.** Trailing whitespace and the missing last newline of upstream files are fixed by the repo's
`trailing-whitespace` and `end-of-file-fixer` hooks (`ban`, `flag`, `iputils`, `template`, `url`, `utils`).
Source: `cec171764`, `.pre-commit-config.yaml` (only `stylua` and `luacheck` skip `lib/`). Tests: `pre-commit run --files lib/...`.
Obsolete: never; use `--ignore-space-at-eol --ignore-blank-lines` when diffing.

### `crowdsec.lua`

`crowdsec.lua` is BunkerWeb's version of upstream's main module, built on the 2025-03 vendoring (`bouncer.lua`). Upstream's module is a
singleton that reads nginx variables and calls `ngx.exit`; this one is built once per distinct service configuration
(`../crowdsec.lua` clears `package.loaded` around `require`, see its `new_bouncer`), keeps its state in one private `runtime` table,
and returns values for BunkerWeb to act on. The function names are upstream's (`init`, `allowIp`, `AppSecCheck`, `Allow`, `SetupStream`,
`SetupMetrics`, `validateCaptcha`, `GetCaptchaBackendKey`, `close`, `debug_metrics`).

**BW-04. Return values instead of `ngx.exit` and nginx variables.** `Allow` returns `(ok, message, banned, evidence)`; a ban is
answered by BunkerWeb (ban page, Bans list, `get_deny_status`) and not by `ban.apply`; `ban.new` is not called. The nginx-variable
switches are not read (section 4). Source: `cec171764`, `a8e6eaf32`. Tests: `test_crowdsec_bouncer_live_coverage_lua.py`
(`test_live_ban_denies_with_provenance_and_cached_ttl`, `test_request_bypasses`), `test_crowdsec_behaviour_lua.py`. Obsolete: never.

**BW-05. One instance per service configuration and cache namespaces.** `init(configFile, userAgent, cachePrefix, cacheFingerprint,
configAliases)`; `namespaced_cache` wraps `crowdsec_cache` and `crowdsec_metadata` with a Local API prefix, the captcha state uses an
explicit challenge prefix passed to `Allow`, per-service API and AppSec endpoints, the shared decision cache is partitioned
(`../cache_partition.lua`, SHA-256). Source: `a4a1a4887`, `c54c49e7e`. Tests: `test_crowdsec_cache_partition_lua.py`,
`test_crowdsec_bouncer_live_coverage_lua.py::test_connection_info_strips_credentials_queries_and_invalid_urls`. Obsolete: never.

**BW-06. Health, connection info, control and refresh.** `Health` (direct authenticated LAPI read, no cache), `ConnectionInfo`,
`HasExcludedLocations`, `RefreshIp`, `Control` (delegates to `../control.lua`). Source: `c54c49e7e`, `80ff4d501`, `a8e6eaf32`.
Tests: `test_crowdsec_bouncer_stream_coverage_lua.py::test_health_*`, `test_crowdsec_bouncer_live_coverage_lua.py::test_refresh_*`,
`test_crowdsec_control_*`. Obsolete: never.

**BW-07. Durable decisions and ban lease fencing.** `allowIp` reads published generations (`decision_cache.lua`), the enforcement
checkpoint (`../enforcement_state.lua`) and bootstrap entries, instead of upstream's one-key-per-decision lookup; stored decisions are
still enforced when the Local API is down, a unban or `refresh_ip` bumps a lease epoch (`bunkerweb.banlease`) so a late answer cannot
reinstall a ban. Source: `4c01f201a`, `a8e6eaf32`. Tests: `test_crowdsec_bouncer_stream_coverage_lua.py`
(`test_stream_error_keeps_ban_and_next_poll_recovers`, `test_disk_refresh_timer_waits_or_fails_closed`),
`test_crowdsec_bouncer_live_coverage_lua.py::test_inflight_epoch_change_cannot_install_ban`, `test_crowdsec_stream_reload.py`.
Obsolete: never.

**BW-08. Excluded locations include subpaths.** `Allow`: `EXCLUDE_LOCATION` matches the exact URI and everything below it, and logs
at DEBUG. Source: `e04bcff83`, and upstream #147 does the same (`utils.starts_with`): drop if the two ever diverge. Tests:
`test_crowdsec_bouncer_live_coverage_lua.py::test_excluded_location_descendant_is_bypassed`,
`::test_excluded_location_does_not_bypass_sibling_prefix`. Obsolete: yes if upstream's matching becomes equivalent.

**BW-09. Rewritten requests.** `Allow` still checks an internal request that was only rewritten (`ngx.ctx.bw.rewritten`).
Source: `a71fb5122`. Test: `test_crowdsec_bouncer_live_coverage_lua.py::test_rewritten_internal_request_is_still_denied`. Obsolete: never.

**BW-10. AppSec.** `AppSecCheck`: `ngx.req.get_headers(MAX_HEADERS)` (BunkerWeb's setting, upstream uses unlimited), a recorded
observation and evidence per call, failure policy (`APPSEC_FAILURE_ACTION`) with `source=failure_policy`, an invalid `APPSEC_URL`
disables AppSec only (`init`), `ngx.var.no_appsec` skips it. Source: `f5895d903` (upstream #173 does the header part with `0`),
`b031cdf5f`, `a4a1a4887`. Tests: `test_crowdsec_bouncer_live_coverage_lua.py` (`test_appsec_outage_obeys_failure_policy`,
`test_invalid_appsec_endpoint_keeps_local_api_checks`, `test_appsec_denial_actions_fall_back_to_ban`). Obsolete: the header limit if
BunkerWeb takes upstream's `get_headers(0)`.

**BW-11. AppSec request body.** Port of upstream #154 (file-buffered body streamed in 64 KiB chunks, `get_body` returns the body or
an iterator, its size, an unreadable flag and a cleanup), #163 (`can_read_body`: only lua-nginx-module 0.10.26 and gRPC cannot read an
HTTP/2+ body without length), #141 (`APPSEC_DROP_UNREADABLE_BODY`, denied with the fallback remediation, no AppSec call), #140
(`x-crowdsec-appsec-transfer-encoding`). Any failure to open, size or rewind the body file is an unreadable body. Source: port of
upstream #154, #163, #141, #140, the failure handling is BunkerWeb's. Tests: `test_crowdsec_upstream_port_lua.py::test_154_*`,
`::test_163_*`, `::test_141_*`, `::test_140_*`. Obsolete: the upstream parts are upstream's; the open/seek failures stay.

**BW-12. Captcha flow.** `Allow`: the captcha body is read only when a solution is pending (`52af3802e`), the solution is checked
before the AppSec call (upstream #153) but only when the Local API allows the IP or asks for a captcha, so a Local API ban is not
lifted by an AppSec captcha (BunkerWeb, `e04bcff83`), and an AppSec answer other than a ban never replaces a Local API ban (`Allow`,
after the AppSec call; test `test_a_local_api_ban_is_not_replaced_by_an_appsec_captcha`); a solved captcha is remembered for `CAPTCHA_EXPIRATION` for both sources and
only a state of the same source skips the page (upstream #153); the page is served with `CAPTCHA_RET_CODE` (upstream #99); a state
created by AppSec is not dropped when the Local API allows the IP. `remediation == "challenge"` falls back to `ban`, as before.
Source: `52af3802e`, `e04bcff83`, port of upstream #153 and #99. Tests: `test_crowdsec_bouncer_live_coverage_lua.py`
(`test_captcha_challenge_then_valid_solution_redirects`, `test_lapi_ban_blocks_pending_appsec_captcha_solution`,
`test_pending_captcha_reads_the_body_to_verify_the_solution`, `test_appsec_only_captcha_solution_redirects`). The captcha path is not
reachable in BunkerWeb today: `CAPTCHA_PROVIDER` renders empty, so `captcha.New` fails and every captcha remediation becomes a ban.
Obsolete: #153 and #99 are upstream's; the BunkerWeb condition stays.

**BW-13. Local API TLS client certificate.** Port of upstream #126. `init` loads `TLS_CLIENT_CERT` and `TLS_CLIENT_KEY` with `ngx.ssl`;
unusable material sets `TLS_AUTH_ERROR`, logs once and makes every Local API request of that configuration fail like an unreachable
Local API, never falling back to the API key; AppSec keeps its own key; an AppSec-only configuration loads nothing. Source: port of
upstream #126, BunkerWeb behaviour on failure. Tests: `test_crowdsec_upstream_port_lua.py::test_126_*`. Obsolete: never (the failure
policy), the loading if upstream's resty.http path works on BunkerWeb's LuaJIT (see BW-29).

**BW-14. Local API certificate check has its own switch.** `API_SSL_VERIFY` (`init`, `sync.request`): when the key is absent the Local
API follows `SSL_VERIFY`, as before the switch existed. The BunkerWeb management requests (`control.lua`) read
`MANAGEMENT_SSL_VERIFY` instead, set by `init`: they send the machine password, so only an explicit `API_SSL_VERIFY=false` turns
their check off. Source: 2026-12-15 port work (`CROWDSEC_API_SSL_VERIFY`). Tests:
`test_crowdsec_upstream_port_lua.py::test_api_verification_follows_ssl_verify_when_not_configured`, `::test_126_the_server_certificate_is_verified_unless_the_api_switch_is_off`,
`test_crowdsec_management_tls.py`.
Obsolete: only if upstream adds a separate switch.

**BW-15. Trailing slash of `API_URL`.** Stripped in `init`. Source: port of upstream #107 (upstream does it too in `init`); keep while
the two agree. Test: `test_crowdsec_upstream_port_lua.py::test_107_trailing_slash_of_the_api_url_is_removed`. Obsolete: yes if upstream's
behaviour stays identical, then drop this entry.

**BW-16. Usage metrics wiring.** `init` builds a `metrics` object when `USAGE_METRICS` is true, `API_URL` is set and the client
certificate is usable; `lookup` counts `processed` per IP version (not on the live recheck), `allowIp` counts `dropped` per IP version
and origin; `SetupMetrics` starts one 15 minute timer per worker whose tick elects the sender; the gauge `active_decisions` comes from
`stream.active_decisions()` (`decision_cache.active_counts`), i.e. from the decisions published under the Local API's cache prefix. Source: port of upstream #80, #98, #117, #146, adapted to
BunkerWeb's storage and instances. Tests: `test_crowdsec_upstream_port_lua.py::test_80_*`. Obsolete: never (see BW-26).

**BW-17. Sub-second durations and worker exit.** Port of upstream #127 (`decision_cache.duration` accepts `ms`, `us`, `ns` and
clamps to 1 ms) and #97 (`ngx.worker.exiting()` guards in `SetupStream`, `SetupMetrics` and the pollers). Tests:
`test_crowdsec_upstream_port_lua.py::test_127_*`, `::test_97_*`. Obsolete: the upstream parts if upstream's parser replaces
`decision_cache.duration`.

### Leaf modules

**BW-18. `captcha.lua` is an instance factory.** `New` returns a private instance (`GetTemplate`, `GetRetCode`,
`GetCaptchaBackendKey`, `Validate`) or `nil, error` instead of writing module state; strict validation of provider, keys, template and
provider answer; `Validate` verifies TLS and refuses on any error (upstream returns `true` on a request error and on an invalid secret).
`apply` is not provided (BW-04). Source: `c54c49e7e` (per-service captcha), `3482fd1b5`. Tests: `test_crowdsec_ban_captcha_coverage_lua.py`.
Obsolete: never.

**BW-19. `CAPTCHA_RET_CODE`.** `New(..., ret_code)` resolves the status through `utils.HTTP_CODE`; `GetRetCode` returns it. Port of
upstream #99 adapted to BW-18. Tests: `test_crowdsec_ban_captcha_coverage_lua.py::test_captcha_ret_code_*`. Obsolete: the upstream
part; the adaptation stays while BW-18 does.

**BW-20. Management credentials.** `config.lua` accepts `MANAGEMENT_LOGIN` and `MANAGEMENT_PASSWORD`, JSON-string encoded, and
refuses a value that does not decode. Source: `80ff4d501`. Tests: `test_crowdsec_lib_helpers_coverage_lua.py::test_config_valid_values_credentials_exclusions_and_defaults`.
Obsolete: never.

**BW-21. `API_SSL_VERIFY`.** Accepted key, validated as `SSL_VERIFY`, no default on purpose (BW-14). Tests: as BW-14.

**BW-22. `USAGE_METRICS`.** Accepted key, `true` or `false`, default `true`, an unsupported value logs and keeps `true`. Source: new.
Tests: `test_crowdsec_upstream_port_lua.py::test_80_the_setting_turns_the_metrics_off`, `tests/unit/jobs/test_crowdsec_port_settings.py::TestUsageMetricsSetting`.
Obsolete: only if upstream adds an equivalent switch.

**BW-23. `split` helper kept.** `config.lua` keeps the global `split(s, delimiter)` that upstream removed as dead code, because
`test_crowdsec_lib_helpers_coverage_lua.py::test_config_split_retains_each_field` reads it. Remove both together.

**BW-24. `iputils.lua`.** `parseIPAddress` reads `::ffff:a.b.c.d` as the IPv4 address and any other address containing `:` only as IPv6; the
IPv4 pattern is anchored. A decision on an IPv6 address with an IPv4 tail must not apply to that IPv4 address. Source: `93109d74e`.
Tests: `test_crowdsec_iputils_bitop_coverage_lua.py` (needs LuaJIT, `BW_LUAJIT`). Obsolete: drop if upstream anchors the pattern and
handles the mapped form.

**BW-25. `live.lua` replaced.** Same job as upstream (one Local API query per unknown IP in live mode), on BunkerWeb's storage:
`live.new(runtime, sync)` returns `{query}`; answers go through the bootstrap decision cache, `v2_allowed_` negative entries with
`CACHE_EXPIRATION`, the enforcement checkpoint, and are fenced by the ban lease epoch; failures use `sync_status`, return the evidence
of the matched decisions. Upstream's `live_query_api`/`live_query_tls`/`live_query_process` do not exist here. Source: `4c01f201a`,
`a8e6eaf32`, `c54c49e7e`, port of upstream #104. Tests: `test_crowdsec_bouncer_live_coverage_lua.py`. Obsolete: never.

**BW-26. `metrics.lua`.** Upstream's counters, JSON payload (`remediation_components`, `feature_flags: []`) and registry, as an instance
(`metrics.new(cache, userAgent, request, bucket)`): the bucket is the hash of the credential (API key or certificate), the counters
live in the instance's namespaced dict, the request goes through `sync.request` (API key or client certificate), a counter is lowered
by what was read instead of deleted, zero counters are not sent, a failed send gives the counts back, `send_if_due` elects one sender
per period with `safe_add`, label values are sanitised, `utc_startup_timestamp` is stored once. Upstream's `metrics:new`, global keys and
API key header are gone. The counters share the dict that holds the decisions, so they never evict: every write that allocates is
`safe_set`/`safe_add` (a full dict drops the sample and logs once a minute), a counter is created with `safe_add(key, 0)` and then
`incr` without `init`, and the registry is a fixed table of 512 slots (`registry_<i>`, open addressing: the search starts at a stable
hash of the counter key and probes linearly, a slot is claimed with `safe_add`, so a failed write consumes no capacity and two workers
never overwrite each other) instead of upstream's one comma-separated key rewritten by every worker. A gauge of an origin that is
gone is set to 0, not deleted, so it is not listed twice. A Local API that answers HTTP 404 to `/v1/usage-metrics` (CrowdSec before about 1.6.3) logs one `WARN` and `send_if_due` returns before taking the period lock, per worker, from module state (`unsupported`, keyed by the Local API URL) and not from the shared dict, so the next reload retries after an upgrade; the counts of that send are given back like any failed send. Other statuses and transport errors keep the `ERR` and the retry. No separate dict: no conf template changes. Source: port of upstream #80,
#98, #117, #146. Tests: `test_crowdsec_upstream_port_lua.py::test_80_*` (`never_use_an_evicting_write`,
`full_dict_drops_the_metric_samples`, `registrations_interleaved_between_workers_lose_no_counter`, `cannot_be_registered`,
`failed_slot_writes_consume_no_registry_capacity`, `511_failed_registrations`, `two_keys_on_one_start_slot`,
`a_full_registry_fails_the_registration`, `gives_the_counts_back_without_an_allocating_write`, `a_local_api_without_the_endpoint_gets_one_warning_and_no_more_sends`, `a_server_error_is_logged_as_an_error_and_retried_every_period`, `a_reload_sends_again_after_a_404`).
Obsolete: the payload part follows upstream.

**BW-27. `stream.lua` replaced.** `stream.new(runtime, sync)` returns `{query, active_decisions}`. `query` is the stream poller of
the 2025 fork: scheduled before any I/O, serialized by `stream_lock`, startup snapshots published as generations in the inactive slot
(`BW-30`), a checkpoint written to disk, failure statuses, `ngx.worker.exiting()` (BW-17), scenario filters (upstream #143, through
`sync.scenario_filters`). Upstream's `stream_query_api`, `stream_query_tls`, `stream_query_process`, `refresh_metrics` and its
`decision_cache/` keys do not exist here. Source: `4c01f201a`, `cf6d780d2`, `c4209c55b`, port of upstream #143 and #158. Tests:
`test_crowdsec_bouncer_stream_coverage_lua.py`, `test_crowdsec_stream_reload.py`. Obsolete: never.

**BW-28. `utils.item_to_string`.** Strict: refuses a non-string, a malformed range, a CIDR out of bounds and non-address text; masks a
range to its network address; returns `(key, ip_version)`. Source: `cec171764`, `4c01f201a`. Tests:
`test_crowdsec_bouncer_stream_coverage_lua.py::test_out_of_range_prefix_is_rejected`, `::test_ip_and_covering_range_bans_are_enforced`.
Obsolete: drop if upstream validates the same.

**BW-29. `utils` requests.** `get_remediation_http_request` and `..._tls` take an optional `opts` (`method`, `body`, `headers`) so the
usage metrics POST uses the decision queries' authentication; the TLS one goes through `../tls_client.lua`, because resty.http's
`ssl_client_cert` counts the certificate chain with `#`, which is 0 on BunkerWeb's LuaJIT (built without Lua 5.2 compatibility).
Source: 2026-12-15 port work. Tests: `test_crowdsec_upstream_port_lua.py::test_126_*`, `::test_80_metrics_go_through_the_client_certificate_and_no_api_key`.
Obsolete: the TLS part if BunkerWeb's LuaJIT gets `LUAJIT_ENABLE_LUA52COMPAT`.

### BunkerWeb-only files

**BW-30. `sync.lua`, `decision_cache.lua`, `stream_lock.lua`.** `sync.lua` is the code `bouncer.lua` held for the poller, the live
query and the control calls (`snapshot_ready`, `needs_startup`, `request`, `sync_status`, `decode_decisions`, `apply_decision`,
`with_stream_lock`, `in_stream_timer`, `refresh_enforcement`, `covering_keys`, `decision_target`). `decision_cache.lua` holds the
generations (`update`, `get`, `clear`, `clear_slot`, `retire_legacy`, `active_counts`, `duration`, `identity`). Two merged
contributions live here:

- PR #4307 (issue #4303): `decision_target` sends a decision with scope `Ip` and a CIDR value through the range key, used by
  `decode_decisions`, `apply_decision` and `RefreshIp`. Tests: `test_crowdsec_bouncer_stream_coverage_lua.py::test_ip_scope_with_cidr_value_is_enforced_as_a_range`,
  `test_crowdsec_bouncer_live_coverage_lua.py::test_live_ip_scope_with_cidr_value_denies`.
- PR #4286 (issue #4285): `store.clear_slot` empties the inactive slot before a `startup=true` snapshot is written (`stream.lua`).
  Tests: `test_crowdsec_bouncer_stream_coverage_lua.py::test_startup_pulls_clear_inactive_slot_metadata_and_stale_decisions`,
  `::test_clear_slot_preserves_active_slot_other_partitions_and_bootstrap_keys`, `::test_clear_slot_works_without_metadata_dict_and_ignores_invalid_slots`.

Source: `4c01f201a` and the PRs above. Obsolete: never.

**BW-33. A checkpoint re-read never takes the stream lock.** The stream poller holds that lock across its own request, up to
`STREAM_REQUEST_TIMEOUT` on a stopped or hanging Local API, so a lookup that had to re-read the checkpoint gave up after two seconds
and denied an address with no decision (after a restart in stream mode, and in a live service sharing its Local API with a stream one).
`refresh_enforcement` now only runs in a timer (`in_stream_timer(fn, pcall)`); `../enforcement_state.lua` reads the single checkpoint
file without a lock and restores the several files under the publication (sequence) lock, which covers local writes only. `save()`
sets its pending token inside that lock, before any file, so a reader that holds the lock trusts the token it reads there: its
writer finished or died, and the files are final. A checkpoint that is unreadable or corrupt
still denies. Source: new. Tests: `test_crowdsec_outage_lua.py`. Obsolete: never.

### Dropped upstream files

**BW-31. `bitop.lua` dropped, `iputils.lua` uses LuaJIT `bit`.** Upstream's `lib/plugins/crowdsec/bitop.lua` came from
`AlberTajuelo/bitop-lua`: that repository is gone (`gh api repos/AlberTajuelo/bitop-lua/license` answers 404) and the licence of the
original could not be determined, so the file is not shipped. `iputils.lua` requires LuaJIT's `bit` (it already needs LuaJIT's FFI, like
`flag.lua`; no `_VERSION` guard, because `bit32` has no `bswap`). `bit` answers a signed int32 where bitop answered 0 to 2^32-1, so
`ipv4_band`, `ipv6_band` and the IPv6 byte swap end in `% 2^32`: the range keys (`ipv4_<mask>_<network>`, `ipv6_<mask>_<network>`)
must stay byte-identical, or decisions written to the shared dict before a reload stop matching after it. `parseIP4Address` builds its
value with `ip * 256 + byte`. The unused globals `bswap16`, `hton16`, `ntoh16`, `hton`, `ntoh`, `_G.bswap` and the unused locals went
with the file. Source: 2026-12-15 licence cleanup. Tests: `test_crowdsec_iputils_bitop_coverage_lua.py::test_ipv4_range_key_is_unsigned_for_every_half_of_the_space`,
`::test_ipv6_range_key_words_are_unsigned` (need LuaJIT, `BW_LUAJIT`). Obsolete: never. Revendor: do not import `bitop.lua`, and
re-apply the `% 2^32` to any `bit` call in a new `iputils.lua`.

### `crowdsec.lua`, added after the vendoring

**BW-32. An excluded location covers both readings of the path.** `Allow`: when the request path holds `%2F` and reads differently
with it left encoded (`bunkerweb.segment_path`), `EXCLUDE_LOCATION` applies only if it covers that reading too (`excluded_location`,
which keeps the exact-or-below matching of BW-08). Source: new. Test:
`test_crowdsec_bouncer_live_coverage_lua.py::test_an_excluded_location_needs_both_readings_of_the_path`. Obsolete: never.

## 4. Upstream features not used

- **nginx-variable switches** (`crowdsec_disable_bouncer`, `crowdsec_enable_bouncer`, `crowdsec_disable_appsec`, `crowdsec_enable_appsec`,
  `crowdsec_always_send_to_appsec`; #111, #114): BunkerWeb enables CrowdSec per service with `USE_CROWDSEC`, so a variable would be a
  second bypass that settings do not govern. `ngx.var.no_appsec` is BunkerWeb's own (BW-10).
- **`.local` configuration merge** (#110): BunkerWeb renders `crowdsec.conf` from settings; a file next to it would escape them.
- **Challenge relay** (`challenge.lua`, #138): the file is vendored and not wired. A `challenge` remediation from AppSec falls back to
  `ban`, as before (BW-12). A separate change relays it (1.7 chantier, which also needs `headers` not to rewrite the CSP).
- **`ban.apply`, `captcha.apply`, `debug_metrics` in the CI nginx conf, the `t/` tests:** BunkerWeb answers itself (BW-04) and tests with its own suite.
- **Upstream's stream/live caches** (one key per decision under `decision_cache/`): replaced by BW-07, BW-25 and BW-27.

## 5. How to revendor

The commands below were run on the real tree on 2026-12-15 (zsh).

1. Pick the new commit and fetch a pristine copy of upstream there, and one at the current pin:

   ```sh
   cd src/common/core/crowdsec/lib
   fetch() { # $1 sha, $2 destination
     mkdir -p "$2"
     for f in LICENSE lib/crowdsec.lua $(gh api "repos/crowdsecurity/lua-cs-bouncer/git/trees/$1?recursive=1" --jq '.tree[] | select(.type=="blob") | .path' | grep -E '^lib/plugins/'); do
       mkdir -p "$2/$(dirname $f)"
       gh api "repos/crowdsecurity/lua-cs-bouncer/contents/$f?ref=$1" --jq .content | base64 -d > "$2/$f"
     done
   }
   OLD=$(mktemp -d) NEW=$(mktemp -d)
   fetch 26314ef0 $OLD && fetch <new sha> $NEW
   ```

2. Read what changed upstream, commit by commit and as a diff:

   ```sh
   gh api "repos/crowdsecurity/lua-cs-bouncer/compare/26314ef0...<new sha>" --jq '.commits[] | .sha[0:8] + " " + (.commit.message | split("\n")[0])'
   diff -ru $OLD/lib $NEW/lib
   ```

3. Check what is vendored now is still what section 2 and 3 say (only the listed entries differ from the old pin). Read the full hunks
   of every vendored file, `crowdsec.lua` included: a stat cannot tell which entry explains a change. Map each hunk to a BW-NN entry;
   a hunk no entry explains is a stray edit. `git diff --no-index` exits 1 when files differ, which is expected:

   ```sh
   for f in crowdsec.lua plugins/crowdsec/*.lua; do
     echo "=== $f"
     git diff --no-index --ignore-space-at-eol --ignore-blank-lines -- "$OLD/lib/$f" "$f"
   done
   ```

4. Never copy upstream's `bitop.lua` (BW-31). For every file section 2 marks "no", copy the new upstream file, then add its header (BW-01), the module name (BW-02) and let the
   hooks fix the whitespace (BW-03). For every file marked "yes", copy the new upstream file and re-apply each BW-NN entry by hand,
   reading the entry's source commit (`git show <commit> -- src/common/core/crowdsec/lib`) and its tests. `crowdsec.lua`, `live.lua`
   and `stream.lua` are not patched but ported: read the upstream diff for fixes that apply to the BunkerWeb equivalent (the port
   report of 2026-12-15 triages upstream commits that way). Update the "Obsolete" notes when upstream took over a modification.
5. Update the pin (section 1), the headers' commit (`sed -i 's/at 26314ef0/at <new sha>/' $(grep -l 'at 26314ef0' crowdsec.lua plugins/crowdsec/*.lua)`)
   and [`CHANGELOG.md`](../../../../../CHANGELOG.md) (one `[DEPS]` line).
6. Run the checks from the repository root, with the unit venv:

   ```sh
   .venv-unit/bin/python -B -m pytest -q -p no:cacheprovider tests/unit/common tests/unit/jobs -k crowdsec
   .venv-unit/bin/python -B -m pytest -q -p no:cacheprovider tests/unit
   pre-commit run --files $(git ls-files -mo src/common/core/crowdsec)
   ```

7. Run the live proof: memory note `reference_crowdsec_live_rig_overlay_tls.md` (overlay images on the released tag, two LAPIs, one TLS,
   AppSec). The usage metrics show up after the first 15 minute period in `cscli metrics show bouncers`.
