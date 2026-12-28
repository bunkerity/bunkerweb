package.path = package.path .. ";./?.lua"

local config = require "crowdsec.lib.config"
local decision_cache = require "crowdsec.lib.decision_cache"
local stream_lock = require "crowdsec.lib.stream_lock"
local semaphore = require "ngx.semaphore"
local cache_partition = require "crowdsec.cache_partition"
local enforcement_state = require "crowdsec.enforcement_state"
local iputils = require "crowdsec.lib.iputils"
local ipaddr = require "bunkerweb.ipaddr"
local http = require "resty.http"
local cjson = require "cjson"
local decision_json = cjson.new()
decision_json.decode_array_with_array_mt(true)
local captcha = require "crowdsec.lib.captcha"
local challenge = require "crowdsec.lib.challenge"
local flag = require "crowdsec.lib.flag"
local utils = require "crowdsec.lib.utils"
local ban = require "crowdsec.lib.ban"
local metrics = require "crowdsec.lib.metrics"
local url = require "crowdsec.lib.url"
-- BunkerWeb local modification: pull MAX_HEADERS from BW config so
-- ngx.req.get_headers() does not silently truncate at 100 when operators raise it.
local bw_utils = require "bunkerweb.utils"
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

-- Usage metrics are sent to the Local API every 15 minutes (upstream METRICS_PERIOD).
local METRICS_PERIOD = 900

local csmod = {}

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
-- shared dict. When those configurations target different Local APIs the caller
-- passes a short prefix so decisions, stream bookkeeping and captcha state cannot
-- bleed between them. Since the prefix became a hash of the Local API URL (port of dev
-- eda5fa2fb) EVERY deployment is prefixed, single-Local-API ones included: the prefix no
-- longer depends on how many endpoints there are, which is exactly what stopped adding an
-- endpoint from reshuffling the namespaces of all the others.
-- Two prefixes exist since the port of dev c54c49e7e: decision and stream keys keep the
-- Local API prefix bound to runtime.cache at init, while challenge state gets an explicit
-- per-service prefix handed to Allow -- several services can share one Local API, and a
-- captcha solved on one of them must not grant a pass on the next.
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
    incr = function(_, key, value, initial, initial_ttl) return dict:incr(prefix .. key, value, initial, initial_ttl) end,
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

local function snapshot_ready()
  local generation = runtime.cache:get("v3_generation")
  return type(generation) == "string" and generation:sub(1, #runtime.fingerprint + 1) == runtime.fingerprint .. "|"
end

local function needs_startup()
  local last = runtime.cache:get("last_successful_sync")
  local full = runtime.cache:get("last_successful_full_sync")
  return not snapshot_ready() or runtime.cache:get("stream_inflight") == true
    or not full or ngx.time() - full > 3600
    or not last or ngx.time() - last > math.max(300, 30 * runtime.conf["UPDATE_FREQUENCY"])
end

-- The request function of the Local API, defined below init: the usage metrics are given it when init builds them.
local request_local_api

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
function csmod.init(configFile, userAgent, cachePrefix, cacheFingerprint, configAliases, sharedPulls)
  local conf, err = config.loadConfig(configFile)
  if conf == nil then
    return nil, err
  end
  -- upstream lua-cs-bouncer #107: a trailing slash would put a double slash in front of every Local API path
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
  -- A stream position shared with another cache cannot be trusted for what changed: pull everything.
  runtime.full_pull = sharedPulls ~= nil and sharedPulls[cache_partition.pull_identity(conf)] == true
  -- Bootstrap live entries must never mutate either published stream slot.
  runtime.bootstrap_cache = namespaced_cache(runtime.cache, "bootstrap_" .. policy .. "|")
  runtime.bootstrap_decisions = decision_cache.new(runtime.bootstrap_cache,
    runtime.metadata and namespaced_cache(runtime.metadata, "bootstrap_" .. policy .. "|"))
  runtime.bootstrap_retry_after = nil
  runtime.enforcement = enforcement_state.new(runtime.cache_prefix, configAliases or {configFile})
  runtime.stream_lock_path = "/var/run/bunkerweb/crowdsec-" .. cache_partition.hash(cachePrefix or conf.API_URL or "") .. ".lock"
  -- Marks this instance, for every worker, while its last stream pull failed (see stream_query).
  runtime.failed_pull_key = "failed_pull_" .. cache_partition.hash(configFile)
  runtime.fallback = runtime.conf["FALLBACK_REMEDIATION"]

  if runtime.conf["ENABLED"] == "false" then
    return "Disabled", nil
  end

  if runtime.conf["REDIRECT_LOCATION"] == "/" then
    ngx.log(ngx.ERR, "redirect location is set to '/' this will lead into infinite redirection")
  end

  -- captcha.New returns an instance now (port of dev c54c49e7e), so the usable/unusable
  -- answer is a field on this worker's runtime rather than a "captcha_ok" key in the shared
  -- dict. That key was the bug the arm below used to work around: an eviction, or a worker
  -- that started before init wrote it, read back nil instead of false.
  local captcha_instance, captcha_err = captcha.New(runtime.conf["SITE_KEY"], runtime.conf["SECRET_KEY"], runtime.conf["CAPTCHA_TEMPLATE_PATH"], runtime.conf["CAPTCHA_PROVIDER"])
  runtime.captcha = captcha_instance
  -- BunkerWeb exposes no SITE_KEY/SECRET_KEY, so this is the normal state here and must not be
  -- an error: a `captcha` remediation is delegated to BunkerWeb's antibot plugin instead (see
  -- delegate_captcha in Allow). Only an operator who did configure a provider gets told.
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

  -- API_SSL_VERIFY keeps following SSL_VERIFY, as it did before the switch existed.
  local api_ssl_verify = runtime.conf["API_SSL_VERIFY"]
  -- The management calls send the machine password and its token: the AppSec switch must not turn their check off.
  runtime.conf["MANAGEMENT_SSL_VERIFY"] = api_ssl_verify ~= "false"
  if runtime.conf["SSL_VERIFY"] == "false" then
    runtime.conf["SSL_VERIFY"] = false
  else
    runtime.conf["SSL_VERIFY"] = true
  end
  if api_ssl_verify == nil then
    runtime.conf["API_SSL_VERIFY"] = runtime.conf["SSL_VERIFY"]
  else
    runtime.conf["API_SSL_VERIFY"] = api_ssl_verify ~= "false"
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
    runtime.metrics = metrics.new(runtime.cache, userAgent, function(...) return request_local_api(...) end, cache_partition.hash(credential))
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


-- `opts` ({method, body, headers}) is for the usage metrics POST.
local function get_remediation_http_request(link, live, opts)
  opts = opts or {}
  local httpc = http.new()
  if runtime.conf['MODE'] == 'stream' and not live then
    httpc:set_timeout(runtime.conf['STREAM_REQUEST_TIMEOUT'])
  else
    httpc:set_timeout(runtime.conf['REQUEST_TIMEOUT'])
  end
  local res, err
  if runtime.conf["TLS_AUTH_ERROR"] then
    -- Never the API key when the operator asked for the certificate
    res, err = nil, "TLS client certificate is unusable: " .. tostring(runtime.conf["TLS_AUTH_ERROR"])
  elseif runtime.conf["USE_TLS_AUTH"] then
    -- The certificate authenticates the bouncer, as upstream lua-cs-bouncer #126 does: no API key header.
    local headers = {
      ['Connection'] = 'close',
      ['User-Agent'] = runtime.userAgent
    }
    for name, value in pairs(opts.headers or {}) do headers[name] = value end
    res, err = require("crowdsec.tls_client").request(httpc, link, {
      method = opts.method or "GET",
      body = opts.body,
      headers = headers,
    }, runtime.conf["API_SSL_VERIFY"], runtime.conf["TLS_CLIENT_CERT_PARSED"], runtime.conf["TLS_CLIENT_KEY_PARSED"])
  else
    local headers = {
      ['Connection'] = 'close',
      [REMEDIATION_API_KEY_HEADER] = runtime.conf["API_KEY"],
      ['User-Agent'] = runtime.userAgent
    }
    for name, value in pairs(opts.headers or {}) do headers[name] = value end
    res, err = httpc:request_uri(link, {
      method = opts.method or "GET",
      body = opts.body,
      headers = headers,
      ssl_verify = runtime.conf["API_SSL_VERIFY"]
    })
  end
  httpc:close()
  if not res then
    -- The request error never reaches the sync status, which names no cause: keep it for TLS diagnosis.
    ngx.log(ngx.DEBUG, "[Crowdsec] Local API request failed: " .. tostring(err))
  end
  return res, err
end

request_local_api = get_remediation_http_request

-- Local API query-string filters on the scenario of a decision (upstream lua-cs-bouncer #143).
-- The Local API does the matching; both stay empty, so no filter, unless configured.
local function scenario_filters()
  return utils.scenario_filters(runtime.conf["SCENARIOS_CONTAINING"], runtime.conf["SCENARIOS_NOT_CONTAINING"])
end

-- A direct authenticated read: no decision cache, stream timer, remediation or
-- AppSec application request can turn an unavailable LAPI into a healthy result.
-- A direct authenticated read: no decision cache, stream timer, remediation or AppSec
-- application request can turn an unavailable Local API into a healthy result. Replaces the
-- Allow("127.0.0.1") the /crowdsec/ping handler used to make -- Allow now needs a per-service
-- challenge namespace the health check has no business inventing, and a cached decision for
-- 127.0.0.1 answered it without touching the Local API at all.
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

-- One identity per address, the one the rest of the core uses (ipaddr.key): an IPv4-mapped IPv6 address
-- (::ffff:a.b.c.d, in any spelling) is the IPv4 address a.b.c.d. Every other IPv6 spelling reaches the same
-- 128-bit value through inet_pton, so only the mapped form needs a rewrite.
local function mapped_to_ipv4(ip)
  local key = ipaddr.key(ip)
  if type(key) == "string" and key ~= ip and not key:find(":", 1, true) then return key end
  return ip
end

local function item_to_string(item, scope)
  if type(item) ~= "string" or type(scope) ~= "string" then return nil end
  local ip, cidr, ip_version
  if scope:lower() == "ip" then
    ip = item:find(":", 1, true) and mapped_to_ipv4(item) or item
  end
  if scope:lower() == "range" then
    if not item:match("^[^/]+/%d+$") then return nil end
    ip, cidr = iputils.splitRange(item, scope)
    -- ::ffff:a.b.c.d/N is the IPv4 range a.b.c.d/(N-96); a shorter prefix also covers addresses that are not
    -- mapped, so it stays an IPv6 range
    if ip and cidr and cidr >= 96 and ip:find(":", 1, true) then
      local mapped = mapped_to_ipv4(ip)
      if mapped ~= ip then ip, cidr = mapped, cidr - 96 end
    end
  end
  if not ip or not ip:match("^[%x:%.]+$") then return nil end

  local ip_network_address, is_ipv4 = iputils.parseIPAddress(ip)
  if ip_network_address == nil then
    return nil
  end
  if is_ipv4 then
    ip_version = "ipv4"
    if cidr == nil then
      cidr = 32
    end
  else
    ip_version = "ipv6"
    ip_network_address = ip_network_address.uint32[3]..":"..ip_network_address.uint32[2]..":"..ip_network_address.uint32[1]..":"..ip_network_address.uint32[0]
    if cidr == nil then
      cidr = 128
    end
  end

  if ip_version == nil then
    return "normal_"..item
  end
  if not cidr or cidr < 0 or cidr > (is_ipv4 and 32 or 128) then return nil end
  local ip_netmask = iputils.cidrToInt(cidr, ip_version)
  if is_ipv4 then
    ip_network_address = iputils.ipv4_band(ip_network_address, tonumber(ip_netmask))
  else
    ip_network_address = iputils.ipv6_band(ip_network_address, iputils.netmasks_by_key_type.ipv6[129 - cidr])
  end
  return ip_version.."_"..ip_netmask.."_"..ip_network_address
end

-- BunkerWeb local modification: the Local API stores a CIDR value under the Ip scope and matches it as a range.
local function decision_target(decision)
  local scope = decision.scope
  if scope:lower() == "ip" and decision.value:find("/", 1, true) then scope = "range" end
  return item_to_string(decision.value, scope)
end

local function sync_status(err)
  -- Logging may evict optional metadata, never enforcement records.
  local status = runtime.metadata or runtime.cache
  if err then
    runtime.cache:safe_set("last_sync_error", err)
    if runtime.metadata then status:set("sync_failed", 1) else status:safe_set("sync_failed", 1) end
    local logged, log_err
    if runtime.metadata then logged, log_err = status:add("sync_error_logged", true, 60)
    else logged, log_err = status:safe_add("sync_error_logged", true, 60) end
    local fallback_log = log_err ~= "exists"
      and (not runtime.last_error_log or ngx.time() - runtime.last_error_log >= 60)
    if logged or fallback_log then
      runtime.last_error_log = ngx.time()
      local hint = err == "Local decision cache is full" and "; increase CROWDSEC_CACHE_SIZE" or ""
      ngx.log(ngx.ERR, "CrowdSec sync failed [cache prefix ", runtime.cache_prefix, "]: ", err, hint)
    end
  else
    runtime.cache:safe_set("last_successful_sync", ngx.time())
    runtime.cache:delete("last_sync_error")
    if (status:get("sync_failed") or 0) > 0 and status:incr("sync_failed", -1) == 0 then
      ngx.log(ngx.NOTICE, "CrowdSec sync recovered [cache prefix ", runtime.cache_prefix, "]")
    end
  end
end

local function decode_decisions(body, stream)
  local ok, decisions = pcall(decision_json.decode, body)
  if not ok then return nil end
  if not stream and decisions == cjson.null then return {} end
  if type(decisions) ~= "table" then return nil end
  if stream then
    if not body:match("^%s*{") then return nil end
    for _, name in ipairs({"new", "deleted"}) do
      local group = decisions[name]
      if group == nil or group == cjson.null then
        decisions[name] = decision_cache.array()
      elseif type(group) ~= "table" or getmetatable(group) ~= cjson.array_mt then return nil end
    end
  elseif getmetatable(decisions) ~= cjson.array_mt then
    return nil
  end
  local groups = stream and {decisions.new, decisions.deleted} or {decisions}
  for i, group in ipairs(groups) do
    if group ~= cjson.null then
      for key, decision in pairs(group) do
        if type(key) ~= "number" or type(decision) ~= "table" or type(decision.scope) ~= "string"
          or type(decision.value) ~= "string" or type(decision.type) ~= "string" or #decision.type > 64
          or not decision_cache.identity(decision) then return nil end
        local scope = decision.scope:lower()
        if scope == "ip" or scope == "range" then
          if not decision_target(decision) then return nil end
          if (not stream or i == 1) and not decision_cache.duration(decision.duration) then return nil end
        end
      end
    end
  end
  return decisions
end

local function apply_decision(decision, deleted, key, max_ttl, generation, store, checkpoint)
  local scope = decision.scope:lower()
  if scope ~= "ip" and scope ~= "range" then return true end
  if runtime.conf["BOUNCING_ON_TYPE"] ~= "all" and runtime.conf["BOUNCING_ON_TYPE"] ~= decision.type then return true end
  local ttl = not deleted and decision_cache.duration(decision.duration) or nil
  local expires = ttl and ngx.time() + ttl
  if max_ttl then ttl = math.min(ttl, max_ttl) end
  local remediation = decision.type
  if remediation ~= "ban" and remediation ~= "captcha" then remediation = runtime.fallback end
  local target = key or decision_target(decision)
  if checkpoint then
    local entries = checkpoint[target] or {}
    checkpoint[target] = entries
    local subject = decision_cache.subject(decision)
    if deleted then
      for id, record in pairs(entries) do
        if record[3] == subject then entries[id] = nil end
      end
    end
    entries[decision_cache.identity(decision)] = not deleted and {expires, remediation, subject} or nil
  end
  if store == false then return true end
  return (store or runtime.decisions).update(
    target, decision, remediation, ttl, deleted, generation)
end

local function stream_query(premature)
  if premature or runtime.conf["API_URL"] == "" then return end
  -- Schedule before I/O/decoding so an invalid response cannot stop synchronization.
  local scheduled = ngx.timer.at(runtime.conf["UPDATE_FREQUENCY"], stream_query)
  if not scheduled then sync_status("Failed to schedule Local API synchronization") end
  -- One pull per period is shared by the services of a Local API, and their timers fire together: an instance whose last
  -- pull failed waits a moment, so that one broken credential cannot take every period. The random part gives each
  -- instance its turn when all of them failed, as after a Local API outage. A sleeping timer is a running one, and
  -- NGINX drops a timer beyond lua_max_running_timers (256) with the chain it carries: past 64, pull without waiting.
  local fired = ngx.time()
  if runtime.cache:get(runtime.failed_pull_key) and ngx.timer.running_count() < 64 then ngx.sleep(0.1 + math.random() * 0.4) end
  local locked, lock_err = stream_lock.run(runtime.stream_lock_path, function()
    runtime.decisions.retire_legacy()
    local last = runtime.cache:get("last_refresh")
    if last and fired - last < runtime.conf["UPDATE_FREQUENCY"] then return end
    local startup_request = runtime.cache:get("startup_request")
    local startup = runtime.full_pull or needs_startup() or runtime.cache:get("startup") == true
      or startup_request ~= runtime.cache:get("startup_completed")
    -- No TTL: a killed worker releases flock but leaves proof of an uncertain cursor.
    local marked = runtime.cache:safe_set("stream_inflight", true)
    if not marked then
      startup = true
      -- Even if this worker dies, a markerless failed full must be retried.
      runtime.cache:delete("last_successful_full_sync")
    end
    runtime.cache:safe_set("last_refresh", fired)
    local answered = false
    local res, err = get_remediation_http_request(runtime.conf["API_URL"] .. "/v1/decisions/stream?startup=" .. tostring(startup) .. scenario_filters())
    if err or not res then
      sync_status("Local API request failed")
    elseif res.status ~= 200 then
      sync_status("Local API returned HTTP " .. tostring(res.status))
    else
      local decisions = decode_decisions(res.body, true)
      if not decisions then
        sync_status("Invalid Local API response")
      else
        answered = true
        local applied, generation = true, nil
        local changed = startup or #decisions.new > 0 or #decisions.deleted > 0
        local checkpoint = changed and runtime.enforcement.prepare(startup) or nil
        if changed and not checkpoint then applied = false end
        if startup then
          -- Retry in the inactive slot: attempt parity must never select the live snapshot.
          local active = runtime.cache:get("v3_generation")
          if type(active) ~= "string" then active = "0:A" end
          local slot = active:sub(-1) == "A" and "B" or "A"
          generation = runtime.cache:incr("v2_generation_counter", 1, 0)
          if generation then
            generation = runtime.fingerprint .. "|" .. generation .. ":" .. slot
            if applied then runtime.decisions.clear_slot(slot) end
          else
            applied = false
          end
        end
        if applied then
          -- Challenge state lives under a per-service prefix this timer does not know (it runs
          -- for one Local API, which several services can share), so deleting a decision clears
          -- that state on the IP's next allowed request -- see the `ok == true` arm in Allow.
          for _, group in ipairs({"deleted", "new"}) do
            if type(decisions[group]) == "table" then
              for _, decision in ipairs(decisions[group]) do
                if not apply_decision(decision, group == "deleted", nil, nil, generation, nil, checkpoint) then
                  applied = false; break
                end
              end
            end
            if not applied then break end
          end
        end
        -- No throttle window: a restart immediately after a changed poll must retain it.
        -- The checkpoint only restores bans after a restart, so a failed write must not hold back enforcement.
        local checkpoint_failed
        if applied and changed then
          checkpoint_failed = not runtime.enforcement.save(checkpoint)
        end
        -- One value publishes policy, slot and generation together, after every record fits.
        if applied and generation then
          applied = runtime.cache:safe_set("v2_config", runtime.fingerprint)
          if applied then applied = runtime.cache:safe_set("v3_generation", generation) end
          if applied then
            runtime.decisions.retire_legacy()
          end
        end
        if applied and startup and marked then
          applied = runtime.cache:safe_set("last_successful_full_sync", ngx.time())
        end
        if applied then
          if startup then
            -- Record exactly the captured request. A concurrent reload increments
            -- startup_request, so even a racing Boolean clear cannot erase it.
            runtime.cache:safe_set("startup_completed", startup_request)
            if startup_request == runtime.cache:get("startup_request") then runtime.cache:safe_set("startup", false) end
          end
          -- Keep the allocated Boolean cell; later requests can mark it without allocating.
          if marked then runtime.cache:safe_set("stream_inflight", false) end
          if checkpoint_failed then
            -- The next poll is a full one, which rebuilds the checkpoint instead of extending the stale one.
            runtime.cache:safe_set("startup", true)
            sync_status("Enforcement checkpoint write failed")
          else
            sync_status(nil)
          end
        else
          runtime.cache:safe_set("startup", true)
          sync_status("Local decision cache is full")
        end
      end
    end
    if answered then runtime.cache:delete(runtime.failed_pull_key) else runtime.cache:safe_set(runtime.failed_pull_key, true) end
  end)
  if not locked and lock_err ~= "busy" then sync_status(lock_err) end
end

-- Run fn while holding the stream poller's lock. The lock is non-blocking, so retry for up to two seconds.
local function with_stream_lock(fn)
  local deadline = ngx.now() + 2
  while true do
    local locked, err = stream_lock.run(runtime.stream_lock_path, fn)
    if locked then return true end
    if err ~= "busy" then return nil, err end
    if ngx.now() >= deadline then return nil, "busy" end
    ngx.sleep(0.05)
  end
end

-- File I/O runs in a timer; request handlers wait through an OpenResty semaphore.
local function in_stream_timer(fn)
  local done = semaphore.new()
  local locked, lock_err
  local cancelled = false
  local function is_cancelled() return cancelled end
  local scheduled, err = ngx.timer.at(0, function(premature)
    if not premature and not cancelled then
      locked, lock_err = with_stream_lock(function()
        if not cancelled then fn(is_cancelled) end
      end)
    end
    done:post()
  end)
  if not scheduled then return nil, err end
  local finished, wait_err = done:wait(5 + (runtime.conf["STREAM_REQUEST_TIMEOUT"] or 2000) / 1000)
  if not finished then cancelled = true; return nil, wait_err end
  return locked, lock_err
end

local function refresh_enforcement()
  if not runtime.enforcement.changed() then return true end
  local refreshed
  local locked = in_stream_timer(function(cancelled)
    if not cancelled() then refreshed = not runtime.enforcement.changed() or runtime.enforcement.refresh() end
  end)
  if not locked or not refreshed then sync_status("Enforcement checkpoint refresh failed") end
  return locked and refreshed
end

-- One key per range that can cover the IP, widest netmask last: the keys allowIp reads
local function covering_keys(key)
  local key_type, _, address = key:match("^([^_]+)_([^_]+)_(.+)$")
  local keys = {}
  for _, mask in ipairs(iputils.netmasks_by_key_type[key_type]) do
    if key_type == "ipv4" then
      keys[#keys + 1] = key_type .. "_" .. mask .. "_" .. iputils.ipv4_band(address, mask)
    else
      keys[#keys + 1] = key_type .. "_" .. table.concat(mask, ":") .. "_" .. iputils.ipv6_band(address, mask)
    end
  end
  return keys
end

-- CrowdSec-owned fence between a live query and refresh_ip, the one invalidation path (unban
-- reaches the bouncer only through Control("refresh_ip")). RefreshIp bumps the IP's epoch before it
-- reads; a live query that started before the bump must not publish an answer that is now stale.
-- Kept in the Local-API-prefixed dict, so it is shared by every worker and service on that API.
local function refresh_epoch(ip_key)
  return runtime.cache:get("refresh_epoch|" .. ip_key) or 0
end

-- The decision lookup; `recheck` is set when a live query asks again after a snapshot was published: such a call is
-- part of the request that is already being counted.
local lookup

local function live_query(ip, bootstrap)
  -- A refresh_ip (and so an unban) that lands while the request below is in flight moves this epoch,
  -- and the answer that returns afterwards must not reach the decision cache or the checkpoint.
  local key = item_to_string(ip, "ip")
  local epoch = refresh_epoch(key)
  local function failed(message)
    if bootstrap then
      local retry_after = ngx.time() + runtime.conf["UPDATE_FREQUENCY"]
      runtime.bootstrap_cache:safe_set("bootstrap_retry_after", retry_after)
      runtime.bootstrap_retry_after = retry_after
    end
    sync_status(message)
    return true, nil, message, nil, true
  end
  local res, err = get_remediation_http_request(runtime.conf["API_URL"] .. "/v1/decisions?ip=" .. ip .. scenario_filters(), true)
  -- The full snapshot wins even when it was published during this live request.
  if bootstrap and snapshot_ready() then return lookup(ip, true) end
  if err or not res then
    return failed("Local API request failed")
  end
  if res.status ~= 200 then
    err = "Local API returned HTTP " .. tostring(res.status)
    return failed(err)
  end
  local decisions = decode_decisions(res.body, false)
  if not decisions then
    return failed("Invalid Local API response")
  end
  if refresh_epoch(key) ~= epoch then return true, nil, "invalidated" end
  local cacheable, checkpoint_error = true, nil
  if not bootstrap or #decisions > 0 then
    local saved
    local locked, lock_err = in_stream_timer(function(cancelled)
      if cancelled() then return end
      if (bootstrap and snapshot_ready()) or refresh_epoch(key) ~= epoch then return end
      local checkpoint = runtime.enforcement.prepare(false, true)
      if not checkpoint then return end
      if not bootstrap then
        for _, target in ipairs(covering_keys(key)) do checkpoint[target] = nil end
      end
      for _, decision in ipairs(decisions) do
        apply_decision(decision, false, nil, nil, nil, false, checkpoint)
      end
      saved = runtime.enforcement.save(checkpoint)
    end)
    if bootstrap and snapshot_ready() then return lookup(ip, true) end
    if refresh_epoch(key) ~= epoch then return true, nil, "invalidated" end
    cacheable = locked == true
    if not locked or not saved then
      checkpoint_error = lock_err or "Enforcement checkpoint write failed"
      sync_status(checkpoint_error)
    end
  end
  -- Live TTLs must not inherit a stream generation's long-lived records.
  local cache, store = runtime.bootstrap_cache, runtime.bootstrap_decisions
  if cacheable then store.clear(key) end
  local applied, remediation = true, nil
  local evidence = {source = "lapi", captured_at = ngx.time(), decisions = decision_cache.array(), metadata_available = true}
  for _, decision in ipairs(decisions) do
    local scope = decision.scope:lower()
    if (scope == "ip" or scope == "range") and (runtime.conf["BOUNCING_ON_TYPE"] == "all" or runtime.conf["BOUNCING_ON_TYPE"] == decision.type) then
      -- Live answers expire with CACHE_EXPIRATION; a bootstrap answer stands in for the stream and keeps the decision lifetime.
      local max_ttl = not bootstrap and runtime.conf["CACHE_EXPIRATION"] or nil
      if cacheable and not apply_decision(decision, false, key, max_ttl, nil, store) then applied = false end
      local candidate = decision.type
      if candidate ~= "ban" and candidate ~= "captcha" then candidate = runtime.fallback end
      if not remediation or candidate == "ban" then remediation = candidate end
      local captured = {expires_at = ngx.time() + decision_cache.duration(decision.duration), remediation = candidate}
      for _, name in ipairs({"id", "origin", "scenario", "type", "scope", "value"}) do
        local value = decision[name]
        if type(value) == "string" then captured[name] = value:sub(1, 512)
        elseif type(value) == "number" then captured[name] = value end
      end
      evidence.decisions[#evidence.decisions + 1] = captured
      evidence.matched_target = evidence.matched_target or decision.value
    end
  end
  if not bootstrap and checkpoint_error and not remediation then return failed(checkpoint_error) end
  if cacheable and not remediation and runtime.conf["CACHE_EXPIRATION"] > 0 then
    cache:safe_set("v2_allowed_" .. key, true, runtime.conf["CACHE_EXPIRATION"])
  end
  if not applied then sync_status("Local decision cache is full")
  elseif not bootstrap and not checkpoint_error then sync_status(nil) end
  -- BunkerWeb local modification: the decoded decision travels back with the remediation so
  -- Allow() can name the scenario in the reason recorded on the report. Live queries only:
  -- a cache hit may retain decision evidence, but it cannot reconstruct this live response.
  return remediation == nil, remediation, nil, evidence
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
local function get_appsec_body()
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

-- The whole body, to read the solution of a pending captcha. Never an iterator: the post arguments are parsed from it.
local function get_body()
  if not can_read_body() then
    ngx.log(ngx.DEBUG, "Cannot read the body of a HTTP/2+ request without content-length")
    return nil
  end
  ngx.req.read_body()
  local body = ngx.req.get_body_data()
  if body == nil then
    local bodyfile = ngx.req.get_body_file()
    if bodyfile then
      local fh, err = io.open(bodyfile, "r")
      if fh then
        body = fh:read("*a")
        fh:close()
      end
    end
  end
  return body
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
  if runtime.timer_started == false and runtime.conf["MODE"] == "stream" then
    local ok, err
    ok, err = ngx.timer.at(runtime.conf["UPDATE_FREQUENCY"], stream_query)
    if not ok then
      return true, nil, "Failed to create the timer: " .. (err or "unknown")
    end
    runtime.timer_started = true
    ngx.log(ngx.DEBUG, "Timer launched")
  end
end

lookup = function(ip, recheck)
  ip = ipaddr.key(ip)
  if runtime.conf == nil then
    return true, nil, "Configuration is bad, cannot run properly"
  end

  if runtime.conf["API_URL"] == "" then
    return true, nil, nil
  end

  csmod.SetupStream()

  local key = item_to_string(ip, "ip")
  if key == nil then
    return true, nil, "Check failed '" .. ip .. "' has no valid IP address"
  end
  if runtime.metrics and not recheck then
    runtime.metrics:increment("processed", 1, {ip_type = key:match("^(ipv[46])_") or "unknown"})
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
        local allowed, remediation, err, matched, failed = live_query(ip, false)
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
    return live_query(ip, bootstrap)
  end
  return true, nil, nil
end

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
    local key = item_to_string(ipaddr.key(ip), "ip")
    runtime.metrics:increment("dropped", 1, {
      ip_type = key and key:match("^(ipv[46])_") or "unknown", origin = decision_origin(evidence, remediation),
    })
  end
  return ok, remediation, err, evidence, reported
end

--- Set up the timer that sends the usage metrics to the Local API (upstream csmod.SetupMetrics).
--- Every worker starts one chain that fires every METRICS_PERIOD; the workers share the counters and elect the one
--- that sends, so a period is reported once per Local API credential, whatever the number of workers or services.
--- The first period only counts: nothing is sent before it has elapsed.
local function worker_exiting() return ngx.worker.exiting and ngx.worker.exiting() end

function csmod.SetupMetrics()
  if not runtime.metrics then
    return
  end
  if runtime.metrics_timer_started or worker_exiting() then
    return
  end
  local function tick(premature)
    if premature or worker_exiting() then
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
      runtime.metrics:set_active_decisions(runtime.decisions.active_counts())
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

  local body, body_len, unreadable_body, close_body = get_appsec_body()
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
  if not dropped then
    res, err = httpc:request_uri(runtime.conf["APPSEC_URL"], {
      method = method,
      headers = headers,
      body = body,
      ssl_verify = runtime.conf["SSL_VERIFY"],
    })
    httpc:close()
  end
  if close_body ~= nil then close_body() end

  local function finish(result_ok, action, status, response, failure, source)
    local observed = { at = ngx.time(), status = res and res.status or 0,
      action = ({ allow = true, ban = true, captcha = true, challenge = true })[action] and action or "unknown",
      error = failure }
    if runtime.cache.safe_set then
      runtime.cache:safe_set("appsec_last_observed", cjson.encode(observed))
    end
    local evidence = { source = source or "appsec", captured_at = observed.at,
      decisions = decision_cache.array(), metadata_available = true,
      appsec = { status = observed.status, action = observed.action } }
    return result_ok, action, status, response, failure, evidence
  end

  if dropped then
    -- upstream lua-cs-bouncer #141: the AppSec can not judge a body that was not read
    ngx.log(ngx.WARN, "Dropping request because its body is unreadable and APPSEC_DROP_UNREADABLE_BODY is enabled")
    return finish(false, runtime.conf["FALLBACK_REMEDIATION"], ngx.HTTP_FORBIDDEN, nil, nil, "failure_policy")
  end

  if err ~= nil or not res then
    ngx.log(ngx.ERR, "Fallback because of err: " .. tostring(err))
    return finish(ok, remediation, status_code, nil, err or "AppSec request failed", "failure_policy")
  end

  if res.status == 200 then
    ok = true
    remediation = "allow"
  elseif res.status == 403 then
    ok = false
    ngx.log(ngx.DEBUG, "Appsec body response: " .. tostring(res.body))
    -- Guarded: an unparsable 403 body used to raise out of AppSecCheck, through Allow, into
    -- helpers.lua's pcall -- which logs an ERR and serves the request UNCHECKED.
    local decoded, response = pcall(cjson.decode, res.body)
    if not decoded or type(response) ~= "table" or type(response.action) ~= "string" then
      ngx.log(ngx.ERR, "Unparsable AppSec response body, falling back: " .. tostring(response))
      return finish(false, runtime.conf["FALLBACK_REMEDIATION"], ngx.HTTP_FORBIDDEN, nil, nil, "failure_policy")
    end
    remediation = response.action
    if type(response.http_status) == "number" then
      ngx.log(ngx.DEBUG, "Got status code from APPSEC: " .. response.http_status)
      status_code = response.http_status
    else
      status_code = ngx.HTTP_FORBIDDEN
    end
    if remediation == "challenge" then
      -- CrowdSec 1.8 bot detection: the 403 carries the page to serve back on the
      -- original URI. user_body_content / user_headers / user_cookies are omitempty,
      -- so any of them can be missing -- Allow() decides what a missing body means.
      return finish(ok, remediation, status_code, {
        body = response.user_body_content,
        headers = response.user_headers,
        cookies = response.user_cookies,
      }, nil)
    end
  elseif res.status == 401 then
    ngx.log(ngx.ERR, "Unauthenticated request to APPSEC")
  else
    ngx.log(ngx.ERR, "Bad request to APPSEC (" .. res.status .. "): " .. res.body)
  end

  return finish(ok, remediation, status_code, nil, err, (res.status == 200 or res.status == 403) and "appsec" or "failure_policy")

end

-- @param ip string: the client address to judge
-- @param no_render boolean: report the remediation, never write a response body. Used by
--   SECURITY_MODE=detect, where a rendered challenge would replace the origin's response and
--   silently turn "detect" into "block" -- the dispatcher can suppress a deny STATUS, but not
--   a body already written.
-- @param antibot_provider string|nil: BunkerWeb's own antibot challenge provider to use for a
--   `captcha` remediation (CROWDSEC_CAPTCHA_PROVIDER, resolved per service by crowdsec:access()).
--   When set, a `captcha` is neither rendered here nor downgraded to FALLBACK_REMEDIATION: it is
--   handed back to the caller, which flags the request for the antibot plugin. nil or "no" keeps
--   the upstream behaviour.
-- @param challengePrefix string: per-service prefix for captcha and challenge state; decision
--   and stream keys instead use the Local API prefix bound to runtime.cache at init.
-- @return boolean ok, string msg, boolean banned, boolean served, table verdict,
--   string antibot_provider, table evidence
--   `served` means the response (AppSec challenge page, or captcha template) has already
--   been written and the caller must end the access phase with ngx.OK, not a deny status.
--   `verdict` describes the remediation for the report/ban reason -- `source` (lapi|appsec),
--   `action` (ban|captcha|challenge), `http_status`, and when LAPI metadata is available
--   `scenario`, `origin` and remaining `duration` (seconds). nil when nothing was remediated.
--   `antibot_provider` is echoed back on -- and only on -- a delegated `captcha`. It is the one
--   unambiguous signal of that path: every other return leaves it nil, so the caller never has to
--   infer "delegated" from a combination of the other four.
--   `evidence` carries bounded LAPI or AppSec details for reports; a failure-policy AppSec
--   fallback keeps its policy source here while the workflow verdict source stays `appsec`.
function csmod.Allow(ip, no_render, antibot_provider, challengePrefix)
  if runtime.conf["ENABLED"] == "false" then
    return true, "disabled"
  end

  if runtime.conf["ENABLE_INTERNAL"] == "false" and ngx.req.is_internal() then
    -- A request that was only rewritten is internal too, but it is the original request: the access phase marks it
    local bw_ctx = ngx.ctx and ngx.ctx.bw
    if not (bw_ctx and bw_ctx.rewritten) then
      return true, "internal"
    end
  end

  -- crowdsec:init() fills challenge_prefixes for exactly the scopes it fills bouncers for, and
  -- access() only reaches here with a bouncer, so this is an assertion rather than a live path.
  -- Refusing beats guessing: an empty prefix would put every service's challenge state back in
  -- one namespace, which is the bug this argument exists to close.
  if not challengePrefix or challengePrefix == "" then
    return false, "missing CrowdSec challenge namespace"
  end
  local challenge_cache = namespaced_cache(ngx.shared.crowdsec_cache, challengePrefix)

  local remediationSource = flag.BOUNCER_SOURCE
  local ret_code = nil
  local appsec_response = nil

  if utils.table_len(runtime.conf["EXCLUDE_LOCATION"]) > 0 then
    for k, v in pairs(runtime.conf["EXCLUDE_LOCATION"]) do
      if ngx.var.uri == v then
        ngx.log(ngx.DEBUG,  "whitelisted location: " .. v)
        return true, "whitelisted " .. v
      end
      local uri_to_check = v
      if utils.ends_with(uri_to_check, "/") == false then
        uri_to_check = uri_to_check .. "/"
      end
      if utils.starts_with(ngx.var.uri, uri_to_check) then
        -- BunkerWeb local modification: this arm logged and fell through, so every
        -- CROWDSEC_EXCLUDE_LOCATION entry only ever matched the exact URI and the
        -- documented prefix form silently bounced anyway. Upstream v1.0.18 exits here
        -- (lib/crowdsec.lua, ngx.exit(ngx.DECLINED)); this fork returns instead because
        -- the BunkerWeb plugin dispatcher owns the exit.
        ngx.log(ngx.DEBUG,  "whitelisted location: " .. uri_to_check)
        return true, "whitelisted " .. uri_to_check
      end
    end
  end

  local ok, remediation, err, decision, reported = csmod.allowIp(ip)
  local evidence = decision and decision.source == "lapi" and decision or nil
  if err ~= nil and not reported then
    ngx.log(ngx.ERR, "[Crowdsec] bouncer error: " .. err)
  end

  -- if the ip is now allowed, try to delete its captcha state in cache.
  -- Only a state created for a LAPI decision is dropped here: an AppSec captcha does not
  -- depend on the IP having a decision, so deleting it would destroy the pending verification
  -- (or the validated grace period) on every single request and make the captcha impossible to
  -- solve -- which also made the :748 loop fix below inert for the AppSec source. Second half
  -- of upstream v1.0.18's captcha/AppSec loop fix (lib/crowdsec.lua).
  if ok == true then
    local _, cached_flags = challenge_cache:get("captcha_" .. ip)
    local cached_source = flag.GetFlags(cached_flags)
    if cached_source ~= flag.APPSEC_SOURCE then
      challenge_cache:delete("captcha_" .. ip)
    end
  end

  -- check with appSec if the remediation component doesn't have decisions for the IP
  -- OR
  -- that user configured the remediation component to always check on the appSec (even if there is a decision for the IP)
  if ok == true or runtime.conf["ALWAYS_SEND_TO_APPSEC"] == true then
    if runtime.conf["APPSEC_ENABLED"] == true and ngx.var.no_appsec ~= "1" then
      local appsecOk, appsecRemediation, status_code, appsec_resp, appsec_err, appsec_evidence = csmod.AppSecCheck(ip)
      if appsec_err ~= nil then
        ngx.log(ngx.ERR, "AppSec check: " .. appsec_err)
      end
      if appsecOk == false then
        ok = false
        remediationSource = flag.APPSEC_SOURCE
        remediation = appsecRemediation
        ret_code = status_code
        appsec_response = appsec_resp
        evidence = appsec_evidence
      end
    end
  end

  -- Port of dev c54c49e7e: this worker's captcha instance, not a "captcha_ok" shared-dict key.
  -- The key came back nil rather than false whenever it had been evicted or the worker started
  -- before init wrote it, and nil ~= false silently skipped the fallback below.
  local captcha_ok = runtime.captcha ~= nil

  -- BunkerWeb local modification: a `captcha` remediation is rendered by BunkerWeb's own antibot
  -- plugin, never by the vendored CrowdSec captcha template -- BunkerWeb exposes no SITE_KEY /
  -- SECRET_KEY, so captcha.New() returns nil at init and `captcha_ok` is false on every request.
  -- Without this arm the block below rewrites every `captcha` decision into FALLBACK_REMEDIATION
  -- (`ban` in the shipped template) before anything downstream can see it, and the delegation
  -- could never happen at all.
  local delegate_captcha = antibot_provider ~= nil and antibot_provider ~= "" and antibot_provider ~= "no"

  if runtime.fallback ~= "" then
    -- if remediation is not supported, fallback
    if remediation ~= "captcha" and remediation ~= "ban" and remediation ~= "challenge" then
      remediation = runtime.fallback
    end
  end

  -- An unusable captcha must DENY, and outside the `runtime.fallback ~= ""` block on purpose
  -- (port of dev c54c49e7e): the rewrite used to target runtime.fallback from inside it, so
  -- FALLBACK_REMEDIATION=captcha left remediation == "captcha" with nothing able to render it --
  -- no arm under `if not ok` matched and the request fell out to `return true, "allow"`, served
  -- on a decision that asked for a captcha. `not delegate_captcha` is the BunkerWeb conjunct
  -- kept from the previous shape: when CROWDSEC_CAPTCHA_PROVIDER names a provider, the antibot
  -- plugin renders the challenge later in this same access phase, so "unusable here" is not
  -- "unusable at all".
  if remediation == "captcha" and not captcha_ok and not delegate_captcha then
    remediation = "ban"
  end

  -- BunkerWeb local modification: what was decided, in the shape crowdsec:access() records as
  -- the report/ban reason. Built here, after the fallback block settled `remediation`, and kept
  -- in step by the one arm below that rewrites it. Only on a remediation: the allow path is the
  -- hot path and must not allocate. A live query or cache hit may carry LAPI metadata;
  -- an AppSec verdict cannot, because its remediation did not come from a LAPI decision.
  local verdict
  if not ok then
    verdict = {
      source = remediationSource == flag.APPSEC_SOURCE and "appsec" or "lapi",
      action = remediation,
      http_status = ret_code,
    }
    if decision ~= nil and remediationSource ~= flag.APPSEC_SOURCE then
      if decision.source == "lapi" then decision = decision.decisions and decision.decisions[1] or {} end
      verdict.scenario = decision.scenario
      verdict.origin = decision.origin
      if type(decision.expires_at) == "number" then
        verdict.duration = tostring(math.max(0, math.floor(decision.expires_at - ngx.time()))) .. "s"
      end
    end
  end

  -- Before the captcha validation block on purpose: that block ends on ngx.redirect(), which
  -- writes a response just as much as a rendered page does.
  if no_render and not ok then
    return true,
      "not rendered, remediation was '" .. tostring(remediation) .. "'",
      remediation ~= "allow",
      nil,
      verdict,
      nil,
      evidence
  end

  if captcha_ok and (ok == true or remediation == "captcha") then
    -- we check if the IP need to validate its captcha before checking it against crowdsec local API
    local previous_uri, flags = challenge_cache:get("captcha_"..ip)
    local source, state_id, err = flag.GetFlags(flags)
    -- the body is only needed to verify a solution: never buffer it for a request that has no pending captcha
    -- the body is only needed to verify a solution: never buffer it for a request that has no pending captcha
    local body = previous_uri ~= nil and state_id == flag.VERIFY_STATE and get_body() or nil

    -- nil body means it was likely not a post, abort here because the user hasn't provided a captcha solution

    if previous_uri ~= nil and state_id == flag.VERIFY_STATE and body ~= nil then
        local captcha_res = ngx.req.get_post_args()[csmod.GetCaptchaBackendKey()] or 0
        if captcha_res ~= 0 then
            local valid, err = csmod.validateCaptcha(captcha_res, ip)
            if err ~= nil then
              ngx.log(ngx.ERR, "Error while validating captcha: " .. err)
            end
            if valid == true then
                -- if the captcha is valid and has been applied by the application security component
                -- then we delete the state from the cache because from the bouncing part, if the user solve the captcha
                -- we will not propose a captcha until the 'CAPTCHA_EXPIRATION'.
                -- But for the Application security component, we serve the captcha each time the user trigger it.
                if source == flag.APPSEC_SOURCE then
                  challenge_cache:delete("captcha_"..ip)
                else
                  local succ, err, forcible = challenge_cache:set("captcha_"..ip, previous_uri, runtime.conf["CAPTCHA_EXPIRATION"], bit.bor(flag.VALIDATED_STATE, source) )
                  if not succ then
                    ngx.log(ngx.ERR, "failed to add key about captcha for ip '" .. ip .. "' in cache: "..err)
                  end
                  if forcible then
                    ngx.log(ngx.ERR, "Lua shared dict (crowdsec cache) is full, please increase dict size in config")
                  end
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
  if not ok then
      -- BunkerWeb local modification: hand a `captcha` remediation to BunkerWeb's antibot rather
      -- than render CrowdSec's own template. First arm on purpose -- `captcha_ok` is false here, so
      -- without it the request falls past the captcha arm below and out of `if not ok` into
      -- `return true, "allow"`: a fail-open on the exact decision this feature exists for.
      -- Nothing is written and nothing is denied: crowdsec:access() flags the request and lets the
      -- plugin chain continue, and the antibot plugin renders the challenge later in the same
      -- access phase (it runs after crowdsec, core/order.json).
      if delegate_captcha and remediation == "captcha" then
        ngx.log(
          ngx.ALERT,
          "[Crowdsec] challenged '"
            .. ip
            .. "' with the BunkerWeb antibot ('"
            .. antibot_provider
            .. "') for a 'captcha' remediation (by "
            .. flag.Flags[remediationSource]
            .. ")"
        )
        return true, "captcha delegated to the BunkerWeb antibot", false, false, verdict, antibot_provider, evidence
      end
      if remediation == "challenge" then
        -- CrowdSec 1.8 bot detection. The page is served exactly as CrowdSec sent it, on the
        -- original URI, with its own status and Set-Cookie, and the origin is never reached.
        if appsec_response ~= nil and type(appsec_response.body) == "string" and appsec_response.body ~= "" then
          ngx.log(ngx.ALERT, "[Crowdsec] challenged '" .. ip .. "' with 'appsec challenge' (by " .. flag.Flags[remediationSource] .. ")")
          challenge.apply(ret_code, appsec_response.body, appsec_response.headers, appsec_response.cookies)
          return true, "challenged", false, true, verdict, nil, evidence
        end
        -- Never fail open on a malformed envelope: an empty body would be served as a blank
        -- page with the origin skipped, which looks like a broken site and hides the cause.
        -- `ban` and not runtime.fallback: `captcha` is also a valid FALLBACK_REMEDIATION
        -- (lib/config.lua) and, with captcha_ok false as it always is here, it would fall
        -- through every arm below to `return true, "allow"` -- a fail-open in the branch whose
        -- whole point is that there is none.
        ngx.log(ngx.ERR, "[Crowdsec] 'appsec challenge' for '" .. ip .. "' carried no challenge body, falling back to 'ban'")
        remediation = "ban"
        verdict.action = remediation
      end
      if remediation == "ban" then
        ngx.log(ngx.ALERT, "[Crowdsec] denied '" .. ip .. "' with '"..remediation.."' (by " .. flag.Flags[remediationSource] .. ")")
        -- ban.apply(ret_code)
        return true, "denied", true, nil, verdict, nil, evidence
      end
      -- if the remediation is a captcha and captcha is well configured
      if remediation == "captcha" and captcha_ok and ngx.var.uri ~= "/favicon.ico" then
          local previous_uri, flags = challenge_cache:get("captcha_"..ip)
          local source, state_id, err = flag.GetFlags(flags)
          -- we check if the IP is already in cache for captcha and not yet validated
          -- A captcha solved for a LAPI decision grants no free pass on the AppSec (and the
          -- other way round), so a validated state only counts for the source that asked for
          -- it. The previous `remediationSource == flag.APPSEC_SOURCE` re-served the captcha
          -- on every single AppSec request: an infinite loop, fixed upstream in v1.0.18.
          if previous_uri == nil or state_id ~= flag.VALIDATED_STATE or source ~= remediationSource then
              ngx.header.content_type = "text/html"
              ngx.header.cache_control = "no-cache"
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
              -- Upstream returns nothing here; in this fork crowdsec:access() reads the first
              -- return value and concatenates the second into an error message, so a bare
              -- return raised "attempt to concatenate a nil value" under helpers.lua's pcall
              -- and the request was then served UNCHECKED. Report the captcha page instead.
              return true, "CrowdSec captcha served", false, true, verdict, nil, evidence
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
  local ip = type(params) == "table" and ipaddr.key(params.ip)
  local ip_key = type(ip) == "string" and item_to_string(ip, "ip")
  if not ip_key then return nil, "invalid ip", 400 end
  -- Fence first: a live query already in flight for this IP must not publish what it read before this refresh.
  -- A TTL keeps one key per refreshed IP from outliving any request that could still compare it.
  if not runtime.cache:incr("refresh_epoch|" .. ip_key, 1, 0, 3600) then return nil, "Local decision cache is full", 502 end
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
    for _, decision in ipairs(fetched) do add(decision_target(decision)) end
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
