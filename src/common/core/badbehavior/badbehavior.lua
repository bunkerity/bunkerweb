local cjson = require "cjson"
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local rediskeys = require "bunkerweb.rediskeys"
local utils = require "bunkerweb.utils"

local badbehavior = class("badbehavior", plugin)

badbehavior.hot_apply = {}

local ngx = ngx
local var = ngx.var
local subsystem = ngx.config.subsystem
local ERR = ngx.ERR
local WARN = ngx.WARN
local NOTICE = ngx.NOTICE
local worker = ngx.worker
local add_ban = utils.add_ban
local remove_ban = utils.remove_ban
local is_whitelisted = utils.is_whitelisted
local is_ip_whitelisted = utils.is_ip_whitelisted
local is_banned = utils.is_banned
local get_security_mode = utils.get_security_mode
local parse_duration = utils.parse_duration
local get_variable = utils.get_variable
local tostring = tostring
local time = os.time
local date = os.date
local encode = cjson.encode
local decode = cjson.decode

-- Queued increments from older workers use the default evidence limits.
local DEFAULT_REASON_MAX_EVENTS = 100
local DEFAULT_REASON_MAX_STRING_SIZE = 512
-- Decrements enforce the event window. Keep the counter through the next
-- five-second tick plus one second for the inclusive, whole-second deadline.
local COUNTER_TTL_MARGIN = 6

local function normalize_report_limit(value, minimum, maximum, default)
	value = tonumber(value)
	if not value or value ~= value or value < minimum or value > maximum then
		return default
	end
	return math.floor(value)
end

function badbehavior:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "badbehavior", ctx)
end

-- A failure mTLS itself caused: its own denial (the access phase recorded the reason) or the 400 nginx
-- answers for a client certificate that is missing or invalid (495/496), which the mTLS error location
-- marks while nginx still tells that apart from any other 400.
function badbehavior:is_mtls_failure()
	local reason = self.ctx.bw.reason
	if reason == nil or reason == "" then
		reason = var.reason
	end
	return reason == "mtls" or var.mtls_cert_error == "yes"
end

function badbehavior:log()
	-- Check if we are whitelisted
	if is_whitelisted(self.ctx) then
		return self:ret(true, "client is whitelisted")
	end
	-- Fallback to whitelist lists/cache in case the request skipped the whitelist phase
	local wl_ip, wl_info = is_ip_whitelisted(self.ctx.bw.remote_addr, self.ctx.bw.server_name)
	if wl_ip == nil then
		self.logger:log(ERR, "can't check whitelist for IP " .. self.ctx.bw.remote_addr .. " : " .. wl_info)
	elseif wl_ip then
		self.ctx.bw.is_whitelisted = "yes"
		if var then
			var.is_whitelisted = "yes"
		end
		return self:ret(true, "client is whitelisted (ip lookup : " .. wl_info .. ")")
	end
	-- Check if bad behavior is activated
	if self.variables["USE_BAD_BEHAVIOR"] ~= "yes" then
		return self:ret(true, "bad behavior not activated")
	end
	-- Check if we have a bad status code. ngx.status does not exist in the stream subsystem, so
	-- reading it there yielded the literal string "nil" and the gate never matched : bad behavior
	-- counted nothing at all on TCP/UDP. $status is the session status in stream.
	local status = tostring(subsystem == "http" and ngx.status or tonumber(var.status))
	if not (" " .. self.variables["BAD_BEHAVIOR_STATUS_CODES"] .. " "):find(" " .. status .. " ", 1, true) then
		return self:ret(true, "not increasing counter")
	end
	-- MTLS_COUNT_BAD_BEHAVIOR (default no): the mTLS failures above do not count, so a client without a valid
	-- certificate is not banned for that alone. Any other 400 on the same service still counts.
	if self:is_mtls_failure() and get_variable("MTLS_COUNT_BAD_BEHAVIOR", true, self.ctx) ~= "yes" then
		return self:ret(true, "mTLS failure, not counted (MTLS_COUNT_BAD_BEHAVIOR=no)")
	end
	-- Fast path: access phase already flagged this request as banned.
	-- Reliable even when Redis cosockets are unreachable from log_by_lua*.
	if self.ctx.bw.is_banned then
		return self:ret(true, "already banned (ctx)")
	end
	-- Best-effort ban lookup from the log phase (local datastore hit only when
	-- cosockets are disabled; timer phase will re-check authoritatively).
	if is_banned(self.ctx.bw.remote_addr, self.ctx.bw.server_name) then
		return self:ret(true, "already banned")
	end
	-- Get security mode
	local security_mode = get_security_mode(self.ctx)
	-- Get country (resolved once per request by fill_ctx())
	local country = self.ctx.bw.country or "local"
	-- Add incr operation so timer can manage it
	local ban_scope = self.variables["BAD_BEHAVIOR_BAN_SCOPE"]
	-- The default server must propagate bans to every service, regardless of configured scope
	if self.ctx.bw.server_name == "_" then
		ban_scope = "global"
	end
	local ban_time = parse_duration(self.variables["BAD_BEHAVIOR_BAN_TIME"], "s") or 0

	local ok, err = self.datastore.dict:rpush(
		"plugin_badbehavior_incr",
		encode({
			ip = self.ctx.bw.remote_addr,
			request_id = self.use_redis and self.ctx.bw.request_id or nil,
			count_time = parse_duration(self.variables["BAD_BEHAVIOR_COUNT_TIME"], "s"),
			ban_time = ban_time,
			threshold = tonumber(self.variables["BAD_BEHAVIOR_THRESHOLD"]),
			report_max_events = normalize_report_limit(
				self.variables["BAD_BEHAVIOR_REPORT_MAX_EVENTS"],
				1,
				10000,
				DEFAULT_REASON_MAX_EVENTS
			),
			report_max_string_size = normalize_report_limit(
				self.variables["BAD_BEHAVIOR_REPORT_MAX_STRING_SIZE"],
				4,
				65536,
				DEFAULT_REASON_MAX_STRING_SIZE
			),
			use_redis = self.use_redis,
			server_name = self.ctx.bw.server_name,
			security_mode = security_mode,
			country = country,
			timestamp = time(date("!*t")),
			status = status,
			ban_scope = ban_scope,
		})
	)
	if not ok then
		return self:ret(false, "can't add incr operation : " .. err)
	end
	self:set_metric("counters", "status_" .. status, 1)
	local request_uri = self.ctx.bw.request_uri or "-"
	-- The client address and the URI are fields of the event record below, never part of a
	-- metric key : a key built from request data mints one cache slot per attacker, which
	-- evicts every other plugin's metrics under a scan flood. Top IPs and top URLs are
	-- derived from these events instead.
	self:set_metric("tables", "increments", {
		date = self.ctx.bw.start_time,
		id = self.ctx.bw.request_id,
		ip = self.ctx.bw.remote_addr,
		country = country,
		server_name = self.ctx.bw.server_name,
		status = status,
		method = self.ctx.bw.request_method or "-",
		url = request_uri,
		security_mode = security_mode,
		ban_scope = ban_scope,
		ban_time = ban_time,
		threshold = tonumber(self.variables["BAD_BEHAVIOR_THRESHOLD"]) or 0,
		count_time = parse_duration(self.variables["BAD_BEHAVIOR_COUNT_TIME"], "s") or 0,
	})
	return self:ret(true, "success")
end

function badbehavior:log_default()
	return self:log()
end

function badbehavior:log_stream()
	return self:log()
end

local function batch_key(event)
	return event.ban_scope == "service" and event.server_name .. "_" .. event.ip or event.ip
end

local function batch_for(batches, event)
	local key = batch_key(event)
	if not batches[key] then
		batches[key] = { replayed = 0, generation = 0, window = 0 }
	end
	return batches[key]
end

local function select_crossing(self, crossings)
	if not crossings then
		return
	end
	local first, whitelisted, info
	for _, event in ipairs(crossings) do
		local wl_ip, wl_info = is_ip_whitelisted(event.ip, event.server_name)
		if wl_ip == nil then
			self:log_throttled(ERR, "whitelist_check", "can't check whitelist for IP " .. event.ip .. " : " .. wl_info)
		elseif not wl_ip and event.security_mode == "block" then
			return event, wl_ip, wl_info
		elseif not first then
			first, whitelisted, info = event, wl_ip, wl_info
		end
	end
	return first, whitelisted, info
end

local function record_offence(self, batches, incr, deadline)
	local batch = batch_for(batches, incr)
	-- Banned earlier in this run : what is still queued predates the ban and costs no lookup.
	if batch.banned then
		return true
	end

	-- The timer can check Redis for out-of-band bans. A lookup error (nil)
	-- must not prevent the local counter from advancing during an outage.
	if is_banned(incr.ip, incr.server_name) then
		self.logger:log(
			NOTICE,
			"skipped counter increase for already banned IP " .. incr.ip .. " on server " .. incr.server_name
		)
		return true
	end

	local counter, increase_err
	-- Check after the potentially yielding lookup. Expired hits contribute to the replay only.
	if time(date("!*t")) > incr.expires_at then
		batch.replayed = batch.replayed + 1
		if deadline then
			deadline.expired[#deadline.expired + 1] = batch
		end
		-- Both backends mirror the running counter here, including earlier drains.
		local err
		counter, err = self.datastore:get("plugin_badbehavior_count_" .. batch_key(incr))
		if not counter and err ~= "not found" then
			self.logger:log(ERR, "(replay) can't get counts from the datastore : " .. err)
		end
		counter = counter or 0
	else
		batch.window = math.max(batch.window, incr.count_time)
		counter, increase_err, incr.redis_epoch = self:increase(incr.ip, incr, batch.window)
		-- An unstored hit can cross the threshold but must never schedule a decrement.
		if not increase_err then
			-- A first hit starts a new counter even if a previous ban or unban left deadlines queued.
			if counter == 1 then
				batch.generation = batch.generation + 1
			end
			incr.generation = batch.generation
		end
	end

	incr.counter = counter + batch.replayed
	local ban_ok, ban_err = true, nil
	if incr.counter >= incr.threshold then
		-- Keep the first crossing for diagnostics and the first block candidate per service.
		batch.crossings = batch.crossings or {}
		batch.seen = batch.seen or {}
		if #batch.crossings == 0 or (incr.security_mode == "block" and not batch.seen[incr.server_name]) then
			batch.crossings[#batch.crossings + 1] = incr
			batch.seen[incr.server_name] = incr.security_mode == "block"
			-- Ban now, not after the rest of the queue. One attempt per run ; a whitelisted or unreadable
			-- whitelist answer leaves the candidate to select_crossing.
			if not batch.enforced and incr.security_mode == "block" then
				local event, wl_ip = select_crossing(self, { incr })
				if event and not wl_ip then
					batch.enforced = true
					ban_ok, ban_err, batch.banned = self:enforce_ban(incr)
				end
			end
		end
	end
	-- A ban that could not be saved outranks a counter that could not be written.
	if not ban_ok then
		return false, ban_err
	end
	if increase_err then
		return false, "can't increase counter : " .. increase_err
	end
	return true
end

function badbehavior:timer()
	-- Only execute on worker 0
	if worker.id() ~= 0 then
		return self:ret(true, "skipped")
	end

	local ret, ret_err = true, "success"
	self.increments_by_ip = nil
	local timestamp = time(date("!*t"))
	local times, timeline, batches = {}, {}, {}
	local function at(t)
		if not timeline[t] then
			times[#times + 1] = t
			timeline[t] = { increments = {}, decrements = {}, expired = {} }
		end
		return timeline[t]
	end

	local decr_len, decr_len_err = self.datastore:llen("plugin_badbehavior_decr")
	if decr_len == nil then
		return self:ret(false, "can't get decr list length : " .. decr_len_err)
	end
	local incr_len, incr_err = self.datastore:llen("plugin_badbehavior_incr")
	if not incr_len then
		return self:ret(false, "can't get incr list length : " .. incr_err)
	end
	for _ = 1, decr_len do
		local raw, decr_err = self.datastore:lpop("plugin_badbehavior_decr")
		if not raw then
			ret, ret_err = false, "can't get decr list element : " .. decr_err
			break
		end
		local decr = decode(raw)
		-- Every outstanding generation is already in this queue. Once it drains, its number
		-- can safely be reused. A short global hit must not truncate a longer hit's TTL.
		local batch = batch_for(batches, decr)
		batch.generation = math.max(batch.generation, decr.generation or 0)
		batch.window = math.max(batch.window, decr.timestamp - timestamp)
		if decr.timestamp < timestamp then
			local due = at(decr.timestamp).decrements
			due[#due + 1] = decr
		else
			local ok, err = self.datastore.dict:rpush("plugin_badbehavior_decr", raw)
			if not ok then
				ret, ret_err = false, "can't add decr list element : " .. err
			end
		end
	end

	local queued = {}
	for i = 1, incr_len do
		local raw, err = self.datastore:lpop("plugin_badbehavior_incr")
		if not raw then
			ret, ret_err = false, "can't get incr list element : " .. err
			break
		end
		local incr = decode(raw)
		incr.ban_scope = incr.ban_scope or "global"
		incr.timestamp = incr.timestamp or timestamp
		incr.expires_at = incr.timestamp + incr.count_time
		queued[i] = incr
		local starts = at(incr.timestamp).increments
		starts[#starts + 1] = incr
		-- Only deadlines before this drain can split two queued offences.
		if incr.expires_at < timestamp then
			at(incr.expires_at)
		end
	end

	-- Workers can enqueue out of order. Count every hit at a given second
	-- before expiring either stored or replay-only hits at that same second.
	table.sort(times)
	for _, t in ipairs(times) do
		local slot = timeline[t]
		for _, incr in ipairs(slot.increments) do
			local ok, err = record_offence(self, batches, incr, timeline[incr.expires_at])
			if not ok then
				ret, ret_err = false, err
			end
		end
		for _, batch in ipairs(slot.expired) do
			batch.replayed = batch.replayed - 1
		end
		for _, decr in ipairs(slot.decrements) do
			local batch = batches[batch_key(decr)]
			if (decr.generation or 0) == batch.generation then
				local ok, err = self:decrease(decr, batch.window)
				if not ok then
					ret, ret_err = false, "can't decrease counter : " .. err
				end
			end
		end
	end

	-- Keep the shared queue in arrival order, with one deadline per stored hit.
	for _, incr in ipairs(queued) do
		if incr.generation then
			local ok, err = self.datastore.dict:rpush(
				"plugin_badbehavior_decr",
				encode({
					ip = incr.ip,
					generation = incr.generation,
					redis_epoch = incr.redis_epoch,
					count_time = incr.count_time,
					threshold = incr.threshold,
					use_redis = incr.redis_epoch ~= nil,
					timestamp = incr.expires_at,
					server_name = incr.server_name,
					status = incr.status,
					ban_scope = incr.ban_scope,
				})
			)
			if not ok then
				ret, ret_err = false, "can't add decr list element : " .. err
			end
		end
	end

	-- Blocking crossings are banned during the replay. What is left : whitelisted and detect-only ones.
	for _, batch in pairs(batches) do
		local data, wl_ip, wl_info
		if not batch.enforced then
			data, wl_ip, wl_info = select_crossing(self, batch.crossings)
		end
		if data then
			if wl_ip then
				local rm_ok, rm_err = remove_ban(data.ip, data.server_name, data.ban_scope)
				if rm_ok == false and rm_err then
					self.logger:log(ERR, "can't remove ban for whitelisted IP " .. data.ip .. " : " .. rm_err)
				end
				self.logger:log(
					NOTICE,
					string.format(
						"skipped badbehavior ban for whitelisted IP %s on server %s (scope %s, info %s)",
						data.ip,
						data.server_name,
						data.ban_scope,
						wl_info or "ip"
					)
				)
			elseif data.security_mode == "block" then
				-- Only reached when the whitelist lookup failed at the crossing and answers now.
				local ok, err = self:enforce_ban(data)
				if not ok then
					ret, ret_err = false, err
				end
			else
				local detection_msg = (tonumber(data.ban_time) or 0) == 0 and "permanently"
					or "for " .. tostring(data.ban_time) .. "s"
				self.logger:log(
					WARN,
					string.format(
						"detected IP %s ban %s (%s/%s) on server %s with scope %s",
						data.ip,
						detection_msg,
						tostring(data.counter),
						tostring(data.threshold),
						data.server_name,
						data.ban_scope
					)
				)
			end
		end
	end

	-- Flush any end-of-window recaps for errors that stopped repeating.
	self:flush_log_recaps()

	return self:ret(ret, ret_err)
end

-- Place the ban of one crossing. Returns false and the reason when it could not be saved, plus whether a
-- ban took effect anyway (published to Redis).
function badbehavior:enforce_ban(data)
	local ret, ret_err = true, "success"
	local ban_time = tonumber(data.ban_time) or 0
	-- The event ring is a single shared table, so it is fetched and indexed by IP once per timer run :
	-- re-reading and rescanning it for every banned IP would be quadratic in the number of bans, and a
	-- scan flood produces plenty of both.
	if not self.increments_by_ip then
		self.increments_by_ip = {}
		for _, increment in ipairs(self:get_metric("tables", "increments") or {}) do
			local bucket = self.increments_by_ip[increment.ip]
			if not bucket then
				bucket = {}
				self.increments_by_ip[increment.ip] = bucket
			end
			bucket[#bucket + 1] = increment
		end
	end
	-- The ring is shared and bounded, so under a distributed flood an IP can be
	-- banned with none of its own events left in it. Fall back to the counter that
	-- triggered the ban so the report still carries why it happened.
	local reason_data = self.increments_by_ip[data.ip]
	if data.ban_scope == "service" then
		reason_data = {}
		for _, increment in ipairs(self.increments_by_ip[data.ip] or {}) do
			if increment.server_name == data.server_name then
				reason_data[#reason_data + 1] = increment
			end
		end
	end
	if not reason_data or #reason_data == 0 then
		reason_data = {
			{
				date = time(date("!*t")),
				ip = data.ip,
				country = data.country,
				server_name = data.server_name,
				status = data.status,
				security_mode = data.security_mode,
				ban_scope = data.ban_scope,
				ban_time = data.ban_time,
				threshold = data.threshold,
				count_time = data.count_time,
			},
		}
	end
	table.sort(reason_data, function(a, b)
		return (tonumber(a.date) or 0) > (tonumber(b.date) or 0)
	end)
	local bounded_reason_data = {}
	local max_events = normalize_report_limit(data.report_max_events, 1, 10000, DEFAULT_REASON_MAX_EVENTS)
	local max_string_size =
		normalize_report_limit(data.report_max_string_size, 4, 65536, DEFAULT_REASON_MAX_STRING_SIZE)
	for i = 1, math.min(data.threshold, max_events, #reason_data) do
		local event = {}
		for key, value in pairs(reason_data[i]) do
			if (key == "url" or key == "method") and type(value) == "string" and #value > max_string_size then
				local cut = max_string_size - 3
				-- Keep valid UTF-8 intact when appending the truncation marker.
				while cut > 0 and value:byte(cut + 1) >= 0x80 and value:byte(cut + 1) < 0xC0 do
					cut = cut - 1
				end
				value = value:sub(1, cut) .. "..."
			end
			event[key] = value
		end
		event.counter = data.counter
		bounded_reason_data[#bounded_reason_data + 1] = event
	end
	local ban_reason_data = bounded_reason_data
	-- luacheck: push ignore 631
	-- shortcut: stream-origin ban evidence stays inline in each report (capped); move it to shared references if stream bans become frequent or a stream-to-HTTP evidence channel exists
	-- luacheck: pop
	if subsystem == "http" then
		local stored, summary = pcall(function()
			return require("metrics/metrics"):new():store_ban_evidence(bounded_reason_data, {
				counter = data.counter,
				threshold = data.threshold,
				count_time = data.count_time,
				ban_time = ban_time,
				ban_scope = data.ban_scope,
				server_name = data.server_name,
			})
		end)
		if stored then
			ban_reason_data = summary
		else
			-- Keep enforcement and bounded evidence even if the store itself fails unexpectedly.
			self:log_throttled(ERR, "ban_evidence", "Can't store shared ban evidence: " .. tostring(summary))
		end
	end
	local ok, err, published =
		add_ban(data.ip, "bad behavior", ban_time, data.server_name, data.country, data.ban_scope, ban_reason_data)
	if not ok then
		ret = false
		ret_err = "can't save ban : " .. err
	end
	-- The ban is in place, so the counter that produced it is dead weight : log()
	-- returns early on a banned IP and the timer skips it before increase(), so
	-- nothing reads this key again until the ban is lifted -- which is exactly when
	-- issue #3818 says it must be zero. Only for a ban that took effect, locally or in
	-- Redis : deleting after a FAILED ban would reset the attacker's progress every time.
	-- A Redis ban consumes the counter even if the local write failed ; expiry won't clear it.
	if ok or published then
		self:delete_counter(data.ip, data.server_name, data.ban_scope, data.use_redis)
	end
	if ok then
		local ban_duration = ban_time == 0 and "permanently" or "for " .. ban_time .. "s"
		self.logger:log(
			WARN,
			string.format(
				"IP %s is banned %s (%s/%s) on server %s with scope %s",
				data.ip,
				ban_duration,
				tostring(data.counter),
				tostring(data.threshold),
				data.server_name,
				data.ban_scope
			)
		)
	end
	return ret, ret_err, ret or published
end

function badbehavior:increase(ip, incr, window)
	local counter, redis_epoch
	local ttl = window + COUNTER_TTL_MARGIN
	local key_suffix = batch_key(incr)
	local threshold, server_name, status, ban_scope = incr.threshold, incr.server_name, incr.status, incr.ban_scope

	-- Redis case
	if incr.use_redis then
		local redis_counter, err, epoch = self:redis_increase(ip, ttl, server_name, ban_scope, incr.request_id)
		if not redis_counter then
			self:log_throttled(
				ERR,
				"redis_increase",
				"(increase) redis_increase failed, falling back to local : " .. err
			)
		else
			counter, redis_epoch = redis_counter, epoch
		end
	end
	-- Local case
	if not counter then
		local local_counter, err = self.datastore:get("plugin_badbehavior_count_" .. key_suffix)
		if not local_counter and err ~= "not found" then
			self.logger:log(ERR, "(increase) can't get counts from the datastore : " .. err)
		end
		if local_counter == nil then
			local_counter = 0
		end
		counter = local_counter + 1
	end
	-- Store local counter
	local ok, err = self.datastore:set_with_retries("plugin_badbehavior_count_" .. key_suffix, counter, ttl)
	if not ok then
		self.logger:log(ERR, "(increase) can't save counts to the datastore : " .. err)
		-- Redis already counted the hit even if its local mirror failed.
		if redis_epoch == nil then
			return counter, err
		end
	end
	self.logger:log(
		NOTICE,
		"increased counter for IP "
			.. ip
			.. " ("
			.. tostring(counter)
			.. "/"
			.. tostring(threshold)
			.. ") on server "
			.. server_name
			.. " (status "
			.. status
			.. ", scope "
			.. ban_scope
			.. ")"
	)
	return counter, nil, redis_epoch
end

-- Bad Behavior owns this counter, so it deletes it itself, in the VM that holds it. That is the
-- half `utils.remove_ban` structurally cannot do : add_ban forwards a Stream ban to the HTTP zone,
-- so a stream service's counter stays in `datastore_stream`, out of the HTTP-side unban's reach.
-- The two purges are complementary -- remove_ban also covers bans this plugin never placed -- and
-- deleting an absent key is a no-op, so the overlap is free.
function badbehavior:delete_counter(ip, server_name, ban_scope, use_redis)
	local key_suffix = ip
	if ban_scope == "service" then
		key_suffix = server_name .. "_" .. ip
	end
	self.datastore:delete("plugin_badbehavior_count_" .. key_suffix)
	-- Not optional : increase() prefers the Redis counter and overwrites the local one with it, so
	-- clearing the local key alone re-bans on the first request after the unban.
	if use_redis then
		local ok, err = self:redis_delete_counter(ip, server_name, ban_scope)
		if not ok then
			self:log_throttled(
				ERR,
				"redis_delete_counter",
				"(delete_counter) can't delete redis counter : " .. tostring(err)
			)
		end
	end
end

function badbehavior:decrease(decr, window)
	local counter
	local ttl = window + COUNTER_TTL_MARGIN
	local key_suffix = batch_key(decr)
	local ip, threshold, server_name, status, ban_scope =
		decr.ip, decr.threshold, decr.server_name, decr.status, decr.ban_scope

	-- Redis case
	if decr.use_redis then
		local redis_counter, err = self:redis_decrease(ip, ttl, server_name, ban_scope, decr.redis_epoch)
		if not redis_counter then
			self:log_throttled(
				ERR,
				"redis_decrease",
				"(decrease) redis_decrease failed, falling back to local : " .. err
			)
		else
			counter = redis_counter
		end
	end
	-- Local case
	if not counter then
		local local_counter, err = self.datastore:get("plugin_badbehavior_count_" .. key_suffix)
		if not local_counter and err ~= "not found" then
			self.logger:log(ERR, "(decrease) can't get counts from the datastore : " .. err)
		end
		if local_counter == nil or local_counter <= 1 then
			counter = 0
		else
			counter = local_counter - 1
		end
	end
	-- Store local counter
	if counter <= 0 then
		counter = 0
		self.datastore:delete("plugin_badbehavior_count_" .. key_suffix)
	else
		local ok, err = self.datastore:set_with_retries("plugin_badbehavior_count_" .. key_suffix, counter, ttl)
		if not ok then
			self.logger:log(ERR, "(decrease) can't save counts to the datastore : " .. err)
			return false, err
		end
	end
	self.logger:log(
		NOTICE,
		"decreased counter for IP "
			.. ip
			.. " ("
			.. tostring(counter)
			.. "/"
			.. tostring(threshold)
			.. ") on server "
			.. server_name
			.. " (status "
			.. status
			.. ", scope "
			.. (ban_scope or "global")
			.. ")"
	)
	return true, "success"
end

-- Redis is shared by independent timer queues. Give each new counter a token in the
-- same slot, with the same bounded TTL. Only add_ban may publish an enforcement key.
function badbehavior:redis_increase(ip, ttl, server_name, ban_scope, request_id)
	local key = rediskeys.badbehavior(ip, ban_scope == "service" and server_name or nil, rediskeys.cluster_mode())
	local redis_script = [[
		local ttl = math.max(tonumber(ARGV[1]), redis.call("TTL", KEYS[1]))
		local count = redis.call("INCR", KEYS[1])
		redis.call("EXPIRE", KEYS[1], ttl)
		local epoch = redis.call("GET", KEYS[2])
		if count == 1 then
			epoch = ARGV[2]
			redis.call("SET", KEYS[2], epoch, "EX", ttl)
		elseif epoch then
			redis.call("EXPIRE", KEYS[2], ttl)
		end
		return {count, epoch or ""}
	]]
	local ok, err = self.clusterstore:connect()
	if not ok then
		return false, err
	end
	local result, err =
		self.clusterstore:call("eval", redis_script, 2, key, key .. ":epoch", ttl, request_id or utils.rand(16))
	self.clusterstore:close()
	if not result then
		return false, err
	end
	return result[1], nil, result[2]
end

function badbehavior:redis_decrease(ip, ttl, server_name, ban_scope, epoch)
	local key = rediskeys.badbehavior(ip, ban_scope == "service" and server_name or nil, rediskeys.cluster_mode())
	local redis_script = [[
		local current = redis.call("GET", KEYS[2]) or ""
		if current ~= ARGV[2] then
			return tonumber(redis.call("GET", KEYS[1])) or 0
		end
		local count = redis.call("DECR", KEYS[1])
		if count <= 0 then
			redis.call("DEL", KEYS[1], KEYS[2])
		else
			local ttl = math.max(tonumber(ARGV[1]), redis.call("TTL", KEYS[1]))
			redis.call("EXPIRE", KEYS[1], ttl)
			if current ~= "" then redis.call("EXPIRE", KEYS[2], ttl) end
		end
		return count
	]]
	local ok, err = self.clusterstore:connect()
	if not ok then
		return false, err
	end
	local counter, err = self.clusterstore:call("eval", redis_script, 2, key, key .. ":epoch", ttl, epoch or "")
	self.clusterstore:close()
	if not counter then
		return false, err
	end
	return counter
end

function badbehavior:redis_delete_counter(ip, server_name, ban_scope)
	-- Determine key based on ban scope
	local counter_key =
		rediskeys.badbehavior(ip, ban_scope == "service" and server_name or nil, rediskeys.cluster_mode())

	-- Connect to server
	local ok, err = self.clusterstore:connect()
	if not ok then
		return false, err
	end
	-- A plain DEL : unlike the decrease path there is nothing to floor or re-expire here.
	local deleted, del_err = self.clusterstore:call("del", counter_key)
	self.clusterstore:close()
	if not deleted then
		return false, del_err
	end
	return true
end

return badbehavior
