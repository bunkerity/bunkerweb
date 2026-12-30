local cjson = require "cjson"
local class = require "middleclass"
local datastore = require "bunkerweb.datastore"
local internal_api = require "bunkerweb.internal_api"
local lrucache = require "resty.lrucache"
local plugin = require "bunkerweb.plugin"
local resty_lock = require "resty.lock"
local signal = require "resty.signal"
local utils = require "bunkerweb.utils"

local metrics = class("metrics", plugin)

-- Counters stay where they are: nothing is rebuilt on an apply. These settings are kept by something that outlives
-- it and still reload: the LRU sized by init_workers(), the timings memo of helpers.call_plugin, and the Redis sync
-- state and TTL-strip latch below.
metrics.hot_apply = {
	reload = {
		MAX_LRU_HISTORY = true,
		METRICS_COLLECT_TIMINGS = true,
		METRICS_SAVE_TO_REDIS = true,
		METRICS_REDIS_TTL = true,
	},
}
local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
local WARN = ngx.WARN
local null = ngx.null
local unescape_uri = ngx.unescape_uri

-- Default cap for the per-worker LRU: governs both the slot count (distinct
-- counter/table keys held) and the per-key event-history array length. Overridden
-- per-worker from the MAX_LRU_HISTORY global setting once init_workers() runs and
-- self.variables is populated.
local DEFAULT_MAX_LRU_HISTORY = 1000

local lru, err_lru = lrucache.new(DEFAULT_MAX_LRU_HISTORY)
if not lru then
	require "bunkerweb.logger":new("METRICS"):log(ERR, "failed to instantiate LRU cache : " .. err_lru)
end
-- Security reports have their own bounded queue: they must not compete with metric keys.
local stream_requests = {}
-- The batch push_stream_reports() has detached and is currently POSTing. Held here rather than
-- only in that closure so persist_stream_reports() can still write it to SHM: a worker that dies
-- mid-POST must not lose reports that were durable a moment earlier.
local inflight_stream_requests = nil
local stream_snapshot_key = nil
local stream_snapshot_nonce = nil
local stream_snapshot_sequence = 0
local stream_restore_pending = false

-- Fold one duration sample (seconds) into a running aggregate. Kept pure and module-level
-- so the arithmetic can be exercised on its own.
-- A negative sample is dropped rather than clamped: it means the clock moved backwards, and
-- a bogus 0 would drag the mean down while looking like a real observation.
-- ponytail: count/sum/max yields mean and worst case, not percentiles. Fixed-bucket
-- histograms are the upgrade path if p95 is ever needed.
local function accumulate_timer(acc, sample)
	if type(sample) ~= "number" or sample ~= sample or sample < 0 then
		return acc
	end
	if not acc then
		return { count = 1, sum = sample, max = sample }
	end
	acc.count = acc.count + 1
	acc.sum = acc.sum + sample
	if sample > acc.max then
		acc.max = sample
	end
	return acc
end

-- Longest templated URI kept in a baseline record. Past this the tail carries no signal a
-- model can use and only costs storage.
local MAX_TEMPLATED_URI = 200

-- Caps for the two client-controlled strings stored verbatim in every record. NGINX accepts an
-- 8k request line and 8k header by default, so a client can put ~16k in each one; multiplied by
-- METRICS_MAX_BLOCKED_REQUESTS (1000 by default) that is megabytes per worker in the LRU, again
-- in the Redis list, and again in every scrape payload -- against a datastore whose maxmemory is
-- 256mb in every shipped stack. Truncate at write, not at read: the tail of a hostile URL or
-- user agent carries no forensic value its head does not.
-- `data` is deliberately not bounded here: it is plugin-supplied (utils.get_reason returns
-- ctx.bw.reason_data), never raw client input, and it is a table rather than a string.
local MAX_STORED_URL = 2048
local MAX_STORED_USER_AGENT = 512

local function bound(value, limit)
	if type(value) ~= "string" or #value <= limit then
		return value
	end
	return value:sub(1, limit) .. "..."
end

-- Decide whether a request joins the sampled baseline. `hash` is a stable hash of the
-- request id and `rate` a percentage.
-- Deterministic on purpose: math.random() has no per-worker seeding here, and a stable
-- decision keeps every subrequest of one request on the same side of the sample.
local function should_sample(hash, rate)
	rate = tonumber(rate) or 0
	-- Full rate short-circuits so a request with no usable id is still sampled. There is no
	-- matching guard for rate <= 0: `hash % 100` is always 0..99, so the comparison below
	-- already rejects everything at 0 or below.
	if rate >= 100 then
		return true
	end
	if type(hash) ~= "number" then
		return false
	end
	return hash % 100 < rate
end

-- Collapse the parts of a path that are unique per user or per object. A raw URI is both a
-- cardinality bomb (one distinct value per request, the problem requests:facet:url already
-- has) and a poor feature: a model should learn that "GET /api/user/<n>" is ordinary, not
-- memorise every id it has ever seen.
local function template_uri(uri)
	if type(uri) ~= "string" then
		return nil
	end
	local out = uri:gsub("%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x", "<uuid>")
	-- Long hex runs (tokens, hashes, object ids) before the digit pass, which would otherwise
	-- only chew the numeric part of them.
	out = out:gsub("%x+", function(token)
		if #token >= 16 then
			return "<hex>"
		end
		return token
	end)
	out = out:gsub("%d+", "<n>")
	if #out > MAX_TEMPLATED_URI then
		out = out:sub(1, MAX_TEMPLATED_URI) .. "..."
	end
	return out
end

-- Combine two {count, sum, max} aggregates coming from different workers. Counts and sums
-- add; max is the larger of the two. Kept separate from accumulate_timer because that one
-- folds a raw duration and this one folds an already-aggregated peer.
local function merge_timer(acc, other)
	if type(other) ~= "table" then
		return acc
	end
	local count, sum, max = tonumber(other.count) or 0, tonumber(other.sum) or 0, tonumber(other.max) or 0
	if not acc then
		return { count = count, sum = sum, max = max }
	end
	acc.count = acc.count + count
	acc.sum = acc.sum + sum
	if max > acc.max then
		acc.max = max
	end
	return acc
end

-- Does a buffered record belong in Reports? Mirrors _report_clause() in
-- db_methods/metrics.py, which filters the same records again once persisted -- keep the two
-- in step.
-- HTTP: blocked (4xx), merely detected, or answered by the plugin itself (above). A stream
-- record is a report by construction, since log() only ever buffers one when a plugin set a
-- reason, and NGINX session statuses do not live in the 4xx range. Records written before
-- `protocol` existed are HTTP.
local function is_report(request)
	local protocol = request.protocol
	if protocol and protocol ~= "http" then
		return true
	end
	-- A reason whose recorded status is the *remediation's* own rather than a block code: the
	-- plugin answered the request itself, or bounced the client somewhere else, and the origin
	-- was never reached. Three of them today:
	--   crowdsec  -- the 1.8 AppSec bot-detection challenge page, served with the status AppSec
	--                chose (a 200).
	--   workflows -- the redirect action, which exits through ngx_redirect() with a 3xx.
	--   antibot   -- the challenge page, served on ngx.OK and rendered by the content phase.
	-- The 4xx arm below would drop all three on the floor: recorded with a reason, shown nowhere.
	-- Tested on the reason and not on a widened status range on purpose: a range that admitted 2xx
	-- and 3xx would drag in every ordinary-looking row a future plugin records for some other
	-- purpose. Written inline, not as a module-level allowlist table, because the unit harness
	-- lifts is_report() out of the module and runs it standalone -- an upvalue here is a nil index
	-- there; string.lower is a global there and a table field here, so it is safe either way.
	-- Mirrored in Python by _SELF_SERVED_REASONS (db_methods/metrics.py), which lowercases too:
	-- the comparison is case-sensitive on PostgreSQL and not on MariaDB's default collation, so
	-- normalising is the only way the two halves answer the same question everywhere.
	-- type() and not a truthiness test: is_report() is fed records decoded straight out of the
	-- shared dict, and string.lower() on a table raises -- which would abort the whole Reports
	-- listing, not just drop one row. The pre-widening form compared with == and could not raise.
	local reason = type(request.reason) == "string" and string.lower(request.reason)
	if reason == "crowdsec" or reason == "workflows" or reason == "antibot" then
		return true
	end
	return (request.status and request.status >= 400 and request.status < 500) or request.security_mode == "detect"
end

local shared = ngx.shared
local subsystem = ngx.config.subsystem
-- ngx.HTTP_* only exists in the http subsystem, and this module is loaded in both. The literal
-- fallbacks matter: push_stream_reports() runs in a stream timer and compared the API's numeric
-- 200 against a nil HTTP_OK, so every successful push was reported as "API refused stream reports
-- with status 200" and the batch was queued again forever.
local HTTP_INTERNAL_SERVER_ERROR = ngx.HTTP_INTERNAL_SERVER_ERROR or 500
local HTTP_OK = ngx.HTTP_OK or 200
local HTTP_BAD_REQUEST = ngx.HTTP_BAD_REQUEST or 400
local HTTP_FORBIDDEN = ngx.HTTP_FORBIDDEN or 403
local HTTP_SERVICE_UNAVAILABLE = ngx.HTTP_SERVICE_UNAVAILABLE or 503
local worker = ngx.worker
local worker_id = worker.id
local worker_pid = worker.pid

local crc32_short = ngx.crc32_short
local ngx_now = ngx.now
local get_reason = utils.get_reason
local has_variable = utils.has_variable
local parse_duration = utils.parse_duration
local is_connection_error = utils.is_connection_error
local is_protocol_error = utils.is_protocol_error
local is_oom_error = utils.is_oom_error
local encode = cjson.encode
local decode = cjson.decode

local function stream_requests_key()
	return "stream_requests_" .. tostring(worker_pid())
end

local match = string.match
local math_min = math.min
-- LuaJIT keeps unpack as a global; Lua 5.2+ moved it to table.unpack. Accept either so the
-- module also loads under a plain-Lua test harness. luacheck runs with --std min (5.1),
-- where table.unpack does not exist -- hence the ignore.
local unpack = unpack or table.unpack -- luacheck: ignore 143
local time = os.time
local tonumber = tonumber
local tostring = tostring
local table_insert = table.insert
local table_remove = table.remove

-- Hostname is stable across worker reloads. Include the subsystem too: HTTP and
-- stream worker zero have independent LRUs even within the same instance.
local instance_id
local function get_instance_id()
	if not instance_id then
		local file = io.open("/proc/sys/kernel/hostname", "r") or io.open("/etc/hostname", "r")
		local name = file and file:read("*l")
		if file then
			file:close()
		end
		if not name or name == "" then
			name = os.getenv("HOSTNAME")
		end
		if not name or name == "" then
			-- gethostname exposed by NGINX; unlike "unknown", this does not merge
			-- every instance whose procfs is unavailable into one Redis writer.
			local ok, hostname = pcall(function()
				return ngx.var.hostname
			end)
			name = ok and hostname or nil
		end
		if not name or name == "" then
			return nil
		end
		instance_id = name:find("[^%w%.%-_]") and "~" .. ngx.md5(name) or name
	end
	return instance_id
end

local function metric_redis_key(key, wid)
	local id = get_instance_id()
	return id and "metrics:" .. key .. ":" .. wid .. "@" .. id .. "~" .. subsystem
end

local synced_tables, synced_counters = {}, {}
local legacy_cursor, legacy_due, legacy_failures = "0", 0, 0
local legacy_done = false
local REDIS_BATCH = 500
local BAN_EVIDENCE_PENDING = "ban_evidence_pending"
local BAN_EVIDENCE_RECOVERY_BATCH = 32

-- A lost reply may replay the append. Accept that exact batch at the expected
-- offset instead of appending it again; a lost/changed list forces a full sync.
local APPEND_METRIC_SCRIPT = [==[
local expected = tonumber(ARGV[1])
local size = redis.call('LLEN', KEYS[1])
local count = #ARGV - 1
if size == expected + count then
  local items = redis.call('LRANGE', KEYS[1], expected, -1)
  for i = 1, count do
    if items[i] ~= ARGV[i + 1] then return -1 end
  end
  return size
end
if size ~= expected then return -1 end
return redis.call('RPUSH', KEYS[1], unpack(ARGV, 2))
]==]

-- Frozen legacy counters keep their current expiry. Give permanent legacy keys
-- one expiry in finite-retention mode; never extend them on every new-worker tick.
local LEGACY_TTL_SCRIPT = [==[
local ttl = tonumber(ARGV[1])
if ttl == 0 then return redis.call('PERSIST', KEYS[1]) end
if redis.call('TTL', KEYS[1]) == -1 then
  return redis.call('EXPIRE', KEYS[1], ttl)
end
return 0
]==]

local function refresh_legacy_counters(self, wid, ttl)
	if legacy_done or ngx_now() < legacy_due then
		return
	end
	for _ = 1, 10 do
		local page = self:redis_call("scan", legacy_cursor, "MATCH", "metrics:*_counter_*:" .. wid, "COUNT", 1000)
		local ok = type(page) == "table" and type(page[1]) == "string" and type(page[2]) == "table"
		if ok then
			for _, key in ipairs(page[2]) do
				-- MATCH is a glob, not a parser. Reject malformed and namespaced keys.
				if key:match("^metrics:[^:]+_counter_[^:]+:" .. wid .. "$") then
					ok = self:redis_call("eval", LEGACY_TTL_SCRIPT, 1, key, ttl)
					if not ok then
						break
					end
				end
			end
		end
		if not ok then
			legacy_failures = legacy_failures + 1
			legacy_due = ngx_now() + math.min(60 * 2 ^ math.min(legacy_failures - 1, 6), 3600)
			self:log_throttled(ERR, "legacy_metrics", "Can't normalize legacy metrics retention; retrying later")
			return
		end
		legacy_failures = 0
		legacy_cursor = page[1]
		if legacy_cursor == "0" then
			legacy_done = true
			return
		end
	end
end

local function sync_table(self, key, redis_key, value)
	-- Capture before the first yield: log() can shift the live array in place.
	local items = {}
	for i, item in ipairs(value) do
		items[i] = type(item) == "table" and encode(item) or tostring(item)
	end
	local state = synced_tables[key]
	local first, dropped = 1, 0
	if state then
		local unchanged = #state == #items
		for i = 1, #items do
			if state[i] ~= items[i] then
				unchanged = false
				break
			end
		end
		if unchanged then
			return true
		end
		-- Last retained item identifies a possible suffix. Verify the whole
		-- overlap as well, so repeated values cannot silently drop history.
		for i = #items, 1, -1 do
			if items[i] == state[#state] and i <= #state then
				dropped = #state - i
				local overlap = true
				for j = 1, i do
					if items[j] ~= state[dropped + j] then
						overlap = false
						break
					end
				end
				if overlap then
					first = i + 1
				end
				break
			end
		end
	end
	synced_tables[key] = nil
	local size = first > 1 and #state or 0
	if first == 1 then
		local ok, err = self:redis_call("del", redis_key)
		if not ok then
			return false, err
		end
	end
	for i = first, #items, REDIS_BATCH do
		local last = math_min(i + REDIS_BATCH - 1, #items)
		local pushed, err = self:redis_call("eval", APPEND_METRIC_SCRIPT, 1, redis_key, size, unpack(items, i, last))
		if pushed == -1 and first > 1 then
			return sync_table(self, key, redis_key, value) -- state is cleared: one full fallback
		end
		if pushed ~= size + last - i + 1 then
			return false, err or "unexpected metric list length"
		end
		size = pushed
	end
	if first > 1 and dropped > 0 then
		local ok, err = self:redis_call("ltrim", redis_key, -#items, -1)
		if not ok then
			return false, err
		end
	end
	synced_tables[key] = items
	return true
end

local function sync_counter(self, key, redis_key, value, wid)
	local state = synced_counters[key]
	if not state then
		-- Keep local/API totals intact while publishing only post-upgrade counts.
		-- The origin lives in SHM so reloads do not count the frozen legacy total twice.
		local origin_key = "__metrics_redis_origin:" .. key .. ":" .. wid
		local origin = tonumber((self.metrics_datastore:get(origin_key)))
		local baseline = tonumber((self.metrics_datastore:get(key .. "_" .. wid))) or 0
		local stored, err = self:redis_call("get", redis_key)
		if stored == false or stored == nil then
			return false, err or "can't restore metric counter"
		end
		if origin == nil then
			local legacy, legacy_err = self:redis_call("get", "metrics:" .. key .. ":" .. wid)
			if legacy == false or legacy == nil then
				return false, legacy_err or "can't check legacy metric counter"
			end
			origin = legacy ~= null and baseline or 0
		end
		-- Redis may outlive SHM (restart), or have accepted the previous SET
		-- before the worker could persist its local total. Preserve that baseline.
		origin = math_min(origin, baseline - (tonumber(stored) or 0))
		local ok, origin_err = self.metrics_datastore:set(origin_key, origin)
		if not ok then
			return false, origin_err or "can't persist metric counter origin"
		end
		state = { origin = origin }
		synced_counters[key] = state
	end
	local total = value - state.origin
	if state.value == total then
		return true
	end
	local ok, err = self:redis_call("set", redis_key, total)
	if ok then
		state.value = total
	end
	return ok, err
end

local function check_synced_keys(self, wid)
	local live = {}
	for _, name in ipairs(lru:get_keys()) do
		live[name] = true
	end
	for key, state in pairs(synced_tables) do
		if not live[key] then
			if self:redis_call("del", metric_redis_key(key, wid)) then
				synced_tables[key] = nil
			end
		elseif #state > 0 and self:redis_call("exists", metric_redis_key(key, wid)) == 0 then
			synced_tables[key] = nil
		end
	end
	for key, state in pairs(synced_counters) do
		if not live[key] then
			if self:redis_call("del", metric_redis_key(key, wid)) then
				synced_counters[key] = nil
			end
		elseif self:redis_call("exists", metric_redis_key(key, wid)) == 0 then
			state.value = nil -- retain the origin when Redis loses this key
		end
	end
end

local REQUEST_FACET_FIELDS = { "ip", "country", "method", "url", "status", "reason", "server_name", "security_mode" }

-- Stripping the TTL is a one-shot migration: in persist mode nothing re-adds one, since
-- every writer uses bare SET/RPUSH/HINCRBY. Later cycles would be pure round trips.
local persisted_redis = false

-- Consecutive cycles that found the reports list gone and refilled it from this worker's
-- buffer. Reset by any cycle that finds the list still there.
local MAX_RECLAIM_ATTEMPTS = 12
local reclaim_attempts = 0

-- Bounded set of nginx $upstream_cache_status values counted per served request
-- (reverseproxy proxy_cache). Distinct axis from the blocked-request facets above;
-- keeps the cache-status counter cardinality fixed and skips nil/unknown statuses.
local CACHE_STATUS_VALUES = {
	HIT = true,
	MISS = true,
	BYPASS = true,
	EXPIRED = true,
	STALE = true,
	UPDATING = true,
	REVALIDATED = true,
}

-- Deduplicate at the Redis sink as well as in HTTP memory: a lost ACK can be retried through
-- another HTTP worker. Any failed write removes the row and ID while the script still owns
-- the tail. Facet OOM invalidates every derived index for a clean rebuild next cycle; unlike
-- HINCRBY rollback, DEL/RPOP/SREM are safe while Redis rejects memory-growing commands.
-- ARGV[1]=json, ARGV[2]=request id, ARGV[3..10]=facet values.
local function request_redis_key(self, suffix)
	return (self.clusterstore and self.clusterstore.cluster_mode and "{requests}" or "requests") .. (suffix or "")
end

local PUSH_SCRIPT = [==[
  if redis.call('GET', (KEYS[1] .. ':facets:initialized')) ~= '1' then
    return {err = 'request indexes need rebuild'}
  end
  if redis.call('SISMEMBER', KEYS[2], ARGV[2]) == 1 then
    return 0
  end
  local pushed = redis.pcall('RPUSH', KEYS[1], ARGV[1])
  if type(pushed) == 'table' and pushed.err then
    return pushed
  end
  local indexed = redis.pcall('SADD', KEYS[2], ARGV[2])
  if type(indexed) == 'table' and indexed.err then
    redis.call('RPOP', KEYS[1])
    return indexed
  end
  local fields = {'ip','country','method','url','status','reason','server_name','security_mode'}
  for i = 1, #fields do
    local facet = redis.pcall('HINCRBY', (KEYS[1] .. ':facet:') .. fields[i], ARGV[2 + i], 1)
    if type(facet) == 'table' and facet.err then
      redis.call('RPOP', KEYS[1])
      redis.call('SREM', KEYS[2], ARGV[2])
      redis.call('DEL', (KEYS[1] .. ':facets:initialized'))
      for j = 1, #fields do redis.call('DEL', (KEYS[1] .. ':facet:') .. fields[j]) end
      return facet
    end
  end
  return pushed
]==]

-- The OOM probe catches the common failure before mutation. If a later decrement still fails,
-- the absent completion marker forces a rebuild from the unchanged list. ARGV[1]=max_requests.
local TRIM_SCRIPT = [==[
  local max = tonumber(ARGV[1])
  if not max or max < 0 then max = 0 end
  local fields = {'ip','country','method','url','status','reason','server_name','security_mode'}
  local function clear_indexes()
    redis.call('DEL', (KEYS[1] .. ':facets:initialized'))
    redis.call('DEL', KEYS[2])
    for i = 1, #fields do redis.call('DEL', (KEYS[1] .. ':facet:') .. fields[i]) end
  end
  if max == 0 then
    -- ARGV[2]='1' asks for the wipe only while the list is still empty. self_heal's probes are
    -- separate round-trips and every one of them yields, so another worker can push a report
    -- between its `LLEN requests == 0` and this call; wiping on that stale read deletes a row
    -- nobody ever counted, silently -- it returns 0 like a clean no-op and re-sets the marker,
    -- so the next push is accepted and nothing is ever logged. Re-reading inside the script is
    -- the only place the race can be closed: EVAL is the atomic unit. Leaving the row alone is
    -- safe, the next tick sees nb > 0 and rebuilds the indexes if they are short.
    -- enforce_redis_requests_cap omits the flag on purpose: a configured cap of 0 means store
    -- nothing, and must wipe whatever is there.
    if ARGV[2] == '1' and redis.call('LLEN', KEYS[1]) > 0 then
      return 0
    end
    redis.call('DEL', KEYS[1])
    clear_indexes()
    local marked = redis.pcall('SET', (KEYS[1] .. ':facets:initialized'), '1')
    if type(marked) == 'table' and marked.err then return marked end
    return 0
  end
  local nb = redis.call('LLEN', KEYS[1])
  if nb <= max then return 0 end
  local probe = redis.pcall('SET', (KEYS[1] .. ':facets:oomprobe'), '1', 'PX', 1)
  if type(probe) == 'table' and probe.err then
    return probe
  end
  redis.call('DEL', (KEYS[1] .. ':facets:initialized'))
  local to_remove = nb - max
  -- Keep the decoded payloads bounded even when a lowered cap removes most reports.
  for start = 0, to_remove - 1, 256 do
    for _, raw in ipairs(redis.call('LRANGE', KEYS[1], start, math.min(start + 255, to_remove - 1))) do
      local ok, req = pcall(cjson.decode, raw)
      if not ok or type(req) ~= 'table' then
        clear_indexes()
        local trimmed = redis.pcall('LTRIM', KEYS[1], to_remove, -1)
        if type(trimmed) == 'table' and trimmed.err then return trimmed end
        return {err = 'invalid request payload while trimming'}
      end
      if req.id ~= nil and req.id ~= cjson.null and req.id ~= '' then
        local removed = redis.pcall('SREM', KEYS[2], tostring(req.id))
        if type(removed) == 'table' and removed.err then
          clear_indexes()
          return removed
        end
      end
      for i = 1, #fields do
        local v = req[fields[i]]
        if v == nil or v == cjson.null or v == '' then v = 'N/A' else v = tostring(v) end
        local n = redis.pcall('HINCRBY', (KEYS[1] .. ':facet:') .. fields[i], v, -1)
        if type(n) == 'table' and n.err then
          clear_indexes()
          return n
        end
        if n <= 0 then
          local deleted = redis.pcall('HDEL', (KEYS[1] .. ':facet:') .. fields[i], v)
          if type(deleted) == 'table' and deleted.err then
            clear_indexes()
            return deleted
          end
        end
      end
    end
    collectgarbage('collect')
  end

  local trimmed = redis.pcall('LTRIM', KEYS[1], to_remove, -1)
  if type(trimmed) == 'table' and trimmed.err then
    clear_indexes()
    return trimmed
  end
  local marked = redis.pcall('SET', (KEYS[1] .. ':facets:initialized'), '1')
  if type(marked) == 'table' and marked.err then
    clear_indexes()
    return marked
  end
  return to_remove
]==]

-- Marker invalidated up-front so an OOM-aborted rebuild retries next cycle instead
-- of latching a partial result.
-- shortcut: one EVAL blocks Redis during facet repair; split EVALs only with concurrency protection.
local REBUILD_SCRIPT = [==[
  local fields = {'ip','country','method','url','status','reason','server_name','security_mode'}
  local function clear_indexes()
    redis.call('DEL', KEYS[2])
    for i = 1, #fields do redis.call('DEL', (KEYS[1] .. ':facet:') .. fields[i]) end
  end
  local probe = redis.pcall('SET', (KEYS[1] .. ':facets:oomprobe'), '1', 'PX', 1)
  if type(probe) == 'table' and probe.err then return probe end
  redis.call('DEL', (KEYS[1] .. ':facets:initialized'))
  clear_indexes()
  local kept = 0
  local size
  repeat
    -- Removed rows shift the list left, so the next slice starts after the retained rows.
    local items = redis.call('LRANGE', KEYS[1], kept, kept + 255)
    size = #items
    for _, raw in ipairs(items) do
      local ok, req = pcall(cjson.decode, raw)
      local id
      if ok and type(req) == 'table' then id = req.id end
      if type(id) ~= 'string' or id == '' then
        redis.call('LREM', KEYS[1], 1, raw)
      else
        local r = redis.pcall('SADD', KEYS[2], tostring(id))
        if type(r) == 'table' and r.err then
          clear_indexes()
          return r
        end
        if r == 0 then
          redis.call('LREM', KEYS[1], 1, raw)
        else
          kept = kept + 1
          for i = 1, #fields do
            local v = req[fields[i]]
            if v == nil or v == cjson.null or v == '' then v = 'N/A' else v = tostring(v) end
            local r = redis.pcall('HINCRBY', (KEYS[1] .. ':facet:') .. fields[i], v, 1)
            if type(r) == 'table' and r.err then
              clear_indexes()
              return r
            end
          end
        end
      end
    end
    items = nil
    collectgarbage('collect')
  until size < 256
  redis.call('SET', (KEYS[1] .. ':facets:initialized'), '1')
  return kept
]==]

-- Parse a count value with optional SI shorthand suffix: "100", "1k", "10K", "1m", "5M".
-- k/K = x1000, m/M = x1_000_000. Returns the integer count, or nil if value is missing
-- or unparsable.
local function parse_count(value)
	if value == nil or value == "" then
		return nil
	end
	local num_str, suffix = match(tostring(value), "^(%d+)([kKmM]?)$")
	if not num_str then
		return nil
	end
	local num = tonumber(num_str)
	if not num then
		return nil
	end
	if suffix == "k" or suffix == "K" then
		return num * 1000
	elseif suffix == "m" or suffix == "M" then
		return num * 1000000
	end
	return num
end

local function get_request_facet_value(request, field)
	local value = request[field]
	if value == nil or value == "" or value == null then
		return "N/A"
	end
	return tostring(value)
end

local function enforce_redis_requests_cap(self)
	local max_requests = parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS_REDIS"])
	if not max_requests then
		-- Unparsable cap must not become 0: cap 0 wipes the list and facets.
		return
	end
	local _, err = self:redis_call(
		"eval",
		TRIM_SCRIPT,
		2,
		request_redis_key(self),
		request_redis_key(self, ":ids"),
		tostring(max_requests)
	)
	if err then
		self:log_throttled(ERR, "cap_enforce", "Can't enforce Redis requests cap: " .. err)
	end
end

-- Redis can lose the list wholesale: a burst past maxmemory evicts it as one key, and an
-- operator DEL or a restart with no persistence does the same. Reports already pushed stay
-- latched synced forever, so nothing ever refilled it and the window restarted from zero
-- while every instance still held its own buffer. An empty list with synced rows still
-- buffered is exactly that condition, so unlatch them and let the normal sync path refill.
-- ponytail: workers race, so in practice one worker's buffer comes back and the others see
-- a list a peer already refilled and stay latched until the next wipe. Recovering them too
-- means re-pushing into a list that is no longer empty, which only PUSH_SCRIPT's ARGV[10]
-- replay path makes safe, at one full LRANGE scan per row. An empty list is the one trigger
-- that needs no scan and can never duplicate a report.
local function reclaim_wiped_requests(self, requests)
	local max_requests = parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS_REDIS"])
	-- Cap 0 means the operator wants no report in Redis at all: the trim deletes the list
	-- every cycle, and re-pushing into it here would fight that forever. An unreadable cap
	-- still leaves reports being pushed, so it must not disable their recovery.
	if max_requests and max_requests <= 0 then
		return
	end
	-- Captured before tonumber: redis_call also returns an error string, which would land
	-- in tonumber's base argument.
	local raw = self:redis_call("llen", request_redis_key(self))
	local llen = tonumber(raw)
	if llen ~= 0 then
		-- Only a list seen alive clears the ceiling; an unreadable reply proves nothing.
		if llen then
			reclaim_attempts = 0
		end
		return
	end
	-- A Redis too small to hold the list re-evicts it every cycle, and eviction raises no
	-- error, so the OOM breaker never trips on it. Without a ceiling the refill becomes a
	-- permanent push storm. One surviving cycle clears it.
	if reclaim_attempts >= MAX_RECLAIM_ATTEMPTS then
		self:log_throttled(
			WARN,
			"requests_reclaim_giveup",
			"Redis keeps losing the requests list, giving up on refilling it: raise its maxmemory"
				.. " or lower METRICS_MAX_BLOCKED_REQUESTS_REDIS"
		)
		return
	end
	reclaim_attempts = reclaim_attempts + 1
	local reclaimed = 0
	for _, request in ipairs(requests) do
		if request.synced then
			request.synced = false
			reclaimed = reclaimed + 1
		end
	end
	if reclaimed > 0 then
		-- No dedup replay flag: an empty list cannot already hold them.
		self:log_throttled(
			WARN,
			"requests_reclaim",
			"Redis lost the requests list, re-syncing " .. reclaimed .. " buffered reports"
		)
	end
end

-- Read-only probes (never denyoom), so they run even under OOM. Every stored request contributes
-- all eight facets (using N/A when absent) and one ID; any missing index triggers a full rebuild.
local function self_heal_request_facets(self)
	-- A probe that errors reads back as 0, and 0 is exactly what fires the wipe below, so a
	-- failed `llen` used to clear a populated list. Skip the tick instead: there is nothing to
	-- heal from reads that did not happen. On a connection/protocol/OOM error redis_call has
	-- already condemned the socket for the rest of the cycle so the later probes would no-op
	-- anyway; a generic error (e.g. WRONGTYPE) does not, which is the other reason to bail here.
	local nb_raw, probe_err = self:redis_call("llen", request_redis_key(self))
	if probe_err then
		return
	end
	local nb = tonumber(nb_raw) or 0
	local marker
	marker, probe_err = self:redis_call("get", request_redis_key(self, ":facets:initialized"))
	if probe_err then
		return
	end
	local marked = marker ~= nil and marker ~= false and marker ~= null and tostring(marker) == "1"
	local facets_present = false
	local facets_complete = true
	for _, field in ipairs(REQUEST_FACET_FIELDS) do
		local facet_len_raw
		facet_len_raw, probe_err = self:redis_call("hlen", request_redis_key(self, ":facet:") .. field)
		if probe_err then
			return
		end
		local facet_len = tonumber(facet_len_raw) or 0
		if facet_len > 0 then
			facets_present = true
		else
			facets_complete = false
		end
	end
	local ids_len_raw
	ids_len_raw, probe_err = self:redis_call("scard", request_redis_key(self, ":ids"))
	if probe_err then
		return
	end
	local ids_len = tonumber(ids_len_raw) or 0
	if nb == 0 then
		-- "1" is the guard: wipe only if the list is still empty when the script runs. The
		-- probes above yield, so nb == 0 is a snapshot, not a promise.
		if not marked then
			local _, clear_err = self:redis_call(
				"eval",
				TRIM_SCRIPT,
				2,
				request_redis_key(self),
				request_redis_key(self, ":ids"),
				"0",
				"1"
			)
			if clear_err then
				self:log_throttled(ERR, "facet_clear", "Can't clear request facets: " .. clear_err)
			end
		else
			if facets_present or ids_len > 0 then
				local _, clear_err = self:redis_call(
					"eval",
					TRIM_SCRIPT,
					2,
					request_redis_key(self),
					request_redis_key(self, ":ids"),
					"0",
					"1"
				)
				if clear_err then
					self:log_throttled(ERR, "facet_clear", "Can't clear request facets: " .. clear_err)
				end
			end
		end
		return
	end
	if not facets_complete or ids_len ~= nb or not marked then
		local _, err =
			self:redis_call("eval", REBUILD_SCRIPT, 2, request_redis_key(self), request_redis_key(self, ":ids"))
		if err then
			self:log_throttled(ERR, "facet_rebuild", "Can't rebuild request facets: " .. err)
		end
	end
end

-- EXPIRE is denyoom-safe, so it must run under OOM to make these pinning keys
-- and this worker's metrics keys evictable; it bypasses the redis_ok breaker
-- (dead socket returns an ignored error).
-- Pipelined : these EXPIREs are independent, order-insensitive and their results are
-- all discarded, so buffering them collapses 11+N round-trips into one. Keep this
-- function free of early returns after init_pipeline -- escaping it would leave the
-- client buffering for the rest of the cycle.
-- METRICS_REDIS_TTL=0 is documented as keeping the keys permanent. Only refreshing the
-- TTL when it is set leaves a key that already carries one expiring for another full
-- period, and under volatile-lru it stays evictable for exactly that long, which is how
-- an operator who set 0 to pin the reports list still loses it. PERSIST makes the
-- documented behaviour true on an instance that ran with a TTL before.
local function refresh_request_ttls(self, ttl, wid)
	local persist = ttl <= 0
	if persist and persisted_redis then
		return
	end
	-- While buffering, every call returns nil with no error, so `healthy` cannot be
	-- falsely poisoned; only commit_pipeline reports a real socket failure.
	self.clusterstore:call("init_pipeline")
	local function touch(key)
		if persist then
			self.clusterstore:call("persist", key)
		else
			self.clusterstore:call("expire", key, ttl)
		end
	end
	touch(request_redis_key(self, ":ids"))
	touch(request_redis_key(self))
	for _, field in ipairs(REQUEST_FACET_FIELDS) do
		touch(request_redis_key(self, ":facet:") .. field)
	end
	touch(request_redis_key(self, ":facets:initialized"))
	if self.variables["METRICS_SAVE_TO_REDIS"] == "yes" then
		for _, key in ipairs(lru:get_keys()) do
			if key ~= "setup" and key ~= "requests" and key ~= "baseline" then
				if key ~= "stream_requests" then
					if not key:match("_timer_") then
						local redis_key = metric_redis_key(key, wid)
						if redis_key then
							touch(redis_key)
						end
					end
				end
			end
		end
	end
	local replies, commit_err = self.clusterstore:call("commit_pipeline")
	-- Silence here is a deferred loss: the key keeps the TTL it already carries, expires a full
	-- period later and stays evictable under volatile-lru until it does. The buffered touches
	-- above return nil with no error by construction, so the whole pass is judged on the commit:
	-- a socket failure comes back as a nil reply set, a per-command Redis error as a
	-- {false, err} entry inside it.
	local failed = not replies
	local first_err = commit_err
	if replies then
		for _, reply in ipairs(replies) do
			if type(reply) == "table" and reply[1] == false then
				failed = true
				first_err = first_err or reply[2]
				break
			end
		end
	end
	if failed then
		self:log_throttled(
			ERR,
			"requests_ttl",
			"Can't "
				.. (persist and "persist" or "refresh the TTL of")
				.. " the request keys: "
				.. (first_err or "unknown error")
		)
	end
	-- Latched only once a pass ran with no error: a half-done pass has to run again. Redis
	-- answers 0 for a key that has no TTL or does not exist, which is a completed strip.
	if persist and not failed then
		persisted_redis = true
	end
end

function metrics:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "metrics", ctx)
	local dict
	if subsystem == "http" then
		dict = shared.metrics_datastore
	else
		dict = shared.metrics_datastore_stream
	end
	self.metrics_datastore = datastore:new(dict)
	self.stream_reports_datastore =
		datastore:new(subsystem == "http" and shared.metrics_stream_reports or shared.metrics_stream_reports_stream)
end

-- init_workers(), not init_worker(): the latter is gated behind a shared "misc_ready" flag
-- and runs once per instance, so it would resize a single worker's LRU and leave every other
-- one on the default. This is per-worker VM state, so it needs the per-worker phase.
function metrics:init_workers()
	-- Resize the per-worker LRU using the configured MAX_LRU_HISTORY (global setting).
	-- Until this runs, the module-level default LRU sized at DEFAULT_MAX_LRU_HISTORY is
	-- used. The resize is skipped when the configured value matches the default to avoid
	-- dropping any entries collected between module load and here.
	local max_lru_history = parse_count(self.variables["MAX_LRU_HISTORY"]) or DEFAULT_MAX_LRU_HISTORY
	if max_lru_history < 1 then
		max_lru_history = DEFAULT_MAX_LRU_HISTORY
	end
	if max_lru_history == DEFAULT_MAX_LRU_HISTORY then
		return self:ret(true, "metrics LRU using default size (MAX_LRU_HISTORY=" .. max_lru_history .. ")")
	end
	local new_lru, err = lrucache.new(max_lru_history)
	if not new_lru then
		self.logger:log(ERR, "failed to resize metrics LRU to " .. max_lru_history .. " slots : " .. err)
		return self:ret(true, "kept default LRU size")
	end
	lru = new_lru
	return self:ret(true, "metrics LRU sized to " .. max_lru_history .. " slots")
end

-- Call Redis with one automatic reconnect attempt on connection error.
-- Must be called after self.clusterstore:connect() has succeeded.
-- Acts as a circuit-breaker: once self.redis_ok is false, all calls
-- are short-circuited for the rest of the timer cycle.
-- A desynced reply stream gets the same one reconnect. It is not a socket condition by name,
-- but the socket is just as unusable: clusterstore:call has already condemned it, and every
-- later call in the cycle would read off the same poisoned stream. Without this a buffered
-- report replay that hit a desync failed the whole replay and left the batch unsynced until
-- the next tick reconnected. One retry, then fail loud -- a desync that survives a fresh
-- connection is not a stale socket.
function metrics:redis_call(method, ...)
	if self.redis_ok == false then
		return false, "Redis unavailable for this cycle"
	end
	local res, call_err = self.clusterstore:call(method, ...)
	if not res and call_err and is_oom_error(call_err) then
		self.redis_ok = false
		return false, call_err -- no reconnect: the connection is healthy under OOM
	end
	if not res and call_err and (is_connection_error(call_err) or is_protocol_error(call_err)) then
		self.clusterstore:close()
		local ok, reconnect_err = self.clusterstore:connect()
		if not ok then
			self:log_throttled(
				ERR,
				"redis_reconnect",
				"Can't reconnect to Redis: " .. (reconnect_err or "unknown error")
			)
			self.redis_ok = false
			return false, call_err
		end
		local res2, err2 = self.clusterstore:call(method, ...)
		if not res2 and err2 then
			self.redis_ok = false
		end
		return res2, err2
	end
	return res, call_err
end

local function sync_ban_evidence(self, ban_id, payload, ttl)
	local key = request_redis_key(self, ":ban_evidence:" .. ban_id)
	if ttl > 0 then
		return self:redis_call("set", key, payload, "NX", "EX", math.ceil(ttl))
	end
	return self:redis_call("set", key, payload, "NX")
end

function metrics:store_ban_evidence(events, summary)
	summary.ban_id = "http:" .. utils.rand(32)
	summary.event_count = #events
	local ttl = parse_duration(self.variables["METRICS_REDIS_TTL"], "s") or 2592000
	local ban_time = tonumber(summary.ban_time) or 0
	ttl = ttl > 0 and ban_time > 0 and ttl + ban_time or 0
	summary.evidence_expires_at = ttl > 0 and time() + ttl or 0
	local evidence = { events = events }
	for key, value in pairs(summary) do
		evidence[key] = value
	end
	local payload = encode(evidence)
	local stored, err =
		self.metrics_datastore:set_with_retries("ban_evidence:" .. summary.ban_id .. ":data", payload, ttl)
	if not stored then
		self:log_throttled(ERR, "ban_evidence_local", "Can't save ban evidence locally: " .. tostring(err))
	end
	if self.use_redis then
		self.redis_ok, err = self.clusterstore:connect()
		local ok = self.redis_ok
		if ok then
			ok, err = sync_ban_evidence(self, summary.ban_id, payload, ttl)
		end
		self.clusterstore:close()
		if not ok then
			self:log_throttled(ERR, "ban_evidence_redis", "Can't save ban evidence in Redis: " .. tostring(err))
			if stored then
				local queued, queue_err = self.metrics_datastore.dict:lpush(BAN_EVIDENCE_PENDING, summary.ban_id)
				if not queued then
					self:log_throttled(
						ERR,
						"ban_evidence_pending",
						"Can't queue ban evidence recovery: " .. tostring(queue_err)
					)
				end
			end
		end
	end
	return summary
end

function metrics:recover_ban_evidence()
	for _ = 1, BAN_EVIDENCE_RECOVERY_BATCH do
		local ban_id = self.metrics_datastore.dict:rpop(BAN_EVIDENCE_PENDING)
		if not ban_id then
			break
		end
		local key = "ban_evidence:" .. ban_id .. ":data"
		local payload = self.metrics_datastore:get(key)
		if payload then
			local ok, ttl = self.metrics_datastore:ttl(key)
			local err
			if ok then
				ok, err = sync_ban_evidence(self, ban_id, payload, ttl)
			end
			if not ok then
				self:log_throttled(ERR, "ban_evidence_recovery", "Can't recover ban evidence: " .. tostring(err or ttl))
				local queued, queue_err = self.metrics_datastore.dict:rpush(BAN_EVIDENCE_PENDING, ban_id)
				if not queued then
					self:log_throttled(
						ERR,
						"ban_evidence_pending",
						"Can't requeue ban evidence: " .. tostring(queue_err)
					)
				end
				break
			end
		end
	end
end

function metrics:api_ban_evidence(ban_id)
	if #ban_id ~= 37 or not ban_id:match("^http:[A-Za-z0-9]+$") then
		return self:ret(true, "invalid ban ID", HTTP_BAD_REQUEST)
	end
	local payload = self.metrics_datastore:get("ban_evidence:" .. ban_id .. ":data")
	if not payload and self.use_redis then
		self.redis_ok = self.clusterstore:connect()
		if self.redis_ok then
			payload = self:redis_call("get", request_redis_key(self, ":ban_evidence:" .. ban_id))
		end
		self.clusterstore:close()
	end
	if payload and payload ~= null then
		local ok, evidence = pcall(decode, payload)
		if ok and type(evidence) == "table" and evidence.ban_id == ban_id and type(evidence.events) == "table" then
			return self:ret(true, evidence, HTTP_OK)
		end
	end
	return self:ret(true, { ban_id = ban_id, evidence_missing = true }, HTTP_OK)
end

-- Writing the stream buffer through to its SHM is the only thing that makes a report survive
-- the worker that produced it: a reload disables the recurrent timer (premature) instead of
-- letting it flush, so anything still Lua-local at that moment dies with the worker. Called
-- from log() as well as from timer(), hence its position above both.
local function persist_stream_reports(self)
	local key = stream_requests_key()
	-- Concatenated without de-duplicating by id, and safe only because keep_for_next_tick() puts the
	-- batch back into the buffer and clears the slot in one block with no yield in between: a report
	-- is in exactly one of the two at any moment this can run. Move that clear below a yield and this
	-- key silently doubles every report in it.
	local queue = stream_requests
	if inflight_stream_requests then
		queue = {}
		for _, request in ipairs(inflight_stream_requests) do
			queue[#queue + 1] = request
		end
		for _, request in ipairs(stream_requests) do
			queue[#queue + 1] = request
		end
	end
	local encoded, reports = pcall(encode, queue)
	if not encoded then
		return false, reports, key
	end
	local previous_key = stream_snapshot_key
	if subsystem == "stream" then
		-- A published snapshot is immutable. A sibling may adopt/delete it while we log
		-- another session; publishing under a fresh key keeps that session out of its claim.
		stream_snapshot_nonce = stream_snapshot_nonce or utils.rand(32)
		stream_snapshot_sequence = stream_snapshot_sequence + 1
		key = key .. "_" .. stream_snapshot_nonce .. "_" .. tostring(stream_snapshot_sequence)
	end
	local ok, err = self.stream_reports_datastore:set(key, reports)
	if ok then
		if subsystem == "stream" then
			stream_snapshot_key = key
			self.stream_reports_datastore:delete(stream_requests_key())
			if previous_key then
				self.stream_reports_datastore:delete(previous_key)
			end
		end
		self.metrics_datastore:delete(stream_requests_key())
	end
	return ok, err, key
end

-- Budget for the log-time write-through below. The whole bounded queue is re-encoded on every
-- call, so a saturated buffer turns each newly blocked session into ~METRICS_MAX_BLOCKED_REQUESTS
-- serializations plus a zone-wide locked SHM write -- on a path a spoofed UDP datagram can reach.
-- A ration per short window keeps the case this exists for exact (a burst of blocked sessions,
-- then a reload) and puts a ceiling on the rest. Read the ceiling honestly: a flood does NOT fall
-- back to the 5 s tick, it falls back to BUDGET/WINDOW = 40 whole-queue re-encodes plus 40
-- safe_set calls per second per worker, with the queue at METRICS_MAX_BLOCKED_REQUESTS. That is
-- survivable -- datastore:set uses safe_set, so a full zone fails this write rather than evicting
-- another worker's queue -- but it is ~200x the tick rate, which is why the budget is small.
-- Why 8 and not the 2 the integration probes need: a real stack blocks sessions on several
-- services at once, and 8 per 200 ms keeps an ordinary burst durable across a 4-worker instance
-- without moving the flood ceiling into a range that matters. Not a plain interval, which would
-- drop the second of two probes landing in the same window.
local STREAM_PERSIST_BUDGET = 8
local STREAM_PERSIST_WINDOW = 0.2
local persist_window_start = 0
local persist_window_writes = 0

local function claim_persist_budget()
	-- ngx.now() is wall clock, not monotonic: an NTP step backwards would otherwise leave the
	-- window open-ended and the ration spent until the clock caught up.
	local now = ngx_now()
	if now < persist_window_start or now - persist_window_start >= STREAM_PERSIST_WINDOW then
		persist_window_start = now
		persist_window_writes = 0
	end
	if persist_window_writes >= STREAM_PERSIST_BUDGET then
		return false
	end
	persist_window_writes = persist_window_writes + 1
	return true
end

-- Adopt every Stream queue left in SHM by a previous generation of workers -- a reload replaces
-- the Lua VM but not the shared dicts -- and merge them, de-duplicated by report id, into this
-- worker's live buffer. Retry while legacy writers are still alive or a claim failed.
local function restore_stream_reports(self)
	local restored = {}
	local seen = {}
	local function remember(requests)
		if type(requests) ~= "table" then
			return
		end
		for _, request in ipairs(requests) do
			if type(request) == "table" and type(request.id) == "string" and not seen[request.id] then
				seen[request.id] = true
				table_insert(restored, request)
			end
		end
	end
	local current_key = stream_requests_key()
	local stale_keys = {}
	stream_restore_pending = false
	for _, store in ipairs({ self.metrics_datastore, self.stream_reports_datastore }) do
		for _, key in ipairs(store:keys()) do
			local legacy_pid = key:match("^stream_requests_([0-9]+)$")
			local snapshot = key:match("^stream_requests_[0-9]+_%w+_[0-9]+$")
			local readable = legacy_pid or snapshot
			if subsystem == "stream" and legacy_pid and key ~= current_key then
				-- Old code can still overwrite PID keys during a graceful reload. Only
				-- ESRCH proves that writer is gone; alive/permission errors defer adoption.
				local alive, probe_err = signal.kill(tonumber(legacy_pid), 0)
				if alive or probe_err ~= "No such process" then
					readable = false
					stream_restore_pending = true
				end
			end
			if readable then
				local persisted = store:get(key)
				if persisted then
					local ok, decoded = pcall(decode, persisted)
					if ok and type(decoded) == "table" then
						remember(decoded)
						if subsystem == "stream" and key ~= current_key then
							table_insert(stale_keys, { store = store, key = key })
						end
					end
				end
			end
		end
	end
	remember(stream_requests)
	for index = #stream_requests, 1, -1 do
		stream_requests[index] = nil
	end
	for index, request in ipairs(restored) do
		stream_requests[index] = request
	end
	-- Persist before retiring immutable snapshots: concurrent claimants can duplicate a
	-- batch, but no writer can replace the exact key we retire with a newer batch.
	-- HTTP generations remain owned by api_ingest_stream_reports() and its ingest lock.
	local claimed, claim_err, claim_key = persist_stream_reports(self)
	if not claimed then
		stream_restore_pending = true
		self:log_throttled(ERR, "stream_reports_store", "can't set " .. claim_key .. " : " .. tostring(claim_err))
		return false
	end
	for _, stale in ipairs(stale_keys) do
		stale.store:delete(stale.key)
	end
	return true
end

function metrics:log(bypass_checks)
	-- Don't go further if metrics is not enabled
	if not bypass_checks and self.variables["USE_METRICS"] == "no" then
		return self:ret(true, "metrics are disabled")
	end
	-- Store blocked requests
	local reason, data, security_mode = get_reason(self.ctx)
	if reason then
		-- Geo data is resolved once per request by fill_ctx()
		local country = self.ctx.bw.country or "local"
		local asn_number, asn_org = self.ctx.bw.asn_number, self.ctx.bw.asn_org
		-- ngx.status is HTTP-only; stream carries the session status in $status -- 200 for a
		-- session nginx let through, and for a denied one whatever we passed to ngx.exit(),
		-- which is utils.get_deny_status() = ngx.HTTP_CLOSE (444) in this subsystem. Both are
		-- stored raw and read against `protocol`, which says which vocabulary the number
		-- belongs to. Stream denies used to be pinned to 403 so that the 4xx-or-detect report
		-- filter would keep them -- an HTTP code invented for a session that never had one. The
		-- filter carries a protocol arm now instead, here and in the two query paths below, so
		-- the real session status survives.
		local status
		if subsystem == "http" then
			status = ngx.status
		else
			status = tonumber(ngx.var.status) or 0
		end
		local request = {
			id = self.ctx.bw.request_id,
			date = self.ctx.bw.start_time or time(),
			-- "http" covers https too: this column discriminates request from session, and the
			-- TLS detail is already carried by the baseline's own `scheme`/`ssl_protocol`.
			protocol = subsystem == "http" and "http" or (self.ctx.bw.protocol or "tcp"),
			ip = self.ctx.bw.remote_addr,
			country = country,
			status = status,
			reason = reason,
			server_name = self.ctx.bw.server_name,
			data = data,
			security_mode = security_mode,
			synced = not self.use_redis,
			asn_number = asn_number,
			asn_org = asn_org,
		}
		if subsystem == "http" then
			request.method = self.ctx.bw.request_method
			-- Early request-body parser denials (ModSecurity 9800200/9800203) can redirect to an error
			-- page before the context saves its request method, so read it off the request line.
			if reason == "modsecurity-body" and ngx.var.request then
				request.method = ngx.var.request:match("^(%S+)") or request.method
			end
			request.url = bound(self.ctx.bw.request_uri, MAX_STORED_URL)
			request.user_agent = bound(self.ctx.bw.http_user_agent or "", MAX_STORED_USER_AGENT)
		else
			-- L4 dimensions, every one of them a free log-phase variable. method/url/user_agent
			-- are deliberately left unset: fill_ctx() still synthesizes them because plugins
			-- branch on them in stream, but nothing fabricated is persisted.
			request.listen_port = tonumber(ngx.var.server_port)
			request.client_port = tonumber(ngx.var.remote_port)
			request.bytes_sent = tonumber(ngx.var.bytes_sent)
			request.bytes_received = tonumber(ngx.var.bytes_received)
			request.session_time = tonumber(ngx.var.session_time)
		end
		local requests = subsystem == "stream" and stream_requests or lru:get("requests") or {}

		-- Add to LRU
		table_insert(requests, request)

		-- Remove old requests if needed
		local max_requests = parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS"]) or 1000
		while #requests > max_requests do
			local dropped = table_remove(requests, 1)
			if dropped and not dropped.synced then
				self:log_throttled(
					WARN,
					"buffer_drop",
					"Blocked-request buffer full, dropping unsynced report (Redis down or OOM?)"
				)
			end
		end

		if subsystem ~= "stream" then
			lru:set("requests", requests)
		else
			-- Write through to SHM now rather than waiting for the next timer tick. The tick only
			-- comes every 5 s and refuses to run at all when the worker is exiting, so a reload --
			-- which BunkerWeb performs on every config and job-cache push -- silently dropped every
			-- session blocked since the last tick. Rationed: see claim_persist_budget().
			-- ponytail: whole-buffer re-encode, O(n) per persisted report; one SHM key per report
			-- would make it O(1) and retire the budget, at the cost of a keyspace to reap.
			if claim_persist_budget() then
				local stream_ok, stream_err, stream_key = persist_stream_reports(self)
				if not stream_ok then
					self:log_throttled(
						ERR,
						"stream_reports_store",
						"can't set " .. stream_key .. " : " .. tostring(stream_err)
					)
				end
			end
		end
	end
	-- Count proxy_cache hit/miss for served requests. Distinct axis from the
	-- blocked-request facets above (never touches the `requests` list): reads the
	-- reverseproxy plugin's $upstream_cache_status (also emitted as the
	-- X-Proxy-Cache header) and increments a bounded per-status counter. nil status
	-- (non-cached requests) is skipped. Exposed via GET /metrics/reverseproxy.
	local cache_status = ngx.var.upstream_cache_status
	if cache_status and CACHE_STATUS_VALUES[cache_status] then
		local lru_key = "reverseproxy_counter_cache_status_" .. cache_status
		local counter = lru:get(lru_key)
			or tonumber((self.metrics_datastore:get(lru_key .. "_" .. tostring(worker_id()))))
		lru:set(lru_key, (counter or 0) + 1)
	end
	-- Sampled baseline of NORMAL traffic. The record above only ever exists when a plugin set
	-- a reason, so the table describes exclusively what was blocked and an anomaly model has
	-- no notion of what ordinary traffic looks like. Every field here is already resolved by
	-- fill_ctx or is a free log-phase NGINX variable, so collection costs no new work on the
	-- request path -- the cost is storage, which is why the sample rate defaults to 0.
	--
	-- The client IP is deliberately NOT stored: this is a model of traffic *shape*, not of
	-- who sent it, and recording every ordinary visitor's address is a far larger privacy
	-- commitment than recording the ones that got blocked.
	-- HTTP only: nearly every field below is an HTTP notion ($request_time, $body_bytes_sent,
	-- scheme, content-type...) and none of them exist for a raw L4 session.
	if not reason and subsystem == "http" then
		local rate = self.variables["METRICS_BASELINE_SAMPLE_RATE"]
		local request_id = self.ctx.bw.request_id
		if request_id and should_sample(crc32_short(request_id), rate) then
			local baseline = lru:get("baseline") or {}
			table_insert(baseline, {
				-- Dedup key for the scrape, exactly like the blocked buffer: the job re-reads
				-- the whole buffer every minute, so without it an overlapping scrape would
				-- insert the same request twice. NGINX-generated, carries no client identity.
				id = request_id,
				date = self.ctx.bw.start_time or time(),
				server_name = self.ctx.bw.server_name,
				method = self.ctx.bw.request_method,
				uri = template_uri(self.ctx.bw.uri),
				status = ngx.status,
				request_time = tonumber(ngx.var.request_time),
				request_length = tonumber(ngx.var.request_length),
				body_bytes_sent = tonumber(ngx.var.body_bytes_sent),
				upstream_time = tonumber(ngx.var.upstream_response_time),
				connection_requests = tonumber(ngx.var.connection_requests),
				http_version = self.ctx.bw.http_version,
				scheme = self.ctx.bw.scheme,
				content_type = self.ctx.bw.http_content_type,
				content_length = tonumber(self.ctx.bw.http_content_length),
				ssl_protocol = ngx.var.ssl_protocol,
				ssl_cipher = ngx.var.ssl_cipher,
				country = self.ctx.bw.country,
				asn_number = self.ctx.bw.asn_number,
				ip_version = self.ctx.bw.ip_version,
				user_agent = bound(self.ctx.bw.http_user_agent, MAX_STORED_USER_AGENT),
			})
			-- Drop oldest first, like the blocked buffer. A burst silently biases the sample
			-- rather than growing memory; lowering the rate is the fix, not a bigger cap.
			local max_baseline = parse_count(self.variables["METRICS_MAX_BASELINE_REQUESTS"]) or 1000
			while #baseline > max_baseline do
				table_remove(baseline, 1)
			end
			lru:set("baseline", baseline)
		end
	end
	-- Whole-request duration, taken from NGINX's own accounting rather than measured in Lua:
	-- $request_time costs nothing here, needs no update_time(), and is the single most useful
	-- feature for the anomaly baseline. Unlike the per-plugin timers it is always collected.
	-- HTTP-only: the stream equivalent is $session_time, which measures a different thing
	-- (whole connection lifetime, not request latency) and would skew the aggregate.
	local request_time = tonumber(ngx.var.request_time)
	if request_time then
		lru:set("metrics_timer_request", accumulate_timer(lru:get("metrics_timer_request"), request_time))
	end
	-- Get metrics from plugins
	local all_metrics = self.ctx.bw.metrics
	if all_metrics then
		-- Loop on plugins
		for plugin_id, plugin_metrics in pairs(all_metrics) do
			-- Loop on kinds
			for kind, kind_metrics in pairs(plugin_metrics) do
				-- Increment counters
				if kind == "counters" then
					for metric_key, metric_value in pairs(kind_metrics) do
						local lru_key = plugin_id .. "_counter_" .. metric_key
						local metric_counter = lru:get(lru_key)
							or tonumber((self.metrics_datastore:get(lru_key .. "_" .. tostring(worker_id()))))
						if not metric_counter then
							metric_counter = metric_value
						else
							metric_counter = metric_counter + metric_value
						end
						lru:set(lru_key, metric_counter)
					end
				-- Fold duration samples into a {count, sum, max} aggregate. One slot per
				-- (plugin, phase) instead of one per observation, so the timing axis costs a
				-- bounded number of LRU slots however much traffic flows through it.
				elseif kind == "timers" then
					for metric_key, metric_value in pairs(kind_metrics) do
						local lru_key = plugin_id .. "_timer_" .. metric_key
						lru:set(lru_key, accumulate_timer(lru:get(lru_key), metric_value))
					end
				-- Add table entries
				elseif kind == "tables" then
					local max_lru_history = parse_count(self.variables["MAX_LRU_HISTORY"]) or DEFAULT_MAX_LRU_HISTORY
					for metric_key, metric_value in pairs(kind_metrics) do
						local lru_key = plugin_id .. "_table_" .. metric_key
						local metric_table = lru:get(lru_key) or {}
						-- Cap event history per (plugin, key) — drop oldest first
						while #metric_table >= max_lru_history do
							table_remove(metric_table, 1)
						end
						-- Add value to table
						table_insert(metric_table, metric_value)
						-- Update LRU cache
						lru:set(lru_key, metric_table)
					end
				end
			end
		end
	end
	return self:ret(true, "success")
end

-- Stream counterpart of log(). Same report path : the subsystem-specific bits (status source,
-- baseline sampling, $request_time, $upstream_cache_status) are already branched inside log(),
-- so there is nothing to duplicate here. Blocked TCP/UDP sessions used to reach no persistent
-- store at all -- they only produced an INFO line in the NGINX log.
function metrics:log_stream()
	return self:log()
end

function metrics:log_default()
	local is_needed, err = has_variable("USE_METRICS", "yes")
	if is_needed == nil then
		return self:ret(false, "can't check USE_METRICS variable : " .. err)
	end
	if is_needed then
		return self:log(true)
	end
	return self:ret(true, "metrics not used")
end

-- Stream half of the handover documented on api_ingest_stream_reports(): drain this worker's
-- buffered reports and POST them to the instance's own API over loopback. Runs from the timer
-- phase, never from log_stream -- cosockets are forbidden in the log phase, which is the same
-- reason badbehavior queues its increments instead of banning inline.
--
-- The batch is only dropped once the API has acknowledged it. On failure it stays in memory
-- and the next tick retries, bounded by METRICS_MAX_BLOCKED_REQUESTS like every other buffer
-- here, so an API that is down costs bounded memory rather than an unbounded backlog.
local function push_stream_reports(max_requests)
	local requests = stream_requests
	if not requests or #requests == 0 then
		return true, "no stream reports to push"
	end

	-- Encode before detaching the queue so even an unexpected cjson failure leaves it intact.
	local encoded, payload = pcall(encode, { requests = requests })
	if not encoded then
		return false, "can't encode stream reports : " .. tostring(payload)
	end

	-- Take the batch and hand the buffer a fresh table right away. log_stream() keeps appending
	-- to it while the cosocket below yields --
	-- so anything logged mid-flight would be appended to the very table being sent, then
	-- counted as acknowledged and dropped without ever having been transmitted.
	local batch = requests
	local count = #batch
	stream_requests = {}
	inflight_stream_requests = batch

	local function keep_for_next_tick()
		local pending = stream_requests
		for index = count, 1, -1 do
			table_insert(pending, 1, batch[index])
		end
		-- Same bound as everywhere else here: an API that stays down costs bounded memory.
		while #pending > (max_requests or 1000) do
			table_remove(pending, 1)
		end
		inflight_stream_requests = nil
	end

	local call_ok, res, err = pcall(internal_api.request, "/metrics/stream-reports", {
		method = "POST",
		headers = { ["Content-Type"] = "application/json" },
		body = payload,
	})
	if not call_ok then
		keep_for_next_tick()
		return false, "can't push stream reports to the API : " .. tostring(res)
	end
	if not res then
		keep_for_next_tick()
		return false, "can't push stream reports to the API : " .. tostring(err)
	end
	if res.status ~= HTTP_OK then
		keep_for_next_tick()
		return false, "API refused stream reports with status " .. tostring(res.status)
	end
	local ack_ok, ack = pcall(decode, res.body or "")
	if
		not ack_ok
		or type(ack) ~= "table"
		or ack.status ~= "success"
		or type(ack.msg) ~= "table"
		or tonumber(ack.msg.accepted) ~= count
	then
		keep_for_next_tick()
		return false, "API returned an invalid stream reports acknowledgement"
	end

	inflight_stream_requests = nil
	return true, "pushed " .. count .. " stream reports"
end

local function sync_request_buffer(self, value)
	local index = 1
	while index <= #value do
		local request = value[index]
		if type(request.id) ~= "string" or request.id == "" then
			self:log_throttled(ERR, "sync_request", "Can't sync request without a stable id")
			table_remove(value, index)
		else
			if not request.synced then
				local facets = {}
				for i, field in ipairs(REQUEST_FACET_FIELDS) do
					facets[i] = get_request_facet_value(request, field)
				end
				local ok, err = self:redis_call(
					"eval",
					PUSH_SCRIPT,
					2,
					request_redis_key(self),
					request_redis_key(self, ":ids"),
					encode(request),
					request.id,
					facets[1],
					facets[2],
					facets[3],
					facets[4],
					facets[5],
					facets[6],
					facets[7],
					facets[8]
				)
				if not ok then
					self:log_throttled(ERR, "sync_request", "Can't sync request to Redis: " .. (err or "unknown error"))
					break
				end
				request.synced = true
			end
			index = index + 1
		end
	end
end

-- Newest occurrence wins, including its sync state; keeps the FIFO cap. Appends newer to older.
local function merge_requests(self, older, newer)
	for _, request in ipairs(newer or {}) do
		table_insert(older, request)
	end
	local requests, seen = {}, {}
	local max_requests = parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS"]) or 1000
	for i = #older, 1, -1 do
		if #requests >= max_requests then
			break
		end
		local request = older[i]
		local id = type(request) == "table" and request.id or encode(request)
		if not seen[id] then
			seen[id] = true
			table_insert(requests, request)
		end
	end
	local merged = {}
	for i = #requests, 1, -1 do
		table_insert(merged, requests[i])
	end
	return merged
end

-- Per-process snapshots keep a late exit safe from the replacement worker's next write.
local HANDOFF_PREFIX = "handoff:requests:"
local HANDOFF_TTL = 600

local function adopt_exit_requests(self, wid)
	local marker = HANDOFF_PREFIX .. wid
	self.metrics_datastore:delete(marker)
	local prefix = marker .. ":"
	local requests = lru:get("requests") or {}
	for _, key in ipairs(self.metrics_datastore:keys()) do
		if key:sub(1, #prefix) == prefix then
			local value = self.metrics_datastore:get(key)
			self.metrics_datastore:delete(key)
			local ok, stored = pcall(decode, value or "")
			if ok and type(stored) == "table" then
				requests = merge_requests(self, stored, requests)
			end
		end
	end
	lru:set("requests", requests)
end

-- Share the normal local flush, with all cosocket work disabled during shutdown.
function metrics:flush_on_exit()
	self.flushing_on_exit = true
	local ret = self:timer()
	self.flushing_on_exit = nil
	return ret
end

function metrics:timer()
	local on_exit = self.flushing_on_exit
	-- Check if metrics is used
	local is_needed, err = has_variable("USE_METRICS", "yes")
	if is_needed == nil then
		return self:ret(false, "can't check USE_METRICS variable : " .. err)
	end
	if not is_needed then
		return self:ret(true, "metrics not used")
	end

	local ret = true
	local ret_err = "metrics updated"
	local wid = tostring(worker_id())

	-- Purpose of following code is to populate the LRU cache.
	-- In case of a reload, everything in LRU cache is removed
	-- so we need to copy it from SHM cache if it exists.
	local setup = lru:get("setup")
	if not setup and not on_exit then
		for _, key in ipairs(self.metrics_datastore:keys()) do
			if key:match("_" .. wid .. "$") and key ~= "stream_requests_" .. wid then
				local name = key:gsub("_" .. wid .. "$", "")
				-- log() recovers a counter's SHM baseline on a cache miss. A
				-- request before this first tick has already added new increments.
				local live_counter = name:find("_counter_", 1, true) and lru:get(name)
				local value
				value, err = self.metrics_datastore:get(key)
				if not value and err ~= "not found" then
					ret = false
					ret_err = err
					self.logger:log(ERR, "error while checking " .. key .. " : " .. err)
				end
				if value and not live_counter then
					local ok, decoded = pcall(decode, value)
					if ok then
						value = decoded
					end
					if name == "requests" and type(value) == "table" then
						value = merge_requests(self, value, lru:get(name))
					end
					lru:set(name, value)
				end
			end
		end
		lru:set("setup", true)
	end
	if not on_exit and (not setup or stream_restore_pending) then
		restore_stream_reports(self)
	end

	self.redis_ok = nil
	local ttl = parse_duration(self.variables["METRICS_REDIS_TTL"], "s")
	-- Stays true after the OOM breaker trips redis_ok, so the TTL refresh still runs.
	local redis_connected = false
	if self.use_redis and not on_exit then
		self.redis_ok, err = self.clusterstore:connect()
		if not self.redis_ok then
			self:log_throttled(
				ERR,
				"redis_connect",
				"Can't connect to Redis server: "
					.. (err or "unknown error")
					.. " - requests will be stored in datastore"
			)
		else
			redis_connected = true
			if self.variables["METRICS_SAVE_TO_REDIS"] == "yes" and get_instance_id() then
				refresh_legacy_counters(self, wid, ttl or 0)
				check_synced_keys(self, wid)
			end
			self_heal_request_facets(self)
		end
	end

	if subsystem == "http" and worker_id() == 0 and self.redis_ok then
		self:recover_ban_evidence()
	end

	if not on_exit and self.metrics_datastore:get("handoff:requests:" .. wid) then
		adopt_exit_requests(self, wid)
	end

	-- Loop on all keys, coldest first. get_keys() hands them back hottest first and lru:get()
	-- promotes what it reads, so walking forward reverses the whole queue on every cycle and
	-- the next insertion evicts the hottest key instead of the coldest. Walking backwards
	-- promotes them in the order they already had, leaving it unchanged.
	local lru_keys = lru:get_keys()
	for idx = #lru_keys, 1, -1 do
		local key = lru_keys[idx]
		-- Get LRU data
		local value = lru:get(key)
		-- A worker that exits before its first tick never loaded the stored values: its timers, tables and sample
		-- hold only what it saw itself and must not replace them. Counters already start from the stored total.
		if
			on_exit
			and not setup
			and key ~= "requests"
			and not key:find("_counter_", 1, true)
			and self.metrics_datastore:get(key .. "_" .. wid) ~= nil
		then
			value = nil
		end
		-- get_keys() returns a snapshot and every redis_call below yields, so a
		-- concurrent log() can evict this key from the (full) LRU in between. A miss
		-- must never be written out: tostring(nil) stores the literal string "nil" in
		-- Redis, and a nil datastore value deletes the entry. Skip it and let the next
		-- cycle resync whatever is still live. The forward walk above made this the
		-- common case rather than a rare one: it left every unvisited key the coldest.
		if value ~= nil then
			if self.redis_ok then
				if key == "requests" then
					-- Stream workers only hand reports over. The HTTP worker that installs the
					-- batch is the sole Redis owner, preventing the same report being pushed once
					-- before handover and again after it.
					if subsystem == "http" then
						reclaim_wiped_requests(self, value)
						sync_request_buffer(self, value)
						-- Update LRU cache
						lru:set(key, value)
					end
				-- Timer aggregates are a {count, sum, max} hash. The list sync below iterates
				-- table values with ipairs, so it would DEL the key and push nothing, leaving an
				-- empty Redis key and burning a DEL per timer per tick. They are read from the
				-- shm through GET /metrics/<plugin>, which needs no Redis, so skip them here.
				-- ponytail: no cross-instance timer aggregation. Sync them as a Redis hash if a
				-- consumer ever needs it.
				elseif key == "baseline" or key:match("_timer_") then -- luacheck: ignore 542
				elseif key ~= "setup" and self.variables["METRICS_SAVE_TO_REDIS"] == "yes" then
					local redis_key = metric_redis_key(key, wid)
					local ok
					if redis_key then
						if type(value) == "table" then
							ok, err = sync_table(self, key, redis_key, value)
						elseif type(value) == "number" then
							ok, err = sync_counter(self, key, redis_key, value, wid)
						else
							ok, err = self:redis_call("set", redis_key, tostring(value))
						end
					else
						ok, err = false, "instance hostname unavailable; keeping metrics local"
					end
					if not ok then
						self:log_throttled(
							ERR,
							"sync_metric",
							"Can't sync metric " .. key .. ": " .. (err or "unknown error")
						)
					end
				end
			end
			if on_exit and key == "requests" then
				local snapshot = HANDOFF_PREFIX .. wid .. ":" .. tostring(worker_pid())
				local ok, snapshot_err =
					self.metrics_datastore:set_with_retries(snapshot, encode(value), HANDOFF_TTL, 1)
				if ok then
					ok, snapshot_err =
						self.metrics_datastore:set_with_retries(HANDOFF_PREFIX .. wid, "1", HANDOFF_TTL, 1)
				end
				if not ok then
					ret, ret_err = false, snapshot_err
					self:log_throttled(ERR, "exit_snapshot", "can't save exit reports : " .. tostring(snapshot_err))
				end
				local decoded, stored = pcall(decode, self.metrics_datastore:get(key .. "_" .. wid) or "")
				value = merge_requests(self, decoded and type(stored) == "table" and stored or {}, value)
			end
			if type(value) == "table" then
				value = encode(value)
			end
			-- Push to dict (with LRU eviction if needed)
			local ok
			local max_retries = tonumber(self.variables["METRICS_MEMORY_MAX_RETRIES"]) or 5
			if key == "baseline" then
				-- Baseline is best-effort model input. safe_set refuses to evict security reports
				-- from the shared dict when the sampled buffer does not fit.
				ok, err = self.metrics_datastore:set(key .. "_" .. wid, value)
			else
				ok, err = self.metrics_datastore:set_with_retries(key .. "_" .. wid, value, nil, max_retries)
			end
			-- Shed the oldest half rather than the whole history: set_with_retries already
			-- force-evicted, so "no memory" means the dict is undersized, and dropping every
			-- stored entry to make one write fit loses far more than needed. The halving is
			-- kept in the LRU, so later cycles start from the reduced size.
			while not ok and err == "no memory" do
				local live = lru:get(key)
				if type(live) ~= "table" or #live < 2 then
					break
				end
				for _ = 1, math.floor(#live / 2) do
					table_remove(live, 1)
				end
				lru:set(key, live)
				self:log_throttled(
					WARN,
					"datastore_shed_" .. key,
					"not enough memory in the metrics datastore, halved LRU key "
						.. key
						.. " to "
						.. #live
						.. " entries : raise METRICS_MEMORY_SIZE"
				)
				-- max_retries, not the 5-arg default: METRICS_MEMORY_MAX_RETRIES is a documented
				-- setting and the shed re-write is the same write, so it must honour it too.
				ok, err = self.metrics_datastore:set_with_retries(key .. "_" .. wid, encode(live), nil, max_retries)
			end
			if not ok then
				-- Nothing left to shed : drop the key so the next cycle starts clean
				if err == "no memory" then
					if on_exit then
						ret, ret_err = false, err
					end
					self:log_throttled(
						WARN,
						"datastore_purge_" .. key,
						"not enough memory in the metrics datastore, purging LRU key " .. key
					)
					lru:delete(key)
				else
					ret = false
					ret_err = err
					self:log_throttled(ERR, "datastore_set", "can't set " .. key .. "_" .. wid .. " : " .. err)
				end
			end
		end
	end

	-- Keep Stream reports outside the capacity-limited metrics LRU, but persist the same
	-- bounded table before handing it to HTTP so a reload cannot lose it.
	if self.redis_ok and subsystem == "http" then
		sync_request_buffer(self, stream_requests)
	end
	local stream_ok, stream_err, stream_key = persist_stream_reports(self)
	if not stream_ok then
		ret = false
		ret_err = stream_err
		self:log_throttled(ERR, "stream_reports_store", "can't set " .. stream_key .. " : " .. tostring(stream_err))
	end

	if self.redis_ok then
		enforce_redis_requests_cap(self)
	end
	if redis_connected and ttl then
		refresh_request_ttls(self, ttl, wid)
	end
	-- Always attempt cleanup when Redis was used, even if connection dropped mid-cycle.
	-- clusterstore:close() handles the "client is not instantiated" case gracefully.
	if self.use_redis and not on_exit then
		self.clusterstore:close()
	end

	-- Hand this stream worker's reports over to the HTTP subsystem, which owns the only shm the
	-- scrape job can read. Done after the flush above so the shm copy survives a worker restart.
	if subsystem == "stream" and not on_exit then
		local pushed, push_msg =
			push_stream_reports(parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS"]) or 1000)
		if not pushed then
			self:log_throttled(ERR, "stream_reports_push", push_msg)
		else
			self.logger:log(INFO, push_msg)
		end
		-- push_stream_reports() yields: persist the replacement queue so reports logged while
		-- the POST was in flight survive a reload before the next timer tick.
		stream_ok, stream_err, stream_key = persist_stream_reports(self)
		if not stream_ok then
			ret = false
			ret_err = stream_err
			self:log_throttled(ERR, "stream_reports_store", "can't set " .. stream_key .. " : " .. tostring(stream_err))
		end
	end

	-- Flush any end-of-window recaps for errors that stopped repeating.
	self:flush_log_recaps()

	-- Done
	return self:ret(ret, ret_err)
end

-- Receives the reports a stream worker buffered and installs them in an independent HTTP-side
-- queue. The shared-memory write happens before the 200 response, making an acknowledged batch
-- visible across workers and durable across a reload; the sender can safely replay a lost ACK.
function metrics:api_ingest_stream_reports()
	if self.ctx.bw.remote_addr ~= "unix:" then
		return self:ret(true, "stream reports ingestion is internal only", HTTP_FORBIDDEN)
	end
	ngx.req.read_body()
	local body = ngx.req.get_body_data()
	if not body then
		local body_file = ngx.req.get_body_file()
		if body_file then
			local file, file_err = io.open(body_file, "rb")
			if not file then
				return self:ret(true, "can't read stream reports body : " .. tostring(file_err), HTTP_BAD_REQUEST)
			end
			body, file_err = file:read("*a")
			file:close()
			if not body then
				return self:ret(true, "can't read stream reports body : " .. tostring(file_err), HTTP_BAD_REQUEST)
			end
		end
	end
	if not body then
		return self:ret(true, "no body", HTTP_BAD_REQUEST)
	end
	local ok, decoded = pcall(decode, body)
	if not ok or type(decoded) ~= "table" or type(decoded.requests) ~= "table" then
		return self:ret(true, "malformed stream reports payload", HTTP_BAD_REQUEST)
	end

	-- Validate the complete dense array before touching either LRU or shared memory. The query
	-- path compares status numerically and may sort every report-facing scalar directly.
	-- Carried by every report, whatever its protocol.
	local string_fields = {
		"ip",
		"country",
		"reason",
		"server_name",
		"security_mode",
	}
	-- HTTP-only dimensions. log() stopped fabricating a method/url/user_agent for a session that
	-- never had one, so a stream report simply does not carry them -- and requiring them here
	-- rejected every single one with 400, five seconds apart, for as long as the instance ran.
	-- No stream report ever reached the query path, the UI, or scrape-persist-reports.
	local http_string_fields = { "method", "url", "user_agent" }
	-- The L4 dimensions a stream report carries instead. Optional: an older instance, or a UDP
	-- session NGINX gives no session_time for, may leave any of them unset.
	local stream_number_fields = { "listen_port", "client_port", "bytes_sent", "bytes_received", "session_time" }
	local function is_finite_number(value)
		return type(value) == "number" and value == value and value ~= math.huge and value ~= -math.huge
	end
	local request_count = 0
	local highest_index = 0
	for index, request in pairs(decoded.requests) do
		local valid = not (
			type(index) ~= "number"
			or index < 1
			or index % 1 ~= 0
			or type(request) ~= "table"
			or type(request.id) ~= "string"
			or request.id == ""
			or not is_finite_number(request.date)
			or not is_finite_number(request.status)
			or type(request.synced) ~= "boolean"
			or (request.asn_number ~= nil and not is_finite_number(request.asn_number))
			or (request.asn_org ~= nil and type(request.asn_org) ~= "string")
		)
		-- A record written before `protocol` existed is HTTP, same convention as is_report().
		-- Only read after the type checks above, since `request` is not known to be a table until
		-- then and indexing a number would raise rather than fail the payload.
		local is_http = true
		if valid then
			is_http = request.protocol == nil or request.protocol == "http"
			if request.protocol ~= nil and type(request.protocol) ~= "string" then
				valid = false
			end
		end
		if valid then
			for _, field in ipairs(string_fields) do
				if type(request[field]) ~= "string" then
					valid = false
					break
				end
			end
		end
		if valid and is_http then
			for _, field in ipairs(http_string_fields) do
				if type(request[field]) ~= "string" then
					valid = false
					break
				end
			end
		end
		if valid and not is_http then
			for _, field in ipairs(stream_number_fields) do
				local value = request[field]
				if value ~= nil and not is_finite_number(value) then
					valid = false
					break
				end
			end
		end
		if not valid then
			return self:ret(true, "malformed stream reports payload", HTTP_BAD_REQUEST)
		end
		request_count = request_count + 1
		if index > highest_index then
			highest_index = index
		end
	end
	if request_count ~= highest_index then
		return self:ret(true, "malformed stream reports payload", HTTP_BAD_REQUEST)
	end

	local max_requests = parse_count(self.variables["METRICS_MAX_BLOCKED_REQUESTS"]) or 1000
	if request_count > max_requests then
		return self:ret(true, "stream reports payload exceeds the queue limit", HTTP_BAD_REQUEST)
	end

	-- Serialize the cross-worker scan and install in the dedicated lock zone. Keeping this out
	-- of metrics_datastore lets an existing queue be replaced even when that SHM is otherwise full.
	local lock, lock_err = resty_lock:new("worker_lock", { timeout = 0, exptime = 5 })
	if not lock then
		return self:ret(
			true,
			"can't create stream reports ingest lock : " .. tostring(lock_err),
			HTTP_SERVICE_UNAVAILABLE
		)
	end
	local elapsed
	elapsed, lock_err = lock:lock("metrics_stream_reports_ingest")
	if elapsed == nil then
		return self:ret(true, "stream reports ingest is busy : " .. tostring(lock_err), HTTP_SERVICE_UNAVAILABLE)
	end

	local function install_reports()
		local live_requests = stream_requests
		local requests = {}
		local seen = {}
		local function remember(items, install)
			if type(items) ~= "table" then
				return
			end
			for _, request in ipairs(items) do
				if
					type(request) == "table"
					and type(request.id) == "string"
					and request.id ~= ""
					and not seen[request.id]
				then
					seen[request.id] = true
					if install then
						table_insert(requests, request)
					end
				end
			end
		end

		-- Reports already in the regular HTTP queue are not reinstalled, but every Stream
		-- generation is merged into this PID-scoped queue before stale generations are removed.
		remember(lru:get("requests"), false)
		local current_key = stream_requests_key()
		local stale_keys = {}
		local function scan_store(store)
			for _, key in ipairs(store:keys()) do
				if key:match("^requests_[0-9]+$") or key:match("^stream_requests_[0-9]+$") then
					local persisted = store:get(key)
					if persisted then
						local decoded_ok, items = pcall(decode, persisted)
						if decoded_ok then
							if key:match("^stream_requests_[0-9]+$") then
								remember(items, true)
								local pid = tonumber(key:match("^stream_requests_([0-9]+)$"))
								if key ~= current_key and pid and pid < worker_pid() then
									table_insert(stale_keys, { store = store, key = key })
								end
							else
								remember(items, false)
							end
						end
					end
				end
			end
		end
		scan_store(self.metrics_datastore)
		scan_store(self.stream_reports_datastore)

		-- The API can run before timer() has restored this worker's SHM after a reload.
		remember(live_requests, true)

		while #requests > max_requests do
			table_remove(requests, 1)
		end
		local added = 0
		for _, request in ipairs(decoded.requests) do
			if not seen[request.id] then
				seen[request.id] = true
				request.synced = not self.use_redis
				table_insert(requests, request)
				added = added + 1
			end
		end

		-- The incoming batch is at most max_requests, so trimming removes only older Stream rows.
		while #requests > max_requests do
			table_remove(requests, 1)
		end

		local encoded, encoded_requests = pcall(encode, requests)
		if not encoded then
			return self:ret(
				true,
				"can't encode stream reports : " .. tostring(encoded_requests),
				HTTP_INTERNAL_SERVER_ERROR
			)
		end
		local installed, install_err = self.stream_reports_datastore:set(current_key, encoded_requests)
		if not installed then
			return self:ret(
				true,
				"can't install stream reports : " .. tostring(install_err),
				HTTP_INTERNAL_SERVER_ERROR
			)
		end
		self.metrics_datastore:delete(current_key)
		for _, stale in ipairs(stale_keys) do
			stale.store:delete(stale.key)
		end
		-- A timer may be paused in Redis while holding this table. Update that same reference so
		-- it cannot resume after the ACK and overwrite SHM with the pre-install queue.
		for index = #live_requests, 1, -1 do
			live_requests[index] = nil
		end
		for index, request in ipairs(requests) do
			live_requests[index] = request
		end

		return self:ret(true, { accepted = request_count, installed = added }, HTTP_OK)
	end

	local installed, response = pcall(install_reports)
	local unlocked, unlock_err = lock:unlock()
	if not unlocked then
		return self:ret(
			true,
			"can't release stream reports ingest lock : " .. tostring(unlock_err),
			HTTP_INTERNAL_SERVER_ERROR
		)
	end
	if not installed then
		return self:ret(true, "can't install stream reports : " .. tostring(response), HTTP_INTERNAL_SERVER_ERROR)
	end
	return response
end

local function collect_buffered_requests(metrics_datastore, stream_reports_datastore)
	local requests = {}
	local ids = {}
	local function collect(store)
		if not store then
			return
		end
		for _, key in ipairs(store:keys()) do
			if key:match("^requests_[0-9]+$") or key:match("^stream_requests_[0-9]+$") then
				local data = store:get(key)
				if data then
					local ok, decoded = pcall(decode, data)
					if ok and type(decoded) == "table" then
						for _, request in ipairs(decoded) do
							if
								type(request) == "table"
								and type(request.id) == "string"
								and request.id ~= ""
								and not ids[request.id]
							then
								ids[request.id] = true
								table_insert(requests, request)
							end
						end
					end
				end
			end
		end
	end
	collect(metrics_datastore)
	collect(stream_reports_datastore)
	return requests
end

function metrics:api()
	-- Match request
	if not match(self.ctx.bw.uri, "^/metrics/.+$") then
		return self:ret(false, "success")
	end
	-- Extract filter parameter
	local filter = self.ctx.bw.uri:gsub("^/metrics/", "")

	-- The only write on this plugin's API, and the only one that is not client-facing: the
	-- stream subsystem hands over its buffered reports here. ngx.shared is built per
	-- subsystem, so the stream workers' metrics_datastore_stream is unreachable from this
	-- HTTP server -- without this handover a blocked TCP/UDP session could never reach the
	-- scrape job, whatever the storage backend.
	if self.ctx.bw.request_method == "POST" then
		if filter == "stream-reports" then
			return self:api_ingest_stream_reports()
		end
		return self:ret(false, "success")
	end

	if self.ctx.bw.request_method ~= "GET" then
		return self:ret(false, "success")
	end

	-- Handle special /metrics/requests/query endpoint for optimized queries
	if filter == "requests/query" then
		return self:api_requests_query()
	end
	if filter:sub(1, 16) == "badbehavior/ban/" then
		return self:api_ban_evidence(filter:sub(17))
	end

	-- Timing aggregates are keyed <plugin>_timer_<phase>, so the prefix filter below can only
	-- reach one plugin at a time. An operator wants the whole picture at once, hence a
	-- dedicated endpoint returning them nested by plugin and phase.
	if filter == "timings" then
		return self:api_timings()
	end
	if filter == "requests" then
		return self:ret(
			true,
			{ requests = collect_buffered_requests(self.metrics_datastore, self.stream_reports_datastore) },
			HTTP_OK
		)
	end

	-- Loop on keys
	local metrics_data = {}
	for _, key in ipairs(self.metrics_datastore:keys()) do
		-- Check if key starts with our filter
		if key:match("^" .. filter .. "_") then
			-- Get the value
			local data, err = self.metrics_datastore:get(key)
			if not data then
				return self:ret(true, "error while fetching metric : " .. err, HTTP_INTERNAL_SERVER_ERROR)
			end
			local metric_key = key:gsub("_[0-9]+$", ""):gsub("^" .. filter .. "_", "")
			if metric_key == "" then
				metric_key = filter
			end
			-- Table case
			local ok, decoded = pcall(decode, data)
			if ok then
				data = decoded
			end
			-- Timer aggregates are a {count, sum, max} hash, not an array: the ipairs merge
			-- below iterates nothing on them and would hand back an empty table for every
			-- timing key. Merge them on their own terms instead.
			if key:match("_timer_") and type(data) == "table" then
				metrics_data[metric_key] = merge_timer(metrics_data[metric_key], data)
			elseif type(data) == "table" then
				if not metrics_data[metric_key] then
					metrics_data[metric_key] = {}
				end
				for _, metric_value in ipairs(data) do
					table_insert(metrics_data[metric_key], metric_value)
				end
			else
				-- Counter case
				if not metrics_data[metric_key] then
					metrics_data[metric_key] = 0
				end
				metrics_data[metric_key] = metrics_data[metric_key] + data
			end
		end
	end
	return self:ret(true, metrics_data, HTTP_OK)
end

-- Split a shm timing key into its plugin and phase. Keys are `<plugin>_timer_<phase>_<wid>`
-- and a phase name may itself contain an underscore (`header_filter`), so the worker suffix
-- is anchored to the end rather than split on the last underscore.
local function parse_timer_key(key)
	if type(key) ~= "string" then
		return nil
	end
	return key:match("^(.-)_timer_(.-)_%d+$")
end

function metrics:api_timings()
	-- One entry per (plugin, phase), summed across this instance's workers. Whole-request
	-- duration shows up here too, as plugin "metrics" / phase "request".
	local timings = {}
	for _, key in ipairs(self.metrics_datastore:keys()) do
		local plugin_id, phase = parse_timer_key(key)
		if plugin_id and phase then
			local data = self.metrics_datastore:get(key)
			if data then
				local ok, decoded = pcall(decode, data)
				if ok and type(decoded) == "table" then
					timings[plugin_id] = timings[plugin_id] or {}
					timings[plugin_id][phase] = merge_timer(timings[plugin_id][phase], decoded)
				end
			end
		end
	end
	return self:ret(true, timings, HTTP_OK)
end

function metrics:api_requests_query()
	-- Parse query parameters from request args
	local args = ngx.req.get_uri_args()
	local start_idx = tonumber(tostring(args.start or "0"))
	local length = tonumber(tostring(args.length or "10"))
	local search = unescape_uri(args.search or "")
	local order_column = args.order_column or "date"
	local order_dir = args.order_dir or "desc"
	local count_only = args.count_only == "true"
	if not start_idx or start_idx < 0 or start_idx % 1 ~= 0 then
		return self:ret(true, "invalid page start", ngx.HTTP_BAD_REQUEST)
	end
	if not length or length < -1 or length % 1 ~= 0 then
		return self:ret(true, "invalid page length", ngx.HTTP_BAD_REQUEST)
	end
	if order_dir ~= "asc" and order_dir ~= "desc" then
		return self:ret(true, "invalid sort direction", ngx.HTTP_BAD_REQUEST)
	end

	-- Parse search panes filters (format: field1:value1,value2;field2:value3)
	local search_panes = {}
	-- Split separators before decoding values that may contain commas or semicolons.
	local search_panes_raw = args.search_panes or ""
	if search_panes_raw ~= "" then
		for field_filter in search_panes_raw:gmatch("[^;]+") do
			local field, values = field_filter:match("^([^:]+):(.+)$")
			if field and values then
				search_panes[field] = {}
				for value in values:gmatch("[^,]+") do
					table_insert(search_panes[field], unescape_uri(value))
				end
			end
		end
	end

	-- Collect all requests from all workers
	local all_requests = collect_buffered_requests(self.metrics_datastore, self.stream_reports_datastore)

	-- Filter requests
	local filtered_requests = {}
	for _, request in ipairs(all_requests) do
		-- Filter: HTTP 4xx / detect, or any stream session (see is_report)
		if is_report(request) then
			local matches = true

			-- Apply search filter
			if search ~= "" then
				local search_lower = search:lower()
				matches = false
				for _, value in pairs(request) do
					if type(value) == "string" and value:lower():find(search_lower, 1, true) then
						matches = true
						break
					elseif type(value) == "number" and tostring(value):find(search_lower, 1, true) then
						matches = true
						break
					end
				end
			end

			-- Apply search panes filters
			if matches then
				for field, allowed_values in pairs(search_panes) do
					local field_value = tostring(request[field] or "N/A")
					local field_matches = false
					for _, allowed in ipairs(allowed_values) do
						if field_value == allowed then
							field_matches = true
							break
						end
					end
					if not field_matches then
						matches = false
						break
					end
				end
			end

			if matches then
				table_insert(filtered_requests, request)
			end
		end
	end

	-- If only count is requested, return early
	if count_only then
		return self:ret(true, { total = #all_requests, filtered = #filtered_requests }, HTTP_OK)
	end

	-- Sort filtered requests
	if order_column == "date" then
		table.sort(filtered_requests, function(a, b)
			local a_val = tonumber(a.date) or 0
			local b_val = tonumber(b.date) or 0
			if order_dir == "desc" then
				return a_val > b_val
			else
				return a_val < b_val
			end
		end)
	else
		table.sort(filtered_requests, function(a, b)
			local a_val = a[order_column] or ""
			local b_val = b[order_column] or ""
			if order_dir == "desc" then
				return a_val > b_val
			else
				return a_val < b_val
			end
		end)
	end

	-- Paginate
	local paginated = {}
	local end_idx = start_idx + length
	if length == -1 then
		end_idx = #filtered_requests
	end

	for i = start_idx + 1, math.min(end_idx, #filtered_requests) do
		table_insert(paginated, filtered_requests[i])
	end

	-- Calculate search panes options
	local pane_counts = {}
	local filtered_ids = {}
	for _, req in ipairs(filtered_requests) do
		filtered_ids[req.id] = true
	end

	local pane_fields =
		{ "protocol", "ip", "country", "method", "url", "status", "reason", "server_name", "security_mode" }
	for _, field in ipairs(pane_fields) do
		pane_counts[field] = {}
	end

	for _, request in ipairs(all_requests) do
		if is_report(request) then
			for _, field in ipairs(pane_fields) do
				local value = tostring(request[field] or "N/A")
				if not pane_counts[field][value] then
					pane_counts[field][value] = { total = 0, count = 0 }
				end
				pane_counts[field][value].total = pane_counts[field][value].total + 1
				if filtered_ids[request.id] then
					pane_counts[field][value].count = pane_counts[field][value].count + 1
				end
			end
		end
	end

	return self:ret(true, {
		total = #all_requests,
		filtered = #filtered_requests,
		data = paginated,
		pane_counts = pane_counts,
	}, HTTP_OK)
end

return metrics
