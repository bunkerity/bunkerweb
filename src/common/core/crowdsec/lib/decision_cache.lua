local cjson = require "cjson"
local hash = require("crowdsec.cache_partition").hash
local M = {}

function M.array()
  return setmetatable({}, cjson.array_mt)
end

function M.duration(value)
  if type(value) ~= "string" then return nil end
  -- Go durations, largest unit first. The Local API prints what is left of a decision, so the last second shows up
  -- as "632.5ms" (upstream lua-cs-bouncer #127), "µs" and "ns" in principle.
  local units = {h = {3600, 1}, m = {60, 2}, s = {1, 3}, ms = {0.001, 4}, us = {0.000001, 5}, ["\194\181s"] = {0.000001, 5}, ns = {0.000000001, 6}}
  local ttl, offset, previous = 0, 1, 0
  for start, number, unit, finish in value:gmatch("()(%d+%.?%d*)([^%d%.]+)()") do
    local spec = units[unit]
    if not spec or start ~= offset or spec[2] <= previous then return nil end
    ttl, offset, previous = ttl + tonumber(number) * spec[1], finish, spec[2]
  end
  if offset ~= #value + 1 or ttl <= 0 or ttl == math.huge then return nil end
  -- A shared dict rounds an expiry to the millisecond, and 0 means "never": keep a live decision from becoming one.
  return math.max(ttl, 0.001)
end

function M.identity(decision)
  local id = decision.id
  if id ~= nil and id ~= cjson.null then
    if type(id) == "string" and #id > 0 and #id <= 128 and not id:find("[%c]") then return id end
    if type(id) == "number" and id >= 0 and id <= 9007199254740991 and id == math.floor(id) then return tostring(id) end
    return nil
  end
  -- Older LAPI responses can omit id; retain distinct provenance when available.
  local parts = {}
  for _, name in ipairs({"origin", "scenario", "type"}) do
    local value = decision[name] or ""
    if type(value) ~= "string" or #value > 512 then return nil end
    parts[#parts + 1] = value
  end
  return "hash:" .. hash(cjson.encode(parts))
end

-- What the Local API's stream speaks of: it reports one decision per type, scope and value (the longest), and reports
-- it deleted only once no decision of those three is active. A deletion therefore retires every record kept for them,
-- including one whose own deletion was withheld while a longer decision was still running.
function M.subject(decision)
  return tostring(decision.type) .. " " .. tostring(decision.scope):lower() .. " " .. tostring(decision.value)
end

function M.new(cache, metadata)
  local store = {}
  local function target_key(key, generation)
    generation = generation or cache:get("v3_generation")
    if type(generation) ~= "string" then generation = "0:A" end
    return generation:sub(-1) .. "|" .. key, generation
  end
  local function records(key, generation, legacy)
    local raw = cache:get("v2_decisions_" .. key)
    if not raw then return {} end
    local ok, decoded = pcall(cjson.decode, raw)
    if not ok or type(decoded) ~= "table" then return {} end
    if not legacy and (decoded.generation ~= generation or type(decoded.records) ~= "table") then return {} end
    local active = {}
    for _, record in ipairs(legacy and decoded or decoded.records) do
      if record[2] > ngx.time() then active[#active + 1] = record end
    end
    return active
  end
  local function save(key, active, generation)
    if #active == 0 then cache:delete("v2_decisions_" .. key); return true end
    local expires = 0
    for _, record in ipairs(active) do expires = math.max(expires, record[2]) end
    local value = cjson.encode({generation = generation, records = active})
    return cache:safe_set("v2_decisions_" .. key, value, expires - ngx.time())
  end
  function store.update(key, decision, remediation, ttl, deleted, generation)
    key, generation = target_key(key, generation)
    local id = M.identity(decision)
    if not id then return nil, "Invalid decision identity" end
    local active = records(key, generation)
    local subject = M.subject(decision)
    for i = #active, 1, -1 do
      local record = active[i]
      if record[1] == id or (deleted and record[4] == subject) then
        if metadata then metadata:delete("v2_evidence_" .. key .. "|" .. record[1]) end
        table.remove(active, i)
      end
    end
    local metadata_key = "v2_evidence_" .. key .. "|" .. id
    if deleted then
      if metadata then metadata:delete(metadata_key) end
    else
      local expires = ngx.time() + ttl
      active[#active + 1] = {id, expires, remediation, subject}
      if metadata then
        local evidence = {
          generation = generation, expires_at = ngx.time() + M.duration(decision.duration), remediation = remediation,
        }
        for _, name in ipairs({"id", "origin", "scenario", "type", "scope", "value"}) do
          local value = decision[name]
          if type(value) == "string" then value = value:sub(1, 512) end
          if type(value) == "string" or type(value) == "number" then evidence[name] = value end
        end
        -- Optional provenance cannot evict decisions, or other provenance entries.
        local ok = metadata:safe_set(metadata_key, cjson.encode(evidence), ttl)
        if not ok then metadata:delete(metadata_key) end
      end
    end
    return save(key, active, generation)
  end
  function store.clear(key)
    cache:delete("v2_decisions_" .. target_key(key))
    local legacy = cache:get("v2_generation")
    if not cache:get("v3_generation") and type(legacy) == "number" then
      cache:delete("v2_decisions_" .. legacy .. "|" .. key)
    end
  end
  function store.get(key)
    local generation, legacy = cache:get("v3_generation"), false
    if not generation and type(cache:get("v2_generation")) == "number" then
      generation, legacy = cache:get("v2_generation"), true
      key = generation .. "|" .. key
    else
      key, generation = target_key(key)
    end
    local active = records(key, generation, legacy)
    if #active == 0 then return nil end
    local remediation, evidence = active[1][3], {
      source = "lapi", captured_at = ngx.time(), decisions = M.array(), metadata_available = true,
    }
    for _, record in ipairs(active) do
      if record[3] == "ban" then remediation = "ban" end
      local raw = metadata and metadata:get("v2_evidence_" .. key .. "|" .. record[1])
      local ok, decision = false, nil
      if raw then ok, decision = pcall(cjson.decode, raw) end
      if ok and type(decision) == "table" and (legacy or decision.generation == generation) then
        decision.generation = nil
        decision.remediation = record[3]
        evidence.decisions[#evidence.decisions + 1] = decision
        evidence.matched_target = evidence.matched_target or decision.value
      else
        evidence.metadata_available = false
      end
    end
    return remediation, evidence
  end
  -- Timer only: drop previous-generation records and metadata from the inactive target slot
  -- before writing a fresh startup snapshot, so rotated decision IDs cannot fill shared dicts.
  function store.clear_slot(slot)
    if slot ~= "A" and slot ~= "B" then return end
    local decisions_prefix = "v2_decisions_" .. slot .. "|"
    local evidence_prefix = "v2_evidence_" .. slot .. "|"
    for _, key in ipairs(cache:get_keys(0)) do
      if key:sub(1, #decisions_prefix) == decisions_prefix then
        cache:delete(key)
      end
    end
    if metadata then
      for _, key in ipairs(metadata:get_keys(0)) do
        if key:sub(1, #evidence_prefix) == evidence_prefix then
          metadata:delete(key)
        end
      end
    end
  end
  -- Active decisions of the published generation by IP version and origin, for the usage metrics (upstream
  -- stream:refresh_metrics). Read from the provenance records: they are optional, so a decision whose record was
  -- evicted is not counted. Returns {ipv4 = {origin = count}, ipv6 = {...}}, nil without a provenance dict.
  function store.active_counts()
    if not metadata then return nil end
    local generation = cache:get("v3_generation")
    local counts = {}
    if type(generation) ~= "string" then return counts end
    local prefix = "v2_evidence_" .. generation:sub(-1) .. "|"
    for _, key in ipairs(metadata:get_keys(0)) do
      if key:sub(1, #prefix) == prefix then
        local raw = metadata:get(key)
        local ok, decision = false, nil
        if raw then ok, decision = pcall(cjson.decode, raw) end
        if ok and type(decision) == "table" and decision.generation == generation
          and type(decision.value) == "string" and type(decision.expires_at) == "number" and decision.expires_at > ngx.time() then
          local ip_type = decision.value:find(":", 1, true) and "ipv6" or "ipv4"
          local origin = type(decision.origin) == "string" and decision.origin or "unknown"
          if origin == "lists" and type(decision.scenario) == "string" then origin = "lists:" .. decision.scenario end
          counts[ip_type] = counts[ip_type] or {}
          counts[ip_type][origin] = (counts[ip_type][origin] or 0) + 1
        end
      end
    end
    return counts
  end
  local cleaned
  -- Timer only: reclaim obsolete numeric generations before allocating the first snapshot.
  function store.retire_legacy()
    local generation = cache:get("v2_generation")
    if type(generation) ~= "number" then return end
    if cleaned == generation then return end
    -- Old workers retain their own shutdown timeout, which the new cycle cannot infer.
    -- Preserve active records' natural TTL; only obsolete generations are reclaimable.
    for _, dict in ipairs({cache, metadata}) do
      for _, key in ipairs(dict:get_keys(0)) do
        local old = key:match("^v2_decisions_(%d+)|") or key:match("^v2_evidence_(%d+)|")
        if old and tonumber(old) ~= generation then dict:delete(key) end
      end
    end
    cleaned = generation
  end
  return store
end

return M
