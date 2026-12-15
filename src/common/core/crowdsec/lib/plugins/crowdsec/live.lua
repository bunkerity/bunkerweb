-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/plugins/crowdsec/live.lua) at 26314ef0
-- Modified by Bunkerity for BunkerWeb, see UPSTREAM.md
-- BunkerWeb replacement of upstream's plugins/crowdsec/live.lua.
--
-- Upstream's version asks the Local API about one IP, caches the answer under a key of its own and returns the
-- decision type and origin. This one keeps the same job (one real-time Local API query per unknown IP) on top of
-- BunkerWeb's decision storage: the answer goes through the decision cache of the bootstrap namespace and the
-- enforcement checkpoint, is fenced against refresh_ip and unban by the ban lease epoch, and comes back with the
-- evidence of the decisions that matched. See UPSTREAM.md.
local decision_cache = require "crowdsec.lib.decision_cache"
-- BunkerWeb local modification: lease epochs fence the decision cache against refresh_ip and unban.
local banlease = require "bunkerweb.banlease"

local live = {}

-- `runtime` is the private state of one bouncer instance, `sync` its helpers (see sync.lua).
function live.new(runtime, sync)
  local item_to_string = sync.item_to_string
  local get_remediation_http_request = sync.request
  local scenario_filters = sync.scenario_filters
  local sync_status = sync.sync_status
  local decode_decisions = sync.decode_decisions
  local apply_decision = sync.apply_decision
  local in_stream_timer = sync.in_stream_timer
  local covering_keys = sync.covering_keys
  local snapshot_ready = sync.snapshot_ready

  -- Ask the Local API about `ip`. `allow_ip` is the bouncer's own check, run again when a full snapshot was published
  -- while this query was in flight.
  local function live_query(ip, bootstrap, allow_ip)
    -- BunkerWeb local modification: a refresh_ip or an unban that lands while the request below is in flight
    -- moves this epoch, and the answer that returns afterwards must not reach the decision cache.
    local lease_epoch = banlease.lease_epoch(ip, false)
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
    if bootstrap and snapshot_ready() then return allow_ip(ip) end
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
    if banlease.lease_epoch(ip, false) ~= lease_epoch then return true, nil, "invalidated" end
    local key = item_to_string(ip, "ip")
    local cacheable, checkpoint_error = true, nil
    if not bootstrap or #decisions > 0 then
      local saved
      local locked, lock_err = in_stream_timer(function(cancelled)
        if cancelled() then return end
        if (bootstrap and snapshot_ready()) or banlease.lease_epoch(ip, false) ~= lease_epoch then return end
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
      if bootstrap and snapshot_ready() then return allow_ip(ip) end
      if banlease.lease_epoch(ip, false) ~= lease_epoch then return true, nil, "invalidated" end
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
    return remediation == nil, remediation, nil, evidence
  end

  return {query = live_query}
end

return live
