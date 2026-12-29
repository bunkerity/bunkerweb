local cjson = require "cjson"
local class = require "middleclass"
local lrucache = require "resty.lrucache"
local plugin = require "bunkerweb.plugin"
local rediskeys = require "bunkerweb.rediskeys"
local segment_path = require "bunkerweb.segment_path"
local utils = require "bunkerweb.utils"

local limit = class("limit", plugin)

local ngx = ngx
local ERR = ngx.ERR
local WARN = ngx.WARN
local HTTP_TOO_MANY_REQUESTS = ngx.HTTP_TOO_MANY_REQUESTS
local get_phase = ngx.get_phase
local has_variable = utils.has_variable
local get_variable = utils.get_variable
local get_multiple_variables = utils.get_multiple_variables
local is_whitelisted = utils.is_whitelisted
local regex_match = utils.regex_match

-- The URI is client input: in cluster mode a {tag} in it would choose the hash slot.
local function redis_limit_key(key)
	if rediskeys.cluster_mode() then
		return rediskeys.escape(key)
	end
	return key
end
local get_security_mode = utils.get_security_mode
local time = os.time
local date = os.date
local encode = cjson.encode
local decode = cjson.decode

local window_seconds = { s = 1, m = 60, h = 3600, d = 86400 }

-- The local counters are a read, a change and a write on a shared dict, and workers run in parallel:
-- without a lock two workers read the same value and one write is lost, so more requests pass than the
-- rate allows. The lock lives in the cachestore lock zone (not in the datastore, the hottest dict), is
-- per counter key, and is only held across dict calls that never yield. The wait is a ceiling for the
-- rare collision of one client's simultaneous requests: past it the request is counted without the
-- lock, as before, rather than delayed any longer. The expiry only matters if a worker dies holding it.
-- The locked section decodes, prunes and re-encodes the whole timestamp list, which is as long as the rate,
-- so past LOCK_MAX_RATE requests per window it costs more throughput than the race it closes (one hot key
-- across 16 workers lost up to a quarter of it). The race changes verdicts noticeably only at small rates,
-- where the list is short: above the bound the counters stay unlocked.
local LOCK_MAX_RATE = 100
local LOCK_ZONE = ngx.config.subsystem == "stream" and "cachestore_locks_stream" or "cachestore_locks"
local LOCK_WAIT = 0.02
local LOCK_EXPIRY = 1
local resty_lock

local function get_resty_lock()
	if resty_lock == nil then
		local ok, lib = pcall(require, "resty.lock")
		resty_lock = ok and lib or false
	end
	return resty_lock
end

-- At most 4 MiB of timestamp JSON per worker. The shared dict remains authoritative.
local busy_windows = lrucache.new(8)
local MAX_WINDOW_BYTES = 512 * 1024

local function limit_req_timestamps(key, rate_max, delay, raw)
	local now = time(date("!*t"))
	local cached = rate_max > LOCK_MAX_RATE and busy_windows:get(key)
	if cached and cached.raw == raw and now - cached.oldest <= delay then
		if cached.count > rate_max then
			return cached.count, cached.oldest
		end
		-- Append to the same JSON array so other workers and Redis fallback retain the full history.
		return cached.count + 1, math.min(now, cached.oldest), raw:sub(1, -2) .. "," .. now .. "]"
	end

	local updated = false
	local retained = {}
	local oldest = now
	for _, timestamp in ipairs(decode(raw)) do
		if now - timestamp <= delay then
			retained[#retained + 1] = timestamp
			-- A clock adjustment can leave the timestamps out of order.
			oldest = math.min(oldest, timestamp)
		else
			updated = true
		end
	end
	-- Keep the first denied request, then stop appending until the window slides.
	if #retained <= rate_max then
		retained[#retained + 1] = now
		updated = true
	end
	return #retained, oldest, updated and encode(retained) or nil
end

function limit:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "limit", ctx)
	-- Load rules if needed
	if get_phase() ~= "init" and self:is_needed() then
		-- Get all rules from internalstore
		local all_rules, err = self.internalstore:get("plugin_limit_rules", true)
		if not all_rules then
			self.logger:log(ERR, err)
			return
		end
		self.rules = {}
		-- The per-URL rules only apply when the service enables them: the service can be needed for the
		-- global rate alone, and the global defaults must not limit it then
		if self.variables["USE_LIMIT_REQ"] == "yes" then
			-- Extract global rules
			if all_rules.global then
				for k, v in pairs(all_rules.global) do
					self.rules[k] = v
				end
			end
			-- Extract and overwrite if needed server rules
			if all_rules[self.ctx.bw.server_name] then
				for k, v in pairs(all_rules[self.ctx.bw.server_name]) do
					self.rules[k] = v
				end
			end
		end
		-- Get global (aggregate, per-service) rate, if any
		local all_global_rules, err = self.internalstore:get("plugin_limit_global_rules", true)
		if not all_global_rules then
			self.logger:log(ERR, err)
			return
		end
		self.global_rate = all_global_rules.global
		if all_global_rules[self.ctx.bw.server_name] then
			self.global_rate = all_global_rules[self.ctx.bw.server_name]
		end
	end
end

function limit:is_needed()
	-- Loading case
	if self.is_loading then
		return false
	end
	-- Request phases (no default)
	if self.is_request and (self.ctx.bw.server_name ~= "_") then
		return self.variables["USE_LIMIT_REQ"] == "yes" or self.variables["USE_LIMIT_REQ_GLOBAL"] == "yes"
	end
	-- Other cases : at least one service uses it
	local is_needed, err = has_variable("USE_LIMIT_REQ", "yes")
	if is_needed == nil then
		self.logger:log(ngx.ERR, "can't check USE_LIMIT_REQ variable : " .. err)
	end
	if not is_needed then
		local is_needed_global, err_global = has_variable("USE_LIMIT_REQ_GLOBAL", "yes")
		if is_needed_global == nil then
			self.logger:log(ngx.ERR, "can't check USE_LIMIT_REQ_GLOBAL variable : " .. err_global)
		end
		is_needed = is_needed_global
	end
	return is_needed
end

function limit:init()
	-- Check if init is needed
	if not self:is_needed() then
		return self:ret(true, "no service uses limit for requests, skipping init")
	end
	-- Get variables
	local variables, err = get_multiple_variables({
		"USE_LIMIT_REQ",
		"LIMIT_REQ_URL",
		"LIMIT_REQ_RATE",
		"USE_LIMIT_REQ_GLOBAL",
		"LIMIT_REQ_GLOBAL_RATE",
	})
	if variables == nil then
		return self:ret(false, err)
	end
	-- Store URLs and rates
	local data = {}
	local global_data = {}
	local i = 0
	for srv, vars in pairs(variables) do
		if vars["USE_LIMIT_REQ"] == "yes" then
			for var, value in pairs(vars) do
				if regex_match(var, "LIMIT_REQ_URL") then
					local url = value
					local rate = vars[var:gsub("URL", "RATE")]
					if data[srv] == nil then
						data[srv] = {}
					end
					data[srv][url] = rate
					i = i + 1
				end
			end
		end
		if vars["USE_LIMIT_REQ_GLOBAL"] == "yes" then
			global_data[srv] = vars["LIMIT_REQ_GLOBAL_RATE"]
		end
	end
	local ok, err = self.internalstore:set("plugin_limit_rules", data, nil, true)
	if not ok then
		return self:ret(false, err)
	end
	local ok_global, err_global = self.internalstore:set("plugin_limit_global_rules", global_data, nil, true)
	if not ok_global then
		return self:ret(false, err_global)
	end
	return self:ret(true, "successfully loaded " .. tostring(i) .. " limit rules for requests")
end

function limit:access()
	-- Check if we are whitelisted
	if is_whitelisted(self.ctx) then
		return self:ret(true, "client is whitelisted")
	end
	-- Check if access is needed
	if not self:is_needed() then
		return self:ret(true, "limit request not enabled")
	end

	local addr = self.ctx.bw.remote_addr

	-- Check global (aggregate, all clients and URLs) rate first : cheap O(1) circuit-breaker
	if self.global_rate then
		local global_rate_max, global_rate_time = self.global_rate:match("(%d+)r/(.)")
		global_rate_max = tonumber(global_rate_max)
		local limited, err, current_rate = self:limit_req_global(global_rate_max, global_rate_time)
		if limited == nil then
			return self:ret(false, err)
		end
		if limited then
			self:set_metric("counters", "limited_global", 1)
			local security_mode = get_security_mode(self.ctx)
			local msg
			if security_mode == "block" then
				msg = string.format(
					"client IP %s is limited by global rate limit (current rate = %sr/%s and max rate = %s)",
					addr,
					current_rate,
					global_rate_time,
					self.global_rate
				)
			else
				msg = string.format(
					"detected client IP %s would be limited by global rate limit (current rate = %sr/%s and max rate = %s)",
					addr,
					current_rate,
					global_rate_time,
					self.global_rate
				)
			end
			local data = {
				scope = "global",
				current_rate = current_rate,
				rate_time = global_rate_time,
				rate = self.global_rate,
			}
			return self:ret(true, msg, HTTP_TOO_MANY_REQUESTS, nil, data)
		end
	end

	-- Check if URI is limited
	local uri = self.ctx.bw.uri
	local rate = self.rules["/"]
	-- Keep the rule that matched : the counter below is keyed by it rather than by the raw
	-- URI, whose values come from the client and are unbounded.
	local matched_rule = "/"
	for pattern, r in pairs(self.rules) do
		if pattern ~= "/" and regex_match(uri, pattern, nil, "LIMIT_REQ_URL") then
			rate = r
			matched_rule = pattern
			break
		end
	end
	local msg = "no rule for " .. uri
	if rate then
		-- Parse rate and extract the maximum limit and time unit
		local rate_max, rate_time = rate:match("(%d+)r/(.)")
		rate_max = tonumber(rate_max)
		local limited, err, current_rate = self:limit_req(rate_max, rate_time)
		if limited == nil then
			return self:ret(false, err)
		end
		if limited then
			return self:deny_url(uri, matched_rule, rate, rate_time, current_rate)
		end
		msg = string.format(
			"client IP %s is not limited for URL %s (current rate = %sr/%s and max rate = %s)",
			addr,
			uri,
			current_rate,
			rate_time,
			rate
		)
	end

	-- A rule that only matches the path with its "%2F" kept counts on a key of its own : the spellings of such
	-- a path are unlimited, so they share the rule's counter. A rule matching both readings adds nothing.
	local segment = segment_path(self.ctx.bw)
	if segment then
		for pattern, r in pairs(self.rules) do
			if
				pattern ~= "/"
				and regex_match(segment, pattern, nil, "LIMIT_REQ_URL")
				and not regex_match(uri, pattern, nil, "LIMIT_REQ_URL")
			then
				local rate_max, rate_time = r:match("(%d+)r/(.)")
				local key = "plugin_limit_rule_" .. self.ctx.bw.server_name .. addr .. pattern
				local limited, err, current_rate = self:limit_req(tonumber(rate_max), rate_time, key)
				if limited == nil then
					return self:ret(false, err)
				end
				if limited then
					return self:deny_url(uri, pattern, r, rate_time, current_rate)
				end
			end
		end
	end
	return self:ret(true, msg)
end

function limit:deny_url(uri, rule, rate, rate_time, current_rate)
	self:set_metric("counters", "limited_uri_" .. rule, 1)
	local addr = self.ctx.bw.remote_addr
	local msg
	if get_security_mode(self.ctx) == "block" then
		msg = string.format(
			"client IP %s is limited for URL %s (current rate = %sr/%s and max rate = %s)",
			addr,
			uri,
			current_rate,
			rate_time,
			rate
		)
	else
		msg = string.format(
			"detected client IP %s limit for URL %s (current rate = %sr/%s and max rate = %s)",
			addr,
			uri,
			current_rate,
			rate_time,
			rate
		)
	end
	local data = {
		uri = uri,
		current_rate = current_rate,
		rate_time = rate_time,
		rate = rate,
	}
	return self:ret(true, msg, HTTP_TOO_MANY_REQUESTS, nil, data)
end

-- Widget frames and ALTCHA proof submissions stay rate limited even when an asset redirect fetches the page again.
function limit:counter_key()
	local ctx_bw = self.ctx.bw
	local uri = ctx_bw.uri
	local capjs_frame = ngx.var.arg_capjs_frame == "1"
	local altcha_frame = ctx_bw.request_method == "GET" and ngx.var.arg_altcha_frame == "1"
	local post = ctx_bw.request_method == "POST"
	if capjs_frame or altcha_frame or post then
		local provider = get_variable("USE_ANTIBOT", true, self.ctx)
		if (provider == "capjs" or provider == "altcha") and uri == get_variable("ANTIBOT_URI", true, self.ctx) then
			if provider == "altcha" and post then
				uri = uri .. "?altcha_post"
			elseif (provider == "capjs" and capjs_frame) or (provider == "altcha" and altcha_frame) then
				uri = uri .. "?" .. provider .. "_frame=1"
			end
		end
	end
	return "plugin_limit_" .. ctx_bw.server_name .. ctx_bw.remote_addr .. uri
end

-- Run method(self, key, a, b) (it returns a value and a message) while holding the lock of one counter
-- key. The method and its arguments are passed, not a closure, so a request allocates none. The lock is
-- released on every path, an error raised by the method included. When it cannot be taken, it runs unlocked.
function limit:with_counter_lock(key, method, a, b)
	local lock, err
	local lib = get_resty_lock()
	if lib then
		lock, err = lib:new(LOCK_ZONE, { timeout = LOCK_WAIT, exptime = LOCK_EXPIRY })
		if lock then
			local elapsed
			elapsed, err = lock:lock("plugin_limit_lock_" .. key)
			if not elapsed then
				lock = nil
			end
		end
	else
		err = "resty.lock is not available"
	end
	if not lock then
		self:log_throttled(
			WARN,
			"counter_lock",
			"cannot lock the request counter, counting without the lock : " .. tostring(err)
		)
		return method(self, key, a, b)
	end
	local ok, value, msg = pcall(method, self, key, a, b)
	lock:unlock()
	if not ok then
		error(value, 0)
	end
	return value, msg
end

-- key defaults to the counter of the requested path
function limit:limit_req(rate_max, rate_time, key)
	key = key or self:counter_key()
	local count
	if self.use_redis then
		local timestamps, err = self:limit_req_redis(rate_max, rate_time, key)
		if timestamps == nil then
			self.logger:log(ERR, "limit_req_redis failed, falling back to local : " .. err)
		else
			local ok, write_err =
				self.datastore:set_with_retries(key, encode(timestamps), window_seconds[rate_time] or 1)
			if not ok then
				return nil, "can't update timestamps : " .. write_err
			end
			count = #timestamps
		end
	end
	if count == nil then
		local err
		count, err = self:limit_req_local(rate_max, rate_time, key)
		if count == nil then
			return nil, "limit_req_local failed : " .. err
		end
	end
	if count > rate_max then
		return true, "success - limited", count
	end
	return false, "success - not limited", count
end

function limit:limit_req_local(rate_max, rate_time, key)
	key = key or self:counter_key()
	if rate_max > LOCK_MAX_RATE then
		return self:count_local(key, rate_max, rate_time)
	end
	return self:with_counter_lock(key, limit.count_local, rate_max, rate_time)
end

function limit:count_local(key, rate_max, rate_time)
	local raw, err = self.datastore:get(key)
	if not raw and err ~= "not found" then
		return nil, err
	end
	local delay = window_seconds[rate_time] or 0
	local count, oldest, updated = limit_req_timestamps(key, rate_max, delay, raw or "{}")
	if updated then
		local ok, write_err = self.datastore:set_with_retries(key, updated, delay)
		if not ok then
			return nil, write_err
		end
		raw = updated
	end
	if rate_max > LOCK_MAX_RATE and count > LOCK_MAX_RATE and #raw <= MAX_WINDOW_BYTES and raw:sub(-1) == "]" then
		busy_windows:set(key, { raw = raw, count = count, oldest = oldest })
	end
	return count, "success"
end

function limit:limit_req_redis(rate_max, rate_time, key)
	-- Redis atomic script
	local redis_script = [[
		local ret_get = redis.pcall("GET", KEYS[1])
		if type(ret_get) == "table" and ret_get["err"] ~= nil then
			redis.log(redis.LOG_WARNING, "limit GET error : " .. ret_get["err"])
			return ret_get
		end
		local timestamps = {}
		if ret_get then
			timestamps = cjson.decode(ret_get)
		end
		-- Keep only timestamps within the delay
		local updated = false
		local new_timestamps = {}
		local rate_max = tonumber(ARGV[1])
		local rate_time = ARGV[2]
		local current_timestamp = tonumber(ARGV[3])
		local delay = 0
		if rate_time == "s" then
			delay = 1
		elseif rate_time == "m" then
			delay = 60
		elseif rate_time == "h" then
			delay = 3600
		elseif rate_time == "d" then
			delay = 86400
		end
		for i, timestamp in ipairs(timestamps) do
			if current_timestamp - timestamp <= delay then
				table.insert(new_timestamps, timestamp)
			else
				updated = true
			end
		end
		-- Only insert the new timestamp if client is not limited already to avoid infinite insert
		if #new_timestamps <= rate_max then
			table.insert(new_timestamps, current_timestamp)
			updated = true
		end
		-- Save new timestamps if needed
		if updated then
			local ret_set = redis.pcall("SET", KEYS[1], cjson.encode(new_timestamps), "EX", delay)
			if type(ret_set) == "table" and ret_set["err"] ~= nil then
				redis.log(redis.LOG_WARNING, "limit SET error : " .. ret_set["err"])
				return ret_set
			end
		end
		return new_timestamps
	]]
	-- Connect
	local ok, err = self.clusterstore:connect()
	if not ok then
		return nil, err
	end
	-- Execute script
	local timestamps, err =
		self.clusterstore:call("eval", redis_script, 1, redis_limit_key(key), rate_max, rate_time, time(date("!*t")))
	if not timestamps then
		self.clusterstore:close()
		return nil, err
	end
	-- Return timestamps
	self.clusterstore:close()
	return timestamps, "success"
end

-- Global (aggregate, per-service) rate limit : fixed-window counter, not the timestamp
-- log used above. The log is O(n) per request (n = rate_max) which is fine at the
-- existing low per-IP defaults but too costly at the hundreds/thousands of req/s a
-- global cap runs at. A fixed-window counter is O(1) per request.
-- ponytail: fixed window allows ~2x rate right at a window boundary; upgrade to a
-- sliding-window counter if precise smoothing is ever needed.
function limit:limit_req_global(rate_max, rate_time)
	local count = nil
	if self.use_redis then
		local redis_count, err = self:limit_req_global_redis(rate_time)
		if redis_count == nil then
			self.logger:log(ERR, "limit_req_global_redis failed, falling back to local : " .. err)
		else
			count = redis_count
		end
	end
	if count == nil then
		local local_count, err = self:limit_req_global_local(rate_max, rate_time)
		if local_count == nil then
			return nil, "limit_req_global_local failed : " .. err
		end
		count = local_count
	end
	if count > rate_max then
		return true, "success - limited", count
	end
	return false, "success - not limited", count
end

function limit:limit_req_global_local(rate_max, rate_time)
	local delay = window_seconds[rate_time] or 1
	local window = math.floor(time(date("!*t")) / delay)
	local key = "plugin_limit_global_" .. self.ctx.bw.server_name .. "_" .. tostring(window)
	if rate_max > LOCK_MAX_RATE then
		return self:count_global_local(key, delay)
	end
	return self:with_counter_lock(key, limit.count_global_local, delay)
end

function limit:count_global_local(key, delay)
	local value, err = self.datastore:get(key)
	if not value and err ~= "not found" then
		return nil, err
	end
	local count = 1
	if value then
		count = tonumber(value) + 1
	end
	-- luacheck: ignore 421
	local ok, err = self.datastore:set_with_retries(key, tostring(count), delay)
	if not ok then
		return nil, err
	end
	return count, "success"
end

function limit:limit_req_global_redis(rate_time)
	local redis_script = [[
		local delay = tonumber(ARGV[1])
		local count = redis.pcall("INCR", KEYS[1])
		if type(count) == "table" and count["err"] ~= nil then
			redis.log(redis.LOG_WARNING, "limit global INCR error : " .. count["err"])
			return count
		end
		if count == 1 then
			local ret_expire = redis.pcall("EXPIRE", KEYS[1], delay)
			if type(ret_expire) == "table" and ret_expire["err"] ~= nil then
				redis.log(redis.LOG_WARNING, "limit global EXPIRE error : " .. ret_expire["err"])
				return ret_expire
			end
		end
		return count
	]]
	-- Connect
	local ok, err = self.clusterstore:connect()
	if not ok then
		return nil, err
	end
	local delay = window_seconds[rate_time] or 1
	local window = math.floor(time(date("!*t")) / delay)
	local key = redis_limit_key("plugin_limit_global_" .. self.ctx.bw.server_name .. "_" .. tostring(window))
	-- Execute script
	local count, err = self.clusterstore:call("eval", redis_script, 1, key, delay)
	if not count then
		self.clusterstore:close()
		return nil, err
	end
	self.clusterstore:close()
	return count, "success"
end

return limit
