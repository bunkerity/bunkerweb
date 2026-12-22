-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/plugins/crowdsec/metrics.lua, flattened to lib/metrics.lua here) at 26314ef0
-- Modified by Bunkerity for BunkerWeb, see UPSTREAM.md
local cjson = require "cjson"
local utils = require "crowdsec.lib.utils"
local osinfo = require "crowdsec.lib.osinfo"
local metrics = {}

metrics.__index = metrics

-- BunkerWeb local modification: Local APIs that answered 404 to /v1/usage-metrics, per worker. Module state, not the
-- shared dict: the dict survives a reload, and a reload after a CrowdSec upgrade must send again.
local unsupported = {}

-- BunkerWeb local modification: one object per bouncer instance, built with the shared dict it counts in (the
-- instance's namespaced cache), the function that sends a request to the Local API with the instance's own
-- authentication (API key or client certificate) and a bucket id. Instances that authenticate the same way to the
-- same Local API share one bucket, so their counters add up across nginx workers and are sent once per period.
-- Upstream counts in the single shared dict under fixed keys and sends with the API key header only.
--
-- The dict is the one that holds the decisions, so a metric must never push a ban record out of it. Every write that
-- allocates is the non-evicting `safe_*` form: on "no memory" the sample is dropped (logged once a minute) and the
-- enforcement entries stay. Only the in-place `incr` of a counter that already exists is used without `safe_`.
-- @param cache the shared dict the counters live in
-- @param userAgent the user agent of the bouncer
-- @param request function(link, live, opts) sending an authenticated request to the Local API
-- @param bucket string identifying the bouncer credential
function metrics.new(cache, userAgent, request, bucket)
  local info = osinfo.get_os_info()
  local self = setmetatable({}, metrics)
  self.cache = cache
  self.request = request
  self.prefix = "metrics_" .. bucket .. "|"
  self.data = {
    version = userAgent,
    os = {
      name = info["NAME"];
      version = info["VERSION_ID"];
    },
    type="lua-bouncer",
    name="nginx bouncer",
  }
  -- the first worker to get here starts the first window: later ones and reloads keep it
  cache:safe_add(self.prefix .. "window_start", ngx.time())
  cache:safe_add(self.prefix .. "startup", ngx.time())
  return self
end

-- A full dict fails every request: log it once a minute
function metrics:log_error(message)
  if not self.last_error_log or ngx.time() - self.last_error_log >= 60 then
    self.last_error_log = ngx.time()
    ngx.log(ngx.ERR, message)
  end
end

-- Most counters a bouncer can register: label values come from the Local API, the registry must stay bounded
local MAX_REGISTERED = 512

-- Stable across workers and reloads (a worker must find the slot another one took): a plain arithmetic hash
local function slot_start(key)
  local h = 5381
  for i = 1, #key do
    h = (h * 33 + key:byte(i)) % 4294967296
  end
  return h % MAX_REGISTERED
end

-- The counters are listed in a fixed table of MAX_REGISTERED slots, `registry_<i>`, with open addressing: the search
-- starts at the slot of the key's hash and goes on linearly. A slot is claimed with `safe_add`, which is atomic and
-- allocates only when it succeeds: two workers registering the same key race on one `safe_add` and the loser finds
-- the key in the slot, two different keys on one slot make the loser probe on, and a failed write consumes nothing.
-- @param key string the counter key
-- @return boolean true if the counter is listed
function metrics:register(key)
  local start = slot_start(key)
  for probe = 0, MAX_REGISTERED - 1 do
    local slot_key = self.prefix .. "registry_" .. ((start + probe) % MAX_REGISTERED + 1)
    local ok, err = self.cache:safe_add(slot_key, key)
    if ok then
      return true
    end
    if err ~= "exists" then
      self:log_error("failed to register metric " .. key .. " (crowdsec cache): " .. tostring(err))
      return false
    end
    if self.cache:get(slot_key) == key then
      return true
    end
  end
  self:log_error("too many metric keys, " .. key .. " is not counted")
  return false
end

-- Create the counter if it does not exist and list it. `safe_add` is atomic: the worker that creates the key is the
-- one that lists it. A counter that cannot be listed would never be sent, so it is not kept.
-- @return boolean true if the counter exists and is listed
function metrics:ensure(key)
  local ok, err = self.cache:safe_add(self.prefix .. key, 0)
  if ok then
    if self:register(key) then
      return true
    end
    self.cache:delete(self.prefix .. key)
    return false
  end
  if err == "exists" then
    return true
  end
  self:log_error("failed to create metric " .. key .. " (crowdsec cache): " .. tostring(err))
  return false
end

-- Add to a counter, creating it when it is not there yet. The increment itself never allocates.
-- @return number|nil the new value, nil if the sample was dropped
function metrics:add(key, increment)
  local cache_key = self.prefix .. key
  local value, err = self.cache:incr(cache_key, increment)
  if err == "not found" and self:ensure(key) then
    value, err = self.cache:incr(cache_key, increment)
  end
  if err then
    self:log_error("failed to increment key: " .. key .. ": " .. tostring(err))
  end
  return value
end

-- Label values come from the Local API: keep them from breaking the key syntax (`/`, `&`, `=`, `,`)
local function clean(value)
  return (tostring(value):gsub("[/&=,%c]", "_"))
end

local function labels_to_string(labels)
  local cleaned = {}
  for k, v in pairs(labels) do
    cleaned[k] = clean(v)
  end
  return utils.table_to_string(cleaned)
end

-- Increment the value of a key or initialize it if it does not exist
-- @param key: the key to increment
-- @param increment: the value to increment the key by
-- @param labels: a table of labels to add to the key
-- @return the new value of the key
function metrics:increment(key, increment, labels)
    increment = increment or 1
    if labels == nil then
      --- Very weird case, should not happen
      --- but no need to crash the bouncer
      ngx.log(ngx.ERR, "no labels")
      labels = {}
    end

    -- keys could look like:
    -- processed/ip_version=ipv4&
    -- active_decisions/ip_version=ipv4&decision_type=ban&
    key = key .. "/" .. labels_to_string(labels)
    return self:add(key, increment)
end

-- Get all metrics as a table: the counters listed in the registry, once each
function metrics:get_all_keys()
    local keys, seen = {}, {}
    for slot = 1, MAX_REGISTERED do
        local key = self.cache:get(self.prefix .. "registry_" .. slot)
        if key and not seen[key] then
            seen[key] = true
            keys[#keys + 1] = key
        end
    end
    return keys
end

--- Replace the active_decisions gauges with the current counts
--- @param counts table counts[ip_type][origin] = number of active decisions, as decision_cache.active_counts gives them
function metrics:set_active_decisions(counts)
  -- gauges of origins that no longer have a decision go to zero, which is not sent
  for _, key in ipairs(self:get_all_keys()) do
    if key:sub(1, #"active_decisions/") == "active_decisions/" then
      self.cache:safe_set(self.prefix .. key, 0)
    end
  end
  for ip_type, origins in pairs(counts or {}) do
    for origin, count in pairs(origins) do
      local key = "active_decisions/" .. labels_to_string({origin = origin, ip_type = ip_type})
      if self:ensure(key) then
        local succ, err = self.cache:safe_set(self.prefix .. key, count)
        if not succ then
          self:log_error("failed to set metrics key " .. key .. ": " .. tostring(err))
        end
      end
    end
  end
end

--- Get the labels from a cache key
--- As labels are stored in the cache key
--- we need to extract them from the key
--- @param key string key: the cache key to extract the labels from
--- @return string the key without the labels and the labels as a table
--- @return table labels as a table
local function get_labels_from_key(key)
  local table = utils.split_on_delimiter(key, "/")
  local labels = {}
  if table == nil then
    return "", {}
  else
    if table[2] ~= nil then
      labels = utils.string_to_table(table[2])
    end
  end
  return table[1], labels
end

-- Export the store data to JSON.
-- BunkerWeb local modification: a counter is read, then lowered by what was read instead of being deleted, so a
-- request counted meanwhile by another worker is kept for the next window. Counters of only zero are not sent.
-- @return the JSON string
-- @return the counters taken, to give back with metrics:restore if the send fails
function metrics:toJson(window)
  local metrics_array = {}
  local taken = {}
  local keys = self:get_all_keys()
  for  _,key in ipairs(keys or {}) do
    local cache_key = self.prefix .. key
    local value = self.cache:get(cache_key)
    ngx.log(ngx.DEBUG, "getting data from cache_key: " .. cache_key .. " value: " .. tostring(value))
    if value ~= nil then
      local final_key, labels = get_labels_from_key(key)
      ngx.log(ngx.DEBUG, "Computed final_key: " .. final_key)

      if value > 0 then
        table.insert(metrics_array, {
                       name = final_key,
                       value = value,
                       unit = (final_key=="active_decisions" and "ip" or "request"),
                       labels = labels
        })
      end

      if final_key ~= "active_decisions" and value > 0 then
        self.cache:incr(cache_key, -value)
        taken[key] = value
      end
    end
  end

  local remediation_components = {}
  local remediation_component = {}
  for k, v in pairs(self.data) do
    remediation_component[k] = v
  end
  remediation_component["utc_startup_timestamp"] = self.cache:get(self.prefix .. "startup") or ngx.time()
  remediation_component["feature_flags"] = setmetatable({}, cjson.array_mt)
  remediation_component["metrics"]= {
    {
      items = setmetatable(metrics_array, cjson.array_mt),
      meta = {
        utc_now_timestamp = ngx.time(),
        window_size_seconds = window
      }
    }
  }
  table.insert(remediation_components, remediation_component)
  local encoded = cjson.encode({log_processors = cjson.null, remediation_components = remediation_components})
  -- feature_flags must serialize as a JSON array []. OpenResty's cjson honors the
  -- array_mt set above, but vanilla lua-cjson (e.g. Alpine's lua5.1-cjson, used by
  -- some builds) has no array_mt and emits {} for empty tables, which LAPI rejects
  -- with HTTP 400 (cannot unmarshal object into []string). Force the literal here so
  -- the payload is valid regardless of the cjson variant in use.
  return (encoded:gsub('"feature_flags":{}', '"feature_flags":[]')), taken
end

-- Give back to the counters what a failed send took
function metrics:restore(taken)
  for key, value in pairs(taken) do
    self:add(key, value)
  end
end

-- BunkerWeb local modification: sent through the instance's own authentication, and counted again on failure.
-- @param link string URL of the Local API
-- @param window number size of the window the counters cover, in seconds
-- @return boolean true if the Local API took the metrics
function metrics:sendMetrics(link, window)
  local body, taken = self:toJson(window)
  body = body .. "\n"
  ngx.log(ngx.DEBUG, "Sending metrics to " .. link .. "/v1/usage-metrics")
  ngx.log(ngx.DEBUG, "metrics: " .. body)
  local res, err = self.request(link .. "/v1/usage-metrics", false, {
    method = "POST",
    body = body,
    headers = {["Content-Type"] = "application/json"},
  })
  if not res then
    self:restore(taken)
    ngx.log(ngx.ERR, "failed to send metrics: ", tostring(err))
    return false
  end
  ngx.log(ngx.DEBUG, "metrics status: " .. res.status)
  if res.status < 200 or res.status > 299 then
    self:restore(taken)
    if res.status == 404 then
      -- old Local API (before CrowdSec 1.6.3) has no endpoint: stop until the next reload, which retries after an upgrade.
      -- Another credential's send to the same link may have been answered first: only the first response logs.
      if not unsupported[link] then
        unsupported[link] = true
        ngx.log(ngx.WARN, "the CrowdSec Local API answered HTTP 404 on /v1/usage-metrics: CrowdSec before 1.6.3 or a proxy "
          .. "that does not forward this path; upgrade CrowdSec, fix the proxy or set CROWDSEC_USAGE_METRICS=no; "
          .. "usage metrics are disabled until the next reload")
      end
      return false
    end
    ngx.log(ngx.ERR, "failed to send metrics: the Local API answered HTTP " .. tostring(res.status))
    return false
  end
  return true
end

--- Send the metrics if no worker has done it for this period. Every worker calls this on its own timer: the first to
--- take the lock sends, the others find it taken.
--- @param link string URL of the Local API
--- @param period number seconds between two sends
--- @param refresh function|nil called before the send, to refresh the gauges
--- @return boolean true if this call sent
function metrics:send_if_due(link, period, refresh)
  -- before the lock: a worker that stopped must not hold the period lock for the workers that still send
  if unsupported[link] then
    return false
  end
  -- shorter than the period, so the next tick of any worker finds the lock gone
  local locked = self.cache:safe_add(self.prefix .. "lock", true, period * 0.9)
  if not locked then
    return false
  end
  local now = ngx.time()
  local started = self.cache:get(self.prefix .. "window_start") or now
  if refresh then
    refresh()
  end
  if not self:sendMetrics(link, math.max(1, now - started)) then
    return false
  end
  self.cache:safe_set(self.prefix .. "window_start", now)
  return true
end

return metrics
