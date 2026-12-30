local cjson = require "cjson"
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local redisendpoints = require "bunkerweb.redisendpoints"
local rediskeys = require "bunkerweb.rediskeys"
local session = require "resty.session"
local utils = require "bunkerweb.utils"

local sessions = class("sessions", plugin)

sessions.hot_apply = {
	reload = {
		-- Identity must be common to all workers. Timeouts are resty.session defaults shared by in-flight requests.
		SESSIONS_SECRET = true,
		SESSIONS_NAME = true,
		SESSIONS_IDLING_TIMEOUT = true,
		SESSIONS_ROLLING_TIMEOUT = true,
		SESSIONS_ABSOLUTE_TIMEOUT = true,
	},
}

local ngx = ngx
local ERR = ngx.ERR
local WARN = ngx.WARN
local NOTICE = ngx.NOTICE
local shared = ngx.shared
local get_variable = utils.get_variable
local parse_duration = utils.parse_duration
local session_init = session.init
local tonumber = tonumber
local encode = cjson.encode

-- Shortest operator-chosen SESSIONS_SECRET that is not warned about
local MIN_SECRET_LENGTH = 16

-- Per worker session config
local sessions_config = {}

-- Random cookie name and secret captured at init, so requests never read them from shared memory
local session_randoms = {}

function sessions:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "sessions", ctx)
	self.randoms = session_randoms
end

function sessions:set()
	if self.is_loading or self.kind ~= "http" then
		return self:ret(true, "set not needed")
	end
	local checks = {
		["IP"] = self.ctx.bw.remote_addr,
		["USER_AGENT"] = self.ctx.bw.http_user_agent or "",
	}
	self.ctx.bw.sessions_checks = {}
	for check, value in pairs(checks) do
		if self.variables["SESSIONS_CHECK_" .. check] == "yes" then
			table.insert(self.ctx.bw.sessions_checks, { check, value })
		end
	end
	session_init(sessions_config)
	return self:ret(true, "success")
end

function sessions:init()
	if self.is_loading or self.kind ~= "http" then
		return self:ret(true, "init not needed")
	end
	-- Only request-time checks and cookie domain can change here. Keep the defaults inherited at fork.
	if ngx.get_phase and ngx.get_phase() ~= "init" then
		return self:ret(true, "session defaults unchanged")
	end
	-- Get redis vars
	local redis_vars = {
		["USE_REDIS"] = "",
		["REDIS_HOST"] = "",
		["REDIS_PORT"] = "",
		["REDIS_DATABASE"] = "",
		["REDIS_SSL"] = "",
		["REDIS_SSL_VERIFY"] = "",
		["REDIS_TIMEOUT"] = "",
		["REDIS_KEEPALIVE_IDLE"] = "",
		["REDIS_KEEPALIVE_POOL"] = "",
		["REDIS_USERNAME"] = "",
		["REDIS_PASSWORD"] = "",
		["REDIS_SENTINEL_HOSTS"] = "",
		["REDIS_SENTINEL_USERNAME"] = "",
		["REDIS_SENTINEL_PASSWORD"] = "",
		["REDIS_SENTINEL_MASTER"] = "",
		["REDIS_CLUSTER_NODES"] = "",
	}
	for k, _ in pairs(redis_vars) do
		local value, err = get_variable(k, false)
		if value == nil then
			return self:ret(false, "can't get " .. k .. " variable : " .. err)
		end
		if value == "" then
			redis_vars[k] = nil
		else
			redis_vars[k] = value
		end
	end
	local config_error = rediskeys.cluster_config_error(
		redis_vars["REDIS_CLUSTER_NODES"],
		redis_vars["REDIS_SENTINEL_HOSTS"],
		redis_vars["REDIS_DATABASE"]
	)
	if config_error then
		self.logger:log(ERR, "invalid redis configuration, sessions use cookie storage : " .. config_error)
		redis_vars["USE_REDIS"] = "no"
	end
	-- Init configuration
	local config = {
		secret = self.variables["SESSIONS_SECRET"],
		cookie_name = self.variables["SESSIONS_NAME"],
		idling_timeout = parse_duration(self.variables["SESSIONS_IDLING_TIMEOUT"], "s"),
		rolling_timeout = parse_duration(self.variables["SESSIONS_ROLLING_TIMEOUT"], "s"),
		absolute_timeout = parse_duration(self.variables["SESSIONS_ABSOLUTE_TIMEOUT"], "s"),
	}
	-- A secret is hashed once and never stretched: a short one can be guessed offline from a captured cookie
	local secret = self.variables["SESSIONS_SECRET"]
	-- Characters, not bytes: every UTF-8 continuation byte (0x80-0xBF) belongs to the character before it
	if secret and secret ~= "random" and #(secret:gsub("[\128-\191]", "")) < MIN_SECRET_LENGTH then
		self.logger:log(
			WARN,
			"SESSIONS_SECRET is shorter than "
				.. MIN_SECRET_LENGTH
				.. " characters, use a long random value or leave it to random"
		)
	end
	-- Reuse the value stored by a previous configuration so the cookie name and secret survive reloads
	local randoms = {}
	for _, item in ipairs({ { "SESSIONS_SECRET", "secret" }, { "SESSIONS_NAME", "cookie_name" } }) do
		local var, key = item[1], item[2]
		if self.variables[var] == "random" then
			local value = self.internalstore:get("storage_sessions_" .. var)
			if not value then
				value = utils.rand(16)
				local ok, err = self.internalstore:set("storage_sessions_" .. var, value)
				if not ok then
					self.logger:log(ERR, "error from internalstore:set : " .. err)
				end
			end
			config[key] = value
			randoms[var] = value
		end
	end
	if redis_vars["USE_REDIS"] ~= "yes" then
		config.storage = "cookie"
	else
		config.storage = "redis"
		config.redis = {
			prefix = "sessions_",
			username = redis_vars["REDIS_USERNAME"],
			password = redis_vars["REDIS_PASSWORD"],
			connect_timeout = parse_duration(redis_vars["REDIS_TIMEOUT"], "ms"),
			send_timeout = parse_duration(redis_vars["REDIS_TIMEOUT"], "ms"),
			read_timeout = parse_duration(redis_vars["REDIS_TIMEOUT"], "ms"),
			keepalive_timeout = parse_duration(redis_vars["REDIS_KEEPALIVE_IDLE"], "ms"),
			pool_size = tonumber(redis_vars["REDIS_KEEPALIVE_POOL"]),
			ssl = redis_vars["REDIS_SSL"] == "yes",
			ssl_verify = redis_vars["REDIS_SSL_VERIFY"] == "yes",
			database = tonumber(redis_vars["REDIS_DATABASE"]),
		}
		if rediskeys.nodes_value(redis_vars["REDIS_CLUSTER_NODES"]) then
			-- lua-resty-session switches to its Redis Cluster backend when nodes is set.
			config.redis.name = "bw"
			config.redis.nodes = rediskeys.parse_nodes(redis_vars["REDIS_CLUSTER_NODES"])
			config.redis.lock_zone = "redis_cluster_locks"
			config.redis.lock_prefix = "bw_sessions_refresh_"
			config.redis.max_redirections = 2
			config.redis.max_connection_attempts = 1
			config.redis.max_connection_timeout = parse_duration(redis_vars["REDIS_TIMEOUT"], "ms")
			config.redis.database = nil
		elseif redis_vars["REDIS_SENTINEL_HOSTS"] ~= nil then
			config.redis.master = redis_vars["REDIS_SENTINEL_MASTER"]
			config.redis.role = "master"
			config.redis.sentinel_username = redis_vars["REDIS_SENTINEL_USERNAME"]
			config.redis.sentinel_password = redis_vars["REDIS_SENTINEL_PASSWORD"]
			config.redis.sentinels = {}
			for sentinel_host in redis_vars["REDIS_SENTINEL_HOSTS"]:gmatch("%S+") do
				local shost, sport = redisendpoints.parse_endpoint(sentinel_host, 26379)
				table.insert(config.redis.sentinels, { host = shost, port = sport })
			end
		else
			config.redis.host = redisendpoints.socket_host(redis_vars["REDIS_HOST"])
			config.redis.port = tonumber(redis_vars["REDIS_PORT"])
		end
	end
	-- Cookie storage is stateless: destroy() only clears the client cookie, so a session stays
	-- valid until it times out. A shm denylist makes destroy authoritative. lua-resty-session
	-- drops the revocation config whenever storage is server-side, so this stays inert while
	-- redis is up and takes over during the redis-down fallback to cookie storage.
	if shared["sessions_revocation"] then
		config.revocation = "shm"
		config.revocation_fail_mode = "open"
		-- Read shared revocations directly so destroy() takes effect across workers immediately.
		config.revocation_cache_ttl = 0
		-- Retry a failed shm lookup directly instead of caching the error on this worker.
		config.revocation_error_cache_ttl = 0
		config.shm = { zone = "sessions_revocation", prefix = "revoked_" }
	else
		self.logger:log(ERR, "lua_shared_dict sessions_revocation is missing, cookie session revocation is disabled")
	end

	local ok_set, err_set = self.internalstore:set("storage_sessions_STORAGE", config.storage)
	if not ok_set then
		self.logger:log(ERR, "error from internalstore:set : " .. err_set)
	end
	ok_set, err_set = self.internalstore:set("storage_sessions_CONFIG", encode(config))
	if not ok_set then
		self.logger:log(ERR, "error from internalstore:set : " .. err_set)
	end
	sessions_config = config
	session_randoms = randoms
	self.randoms = randoms
	session_init(config)
	return self:ret(true, "sessions init successful")
end

function sessions:timer()
	-- No loading and only for http
	if self.is_loading or self.kind ~= "http" then
		return self:ret(true, "timer not needed")
	end

	-- Check if Redis is enabled
	local storage = "cookie"
	local change = false
	local use_redis, _ = get_variable("USE_REDIS", false)
	local prev_storage, prev_err = self.internalstore:get("storage_sessions_STORAGE")
	if prev_storage == nil and prev_err then
		self.logger:log(
			ERR,
			"failed to get previous session storage from internalstore: " .. prev_err .. ", assuming cookie"
		)
		prev_storage = "cookie"
	end
	if use_redis ~= "yes" then
		if prev_storage ~= "cookie" then
			change = true
		end
		local ok_set, err_set = self.internalstore:set("storage_sessions_STORAGE", storage)
		if not ok_set then
			self.logger:log(ERR, "failed to set storage_sessions_STORAGE: " .. err_set)
			return self:ret(false, "redis disabled -> cookie")
		end
		self.internalstore:set("storage_sessions_CHANGE", change)
		return self:ret(true, "timer done (storage = " .. storage .. ")")
	end

	-- Our ret values
	local ret = true
	local ret_err

	-- Check redis connection
	local ok, err = self.clusterstore:connect(true)
	if not ok then
		if prev_storage == "redis" then
			change = true
		end
		ret_err = "redis connect error : " .. err
	else
		-- Send ping
		ok, err = self.clusterstore:call("ping")
		self.clusterstore:close()
		if err or not ok then
			if prev_storage == "redis" then
				change = true
			end
			ret_err = "error while sending ping command to redis server : " .. (err or "ping failed")
		else
			storage = "redis"
			if prev_storage ~= "redis" then
				change = true
			end
		end
	end

	if ret_err == nil then
		ret_err = "timer done (storage = " .. storage .. ")"
	end
	sessions_config.storage = storage

	if storage ~= "redis" then
		self:log_throttled(ERR, "redis_unavailable", "redis not available, falling back to cookie storage")
	else
		-- Added NOTICE log when redis becomes available again
		if prev_storage ~= "redis" then
			self.logger:log(NOTICE, "redis is available again, switching session storage to redis")
		end
	end

	-- Save storage type and change flag
	local ok_set, err_set = self.internalstore:set("storage_sessions_STORAGE", storage)
	if not ok_set then
		ret = false
		ret_err = "failed to set storage_sessions_STORAGE: " .. err_set
		self.logger:log(ERR, "failed to set storage_sessions_STORAGE: " .. err_set)
	end
	self.internalstore:set("storage_sessions_CHANGE", change)

	-- Flush any end-of-window recaps for errors that stopped repeating.
	self:flush_log_recaps()

	return self:ret(ret, ret_err)
end

return sessions
