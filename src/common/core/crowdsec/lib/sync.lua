-- BunkerWeb only: no upstream counterpart. The state and helpers the decision synchronization shares between the
-- stream poller (plugins/crowdsec/stream.lua), the live query (plugins/crowdsec/live.lua) and crowdsec.lua.
--
-- Upstream keeps one cache key per decision and has no notion of a published snapshot. BunkerWeb publishes
-- generations of decisions (decision_cache.lua), keeps an enforcement checkpoint on disk (enforcement_state.lua) and
-- serializes the pollers with a file lock (stream_lock.lua): this module holds the code those need in common.
-- `runtime` is the private state table of one bouncer instance (see crowdsec.lua); every function reads it at call time.
local cjson = require "cjson"
local decision_json = cjson.new()
decision_json.decode_array_with_array_mt(true)
local semaphore = require "ngx.semaphore"
local decision_cache = require "crowdsec.lib.decision_cache"
local stream_lock = require "crowdsec.lib.stream_lock"
local iputils = require "crowdsec.lib.plugins.crowdsec.iputils"
local utils = require "crowdsec.lib.plugins.crowdsec.utils"

local REMEDIATION_API_KEY_HEADER = 'x-api-key'

local M = {}

function M.new(runtime)
  local item_to_string = utils.item_to_string

  -- Local API query-string filters on the scenario of a decision (upstream lua-cs-bouncer #143).
  -- The LAPI does the matching; both stay empty, so no filter, unless configured.
  local function scenario_filters()
    return utils.scenario_filters(runtime.conf["SCENARIOS_CONTAINING"], runtime.conf["SCENARIOS_NOT_CONTAINING"])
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

  -- One authenticated request to the Local API: the client certificate or the API key, never both.
  -- `opts` ({method, body, headers}) is for the usage metrics POST.
  local function get_remediation_http_request(link, live, opts)
    local timeout
    if runtime.conf['MODE'] == 'stream' and not live then
      timeout = runtime.conf['STREAM_REQUEST_TIMEOUT']
    else
      timeout = runtime.conf['REQUEST_TIMEOUT']
    end
    local ssl_verify = runtime.conf["API_SSL_VERIFY"]
    if ssl_verify == nil then ssl_verify = runtime.conf["SSL_VERIFY"] end
    local res, err
    if runtime.conf["TLS_AUTH_ERROR"] then
      -- Never the API key when the operator asked for the certificate
      res, err = nil, "TLS client certificate is unusable: " .. tostring(runtime.conf["TLS_AUTH_ERROR"])
    elseif runtime.conf["USE_TLS_AUTH"] then
      -- The certificate authenticates the bouncer, as upstream lua-cs-bouncer #126 does: no API key header.
      res, err = utils.get_remediation_http_request_tls(link, timeout, runtime.userAgent, ssl_verify,
        runtime.conf["TLS_CLIENT_CERT_PARSED"], runtime.conf["TLS_CLIENT_KEY_PARSED"], opts)
    else
      res, err = utils.get_remediation_http_request(link, timeout, REMEDIATION_API_KEY_HEADER, runtime.conf["API_KEY"],
        runtime.userAgent, ssl_verify, opts)
    end
    if not res then
      -- The request error never reaches the sync status, which names no cause: keep it for TLS diagnosis.
      ngx.log(ngx.DEBUG, "[Crowdsec] Local API request failed: " .. tostring(err))
    end
    return res, err
  end

  -- BunkerWeb local modification (PR #4307): the Local API stores a CIDR value under the Ip scope and matches it
  -- as a range, so it goes through the range key path.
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
      entries[decision_cache.identity(decision)] = not deleted and {expires, remediation} or nil
    end
    if store == false then return true end
    return (store or runtime.decisions).update(
      target, decision, remediation, ttl, deleted, generation)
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
  -- `run` calls fn under a lock, the stream poller's unless the caller names another way.
  local function in_stream_timer(fn, run)
    local done = semaphore.new()
    local locked, lock_err
    local cancelled = false
    local function is_cancelled() return cancelled end
    local scheduled, err = ngx.timer.at(0, function(premature)
      if not premature and not cancelled then
        locked, lock_err = (run or with_stream_lock)(function()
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
    end, pcall) -- not the stream lock, held for as long as a stopped or hanging Local API takes to fail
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
  return {
    snapshot_ready = snapshot_ready,
    needs_startup = needs_startup,
    request = get_remediation_http_request,
    sync_status = sync_status,
    decode_decisions = decode_decisions,
    apply_decision = apply_decision,
    with_stream_lock = with_stream_lock,
    in_stream_timer = in_stream_timer,
    refresh_enforcement = refresh_enforcement,
    covering_keys = covering_keys,
    scenario_filters = scenario_filters,
    item_to_string = item_to_string,
    decision_target = decision_target,
  }
end

return M
