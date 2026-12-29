-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/crowdsec.lua) at 26314ef0
-- Modified by Bunkerity for BunkerWeb, see UPSTREAM.md
package.path = package.path .. ";./?.lua"

-- BunkerWeb build of upstream lua-cs-bouncer's lib/crowdsec.lua, see UPSTREAM.md.
-- Upstream's modules are `plugins.crowdsec.*`; here they live under `crowdsec.lib.plugins.crowdsec.*`.
local config = require "crowdsec.lib.plugins.crowdsec.config"
local decision_cache = require "crowdsec.lib.decision_cache"
local cache_partition = require "crowdsec.cache_partition"
local enforcement_state = require "crowdsec.enforcement_state"
local iputils = require "crowdsec.lib.plugins.crowdsec.iputils"
local http = require "resty.http"
local cjson = require "cjson"
local captcha = require "crowdsec.lib.plugins.crowdsec.captcha"
local flag = require "crowdsec.lib.plugins.crowdsec.flag"
local utils = require "crowdsec.lib.plugins.crowdsec.utils"
local url = require "crowdsec.lib.plugins.crowdsec.url"
local metrics = require "crowdsec.lib.plugins.crowdsec.metrics"
local sync_lib = require "crowdsec.lib.sync"
local stream_lib = require "crowdsec.lib.plugins.crowdsec.stream"
local live_lib = require "crowdsec.lib.plugins.crowdsec.live"
-- BunkerWeb local modification: pull MAX_HEADERS from BW config so
-- ngx.req.get_headers() does not silently truncate at 100 when operators raise it.
local bw_utils = require "bunkerweb.utils"
-- BunkerWeb local modification: lease epochs fence the decision cache against refresh_ip and unban.
local banlease = require "bunkerweb.banlease"
-- BunkerWeb local modification: an excluded location must cover both readings of a path with "%2F".
local segment_path = require "bunkerweb.segment_path"
local bit
if _VERSION == "Lua 5.1" then bit = require "bit" else bit = require "bit32" end

-- contain runtime = {}
local runtime = {}
-- remediations are stored in cache as int (shared dict tags)
-- we need to translate IDs to text with this.
runtime.remediations = {}
runtime.remediations["1"] = "ban"
runtime.remediations["2"] = "captcha"


runtime.timer_started = false

local csmod = {}

-- BunkerWeb only: the helpers the synchronization shares, and the upstream plugins built on them (see sync.lua).
-- Everything is built per instance: this module is loaded once per distinct per-service configuration.
local sync = sync_lib.new(runtime)
local snapshot_ready = sync.snapshot_ready
local needs_startup = sync.needs_startup
local get_remediation_http_request = sync.request
local sync_status = sync.sync_status
local decode_decisions = sync.decode_decisions
local apply_decision = sync.apply_decision
local in_stream_timer = sync.in_stream_timer
local refresh_enforcement = sync.refresh_enforcement
local covering_keys = sync.covering_keys
local scenario_filters = sync.scenario_filters
local item_to_string = sync.item_to_string
local stream = stream_lib.new(runtime, sync)
local live_check = live_lib.new(runtime, sync)

-- Usage metrics are sent to the Local API every 15 minutes (upstream METRICS_PERIOD).
local METRICS_PERIOD = 900

--- only for debug purpose
--- called only from within the nginx configuration file in the CI
function csmod.debug_metrics()
    METRICS_PERIOD = 15
    ngx.log(ngx.DEBUG, "Shortening metrics period to 15 seconds")
end

local PASSTHROUGH = "passthrough"
local DENY = "deny"

local APPSEC_API_KEY_HEADER = "x-crowdsec-appsec-api-key"
local APPSEC_IP_HEADER = "x-crowdsec-appsec-ip"
local APPSEC_HOST_HEADER = "x-crowdsec-appsec-host"
local APPSEC_VERB_HEADER = "x-crowdsec-appsec-verb"
local APPSEC_URI_HEADER = "x-crowdsec-appsec-uri"
local APPSEC_USER_AGENT_HEADER = "x-crowdsec-appsec-user-agent"
local APPSEC_TRANSFER_ENCODING_HEADER = "x-crowdsec-appsec-transfer-encoding"
local REMEDIATION_API_KEY_HEADER = 'x-api-key'

-- BunkerWeb local modification: BunkerWeb loads one private copy of this module per
-- distinct per-service configuration, and they all share the single crowdsec_cache
-- shared dict. Decision/stream keys use a Local API prefix; challenge keys use
-- an explicit service/config prefix passed to Allow, never request-global state.
local function namespaced_cache(dict, prefix)
  return {
    get = function(_, key) return dict:get(prefix .. key) end,
    set = function(_, key, value, exptime, flags)
      return dict:set(prefix .. key, value, exptime or 0, flags or 0)
    end,
    delete = function(_, key) return dict:delete(prefix .. key) end,
    safe_set = function(_, key, value, exptime) return dict:safe_set(prefix .. key, value, exptime or 0) end,
    add = function(_, key, value, exptime) return dict:add(prefix .. key, value, exptime or 0) end,
    safe_add = function(_, key, value, exptime) return dict:safe_add(prefix .. key, value, exptime or 0) end,
    incr = function(_, key, value, initial) return dict:incr(prefix .. key, value, initial) end,
    ttl = function(_, key) return dict:ttl(prefix .. key) end,
    expire = function(_, key, ttl) return dict:expire(prefix .. key, ttl) end,
    get_keys = function()
      local keys = {}
      for _, key in ipairs(dict:get_keys(0)) do
        if key:sub(1, #prefix) == prefix then keys[#keys + 1] = key:sub(#prefix + 1) end
      end
      return keys
    end,
  }
end


-- Parse the PEM client certificate and private key used for mTLS to the Local API (upstream lua-cs-bouncer #126).
-- resty.http wants the cdata objects ngx.ssl builds, not the file paths.
local function load_client_certificate(cert_path, key_path)
  if cert_path == nil or cert_path == "" then
    return nil, nil, "TLS_CLIENT_CERT path is required when USE_TLS_AUTH is enabled"
  end
  if key_path == nil or key_path == "" then
    return nil, nil, "TLS_CLIENT_KEY path is required when USE_TLS_AUTH is enabled"
  end
  local ssl = require "ngx.ssl"
  local function read(path, what)
    local handle, open_err = io.open(path, "r")
    if not handle then
      return nil, "Failed to open client " .. what .. " " .. path .. ": " .. tostring(open_err)
    end
    local data = handle:read("*a")
    handle:close()
    return data
  end
  local cert_pem, cert_err = read(cert_path, "certificate")
  if not cert_pem then return nil, nil, cert_err end
  local cert, parse_err = ssl.parse_pem_cert(cert_pem)
  if not cert then
    return nil, nil, "Failed to parse client certificate " .. cert_path .. ": " .. tostring(parse_err)
  end
  local key_pem, key_err = read(key_path, "private key")
  if not key_pem then return nil, nil, key_err end
  local key, key_parse_err = ssl.parse_pem_priv_key(key_pem)
  if not key then
    return nil, nil, "Failed to parse client private key " .. key_path .. ": " .. tostring(key_parse_err)
  end
  return cert, key, nil, cert_pem
end

-- init function
-- BW local mod: shared prefix/policy and durable service bindings.
function csmod.init(configFile, userAgent, cachePrefix, cacheFingerprint, configAliases)
  local conf, err = config.loadConfig(configFile, true)
  if conf == nil then
    return nil, err
  end
  -- Upstream lua-cs-bouncer #107: a trailing slash would build "//v1/decisions" URLs.
  conf["API_URL"] = (conf["API_URL"]:gsub("/+$", ""))
  runtime.conf = conf
  runtime.userAgent = userAgent
  runtime.cache = ngx.shared.crowdsec_cache
  if cachePrefix and cachePrefix ~= "" then -- BW local mod
    runtime.cache = namespaced_cache(runtime.cache, cachePrefix)
  end
  runtime.metadata = ngx.shared.crowdsec_metadata
  if runtime.metadata and cachePrefix and cachePrefix ~= "" then
    runtime.metadata = namespaced_cache(runtime.metadata, cachePrefix)
  end
  runtime.decisions = decision_cache.new(runtime.cache, runtime.metadata)
  runtime.cache_prefix = cachePrefix or "(default)"
  runtime.fingerprint = cacheFingerprint or cache_partition.fingerprint(conf)
  local policy = cache_partition.fingerprint(conf)
  -- Bootstrap live entries must never mutate either published stream slot.
  runtime.bootstrap_cache = namespaced_cache(runtime.cache, "bootstrap_" .. policy .. "|")
  runtime.bootstrap_decisions = decision_cache.new(runtime.bootstrap_cache,
    runtime.metadata and namespaced_cache(runtime.metadata, "bootstrap_" .. policy .. "|"))
  runtime.bootstrap_retry_after = nil
  runtime.enforcement = enforcement_state.new(runtime.cache_prefix, configAliases or {configFile})
  runtime.stream_lock_path = "/var/run/bunkerweb/crowdsec-" .. cache_partition.hash(cachePrefix or conf.API_URL or "") .. ".lock"
  runtime.fallback = runtime.conf["FALLBACK_REMEDIATION"]

  if runtime.conf["ENABLED"] == "false" then
    return "Disabled", nil
  end

  if runtime.conf["REDIRECT_LOCATION"] == "/" then
    ngx.log(ngx.ERR, "redirect location is set to '/' this will lead into infinite redirection")
  end

  local captcha_instance, captcha_err = captcha.New(runtime.conf["SITE_KEY"], runtime.conf["SECRET_KEY"], runtime.conf["CAPTCHA_TEMPLATE_PATH"], runtime.conf["CAPTCHA_PROVIDER"], runtime.conf["CAPTCHA_RET_CODE"])
  runtime.captcha = captcha_instance
  if not captcha_instance and runtime.conf["CAPTCHA_PROVIDER"] ~= nil and runtime.conf["CAPTCHA_PROVIDER"] ~= "" then
    ngx.log(ngx.ERR, "captcha configuration rejected, captcha remediations fall back to ban: " .. tostring(captcha_err))
  end


  -- local err = ban.new(runtime.conf["BAN_TEMPLATE_PATH"], runtime.conf["REDIRECT_LOCATION"], runtime.conf["RET_CODE"])
  -- if err ~= nil then
  --   ngx.log(ngx.ERR, "error loading ban plugins: " .. err)
  -- end

  if runtime.conf["REDIRECT_LOCATION"] ~= "" then
    table.insert(runtime.conf["EXCLUDE_LOCATION"], runtime.conf["REDIRECT_LOCATION"])
  end

  if runtime.conf["SSL_VERIFY"] == "false" then
    runtime.conf["SSL_VERIFY"] = false
  else
    runtime.conf["SSL_VERIFY"] = true
  end

  -- BW local mod: the Local API has its own verification switch. A configuration that does not carry
  -- API_SSL_VERIFY keeps following SSL_VERIFY, as it did before the switch existed.
  -- control.lua sends the machine password: only an explicit API_SSL_VERIFY=false turns its certificate check off.
  runtime.conf["MANAGEMENT_SSL_VERIFY"] = runtime.conf["API_SSL_VERIFY"] ~= "false"
  if runtime.conf["API_SSL_VERIFY"] == nil then
    runtime.conf["API_SSL_VERIFY"] = runtime.conf["SSL_VERIFY"]
  else
    runtime.conf["API_SSL_VERIFY"] = runtime.conf["API_SSL_VERIFY"] ~= "false"
  end

  -- Upstream lua-cs-bouncer #126: authenticate to the Local API with a TLS client certificate.
  -- Unusable material only disables the Local API side of this configuration, as an invalid AppSec endpoint only
  -- disables AppSec: the Local API requests then fail like those to an unreachable Local API (and never fall back
  -- to the API key), while AppSec keeps checking. An AppSec-only configuration has no Local API to load it for.
  runtime.conf["USE_TLS_AUTH"] = runtime.conf["USE_TLS_AUTH"] == "true"
  runtime.conf["TLS_AUTH_ERROR"] = nil
  local credential = "key:" .. tostring(runtime.conf["API_KEY"])
  if runtime.conf["USE_TLS_AUTH"] and runtime.conf["API_URL"] ~= "" then
    local cert, key, tls_err, cert_pem = load_client_certificate(runtime.conf["TLS_CLIENT_CERT"], runtime.conf["TLS_CLIENT_KEY"])
    if cert then
      credential = "tls:" .. cert_pem
      runtime.conf["TLS_CLIENT_CERT_PARSED"] = cert
      runtime.conf["TLS_CLIENT_KEY_PARSED"] = key
    else
      runtime.conf["TLS_AUTH_ERROR"] = tls_err
      ngx.log(ngx.ERR, "TLS client authentication to the Local API is unusable in ", configFile, " (", tostring(tls_err),
        "): Local API requests of this configuration will fail, the API key is not used instead")
    end
  end

  -- Upstream lua-cs-bouncer #80: usage metrics. They go to the Local API only, through the same authentication as
  -- the decision queries. Services that authenticate the same way to the same Local API share one counter bucket, so
  -- their counts add up across workers and one send per period reports them all.
  runtime.conf["USAGE_METRICS"] = runtime.conf["USAGE_METRICS"] ~= "false"
  runtime.metrics = nil
  if runtime.conf["USAGE_METRICS"] and runtime.conf["API_URL"] ~= "" and not runtime.conf["TLS_AUTH_ERROR"] then
    runtime.metrics = metrics.new(runtime.cache, userAgent, get_remediation_http_request, cache_partition.hash(credential))
  end

  runtime.conf["APPSEC_DROP_UNREADABLE_BODY"] = runtime.conf["APPSEC_DROP_UNREADABLE_BODY"] == "true"

  if runtime.conf["ALWAYS_SEND_TO_APPSEC"] == "false" then
    runtime.conf["ALWAYS_SEND_TO_APPSEC"] = false
  else
    runtime.conf["ALWAYS_SEND_TO_APPSEC"] = true
  end

  runtime.conf["APPSEC_ENABLED"] = false

  if runtime.conf["APPSEC_URL"] ~= "" then
    local ok, u = pcall(url.parse, runtime.conf["APPSEC_URL"])
    if ok and u and u.host and (u.scheme == "http" or u.scheme == "https") then
      runtime.conf["APPSEC_ENABLED"] = true
      runtime.conf["APPSEC_HOST"] = u.host .. (u.port and ":" .. u.port or "")
      ngx.log(ngx.NOTICE, "APPSEC is enabled on '" .. runtime.conf["APPSEC_HOST"] .. "'")
    else
      ngx.log(ngx.ERR, "Invalid AppSec URL in ", configFile, ", disabling AppSec for this configuration")
      runtime.conf["APPSEC_URL"] = ""
    end
  end


  -- Shared decisions survive reloads; only a changed policy or stale sync needs a snapshot.
  if needs_startup() then
    runtime.cache:incr("startup_request", 1, 0)
    local succ, err = runtime.cache:safe_set("startup", true)
    if not succ then
      ngx.log(ngx.ERR, "failed to add startup key in cache: "..err)
    end
  end

  if runtime.conf["API_URL"] == "" and  runtime.conf["APPSEC_URL"] == "" then
    ngx.log(ngx.ERR, "Neither API_URL or APPSEC_URL are defined, remediation component will not do anything")
  end

  if runtime.conf["API_URL"] == "" and  runtime.conf["APPSEC_URL"] ~= "" then
    ngx.log(ngx.ERR, "Only APPSEC_URL is defined, local API decisions will be ignored")
  end



  return true, nil
end


function csmod.validateCaptcha(captcha_res, remote_ip)
  if not runtime.captcha then return false, "captcha is not configured" end
  return runtime.captcha.Validate(captcha_res, remote_ip)
end


-- A direct authenticated read: no decision cache, stream timer, remediation or
-- AppSec application request can turn an unavailable LAPI into a healthy result.
function csmod.Health()
  if not runtime.conf then return false, "CrowdSec configuration is not loaded" end
  if runtime.conf["API_URL"] == "" then
    return runtime.conf["APPSEC_ENABLED"], "No Local API configured; AppSec health is not checked", false
  end
  local res, err = get_remediation_http_request(runtime.conf["API_URL"] .. "/v1/decisions?ip=127.0.0.1")
  if err or not res then return false, "Local API request failed" end
  if res.status ~= 200 then return false, "Local API returned HTTP " .. tostring(res.status) end
  local ok, decisions = pcall(cjson.decode, res.body)
  if not ok or (decisions ~= cjson.null and (type(decisions) ~= "table" or not res.body:match("^%s*%["))) then
    return false, "Invalid Local API response"
  end
  return true, nil, true
end


local METHODS_WITH_BODY = {POST = true, PUT = true, PATCH = true, DELETE = true}

-- Chunk size when a file-backed request body is streamed to the AppSec (upstream lua-cs-bouncer #154).
local BODY_CHUNK_SIZE = 65536

-- Whether ngx.req.read_body() can be called on this request (upstream lua-cs-bouncer #163).
-- The body of an HTTP/2 or HTTP/3 request without a content-length can not be read when
--  * lua-nginx-module is 0.10.26, which throws for such requests (reverted in 0.10.27), or
--  * it is gRPC, whose stream may stay open: read_body() would block until client_body_timeout.
local function can_read_body()
  if ngx.req.http_version() < 2 or ngx.var.http_content_length ~= nil then
    return true
  end
  if ((ngx.config or {}).ngx_lua_version) == 10026 then
    return false
  end
  local content_type = ngx.var.http_content_type
  if content_type ~= nil and content_type:sub(1, 16):lower() == "application/grpc" then
    return false
  end
  return true
end

-- The request body, to forward it to the AppSec (upstream lua-cs-bouncer #154).
-- A body nginx kept in memory is returned as is. A body it buffered to a temporary file is returned as an
-- iterator that lua-resty-http pumps chunk by chunk: it can be as large as client_max_body_size, and
-- loading it whole would put it on the Lua heap.
-- Returns the body (string, iterator or nil), the number of bytes the AppSec should expect, whether the
-- request should have a body that could not be read, and a cleanup to call once the request is done.
local function get_body()
  if not can_read_body() then
    ngx.log(ngx.DEBUG, "Cannot read the body of a HTTP/2+ request without content-length")
    return nil, 0, METHODS_WITH_BODY[ngx.var.request_method] == true, nil
  end
  ngx.req.read_body()

  local body = ngx.req.get_body_data()
  if body ~= nil then
    return body, #body, false, nil
  end

  -- the body did not fit in client_body_buffer_size and nginx buffered it to a temporary file
  local bodyfile = ngx.req.get_body_file()
  if bodyfile == nil then
    return nil, 0, false, nil
  end
  -- From here on a body exists: any failure to read it is an unreadable body, so that
  -- APPSEC_DROP_UNREADABLE_BODY applies instead of the request passing unchecked.
  local fh, err = io.open(bodyfile, "rb")
  if fh == nil then
    ngx.log(ngx.ERR, "failed to open request body file " .. bodyfile .. ": " .. tostring(err))
    return nil, 0, true, nil
  end
  -- the file holds the decoded body: its size is what the AppSec must expect, whatever the client announced
  local size = fh:seek("end")
  if size == nil then
    fh:close()
    ngx.log(ngx.ERR, "failed to get the size of request body file " .. bodyfile)
    return nil, 0, true, nil
  end
  if fh:seek("set") == nil then
    fh:close()
    ngx.log(ngx.ERR, "failed to rewind request body file " .. bodyfile)
    return nil, 0, true, nil
  end
  local closed = false
  local function close_body()
    if not closed then
      closed = true
      fh:close()
    end
  end
  local function iterator()
    if closed then return nil end
    local chunk = fh:read(BODY_CHUNK_SIZE)
    if chunk == nil then close_body() end
    return chunk
  end
  return iterator, size, false, close_body
end

-- The POST arguments of a pending captcha solution. nil when the body can not be read, or when nginx
-- buffered it to a file (get_post_args then fails).
local function get_post_args()
  if not can_read_body() then return nil end
  ngx.req.read_body()
  return (ngx.req.get_post_args())
end

function csmod.GetCaptchaTemplate()
  return runtime.captcha and runtime.captcha.GetTemplate()
end

function csmod.GetCaptchaBackendKey()
  return runtime.captcha and runtime.captcha.GetCaptchaBackendKey()
end

function csmod.SetupStream()
  -- if it stream mode and startup start timer
  if runtime.conf["API_URL"] == "" then
    return
  end
  ngx.log(ngx.DEBUG, "timer started: " .. tostring(runtime.timer_started) .. " in worker " .. tostring(ngx.worker.id()))
  -- upstream lua-cs-bouncer #97: no timer is created in a worker that is shutting down
  if runtime.timer_started == false and runtime.conf["MODE"] == "stream" and not ngx.worker.exiting() then
    local ok, err
    ok, err = ngx.timer.at(runtime.conf["UPDATE_FREQUENCY"], stream.query)
    if not ok then
      return true, nil, "Failed to create the timer: " .. (err or "unknown")
    end
    runtime.timer_started = true
    ngx.log(ngx.DEBUG, "Timer launched")
  end
end

--- Set up the timer that sends the usage metrics to the Local API (upstream csmod.SetupMetrics).
--- Every worker starts one chain that fires every METRICS_PERIOD; the workers share the counters and elect the one
--- that sends, so a period is reported once per Local API credential, whatever the number of workers or services.
--- The first period only counts: nothing is sent before it has elapsed.
function csmod.SetupMetrics()
  if not runtime.metrics then
    return
  end
  if runtime.metrics_timer_started or ngx.worker.exiting() then
    return
  end
  local function tick(premature)
    if premature or ngx.worker.exiting() then
      return
    end
    -- scheduled before the send, so a failure cannot end the chain
    local ok, err = ngx.timer.at(METRICS_PERIOD, tick)
    if not ok then
      ngx.log(ngx.ERR, "Failed to create the metrics timer: " .. tostring(err))
    end
    local sent, send_err = pcall(runtime.metrics.send_if_due, runtime.metrics, runtime.conf["API_URL"], METRICS_PERIOD, function()
      -- Counted from the decisions published under this Local API's cache prefix, whichever instance of the bucket
      -- sends: a live-mode service sharing the Local API and the credential of a stream-mode one reports its gauge,
      -- and a Local API with live services only has no published decisions, so no gauge.
      runtime.metrics:set_active_decisions(stream.active_decisions())
    end)
    if not sent then
      ngx.log(ngx.ERR, "Failed to send the metrics: " .. tostring(send_err))
    end
  end
  local ok, err = ngx.timer.at(METRICS_PERIOD, tick)
  if not ok then
    return true, nil, "Failed to create the metrics timer: " .. tostring(err)
  end
  runtime.metrics_timer_started = true
  ngx.log(ngx.DEBUG, "Metrics timer started in " .. tostring(METRICS_PERIOD) .. " seconds")
end

-- The decision lookup. `recheck` is set when live.lua asks again after a snapshot was published: such a call is part
-- of the request that is already being counted.
local recheck_ip
local function lookup(ip, recheck)
  if runtime.conf == nil then
    return true, nil, "Configuration is bad, cannot run properly"
  end

  if runtime.conf["API_URL"] == "" then
    return true, nil, nil
  end

  csmod.SetupStream()

  local key, ip_type = item_to_string(ip, "ip")
  if key == nil then
    return true, nil, "Check failed '" .. ip .. "' has no valid IP address"
  end
  if runtime.metrics and not recheck then
    runtime.metrics:increment("processed", 1, {ip_type = ip_type})
  end
  local selected, evidence
  local live = runtime.conf["MODE"] == "live"
  local bootstrap = runtime.conf["MODE"] == "stream" and not snapshot_ready()
  -- A policy mismatch still has a published snapshot. Disk fallback is used only
  -- without any published pointer, and never overrides a newer publication.
  local published = type(runtime.cache:get("v3_generation")) == "string"
  if not live and not published and not refresh_enforcement() then
    return false, "ban"
  end
  local store = live and runtime.bootstrap_decisions or runtime.decisions
  for _, target in ipairs(covering_keys(key)) do
    local remediation, matched = store.get(target)
    if not live and not published and not remediation then remediation, matched = runtime.enforcement.get(target) end
    if bootstrap and not remediation then remediation, matched = runtime.bootstrap_decisions.get(target) end
    if remediation then
      if not selected or remediation == "ban" then selected = remediation end
      if not evidence then evidence = matched else
        evidence.metadata_available = evidence.metadata_available and matched.metadata_available
        for _, decision in ipairs(matched.decisions) do evidence.decisions[#evidence.decisions + 1] = decision end
      end
    end
  end
  if selected then return false, selected, nil, evidence end
  if live or bootstrap then
    local cache = runtime.bootstrap_cache
    if cache:get("v2_allowed_" .. key) then return true end
    if live then
      local query_failed = false
      if not cache:get("live_retry_" .. key) then
        local allowed, remediation, err, matched, failed = live_check.query(ip, false, recheck_ip)
        if not failed then return allowed, remediation, err, matched end
        query_failed = true
      end
      -- Restored records protect outages, but never suppress normal live revalidation.
      if not refresh_enforcement() then return false, "ban" end
      for _, target in ipairs(covering_keys(key)) do
        local remediation, matched
        if not published then remediation, matched = runtime.decisions.get(target) end
        if not remediation then remediation, matched = runtime.enforcement.get(target) end
        if remediation and (not selected or remediation == "ban") then selected, evidence = remediation, matched end
      end
      if selected and query_failed and runtime.conf["CACHE_EXPIRATION"] > 0 then
        cache:safe_set("live_retry_" .. key, true, runtime.conf["CACHE_EXPIRATION"])
      end
      return selected == nil, selected, nil, evidence
    end
    if bootstrap and ngx.time() < math.max(runtime.bootstrap_cache:get("bootstrap_retry_after") or 0,
      runtime.bootstrap_retry_after or 0) then return true end
    return live_check.query(ip, bootstrap, recheck_ip)
  end
  return true, nil, nil
end

recheck_ip = function(ip) return lookup(ip, true) end

-- The origin of the decision that makes `remediation` apply, for the usage metrics (upstream t[2] of the decision)
local function decision_origin(evidence, remediation)
  for _, decision in ipairs(evidence and evidence.decisions or {}) do
    if decision.remediation == remediation and type(decision.origin) == "string" then
      if decision.origin == "lists" and type(decision.scenario) == "string" then
        return "lists:" .. decision.scenario
      end
      return decision.origin
    end
  end
  return "unknown"
end

function csmod.allowIp(ip)
  local ok, remediation, err, evidence, reported = lookup(ip)
  -- upstream counts a request as dropped once a decision applies to it
  if runtime.metrics and ok == false and remediation ~= nil then
    local _, ip_type = item_to_string(ip, "ip")
    runtime.metrics:increment("dropped", 1, {ip_type = ip_type or "unknown", origin = decision_origin(evidence, remediation)})
  end
  return ok, remediation, err, evidence, reported
end

function csmod.AppSecCheck(ip)
  local httpc = http.new()
  httpc:set_timeouts(runtime.conf["APPSEC_CONNECT_TIMEOUT"], runtime.conf["APPSEC_SEND_TIMEOUT"], runtime.conf["APPSEC_PROCESS_TIMEOUT"])

  local uri = ngx.var.request_uri
  local headers = ngx.req.get_headers(tonumber((bw_utils.get_variable("MAX_HEADERS", false))) or 100) -- BW local mod

  -- overwrite headers with crowdsec appsec require headers
  headers[APPSEC_IP_HEADER] = ip
  headers[APPSEC_HOST_HEADER] = ngx.var.http_host
  headers[APPSEC_VERB_HEADER] = ngx.var.request_method
  headers[APPSEC_URI_HEADER] = uri
  headers[APPSEC_USER_AGENT_HEADER] = ngx.var.http_user_agent
  headers[APPSEC_API_KEY_HEADER] = runtime.conf["API_KEY"]

  -- set CrowdSec APPSEC Host
  headers["host"] = runtime.conf["APPSEC_HOST"]

  local ok, remediation, status_code = true, "allow", 200
  if runtime.conf["APPSEC_FAILURE_ACTION"] == DENY then
    ok = false
    remediation = runtime.conf["FALLBACK_REMEDIATION"]
  end

  local method = "GET"

  local body, body_len, unreadable_body, close_body = get_body()
  local dropped = unreadable_body and runtime.conf["APPSEC_DROP_UNREADABLE_BODY"]
  if body ~= nil then
    if body_len > 0 then
      method = "POST"
      -- announce what is really sent: a chunked body has no content-length, and lua-resty-http requires one
      -- when the body is an iterator
      headers["content-length"] = tostring(body_len)
      -- upstream lua-cs-bouncer #140: nginx already de-chunked the body, so a transfer-encoding header would make
      -- lua-resty-http frame it again. The AppSec still gets the original value.
      if headers["transfer-encoding"] ~= nil then
        headers[APPSEC_TRANSFER_ENCODING_HEADER] = headers["transfer-encoding"]
        headers["transfer-encoding"] = nil
      end
    end
  else
    headers["content-length"] = nil
  end

  local res, err
  if dropped then
    -- upstream lua-cs-bouncer #141: the AppSec can not judge a body that was not read
    ngx.log(ngx.WARN, "Dropping request because its body is unreadable and APPSEC_DROP_UNREADABLE_BODY is enabled")
    ok, remediation, status_code = false, runtime.conf["FALLBACK_REMEDIATION"], ngx.HTTP_FORBIDDEN
  else
    res, err = httpc:request_uri(runtime.conf["APPSEC_URL"], {
      method = method,
      headers = headers,
      body = body,
      ssl_verify = runtime.conf["SSL_VERIFY"],
    })
    httpc:close()
    if close_body ~= nil then close_body() end
  end

  local observation = {at = ngx.time(), status = res and res.status or 0}
  local source = "appsec"
  if dropped then
    source = "failure_policy"
  elseif err or not res then
    err, source = "AppSec request failed", "failure_policy"
  elseif res.status == 200 then
    ok, remediation = true, "allow"
  elseif res.status == 403 then
    local decoded, response = pcall(cjson.decode, res.body)
    if decoded and type(response) == "table" and type(response.action) == "string" then
      ok = false
      remediation = response.action
      status_code = type(response.http_status) == "number" and response.http_status or ngx.HTTP_FORBIDDEN
    else
      err, source = "Invalid AppSec response", "failure_policy"
    end
  else
    err, source = "AppSec returned HTTP " .. tostring(res.status), "failure_policy"
  end
  -- Only known action labels and the response status leave this boundary.
  local known = {allow = true, ban = true, captcha = true, challenge = true}
  observation.action = known[remediation] and remediation or "unknown"
  observation.error = err
  runtime.cache:safe_set("appsec_last_observed", cjson.encode(observation))
  local evidence = {source = source, captured_at = observation.at, decisions = decision_cache.array(), metadata_available = true,
    appsec = {status = observation.status, action = observation.action}}
  return ok, remediation, status_code, err, evidence

end

-- BunkerWeb local modification: the excluded location covering this reading of the path, if any
local function excluded_location(path)
  for _, v in pairs(runtime.conf["EXCLUDE_LOCATION"]) do
    if path == v then
      return v
    end
    local uri_to_check = v
    if utils.ends_with(uri_to_check, "/") == false then
      uri_to_check = uri_to_check .. "/"
    end
    if utils.starts_with(path, uri_to_check) then
      return uri_to_check
    end
  end
end

function csmod.Allow(ip, challengePrefix)
  if runtime.conf["ENABLED"] == "false" then
    return true, "disabled"
  end

  -- A request that was only rewritten is internal too, but it is the original request and is marked by the access phase
  local bw_ctx = ngx.ctx.bw
  if runtime.conf["ENABLE_INTERNAL"] == "false" and ngx.req.is_internal() and not (bw_ctx and bw_ctx.rewritten) then
    return true, "internal"
  end

  if not challengePrefix or challengePrefix == "" then
    return false, "missing CrowdSec challenge namespace"
  end
  local challenge_cache = namespaced_cache(ngx.shared.crowdsec_cache, challengePrefix)

  local remediationSource = flag.BOUNCER_SOURCE
  local ret_code = nil

  if utils.table_len(runtime.conf["EXCLUDE_LOCATION"]) > 0 then
    local location = excluded_location(ngx.var.uri)
    if location then
      local segment = bw_ctx and segment_path(bw_ctx)
      if not segment or excluded_location(segment) then
        ngx.log(ngx.DEBUG,  "whitelisted location: " .. location)
        return true, "whitelisted " .. location
      end
    end
  end

  local ok, remediation, err, evidence, reported = csmod.allowIp(ip)
  if err ~= nil and not reported then
    ngx.log(ngx.ERR, "[Crowdsec] bouncer error: " .. err)
  end

  -- if the ip is now allowed, try to delete its captcha state in cache.
  -- only a state created for a LAPI decision is dropped here: an appsec captcha
  -- does not depend on the IP having a decision, so deleting it would destroy the
  -- pending verification (or the validated grace period) on every single request
  -- and make the captcha impossible to solve. (upstream lua-cs-bouncer #153)
  if ok == true then
    local _, cached_flags = challenge_cache:get("captcha_" .. ip)
    local cached_source = flag.GetFlags(cached_flags)
    if cached_source ~= flag.APPSEC_SOURCE then
      challenge_cache:delete("captcha_" .. ip)
    end
  end

  local captcha_ok = runtime.captcha ~= nil

  -- if captcha can be used (configuration is valid), we check whether this request is the submission of a captcha we
  -- are waiting for. This is done before querying the appsec: the form is posted back to the URI that triggered the
  -- captcha, so letting the appsec judge it again would just return the same remediation and we would never get a
  -- chance to validate the answer. (upstream lua-cs-bouncer #153)
  -- BunkerWeb local modification: only when the Local API allows the IP or asks for a captcha. A Local API ban is not
  -- lifted by solving a captcha that AppSec had asked for earlier.
  if captcha_ok and (ok == true or remediation == "captcha") then
    local previous_uri, flags = challenge_cache:get("captcha_"..ip)
    local source, state_id, err = flag.GetFlags(flags)
    -- the body is only needed to verify a solution: never buffer it for a request that has no pending captcha
    local post_args = previous_uri ~= nil and state_id == flag.VERIFY_STATE and get_post_args() or nil

    -- no arguments means it was likely not a post, abort here because the user hasn't provided a captcha solution

    if post_args ~= nil then
        local captcha_res = post_args[csmod.GetCaptchaBackendKey()] or 0
        if captcha_res ~= 0 then
            local valid, err = csmod.validateCaptcha(captcha_res, ip)
            if err ~= nil then
              ngx.log(ngx.ERR, "Error while validating captcha: " .. err)
            end
            if valid == true then
                -- the captcha has been solved: remember it for 'CAPTCHA_EXPIRATION' so we do not ask for another one
                -- right away. This applies to both sources: an appsec captcha is triggered by the request itself, so
                -- without this grace period the redirect below would hit the very rule that asked for the captcha
                -- and we would serve it again, forever. (upstream lua-cs-bouncer #153)
                local succ, err, forcible = challenge_cache:set("captcha_"..ip, previous_uri, runtime.conf["CAPTCHA_EXPIRATION"], bit.bor(flag.VALIDATED_STATE, source) )
                if not succ then
                  ngx.log(ngx.ERR, "failed to add key about captcha for ip '" .. ip .. "' in cache: "..err)
                end
                if forcible then
                  ngx.log(ngx.ERR, "Lua shared dict (crowdsec cache) is full, please increase dict size in config")
                end
                -- captcha is valid, we redirect the IP to its previous URI but in GET method
                ngx.req.set_method(ngx.HTTP_GET)
                return ngx.redirect(previous_uri)
            else
                ngx.log(ngx.ALERT, "Invalid captcha from " .. ip)
            end
        end
    end
  end

  -- check with appSec if the remediation component doesn't have decisions for the IP
  -- OR
  -- that user configured the remediation component to always check on the appSec (even if there is a decision for the IP)
  if ok == true or runtime.conf["ALWAYS_SEND_TO_APPSEC"] == true then
    if runtime.conf["APPSEC_ENABLED"] == true and ngx.var.no_appsec ~= "1" then
      local appsecOk, appsecRemediation, status_code, err, appsec_evidence = csmod.AppSecCheck(ip)
      if err ~= nil then
        ngx.log(ngx.ERR, "AppSec check: " .. err)
      end
      -- BunkerWeb local modification: a Local API ban is never downgraded by an AppSec answer (a captcha, or a
      -- remediation the fallback maps to something weaker). An AppSec ban still replaces it for its evidence.
      local lapi_ban = ok == false and remediation == "ban"
      if appsecOk == false and not (lapi_ban and appsecRemediation ~= "ban") then
        ok = false
        remediationSource = flag.APPSEC_SOURCE
        remediation = appsecRemediation
        ret_code = status_code
        evidence = appsec_evidence
      end
    end
  end

  if runtime.fallback ~= "" then
    -- if remediation is not supported, fallback
    if remediation ~= "captcha" and remediation ~= "ban" then
      remediation = runtime.fallback
    end
  end

  -- An unusable captcha must deny even when the configured fallback is captcha.
  if remediation == "captcha" and not captcha_ok then
    remediation = "ban"
  end

  if not ok then
      if remediation == "ban" then
        ngx.log(ngx.ALERT, "[Crowdsec] denied '" .. ip .. "' with '"..remediation.."' (by " .. flag.Flags[remediationSource] .. ")")
        -- ban.apply(ret_code)
        evidence = evidence or {source = "lapi", captured_at = ngx.time(), decisions = decision_cache.array(), metadata_available = false}
        evidence.remediation = "ban"
        return true, "denied", true, evidence
      end
      -- if the remediation is a captcha and captcha is well configured
      if remediation == "captcha" and captcha_ok and ngx.var.uri ~= "/favicon.ico" then
          local previous_uri, flags = challenge_cache:get("captcha_"..ip)
          local source, state_id, err = flag.GetFlags(flags)
          -- we check if the IP is already in cache for captcha and not yet validated.
          -- a captcha solved for a LAPI decision does not grant a free pass on the appsec
          -- (and the other way around), so a validated state only counts for the source
          -- that asked for it. (upstream lua-cs-bouncer #153)
          if previous_uri == nil or state_id ~= flag.VALIDATED_STATE or source ~= remediationSource then
              ngx.header.content_type = "text/html"
              ngx.header.cache_control = "no-cache"
              -- upstream lua-cs-bouncer #99: CAPTCHA_RET_CODE
              local captcha_status = runtime.captcha.GetRetCode and runtime.captcha.GetRetCode() or ngx.HTTP_OK
              if captcha_status ~= ngx.HTTP_OK then ngx.status = captcha_status end
              ngx.say(csmod.GetCaptchaTemplate())
              local uri = ngx.var.uri
              -- in case its not a GET request, we prefer to fallback on referer
              if ngx.req.get_method() ~= "GET" then
                local headers, err = ngx.req.get_headers(tonumber((bw_utils.get_variable("MAX_HEADERS", false))) or 100) -- BW local mod
                for k, v in pairs(headers) do
                  if k == "referer" then
                    uri = v
                  end
                end
              end
              local succ, err, forcible = challenge_cache:set("captcha_"..ip, uri , 60, bit.bor(flag.VERIFY_STATE, remediationSource))
              if not succ then
                ngx.log(ngx.ERR, "failed to add key about captcha for ip '" .. ip .. "' in cache: "..err)
              end
              if forcible then
                ngx.log(ngx.ERR, "Lua shared dict (crowdsec cache) is full, please increase dict size in config")
              end
              ngx.log(ngx.ALERT, "[Crowdsec] denied '" .. ip .. "' with '"..remediation.."'")
              return
          end
      end
  end
  return true, "allow"
end


-- True when the effective exclude list (including a redirect location the plugin appended) is not empty
function csmod.HasExcludedLocations()
  local locations = runtime.conf and runtime.conf["EXCLUDE_LOCATION"]
  return type(locations) == "table" and #locations > 0
end

-- Read the decisions of one IP again from the Local API and replace this instance's cached entries for it,
-- with the lifetime rules the live query and the stream poller apply. Used after a decision was removed.
function csmod.RefreshIp(params)
  local ip = type(params) == "table" and params.ip
  local ip_key = type(ip) == "string" and item_to_string(ip, "ip")
  if not ip_key then return nil, "invalid ip", 400 end
  -- Fence first: whatever was captured before this point can no longer become a lease or a cache entry
  banlease.bump_lease_epoch(ip)
  local live = runtime.conf["MODE"] == "live"
  local fetched, fetch_err, fetch_status
  local function fetch(cancelled)
    if runtime.conf["API_URL"] == "" then
      fetched = decision_cache.array()
      return
    end
    local res, err = get_remediation_http_request(runtime.conf["API_URL"] .. "/v1/decisions?ip=" .. ip .. "&contains=true" .. scenario_filters())
    if cancelled() then return end
    if err or not res then
      fetch_err, fetch_status = "Local API request failed", 502
    elseif res.status ~= 200 then
      fetch_err, fetch_status = "Local API returned HTTP " .. tostring(res.status), 502
    else
      fetched = decode_decisions(res.body, false)
      if not fetched then fetch_err, fetch_status = "Invalid Local API response", 502 end
    end
    if not fetched then return end
    local checkpoint = runtime.enforcement.prepare(false, true)
    -- Replace every entry that can cover this IP, then apply what the Local API reports now
    local keys, seen = {}, {}
    local function add(item)
      if item and not seen[item] then seen[item] = true; keys[#keys + 1] = item end
    end
    for _, target in ipairs(covering_keys(ip_key)) do add(target) end
    for _, decision in ipairs(fetched) do add(sync.decision_target(decision)) end
    for _, item in ipairs(keys) do
      runtime.decisions.clear(item)
      runtime.bootstrap_decisions.clear(item)
      if checkpoint then checkpoint[item] = nil end
    end
    for _, decision in ipairs(fetched) do
      local scope = decision.scope:lower()
      if (scope == "ip" or scope == "range") and (runtime.conf["BOUNCING_ON_TYPE"] == "all" or runtime.conf["BOUNCING_ON_TYPE"] == decision.type) then
        local applied
        if live then
          applied = apply_decision(decision, false, ip_key, runtime.conf["CACHE_EXPIRATION"], nil, runtime.bootstrap_decisions, checkpoint)
        else
          applied = apply_decision(decision, false, nil, nil, nil, nil, checkpoint)
        end
        if not applied then
          fetched, fetch_err, fetch_status = nil, "Local decision cache is full", 502
          return
        end
      end
    end
    if checkpoint and not runtime.enforcement.save(checkpoint) then
      fetched, fetch_err, fetch_status = nil, "Enforcement checkpoint write failed", 502
      return
    end
    runtime.cache:delete("v2_allowed_" .. ip_key)
    runtime.bootstrap_cache:delete("v2_allowed_" .. ip_key)
  end
  -- Taken before the request: a poll that finishes first can never write older state over this one.
  local locked, lock_err = in_stream_timer(fetch)
  if not locked then
    if lock_err == "busy" then return nil, "busy", 503 end
    return nil, lock_err, 502
  end
  if not fetched then return nil, fetch_err, fetch_status end
  local remediation
  local ids = decision_cache.array()
  for _, decision in ipairs(fetched) do
    local scope = decision.scope:lower()
    if (scope == "ip" or scope == "range") and (runtime.conf["BOUNCING_ON_TYPE"] == "all" or runtime.conf["BOUNCING_ON_TYPE"] == decision.type) then
      local candidate = decision.type
      if candidate ~= "ban" and candidate ~= "captcha" then candidate = runtime.fallback end
      if not remediation or candidate == "ban" then remediation = candidate end
      ids[#ids + 1] = decision.id
    end
  end
  local bumped, bump_err = banlease.bump_redis_epoch(ip)
  if not bumped then return nil, "redis: " .. tostring(bump_err), 502 end
  return {ip = ip, remediation = remediation, decision_ids = ids, observed_at = ngx.time()}, nil, 200
end

function csmod.Control(action, params)
  if action == "refresh_ip" then return csmod.RefreshIp(params) end
  return require("crowdsec.control").run(runtime.conf, runtime.cache, action, params)
end

function csmod.ConnectionInfo()
  local conf = runtime.conf or {}
  local function safe_url(value)
    if type(value) ~= "string" then return "" end
    local scheme, authority, path = value:match("^([%a][%w+%.%-]*)://([^/?#]+)([^?#]*)")
    if not scheme or (scheme:lower() ~= "http" and scheme:lower() ~= "https") then return "" end
    authority = authority:match("([^@]+)$")
    if not authority or authority:find("[%s%c%%\\]") or path:find("[%s%c\\]") then return "" end
    if not authority:match("^[%w%.%-]+:?%d*$") and not authority:match("^%[[%x:%.]+%]:?%d*$") then return "" end
    return scheme:lower() .. "://" .. authority .. path
  end
  local info = {lapi_url = safe_url(conf.API_URL), appsec_url = safe_url(conf.APPSEC_URL), mode = conf.MODE,
    update_frequency = conf.UPDATE_FREQUENCY, cache_expiration = conf.CACHE_EXPIRATION,
    management_configured = type(conf.MANAGEMENT_LOGIN) == "string" and conf.MANAGEMENT_LOGIN ~= ""
      and type(conf.MANAGEMENT_PASSWORD) == "string" and conf.MANAGEMENT_PASSWORD ~= ""}
  if runtime.cache then
    info.last_successful_sync = runtime.cache:get("last_successful_sync")
    info.last_sync_error = runtime.cache:get("last_sync_error")
    local raw = runtime.cache:get("appsec_last_observed")
    if raw then
      local ok, observed = pcall(cjson.decode, raw)
      if ok then info.appsec_last_observed = observed end
    end
  end
  return info
end

-- Use it if you are able to close at shuttime
function csmod.close()
end

return csmod
