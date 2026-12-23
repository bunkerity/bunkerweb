-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/plugins/crowdsec/stream.lua) at 26314ef0
-- Modified by Bunkerity for BunkerWeb, see UPSTREAM.md
-- BunkerWeb replacement of upstream's plugins/crowdsec/stream.lua.
--
-- Upstream polls /v1/decisions/stream from one timer chain and writes one shared-dict key per decision. This one
-- keeps the same job (a poller that applies the new and deleted decisions of the Local API) on top of BunkerWeb's
-- decision storage: published generations (decision_cache.lua) so a startup resync never exposes a half-built
-- snapshot, an enforcement checkpoint on disk (enforcement_state.lua) so bans survive a restart, and a file lock
-- (stream_lock.lua) so only one worker of one instance polls at a time. See UPSTREAM.md.
local stream_lock = require "crowdsec.lib.stream_lock"

local stream = {}

-- `runtime` is the private state of one bouncer instance, `sync` its helpers (see sync.lua).
function stream.new(runtime, sync)
  local sync_status = sync.sync_status
  local needs_startup = sync.needs_startup
  local get_remediation_http_request = sync.request
  local scenario_filters = sync.scenario_filters
  local decode_decisions = sync.decode_decisions
  local apply_decision = sync.apply_decision

  local function stream_query(premature)
    if premature or ngx.worker.exiting() or runtime.conf["API_URL"] == "" then return end
    -- Schedule before I/O/decoding so an invalid response cannot stop synchronization.
    local scheduled = ngx.timer.at(runtime.conf["UPDATE_FREQUENCY"], stream_query)
    if not scheduled then sync_status("Failed to schedule Local API synchronization") end
    local locked, lock_err = stream_lock.run(runtime.stream_lock_path, function()
      runtime.decisions.retire_legacy()
      local last = runtime.cache:get("last_refresh")
      if last and ngx.time() - last < runtime.conf["UPDATE_FREQUENCY"] then return end
      local startup_request = runtime.cache:get("startup_request")
      local startup = needs_startup() or runtime.cache:get("startup") == true
        or startup_request ~= runtime.cache:get("startup_completed")
      -- No TTL: a killed worker releases flock but leaves proof of an uncertain cursor.
      local marked = runtime.cache:safe_set("stream_inflight", true)
      if not marked then
        startup = true
        -- Even if this worker dies, a markerless failed full must be retried.
        runtime.cache:delete("last_successful_full_sync")
      end
      runtime.cache:safe_set("last_refresh", ngx.time())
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
          -- BunkerWeb local modification (PR #4286): start the inactive slot empty
          if applied then runtime.decisions.clear_slot(slot) end
            else
              applied = false
            end
          end
          if applied then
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
    end)
    if not locked and lock_err ~= "busy" then sync_status(lock_err) end
  end

  -- Number of active decisions by IP version and origin, for the usage metrics (upstream stream:refresh_metrics).
  -- Returns nil when the provenance of the decisions is not available.
  local function active_decisions()
    return runtime.decisions.active_counts()
  end

  return {query = stream_query, active_decisions = active_decisions}
end

return stream
