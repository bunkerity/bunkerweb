local ngx = ngx
local cdatastore = require "bunkerweb.datastore"
local clogger = require "bunkerweb.logger"
local ipaddr = require "bunkerweb.ipaddr"
local mmdb = require "bunkerweb.mmdb"
local rediskeys = require "bunkerweb.rediskeys"

local cjson = require "cjson"
local ipmatcher = require "resty.ipmatcher"
local random = require "resty.random"
local resolver = require "resty.dns.resolver"
local resty_lock = require "resty.lock"
local session = require "resty.session"

local logger = clogger:new("UTILS")

local var = ngx.var
local ERR = ngx.ERR
local INFO = ngx.INFO
local WARN = ngx.WARN
local HTTP_FORBIDDEN = ngx.HTTP_FORBIDDEN
local HTTP_CLOSE = ngx.HTTP_CLOSE or 444
local null = ngx.null
local re_match = ngx.re.match
local get_headers = ngx.req and ngx.req.get_headers
local subsystem = ngx.config.subsystem
local get_phase = ngx.get_phase
local kill = ngx.thread.kill
local ipmatcher_new = ipmatcher.new
local ip_key = ipaddr.key
local parse_ipv4 = ipmatcher.parse_ipv4
local parse_ipv6 = ipmatcher.parse_ipv6
local open = io.open
local encode = cjson.encode
local decode = cjson.decode
local bytes = random.bytes
local char = string.char
local session_start = session.start
local tonumber = tonumber

local shared = ngx.shared
local math_ceil = math.ceil
local math_min = math.min
local math_max = math.max
-- LuaJIT keeps unpack as a global; Lua 5.2+ moved it to table.unpack. The Lua unit-test
-- harness under tests/unit/common runs plain Lua, so accept either. luacheck runs with
-- --std min (5.1), where table.unpack does not exist -- hence the ignore.
local unpack = unpack or table.unpack -- luacheck: ignore 143
local wall_time = ngx.now or os.time

local datastore = cdatastore:new()
local internalstore
local ban_epoch_store
local stream_syncstore

if subsystem == "http" then
	internalstore = cdatastore:new(shared.internalstore)
	ban_epoch_store = cdatastore:new(shared.ban_sync)
else
	internalstore = cdatastore:new(shared.internalstore_stream)
	stream_syncstore = cdatastore:new(shared.ban_sync_stream)
end

-- Failed DNS lookups are remembered here for DNS_FAILURE_CACHE_TIME seconds. The dict is local to the instance and
-- kept apart from the cachestore on purpose: nothing in it is an answer, and it must not travel through Redis.
-- It is nil on an older template : lookups then behave as they did before the failure memory.
local dns_failures = shared[subsystem == "http" and "dns_failures" or "dns_failures_stream"]

local internal_api = subsystem == "stream" and require "bunkerweb.internal_api" or nil
local BAN_EPOCH_KEY = "ban_snapshot_epoch"
local BAN_SNAPSHOT_KEY = "ban_snapshot"
local BAN_SNAPSHOT_LOCK_KEY = "ban_snapshot_mutation"
local BAN_SNAPSHOT_LOCK_OPTIONS = { timeout = 10, exptime = 30 }
local INTERNAL_API_TIMEOUT = 1000

-- Short TTL for locally cached HTTP bans so unbans propagate from Redis.
local BAN_LOCAL_CACHE_TTL = 30

-- A CrowdSec lease is an ordinary ban: reason "crowdsec" plus reason_data.lease. It is a short,
-- renewed block, never a decision of the operator, so any explicit ban ranks before it.
local function is_lease(reason, reason_data)
	return reason == "crowdsec" and type(reason_data) == "table" and reason_data.lease == true
end

-- Precedence of the four places a ban can sit, lowest wins. Shared by is_banned and the
-- ClientHello selector (is_banned_local), so the reason shown and the handshake verdict agree.
local BAN_RANK = { explicit_service = 1, explicit_global = 2, lease_service = 3, lease_global = 4 }

-- Compare-and-delete of one lease key. Twin of the Python replay in sync-bans (job side): keep
-- the two scripts identical, a test pins them.
-- Replies "removed", "absent" or "changed" (the key now holds another lease or an explicit ban).
local REMOVE_LEASE_SCRIPT = [[
	local raw = redis.call("GET", KEYS[1])
	if not raw then
		return "absent"
	end
	local ok, data = pcall(cjson.decode, raw)
	if
		ok
		and type(data) == "table"
		and data.reason == "crowdsec"
		and type(data.reason_data) == "table"
		and data.reason_data.lease_id == ARGV[1]
	then
		redis.call("DEL", KEYS[1])
		return "removed"
	end
	return "changed"
]]

-- Stream reads its own bans from a snapshot, so a Redis fallback hit must not be written
-- back under the bare bans_* name: those entries are the legacy shared-memory ones a live
-- upgrade leaves behind. Keep the fallback cache in its own bounded namespace.
local function local_ban_key(key)
	return subsystem == "stream" and "ban_redis_cache_" .. key or key
end

-- Bad Behavior's per-IP abuse counters, purged by remove_ban along with the ban they produced
-- (issue #3818). The same state is spelled differently in the two stores, so both prefixes have
-- to be known here : handling one shape only fixes the deployments that use that store.
-- Knowing a plugin's key shapes inside utils is coupling in the wrong direction. The conception
-- (Outline 2UuqIAeeha) describes the alternative : a registry each plugin declares its ban-linked
-- state keys in, swept blind by remove_ban.
-- ponytail: hard-coded because Bad Behavior is currently the only plugin with an accumulated
-- abuse counter; move both prefixes to a plugin-declared registry as soon as a second one appears.
--
-- Known limitation, HTTP only : this purge cannot reach a Stream service's counter, so for a
-- stream service running without Redis issue #3818 is NOT fixed. Bad Behavior declares
-- `"stream": "yes"` and its timer runs in the Stream VM too (see init-stream-lua.conf), keeping
-- its own plugin_badbehavior_count_* in the `datastore_stream` zone -- while add_ban/remove_ban
-- forward Stream -> HTTP over the internal API, so the ban itself lives in the HTTP zone. The two
-- lua_shared_dict namespaces are not addressable from one VM and the only channel runs one way,
-- so an HTTP-side unban deletes the ban and cannot touch that counter. With Redis it self-heals :
-- badbehavior:increase() prefers the Redis counter and overwrites the local one with it on the
-- next hit. Closing it for the no-Redis case needs an HTTP -> Stream channel, or the counter
-- deleted by its owner (badbehavior.lua) at ban time instead of here.
local BADBEHAVIOR_LOCAL_COUNTER_PREFIX = "plugin_badbehavior_count_"

local utils = {}

utils.parse_duration = require("bunkerweb.duration").parse_duration
utils.REMOVE_LEASE_SCRIPT = REMOVE_LEASE_SCRIPT

local function ensure_ban_epoch()
	if not ban_epoch_store then
		return false, "ban epoch is only available in the HTTP subsystem"
	end
	local ok, err = ban_epoch_store.dict:safe_add(BAN_EPOCH_KEY, 0)
	if not ok and err ~= "exists" then
		return false, "can't initialize ban snapshot epoch without eviction : " .. tostring(err)
	end
	return true
end

local function get_ban_epoch()
	local ok, err = ensure_ban_epoch()
	if not ok then
		return nil, err
	end
	local epoch
	epoch, err = ban_epoch_store:get(BAN_EPOCH_KEY)
	if epoch == nil then
		return nil, "can't read ban snapshot epoch : " .. tostring(err)
	end
	epoch = tonumber(epoch)
	if not epoch or epoch < 0 or epoch % 1 ~= 0 then
		return nil, "invalid ban snapshot epoch"
	end
	return epoch
end

local function advance_ban_epoch()
	local ok, err = ensure_ban_epoch()
	if not ok then
		return nil, err
	end
	local epoch
	epoch, err = ban_epoch_store.dict:incr(BAN_EPOCH_KEY, 1)
	if not epoch then
		return nil, "can't advance ban snapshot epoch : " .. tostring(err)
	end
	return epoch
end

local function with_ban_snapshot_lock(callback)
	if subsystem ~= "http" then
		return false, "ban snapshot lock is only available in the HTTP subsystem"
	end
	local lock, err = resty_lock:new("cachestore_locks", BAN_SNAPSHOT_LOCK_OPTIONS)
	if not lock then
		return false, "can't create ban snapshot lock : " .. tostring(err)
	end
	local elapsed
	elapsed, err = lock:lock(BAN_SNAPSHOT_LOCK_KEY)
	if elapsed == nil then
		return false, "can't acquire ban snapshot lock : " .. tostring(err)
	end

	local call_ok, result, result_err = pcall(callback)
	local unlock_ok, unlock_err = lock:unlock()
	if not call_ok then
		error(result, 0)
	end
	if not unlock_ok then
		return false, "can't release ban snapshot lock : " .. tostring(unlock_err)
	end
	return result, result_err
end

utils.get_ban_epoch = get_ban_epoch
utils.next_ban_snapshot_epoch = advance_ban_epoch
utils.with_ban_snapshot_lock = with_ban_snapshot_lock

local stream_snapshot_raw
local stream_snapshot
local EMPTY_STREAM_SNAPSHOT = { generation_epoch = 0, bans = {} }

local function get_stream_snapshot()
	local raw, err = stream_syncstore:get(BAN_SNAPSHOT_KEY)
	if not raw then
		if err == "not found" then
			return EMPTY_STREAM_SNAPSHOT
		end
		return nil, "can't read Stream ban snapshot : " .. tostring(err)
	end
	if raw == stream_snapshot_raw then
		return stream_snapshot
	end
	local ok, decoded = pcall(decode, raw)
	if
		not ok
		or type(decoded) ~= "table"
		or type(decoded.bans) ~= "table"
		or type(decoded.generation_epoch) ~= "number"
	then
		return nil, "invalid Stream ban snapshot"
	end
	stream_snapshot_raw = raw
	stream_snapshot = decoded
	return decoded
end

local function forward_stream_ban(path, payload)
	payload.not_after = wall_time() + (INTERNAL_API_TIMEOUT / 1000)
	local encoded_ok, body = pcall(encode, payload)
	if not encoded_ok then
		local err = "can't encode Stream ban mutation : " .. tostring(body)
		logger:log(ERR, err .. " (not queued for retry)")
		return false, err
	end

	local call_ok, response, request_err = pcall(internal_api.request, path, {
		method = "POST",
		timeout = INTERNAL_API_TIMEOUT,
		headers = { ["Content-Type"] = "application/json" },
		body = body,
	})
	if not call_ok then
		request_err = "internal API request raised : " .. tostring(response)
		response = nil
	end
	if not response then
		local err = request_err or "internal API request failed"
		logger:log(ERR, err .. " (Stream ban mutation not queued for retry)")
		return false, err
	end
	if response.status ~= 200 then
		local err = "internal API returned HTTP " .. tostring(response.status)
		logger:log(ERR, err .. " (Stream ban mutation not queued for retry)")
		return false, err
	end
	return true, "success"
end

math.randomseed(os.time())

utils.get_variable = function(variable, site_search, ctx)
	-- Default site search to true
	if site_search == nil then
		site_search = true
	end
	-- Get global value
	local variables, err = internalstore:get("variables", true, variable)
	if not variables then
		return nil, "can't access variables from internalstore : " .. err
	end
	local value = variables["global"][variable]
	-- Site search case
	if site_search and variables["global"]["MULTISITE"] == "yes" then
		local server_name
		if ctx and ctx.bw then
			server_name = ctx.bw.server_name
		else
			server_name = var.server_name
		end
		-- Keep the global value when the service has no entry of its own, otherwise a
		-- partially populated per-service table hides settings that do exist globally.
		if variables[server_name] and variables[server_name][variable] ~= nil then
			value = variables[server_name][variable]
		end
	end
	if value == nil then
		return nil, "not found"
	end
	return value, "success"
end

-- Ordered port list a `multiple` port setting resolves to inside one variables table:
-- BASE, BASE_1, BASE_2 ... with empty values dropped. An empty value is a port the operator
-- deliberately disabled -- `HTTP_PORT=""` is the documented way to stop listening
-- (settings.json:23) -- and it is also how a service shortens an inherited list, since a merge can
-- overwrite a key but never remove one. A key a service did NOT declare is not empty here, it is
-- absent: `Templator._inherited_port_keys` leaves it out of variables.env entirely, so this table
-- carries the list the service's server block actually listens on.
-- pairs() has no order, so the suffixes are sorted rather than walked: they need not be
-- contiguous, and stopping at the first gap would silently truncate the list.
local function port_list(variables_table, base_setting)
	local ports = {}
	if not variables_table then
		return ports
	end
	local escaped = base_setting:gsub("([^%w])", "%%%1")
	local indexed = {}
	for key, value in pairs(variables_table) do
		if key == base_setting then
			indexed[#indexed + 1] = { 0, value }
		else
			local suffix = key:match("^" .. escaped .. "_(%d+)$")
			if suffix then
				indexed[#indexed + 1] = { tonumber(suffix), value }
			end
		end
	end
	table.sort(indexed, function(a, b)
		return a[1] < b[1]
	end)
	for _, entry in ipairs(indexed) do
		if entry[2] ~= "" then
			ports[#ports + 1] = entry[2]
		end
	end
	return ports
end

-- The port an absolute URL built for `server_name` must carry, or nil to carry none.
--
-- nil means "this service still listens where the fleet does", and every caller then behaves
-- exactly as it did before per-service ports existed. That is the whole point: the rendered port
-- is NOT the published port -- the product's own compose publishes 80:8080 and 443:8443
-- (misc/integrations/docker.yml:16-18) -- so emitting a service's own 8443 into a redirect would
-- break every default install. A list that DIFFERS from the global one is the only reliable sign
-- that an operator moved this service on purpose, and with no NAT modelling in scope the rendered
-- port is then the reachable one.
--
-- Costs one worker-LRU lookup (internalstore:get(..., true) is an in-process table read), whatever
-- the length of the list.
utils.listen_port_override = function(base_setting, server_name)
	local variables, err = internalstore:get("variables", true, base_setting)
	if not variables then
		return nil, "can't access variables from internalstore : " .. err
	end
	-- `variables.global and`, same guard as internal_api.lua:20: init_by_lua can leave a partial
	-- table behind (a truncated variables.env keeps the previous LRU data, api.lua:225), and
	-- indexing a nil `global` here would raise inside the access phase rather than degrade.
	if not variables.global or variables.global["MULTISITE"] ~= "yes" then
		return nil, "not multisite"
	end
	if not server_name or not variables[server_name] then
		return nil, "unknown service " .. tostring(server_name)
	end
	local service_ports = port_list(variables[server_name], base_setting)
	local global_ports = port_list(variables["global"], base_setting)
	if #service_ports == #global_ports then
		local identical = true
		for index = 1, #service_ports do
			if service_ports[index] ~= global_ports[index] then
				identical = false
				break
			end
		end
		if identical then
			return nil, "same list as the global one"
		end
	end
	if #service_ports == 0 then
		return nil, "no listener of its own"
	end
	return service_ports[1], "success"
end

-- `host` without its port, so a port of our own can replace it. An IPv6 literal keeps its
-- brackets and its inner colons: only a trailing ":<digits>" outside them is a port.
utils.host_without_port = function(host)
	local bracketed = host:match("^(%[.-%])")
	if bracketed then
		return bracketed
	end
	return (host:gsub(":%d+$", ""))
end

-- Absolute-URL authority for `server_name`, given the host the client used and which port
-- setting applies. Returns `host` untouched whenever the service did not move.
utils.public_authority = function(host, base_setting, server_name)
	local port = utils.listen_port_override(base_setting, server_name)
	if not port then
		return host
	end
	return utils.host_without_port(host) .. ":" .. port
end

utils.has_variable = function(variable, value)
	-- Get global variable
	local variables, err = internalstore:get("variables", true, variable)
	if not variables then
		return nil, "can't access variables " .. variable .. " from internalstore : " .. err
	end
	-- Multisite case
	local multisite = variables["global"]["MULTISITE"] == "yes"
	if multisite then
		local servers = variables["global"]["SERVER_NAME"]
		local global_value = variables["global"][variable]
		-- Check each server
		for server in servers:gmatch("%S+") do
			-- Same effective-value rule as get_variable: a service inherits the global value for
			-- every key its own table does not carry, otherwise a partially populated service
			-- hides a setting that is enabled globally and every hook gated on this returns false.
			local server_value = variables[server][variable]
			if server_value == nil then
				server_value = global_value
			end
			if server_value == value then
				return true, "success"
			end
		end
		if servers ~= "" then
			return false, "success"
		end
	end
	return variables["global"][variable] == value, "success"
end

utils.has_not_variable = function(variable, value)
	-- Get global variable
	local variables, err = internalstore:get("variables", true, variable)
	if not variables then
		return nil, "can't access variables " .. variable .. " from internalstore : " .. err
	end
	-- Multisite case
	local multisite = variables["global"]["MULTISITE"] == "yes"
	if multisite then
		local servers = variables["global"]["SERVER_NAME"]
		-- Check each server
		for server in servers:gmatch("%S+") do
			if variables[server][variable] ~= value then
				return true, "success"
			end
		end
		if servers ~= "" then
			return false, "success"
		end
	end
	return variables["global"][variable] ~= value, "success"
end

utils.get_multiple_variables = function(vars)
	local patterns = {}
	for i, tvar in ipairs(vars) do
		patterns[i] = "^" .. tvar .. "_?[0-9]*$"
	end
	local variables, err = internalstore:get("variables", true, vars)
	if not variables then
		return nil, "can't access variables " .. table.concat(vars, ", ") .. " from internalstore : " .. err
	end
	local result = {}
	-- Loop on scoped vars
	for scope, scoped_vars in pairs(variables) do
		-- A hot apply's build lets requests run between two services (hotapply.lua).
		if internalstore.breathe then
			internalstore.breathe()
		end
		result[scope] = {}
		-- Loop on vars
		for variable, value in pairs(scoped_vars) do
			for _, pattern in ipairs(patterns) do
				if variable:find(pattern) then
					result[scope][variable] = value
				end
			end
		end
	end
	return result
end

-- Pair <PREFIX>_NAME_<n> with <PREFIX>_VALUE_<n> once, during init. Resolving the numeric
-- suffixes per request would mean walking every scoped variable on every request.
-- Returns { [server_name] = { { name = "x-internal-auth", value = "^s3cr3t$" }, ... } } where
-- a nil value means "match on the header being present, whatever it carries".
utils.get_header_rules = function(prefix)
	local variables, err = utils.get_multiple_variables({ prefix .. "_NAME", prefix .. "_VALUE" })
	if not variables then
		return nil, err
	end
	local global_vars = variables["global"] or {}
	local name_pattern = "^" .. prefix .. "_NAME(_?%d*)$"

	-- Same effective-value rule as get_variable : a service inherits the global value for every
	-- key its own table does not carry. Without the fallback a non-multisite setup, which only
	-- ever has the "global" scope, would silently match nothing.
	local function build(vars, server)
		local keys = {}
		for variable in pairs(global_vars) do
			keys[variable] = true
		end
		for variable in pairs(vars) do
			keys[variable] = true
		end
		local rules = {}
		for variable in pairs(keys) do
			local suffix = variable:match(name_pattern)
			if suffix then
				local name = vars[variable]
				if name == nil then
					name = global_vars[variable]
				end
				local value_key = prefix .. "_VALUE" .. suffix
				local value = vars[value_key]
				if value == nil then
					value = global_vars[value_key]
				end
				if value == "" then
					value = nil
				end
				if name and name ~= "" then
					local keep = true
					if value then
						-- Compile here so a broken pattern is caught once, at init. It must never reach
						-- the request path : that error log echoes the pattern, and the pattern holds the
						-- operator's shared secret. An empty subject isolates compile failure exactly.
						local _, compile_err = re_match("", value, "o")
						if compile_err then
							logger:log(
								ERR,
								"ignoring "
									.. prefix
									.. " rule for header "
									.. name
									.. " on server "
									.. server
									.. " : its value is not a valid regex"
							)
							keep = false
						end
					end
					if keep then
						rules[#rules + 1] = { name = name:lower(), value = value }
					end
				end
			end
		end
		return rules
	end

	-- Every scope is stored, empty ones included : an empty service table means "this service
	-- has no header rules", which must not fall back to the global scope in pick_header_rules.
	local result = {}
	for server, vars in pairs(variables) do
		result[server] = build(vars, server)
	end
	return result
end

-- Pick the rule set that applies to this request. A service falls back to the global scope,
-- which is the only scope a non-multisite setup ever has.
utils.pick_header_rules = function(stored, server_name)
	if not stored then
		return {}
	end
	return (server_name and stored[server_name]) or stored["global"] or {}
end

-- Deliberately not utils.regex_match : its failure path logs the pattern, which here is the
-- shared secret. Errors are reported with the header name only.
local function header_value_matches(value, rule, source)
	local match, match_err = re_match(value, rule.value, "o")
	if match_err then
		logger:log(
			ERR,
			"error while matching " .. (source or "header rule") .. " on header " .. rule.name .. " : " .. match_err
		)
		return false
	end
	return match ~= nil
end

-- Request-time counterpart of get_header_rules. Returns the name of the header that matched,
-- never its value, so callers can log the reason without leaking the secret.
utils.match_header_rules = function(ctx, rules, source)
	if not rules or #rules == 0 then
		return nil
	end
	-- The stream subsystem has no request headers at all, and no ngx.req.get_headers to call.
	if not get_headers then
		return nil
	end
	local headers = ctx.bw.http_headers
	if not headers then
		-- Without the explicit cap get_headers() silently stops at 100, so raising MAX_HEADERS
		-- would let a client push the matching header out of reach - and a padded request would
		-- slip past a blacklist rule entirely.
		headers = get_headers(tonumber((utils.get_variable("MAX_HEADERS", false))) or 100)
		ctx.bw.http_headers = headers
	end
	for _, rule in ipairs(rules) do
		local value = headers[rule.name]
		if value ~= nil then
			if not rule.value then
				return rule.name
			end
			if type(value) == "table" then
				-- A repeated header arrives as a list : any occurrence may carry the secret.
				for _, one in ipairs(value) do
					if header_value_matches(one, rule, source) then
						return rule.name
					end
				end
			elseif header_value_matches(value, rule, source) then
				return rule.name
			end
		end
	end
	return nil
end

utils.is_ip_in_networks = function(ip, networks)
	-- Instantiate ipmatcher
	local ipm, err = ipmatcher_new(networks)
	if not ipm then
		return nil, "can't instantiate ipmatcher : " .. err
	end
	-- Match
	local matched, err = ipm:match(ip)
	if err then
		return nil, "can't check ip : " .. err
	end
	return matched
end

utils.is_ipv4 = function(ip)
	return parse_ipv4(ip)
end

-- Canonical identity of a client address: RFC 5952 text for IPv6, plain IPv4 for an IPv4-mapped IPv6 address, nil when
-- `ip` is not an address. Every ban, lease and unban key goes through it: one address, one ban.
utils.normalize_ip = ipaddr.normalize

utils.is_ipv6 = function(ip)
	return parse_ipv6(ip)
end

local reserved_ipmatcher

utils.ip_is_global = function(ip)
	ip = ip_key(ip)
	if not reserved_ipmatcher then
		-- Mapped clients are IPv4; ::ffff:0:0/96 would become 0.0.0.0/0 in ipmatcher.
		-- Reserved, non public IPs
		local reserved_ips = {
			"0.0.0.0/8",
			"10.0.0.0/8",
			"100.64.0.0/10",
			"127.0.0.0/8",
			"169.254.0.0/16",
			"172.16.0.0/12",
			"192.0.0.0/24",
			"192.88.99.0/24",
			"192.168.0.0/16",
			"198.18.0.0/15",
			"198.51.100.0/24",
			"203.0.113.0/24",
			"224.0.0.0/4",
			"233.252.0.0/24",
			"240.0.0.0/4",
			"255.255.255.255/32",
			"::/128",
			"::1/128",
			"::ffff:0:0:0/96",
			"64:ff9b::/96",
			"64:ff9b:1::/48",
			"100::/64",
			"2001:0000::/32",
			"2001:20::/28",
			"2001:db8::/32",
			"2002::/16",
			"fc00::/7",
			"fe80::/10",
			"ff00::/8",
		}
		-- Instantiate ipmatcher once per worker; a failure is not cached, the next call retries
		local err
		reserved_ipmatcher, err = ipmatcher_new(reserved_ips)
		if not reserved_ipmatcher then
			return nil, "can't instantiate ipmatcher : " .. err
		end
	end
	-- Match
	local matched, err = reserved_ipmatcher:match(ip)
	if err then
		return nil, "can't check ip : " .. err
	end
	return not matched, "success"
end

utils.get_integration = function(ctx)
	-- Check if already in ctx
	if ctx and ctx.bw.integration then
		return ctx.bw.integration
	end
	-- Check if already in internalstore
	local integration, _ = internalstore:get("misc_integration", true)
	if integration then
		return integration
	end
	local variables, err = internalstore:get("variables", true, { "SWARM_MODE", "KUBERNETES_MODE", "AUTOCONF_MODE" })
	if not variables then
		logger:log(ERR, "can't get variables from internalstore : " .. err)
		return "unknown"
	end
	-- Swarm
	if variables["global"]["SWARM_MODE"] == "yes" then
		integration = "swarm"
	else
		-- Kubernetes
		if variables["global"]["KUBERNETES_MODE"] == "yes" then
			integration = "kubernetes"
		else
			-- Autoconf
			if variables["global"]["AUTOCONF_MODE"] == "yes" then
				integration = "autoconf"
			else
				-- Already present (e.g. : linux)
				local f, _ = open("/usr/share/bunkerweb/INTEGRATION", "r")
				if f then
					integration = f:read("*a"):gsub("[\n\r]", "")
					f:close()
				else
					f, _ = open("/etc/os-release", "r")
					if f then
						local data = f:read("*a")
						f:close()
						-- Docker
						if data:find("Alpine") then
							integration = "docker"
						end
						-- Strange case ...
					else
						integration = "unknown"
					end
				end
			end
		end
	end
	-- Save integration
	local ok, err = internalstore:set("misc_integration", integration, nil, true)
	if not ok then
		logger:log(ERR, "can't cache integration to internalstore : " .. err)
	end
	if ctx then
		ctx.bw.integration = integration
	end
	return integration
end

utils.get_version = function(ctx)
	-- Check if already in ctx
	if ctx and ctx.bw.version then
		return ctx.bw.version
	end
	-- Check if already in internalstore
	local version, _ = internalstore:get("misc_version", true)
	if version then
		return version
	end
	-- Read VERSION file
	local f, err = open("/usr/share/bunkerweb/VERSION", "r")
	if not f then
		logger:log(ERR, "can't read VERSION file : " .. err)
		return nil
	end
	version = f:read("*a"):gsub("[\n\r]", "")
	f:close()
	-- Save version
	local ok, err = internalstore:set("misc_version", version, nil, true)
	if not ok then
		logger:log(ERR, "can't cache version to internalstore : " .. err)
	end
	if ctx then
		ctx.bw.version = version
	end
	return version
end

-- Bound request-controlled report data, keeping UTF-8 characters intact.
local REASON_MAX_ITEM_SIZE = 512
local REASON_MAX_ITEMS = 32

local function bound_reason_item(item)
	if #item <= REASON_MAX_ITEM_SIZE then
		return item
	end
	local cut = REASON_MAX_ITEM_SIZE
	while cut > 0 do
		local byte = item:byte(cut + 1)
		if byte < 0x80 or byte >= 0xC0 then
			break
		end
		cut = cut - 1
	end
	return item:sub(1, cut) .. "..."
end

utils.get_reason = function(ctx)
	-- ngx.ctx
	local security_mode
	if ctx and ctx.bw then
		security_mode = ctx.bw.security_mode or utils.get_security_mode(ctx)
		if ctx.bw.reason then
			return ctx.bw.reason, ctx.bw.reason_data or {}, security_mode
		end
	end
	security_mode = security_mode or utils.get_security_mode(ctx)
	-- ngx.var
	local var_reason = var.reason
	if var_reason and var_reason ~= "" then
		local reason_data = {}
		local var_reason_data = var.reason_data
		if var_reason_data and reason_data ~= "" then
			local ok, data = pcall(decode, var_reason_data)
			if ok then
				reason_data = data
			end
		end
		return var_reason, reason_data, security_mode
	end
	-- ngx.var / modsecurity
	local modsecurity_reason = ngx.var.modsecurity_reason
	-- Keep parser IDs separate from CRS's accumulated IDs and matched request data.
	-- A later CRS summary takes precedence in DetectionOnly without mixing metadata.
	local body_rule_id = modsecurity_reason and modsecurity_reason:match("^modsecurity%-body%-(980020[0-5])$")
	if body_rule_id then
		return "modsecurity-body", { ids = { body_rule_id } }, security_mode
	end
	if modsecurity_reason == "modsecurity" then
		local reason_data = {}

		-- Handle IDs
		local env_reason_data_ids = ngx.var.modsecurity_rules
		if env_reason_data_ids and env_reason_data_ids ~= "" and env_reason_data_ids ~= "none" then
			if env_reason_data_ids:sub(1, 1) == " " then
				env_reason_data_ids = env_reason_data_ids:sub(2)
			end
			reason_data["ids"] = {}
			for rule_id in env_reason_data_ids:gmatch("%S+") do
				table.insert(reason_data["ids"], rule_id)
			end
		end

		-- Handle messages, matched_vars, and matched_var_names
		local env_unique_id_separator = ngx.var.modsecurity_unique_id
		local data_types = {
			{ key = "msgs", env_var = "modsecurity_msgs" },
			{ key = "matched_vars", env_var = "modsecurity_matched_vars" },
			{ key = "matched_var_names", env_var = "modsecurity_matched_var_names" },
			{ key = "anomaly_score", env_var = "modsecurity_anomaly_score" },
		}

		for _, data_type in ipairs(data_types) do
			local env_data = ngx.var[data_type.env_var]
			if env_data and env_data ~= "" and env_data ~= "none" and env_unique_id_separator then
				-- Remove leading |separator| if present
				local separator_pattern = "|" .. env_unique_id_separator .. "|"
				if env_data:sub(1, #separator_pattern) == separator_pattern then
					env_data = env_data:sub(#separator_pattern + 1)
				end
				local items = {}
				reason_data[data_type.key] = items
				-- The matched values and their variable names are index-aligned, and consumers (the
				-- BunkerNet header filter) pair them by position: an empty entry keeps its slot, or
				-- every later value shifts onto the wrong name. Both lists are cut at the same count,
				-- so a capped pair still lines up.
				local keep_empty = data_type.key == "matched_vars" or data_type.key == "matched_var_names"
				-- Split by |separator| pattern
				local position = 1
				while #items < REASON_MAX_ITEMS do
					local separator_pos = env_data:find(separator_pattern, position, true)
					local item = env_data:sub(position, (separator_pos or #env_data + 1) - 1)
					if item ~= "" or keep_empty then
						table.insert(items, bound_reason_item(item))
					end
					if not separator_pos then
						break
					end
					position = separator_pos + #separator_pattern
				end
			end
		end

		return "modsecurity", reason_data, security_mode
	end
	-- datastore ban
	local ip
	if ctx and ctx.bw then
		ip = ctx.bw.remote_addr
	else
		ip = var.remote_addr
	end
	local banned, _ = datastore:get("bans_ip_" .. ip_key(ip))
	if banned then
		local ok, ban_data = pcall(decode, banned)
		if ok then
			banned = ban_data["reason"]
		end
		return banned, {}, security_mode
	end
	-- unknown BunkerWeb denial. $upstream_status is the tell: when the upstream itself answered
	-- with the deny status, this was not our decision and labelling it "unknown" credits the WAF
	-- with a block it never made -- in the access log, in Reports and in the metrics counters.
	-- The last 3-digit group is the final attempt: nginx joins retries as "502, 200" / "502 : 200".
	local upstream_status = var.upstream_status
	local upstream_denied = upstream_status and tonumber(upstream_status:match("(%d%d%d)%s*$")) == ngx.status
	if ngx.status == utils.get_deny_status() and not upstream_denied then
		return "unknown", {}, security_mode
	end
	return nil
end

utils.set_reason = function(reason, reason_data, ctx, security_mode)
	if ctx and ctx.bw then
		ctx.bw.reason = reason or "unknown"
		ctx.bw.reason_data = reason_data or {}
		ctx.bw.security_mode = security_mode or utils.get_security_mode(ctx)
	end
	if var.reason then
		var.reason = reason
		if var.reason_data then
			var.reason_data = encode(reason_data or {})
		end
	end
end

utils.is_whitelisted = function(ctx)
	-- ngx.ctx
	if ctx and ctx.bw and ctx.bw.is_whitelisted then
		return ctx.bw.is_whitelisted == "yes"
	end
	-- ngx.var
	if var.is_whitelisted and var.is_whitelisted == "yes" then
		return true
	end
	return false
end

-- opts.local_only is the ClientHello-safe mode: worker LRU and shared dict reads only, no ngx.var,
-- and every error is returned instead of falling through to the next step.
utils.is_ip_whitelisted = function(ip, server_name, opts)
	ip = ip_key(ip)
	local local_only = opts and opts.local_only
	if not ip then
		return nil, "ip is nil"
	end
	-- Allow caller to provide service name; otherwise use current server_name
	if not local_only and (not server_name or server_name == "") then
		server_name = var.server_name
	end

	local variables, variables_err = internalstore:get("variables", true, "USE_WHITELIST")
	if not variables then
		return nil, "can't get variables : " .. variables_err
	end
	local global_variables = variables["global"] or {}

	-- Effective USE_WHITELIST for a service, same rule as get_variable: the service value when
	-- its table carries one, the global value otherwise. The stored lists exist for every
	-- service whether or not the plugin is enabled for it, so without this gate a service with
	-- whitelisting turned off still lifts an active ban through its own configured entries.
	local function whitelist_enabled(name)
		local value = variables[name] and variables[name]["USE_WHITELIST"]
		if value == nil then
			value = global_variables["USE_WHITELIST"]
		end
		return value == "yes"
	end

	-- Helper to check a specific service whitelist list
	local function check_service(name)
		if not name or name == "" then
			return nil, "no service name"
		end
		if not whitelist_enabled(name) then
			return false, "ok"
		end
		-- Fast path: check whitelist cache for the service
		local cache = require("bunkerweb.cachestore"):new(false)
		local ok_cache, cached
		if local_only then
			ok_cache, cached = cache:get_local_nolock("plugin_whitelist:" .. name .. "/ip/" .. ip)
		else
			ok_cache, cached = cache:get("plugin_whitelist:" .. name .. "/ip/" .. ip)
		end
		if not ok_cache then
			return nil, "can't check whitelist cache : " .. cached
		end
		if cached then
			if cached ~= "ok" then
				return true, cached
			end
			return false, "ok"
		end

		local lists, err = internalstore:get("plugin_whitelist_lists_" .. name, true)
		if not lists then
			return nil, "can't get whitelist lists : " .. err
		end
		if not lists["IP"] or #lists["IP"] == 0 then
			return false, "ok"
		end
		local ipm, ipm_err = ipmatcher_new(lists["IP"])
		if not ipm then
			return nil, "can't instantiate ipmatcher : " .. ipm_err
		end
		local match, match_err = ipm:match(ip)
		if match_err then
			return nil, "can't check ip : " .. match_err
		end
		if match then
			return true, "ip"
		end
		return false, "ok"
	end

	-- First try the current service (except default placeholder "_")
	if server_name and server_name ~= "" and server_name ~= "_" then
		local ok, info = check_service(server_name)
		if ok ~= nil or local_only then
			return ok, info
		end
	end

	-- Fallback: iterate all configured services (covers default-server paths)
	local servers = global_variables["SERVER_NAME"] or ""
	for srv in servers:gmatch("%S+") do
		local ok, info = check_service(srv)
		if ok then
			return true, info
		elseif ok == nil and local_only then
			return nil, info
		end
	end

	-- Last resort: check global whitelist IPs directly (useful when no services matched).
	-- Gated the same way: a global list is only in force while whitelisting is on globally.
	local global_wl = global_variables["WHITELIST_IP"] or ""
	if global_wl ~= "" and global_variables["USE_WHITELIST"] == "yes" then
		local networks = {}
		for n in global_wl:gmatch("%S+") do
			table.insert(networks, n)
		end
		if #networks > 0 then
			local ipm, ipm_err = ipmatcher_new(networks)
			if not ipm then
				return nil, "can't instantiate ipmatcher : " .. (ipm_err or "unknown")
			end
			local match, match_err = ipm:match(ip)
			if match_err then
				return nil, "can't check ip : " .. match_err
			end
			if match then
				return true, "ip"
			end
		end
	end

	return false, "ok"
end

utils.get_resolvers = function()
	-- Get resolvers from internalstore if existing
	local resolvers, _ = internalstore:get("misc_resolvers", true)
	if resolvers then
		return resolvers
	end
	-- Otherwise extract DNS_RESOLVERS variable
	local variables, err = internalstore:get("variables", true, "DNS_RESOLVERS")
	if not variables then
		logger:log(ERR, "can't get variables from internalstore : " .. err)
		return "unknown"
	end
	-- Make table for resolver1 resolver2 ... string
	resolvers = {}
	for str_resolver in variables["global"]["DNS_RESOLVERS"]:gmatch("%S+") do
		table.insert(resolvers, str_resolver)
	end
	-- Add it to the internalstore
	local ok, err = internalstore:set("misc_resolvers", resolvers, nil, true)
	if not ok then
		logger:log(ERR, "can't save misc_resolvers to internalstore : " .. err)
	end
	return resolvers
end

-- How long a failed DNS lookup is remembered : DNS_FAILURE_CACHE_TIME, or 60 seconds when it is missing or invalid
local function dns_failure_ttl()
	local ttl = tonumber((utils.get_variable("DNS_FAILURE_CACHE_TIME", false)))
	if not ttl or ttl < 1 or ttl > 3600 or ttl % 1 ~= 0 then
		return 60
	end
	return ttl
end
utils.get_dns_failure_ttl = dns_failure_ttl

-- A remembered failure is never an answer : it only makes the lookup skip the query and report the failure again
local function get_dns_failure(key)
	if not dns_failures then
		return nil
	end
	return dns_failures:get(key)
end

-- Returns true when this call recorded the failure (the caller then logs it), or when no memory exists.
-- add() is atomic : of several requests that failed together, only one records and logs.
local function remember_dns_failure(key, err)
	if not dns_failures then
		return true
	end
	local ok, add_err = dns_failures:add(key, tostring(err):sub(1, 200), dns_failure_ttl())
	if ok then
		return true
	end
	if add_err ~= "exists" then
		logger:log(ERR, "can't remember DNS failure of " .. key .. " (" .. tostring(err) .. ") : " .. tostring(add_err))
	end
	return false
end

-- A lookup where one record type failed and another answered : the answer is kept here, with the failed types, for the
-- same time as a failure. It never goes to the cachestore, so it can't be shared through Redis or live for an hour.
-- Returns true when this call recorded it (the caller then logs it), or when no memory exists : add() is atomic.
local function remember_dns_partial(key, ips, err, failed)
	if not dns_failures then
		return true
	end
	local ok, add_err =
		dns_failures:add("partial_" .. key, encode({ ips = ips, err = err, failed = failed }), dns_failure_ttl())
	if ok then
		return true
	end
	if add_err ~= "exists" then
		logger:log(ERR, "can't remember partial DNS answer of " .. key .. " : " .. tostring(add_err))
	end
	return false
end

-- Returns the PTR names and a message. When the lookup failed (timeout, SERVFAIL, REFUSED...), returns false, the
-- error, and a third value that is true when the failure was only remembered from an earlier lookup. A failure is
-- not an empty answer: only NXDOMAIN ("no PTR") is cached as one.
utils.get_rdns = function(ip, ctx, pool)
	ip = ip_key(ip)
	-- Check cache
	local cachestore = utils.new_cachestore(ctx, pool)
	local ok, value = cachestore:get("rdns_" .. ip)
	if not ok then
		logger:log(ERR, "can't get rdns from cachestore : " .. value)
	elseif value then
		return decode(value), "success"
	end
	-- A failed lookup is remembered for a short time : no query, same failure (third value)
	local failure = get_dns_failure("rdns_" .. ip)
	if failure then
		return false, failure, true
	end
	-- Get resolvers
	local resolvers, err = utils.get_resolvers()
	if not resolvers then
		remember_dns_failure("rdns_" .. ip, err)
		return false, err
	end
	-- Instantiate resolver
	local rdns, err = resolver:new {
		nameservers = resolvers,
		retrans = 1,
		timeout = 1000,
	}
	if not rdns then
		remember_dns_failure("rdns_" .. ip, err)
		return false, err
	end
	-- Our results
	local ptrs = {}
	local ret_err = "success"
	-- Do rDNS query
	local answers, err = rdns:reverse_query(ip)
	-- Resolver failures (timeout, SERVFAIL...) are not negative answers: never cache them as one, remember them briefly
	if not answers then
		if remember_dns_failure("rdns_" .. ip, err) then
			logger:log(WARN, "error while doing reverse DNS query for " .. ip .. " : " .. err)
		end
		return false, err
	end
	if answers.errcode then
		ret_err = answers.errstr or tostring(answers.errcode)
		if answers.errcode ~= 3 then
			if remember_dns_failure("rdns_" .. ip, ret_err) then
				logger:log(WARN, "error while doing reverse DNS query for " .. ip .. " : " .. ret_err)
			end
			return false, ret_err
		end
	end
	-- Extract all PTR
	for _, answer in ipairs(answers) do
		if answer.ptrdname then
			table.insert(ptrs, answer.ptrdname)
		end
	end
	-- Save to cache
	ok, err = cachestore:set("rdns_" .. ip, encode(ptrs), 3600)
	if not ok then
		logger:log(ERR, "can't set rdns into cachestore : " .. err)
	end
	return ptrs, ret_err
end

-- Returns the IPs of fqdn and a message. When the lookup failed, returns false, the error, and a third value that is
-- true when the failure was remembered. A partial answer (one record type failed, another answered) is returned as a
-- success with a fourth value : the set of failed types ("A", "AAAA").
utils.get_ips = function(fqdn, ipv6, ctx, pool, force_ipv6)
	-- Ordinary lookups retain USE_IPV6 semantics; FCrDNS can request AAAA for an IPv6 client.
	if ipv6 == nil then
		ipv6 = true
	end
	local query_aaaa = force_ipv6 == true
	if ipv6 and not query_aaaa then
		local use_ipv6, err = utils.get_variable("USE_IPV6", false)
		if not use_ipv6 then
			logger:log(ERR, "can't get USE_IPV6 variable " .. err)
		else
			query_aaaa = use_ipv6 == "yes"
		end
	end
	-- Cache entries must match the query families, including negative results.
	local cache_key = "dns_" .. (query_aaaa and "46_" or "4_") .. fqdn
	local cachestore = utils.new_cachestore(ctx, pool)
	local ok, value = cachestore:get(cache_key)
	if not ok then
		logger:log(ERR, "can't get dns from cachestore : " .. value)
	elseif value then
		return decode(value), "success"
	end
	-- A failed or partial lookup is remembered for a short time : no query, same result
	local failure = get_dns_failure(cache_key)
	if failure then
		return false, failure, true
	end
	local partial = get_dns_failure("partial_" .. cache_key)
	if partial then
		partial = decode(partial)
		return partial.ips, partial.err, true, partial.failed
	end
	-- Get resolvers
	local resolvers, err = utils.get_resolvers()
	if not resolvers then
		remember_dns_failure(cache_key, err)
		return false, err
	end
	-- Instantiante resolver
	local res, err = resolver:new {
		nameservers = resolvers,
		retrans = 1,
		timeout = 1000,
	}
	if not res then
		remember_dns_failure(cache_key, err)
		return false, err
	end
	-- Get query types : AAAA and A if using IPv6 / only A if not using IPv6
	local qtypes = {}
	if query_aaaa then
		table.insert(qtypes, res.TYPE_AAAA)
	end
	table.insert(qtypes, res.TYPE_A)
	-- Loop on qtypes
	local res_answers = {}
	local res_errors = {}
	local ans_errors = {}
	local failed = {}
	-- Logged only by the call that records the failure (see remember_dns_failure and remember_dns_partial)
	local error_lines = {}
	local has_answer = false
	local answers
	for _, qtype in ipairs(qtypes) do
		-- Query FQDN
		answers, err = res:query(fqdn, { qtype = qtype }, {})
		local qtype_str = qtype == res.TYPE_AAAA and "AAAA" or "A"
		if not answers then
			res_errors[qtype_str] = err
			failed[qtype_str] = true
		elseif answers.errcode then
			ans_errors[qtype_str] = answers.errstr
			if answers.errcode == 3 then
				has_answer = true
			else
				ans_errors[qtype_str] = answers.errstr or tostring(answers.errcode)
				failed[qtype_str] = true
				table.insert(
					error_lines,
					"error while doing " .. qtype_str .. " DNS query for " .. fqdn .. " : " .. ans_errors[qtype_str]
				)
			end
		else
			has_answer = true
			table.insert(res_answers, answers)
		end
	end
	for qtype, error in pairs(res_errors) do
		table.insert(error_lines, "error while doing " .. qtype .. " DNS query for " .. fqdn .. " : " .. error)
	end
	local function log_errors()
		for _, line in ipairs(error_lines) do
			logger:log(ERR, line)
		end
	end
	local message = encode(res_errors) .. " " .. encode(ans_errors)
	-- Resolver failures are not negative DNS answers : never cache them as one, remember them briefly.
	if not has_answer then
		if remember_dns_failure(cache_key, message) then
			log_errors()
		end
		return false, message
	end
	-- Extract all IPs
	local ips = {}
	-- luacheck: ignore 421
	for _, answers in ipairs(res_answers) do
		for _, answer in ipairs(answers) do
			if answer.address then
				table.insert(ips, answer.address)
			end
		end
	end
	-- A partial answer is kept for the failure time only, and never in the cachestore (see remember_dns_partial)
	if next(failed) then
		if remember_dns_partial(cache_key, ips, message, failed) then
			log_errors()
		end
		return ips, message, nil, failed
	end
	-- Save to cache
	ok, err = cachestore:set(cache_key, encode(ips), 3600)
	if not ok then
		logger:log(ERR, "can't set dns into cachestore : " .. err)
	end
	return ips, message, nil, nil
end

-- Forward-confirmed reverse DNS (FCrDNS) suffix check.
-- For each PTR in rdns_list, if it ends with any suffix in suffix_list, the name is forward-resolved
-- (A/AAAA via get_ips) and each result compared to remote_addr. Returns (matched_suffix, matched_rdns)
-- only when a suffix match is forward-confirmed; returns nil otherwise.
-- Fail-closed: a suffix match that cannot be confirmed (resolver error, or empty/non-matching forward
-- result) returns nil and is logged as a possible spoof. IP matching accepts equivalent IPv6 spellings.
-- When no suffix is confirmed and a forward lookup failed (including the record type of the client's own family),
-- the third value is true : the check is incomplete and the caller must not cache the negative verdict.
utils.rdns_forward_confirmed = function(rdns_list, suffix_list, ctx, remote_addr, plugin_logger)
	remote_addr = ip_key(remote_addr)
	if not rdns_list or not suffix_list then
		return nil
	end
	local log_logger = plugin_logger or logger
	local forward_failed = false
	for _, rdns in ipairs(rdns_list) do
		for _, suffix in ipairs(suffix_list) do
			if rdns:sub(-#suffix) == suffix then
				local force_ipv6 = remote_addr:find(":", 1, true) ~= nil
				local ip_list, err, remembered, failed = utils.get_ips(rdns, nil, ctx, true, force_ipv6)
				if ip_list then
					local matcher, matcher_err = ipmatcher_new(ip_list)
					if not matcher then
						log_logger:log(ERR, "can't build rdns forward matcher : " .. matcher_err)
					else
						local matched, match_err = matcher:match(remote_addr)
						if match_err then
							log_logger:log(ERR, "can't match IP in rdns forward check : " .. match_err)
						elseif matched then
							return suffix, rdns
						end
					end
					if failed and failed[force_ipv6 and "AAAA" or "A"] then
						-- No address of the client's family : this proves nothing, it is not a spoof
						forward_failed = true
					elseif plugin_logger then
						plugin_logger:log(WARN, "IP " .. remote_addr .. " may spoof reverse DNS " .. rdns)
					end
				else
					forward_failed = true
					log_logger:log(remembered and INFO or ERR, "error while getting rdns (forward check) : " .. err)
				end
			end
		end
	end
	return nil, nil, forward_failed
end

utils.get_country = function(ip)
	ip = ip_key(ip)
	-- Check if mmdb is loaded
	if not mmdb.country_db then
		return false, "mmdb country not loaded"
	end
	-- Perform lookup
	local ok, result, err = pcall(mmdb.country_db.lookup, mmdb.country_db, ip)
	if not ok then
		return nil, result
	end
	if not result then
		return nil, err
	end
	return result.country.iso_code, "success"
end

utils.get_city = function(ip)
	ip = ip_key(ip)
	-- Optional database : GEOIP_CITY is off by default and nothing is bundled
	if not mmdb.city_db then
		return false, "mmdb city not loaded"
	end
	-- Read the single field we expose instead of decoding the whole record : a city
	-- entry carries every language and subdivision, which is wasteful per request
	local ok, result, err = pcall(mmdb.city_db.lookup_value, mmdb.city_db, ip, "city", "names", "en")
	if not ok then
		return nil, result
	end
	if not result then
		return nil, err
	end
	return result, "success"
end

utils.get_asn = function(ip)
	ip = ip_key(ip)
	-- Check if mmdp is loaded
	if not mmdb.asn_db then
		return false, nil, "mmdb asn not loaded"
	end
	-- Perform lookup
	local ok, result, err = pcall(mmdb.asn_db.lookup, mmdb.asn_db, ip)
	if not ok then
		return nil, nil, result
	end
	if not result then
		return nil, nil, err
	end
	return result.autonomous_system_number, result.autonomous_system_organization, "success"
end

utils.rand = function(nb, no_numbers, alphabet)
	local charset = {}
	if alphabet then
		-- Use custom alphabet
		for i = 1, #alphabet do
			table.insert(charset, alphabet:sub(i, i))
		end
	else
		if not no_numbers then
			for i = 48, 57 do
				table.insert(charset, char(i))
			end -- Numbers
		end
		for i = 65, 90 do
			table.insert(charset, char(i))
		end -- Uppercase
		for i = 97, 122 do
			table.insert(charset, char(i))
		end -- Lowercase
	end

	local result = {}
	for _ = 1, nb do
		local byte = bytes(1, true):byte() -- Get a secure random byte
		local index = (byte % #charset) + 1 -- Map byte to charset index
		table.insert(result, charset[index])
	end

	return table.concat(result)
end

utils.get_deny_status = function()
	if subsystem == "http" then
		local variables, err = internalstore:get("variables", true, "DENY_HTTP_STATUS")
		if not variables then
			logger:log(ERR, "can't get variables from internalstore : " .. err)
			return HTTP_FORBIDDEN
		end
		return tonumber(variables["global"]["DENY_HTTP_STATUS"]) or HTTP_FORBIDDEN
	end
	return HTTP_CLOSE
end

utils.get_security_mode = function(ctx)
	-- Resolved once per request : set_reason() already shares this key, and several plugins
	-- (limit, badbehavior, misc, workflows) ask for the mode on the same request
	if ctx and ctx.bw and ctx.bw.security_mode then
		return ctx.bw.security_mode
	end
	local security_mode, _ = utils.get_variable("SECURITY_MODE", true, ctx)
	if not security_mode then
		security_mode = "block"
	end
	if ctx and ctx.bw then
		ctx.bw.security_mode = security_mode
	end
	return security_mode
end

utils.get_session = function(ctx)
	-- Return session from ctx if already there
	if ctx.bw.sessions_session then
		return ctx.bw.sessions_session
	end
	-- Resolve per-server cookie domain from the multisite SESSIONS_DOMAIN setting. An empty value
	-- must leave cookie_domain nil so lua-resty-session keeps the host-only default, and the
	-- multisite lookup guarantees unrelated tenants never receive a cross-tenant Domain attribute.
	local start_config
	local sessions_domain, sessions_domain_err = utils.get_variable("SESSIONS_DOMAIN", true, ctx)
	if sessions_domain == nil then
		logger:log(ERR, "error while getting variable SESSIONS_DOMAIN : " .. (sessions_domain_err or ""))
	elseif sessions_domain ~= "" then
		start_config = { cookie_domain = sessions_domain }
	end
	-- Open/create and do an optional refresh
	local err, exists, refreshed
	session, err, exists, refreshed = session_start(start_config)
	if not session then
		return nil, err
	end
	if err then
		logger:log(WARN, "can't open session : " .. err)
	end
	local checks = {
		["IP"] = ctx.bw.remote_addr,
		["USER_AGENT"] = ctx.bw.http_user_agent or "",
	}
	if exists then
		logger:log(INFO, "opening an existing session")
		if refreshed then
			logger:log(INFO, "existing session refreshed")
		end
		-- Get metadata
		local metadata = session:get("metadata")
		if metadata then
			-- Check if session passes the checks
			for check, value in pairs(checks) do
				local check_value
				check_value, err = utils.get_variable("SESSIONS_CHECK_" .. check, false, nil)
				if not check_value then
					logger:log(ERR, "error while getting variable SESSIONS_CHECK_" .. check .. " : " .. err)
				elseif check_value == "yes" and value ~= metadata[check] then
					logger:log(WARN, "session check failed : " .. check .. "!=" .. metadata[check])
					session:clear_request_cookie()
					local ok
					ok, err = session:destroy()
					-- The cookie is cleared and the session closed even when the revocation write fails
					-- (lua-resty-session 4.5.0 returns that error, 4.3.0 swallowed it): carry on with a new session.
					if not ok then
						if err and err:find("unable to mark session revoked", 1, true) then
							logger:log(WARN, "can't revoke the destroyed session : " .. err)
						else
							return nil, err
						end
					end
					return utils.get_session(ctx)
				end
			end
		end
	else
		logger:log(INFO, "creating a new session")
		session:set("metadata", checks)
		ctx.bw.sessions_updated = true
	end
	ctx.bw.sessions_session = session
	return session
end

utils.save_session = function(ctx)
	if ctx.bw.sessions_session then
		if ctx.bw.sessions_updated then
			local ok, err = ctx.bw.sessions_session:save()
			if not err then
				err = "session saved"
			end
			return ok, err
		else
			return true, "session not updated"
		end
	else
		return true, "no session"
	end
end

utils.is_banned = function(ip, server_name)
	ip = ip_key(ip)
	if subsystem == "stream" then
		local snapshot, snapshot_err = get_stream_snapshot()
		if not snapshot then
			return nil, snapshot_err, nil, nil
		end

		local function check_snapshot(key)
			local ban = snapshot.bans[key]
			if ban == nil then
				return false, "not banned", nil, nil
			end
			if type(ban) ~= "table" then
				return nil, "invalid ban in Stream snapshot", nil, nil
			end
			local expires_at = tonumber(ban.expires_at)
			local permanent = ban.permanent == true
			if permanent then
				expires_at = 0
			elseif not expires_at or expires_at <= wall_time() then
				return false, "not banned", nil, nil
			end
			local ttl = permanent and 0 or math_max(math_ceil(expires_at - wall_time()), 0)
			if not permanent and ttl <= 0 then
				return false, "not banned", nil, nil
			end
			return true, ban.reason or "unknown", ttl, ban.reason_data
		end

		if server_name then
			local banned, reason, ttl, reason_data = check_snapshot("bans_service_" .. server_name .. "_ip_" .. ip)
			if banned and is_lease(reason, reason_data) then
				-- An explicit global ban outranks a service lease.
				local g_banned, g_reason, g_ttl, g_reason_data = check_snapshot("bans_ip_" .. ip)
				if g_banned and not is_lease(g_reason, g_reason_data) then
					return g_banned, g_reason, g_ttl, g_reason_data
				end
			end
			if banned or banned == nil then
				return banned, reason, ttl, reason_data
			end
		end
		local banned, reason, ttl, reason_data = check_snapshot("bans_ip_" .. ip)
		if banned or banned == nil then
			return banned, reason, ttl, reason_data
		end
	end

	-- HTTP retains its local/Redis lookup path. Stream reaches this path only
	-- after a snapshot miss. With Redis enabled, absence from the node-local
	-- snapshot is not authoritative: this read-only fallback preserves cold-start
	-- and cross-instance cluster bans without mutating central authority.
	local use_redis, err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		return nil, "can't get USE_REDIS variable: " .. err, nil, nil
	end
	use_redis = use_redis == "yes"

	-- Check local bans before opening a Redis connection.
	local function check_ban(key)
		-- Ignore legacy Stream bans_* entries left in shared memory across a live
		-- upgrade. Redis fallback hits use a fresh, bounded cache namespace.
		local value
		value, err = datastore:get(local_ban_key(key))
		if value and err ~= "not found" then
			local reason = value
			local reason_data
			local ok, ban_data = pcall(decode, value)
			if ok and type(ban_data) == "table" then
				reason = ban_data.reason or reason
				reason_data = ban_data.reason_data
			end

			local ttl
			ok, ttl = datastore:ttl(local_ban_key(key))
			if ok and ban_data and ban_data.permanent then
				ttl = 0
			end
			return true, reason, ttl or 0, reason_data
		elseif err ~= "not found" then
			return nil, "datastore:get() error: " .. tostring(err), nil, nil
		end

		return false, "not banned", nil, nil
	end

	local keys = {}
	local banned, local_reason, ttl, local_reason_data
	if server_name then
		keys[1] = "bans_service_" .. server_name .. "_ip_" .. ip
	end
	keys[#keys + 1] = "bans_ip_" .. ip
	local local_misses = 0
	for _, key in ipairs(keys) do
		banned, local_reason, ttl, local_reason_data = check_ban(key)
		if banned or banned == nil then
			break
		end
		local_misses = local_misses + 1
	end
	-- A lease on the service key does not hide an explicit global ban: one more shm read, paid only
	-- when that first key holds a lease.
	if banned and server_name and local_misses == 0 and is_lease(local_reason, local_reason_data) then
		local g_banned, g_reason, g_ttl, g_reason_data = check_ban("bans_ip_" .. ip)
		if g_banned and not is_lease(g_reason, g_reason_data) then
			banned, local_reason, ttl, local_reason_data = g_banned, g_reason, g_ttl, g_reason_data
		end
	end
	-- Redis is consulted only when no scope answered locally at all. Deliberately narrower
	-- than dev's ordering, which asks Redis for the higher-priority scopes even after a
	-- lower-priority local hit: here a cached ban stays authoritative through a Redis
	-- outage instead of turning the whole check into an error, which is what
	-- tests/unit/common/test_ban_sync.py's local-cache-before-outage cases pin.
	if not use_redis or local_misses < #keys then
		return banned, local_reason, ttl, local_reason_data
	end

	local function decode_ban(raw)
		local reason, reason_data = raw, nil
		local ok, ban_data = pcall(decode, raw)
		if ok and type(ban_data) == "table" then
			reason = ban_data.reason or reason
			reason_data = ban_data.reason_data
		end
		return reason, reason_data
	end

	local clusterstore = require "bunkerweb.clusterstore":new()
	local connected, connect_err = clusterstore:connect(true)
	if not connected then
		return nil, "can't connect to redis: " .. connect_err, nil, nil
	end
	-- One EVAL for both scopes instead of one per key. It reports every key that holds a value as a
	-- (value, ttl, key index) triple, in the order the keys were given; the ranking happens below, in
	-- Lua, with the same is_lease helper as the local pass.
	local redis_script = [[
		local out = {}
		for i, key in ipairs(KEYS) do
			local ret_get = redis.pcall("GET", key)
			if type(ret_get) == "table" and ret_get["err"] ~= nil then
				return {err = ret_get["err"]}
			end
			local ret_ttl = redis.pcall("TTL", key)
			if type(ret_ttl) == "table" and ret_ttl["err"] ~= nil then
				return {err = ret_ttl["err"]}
			end
			if ret_get ~= false then
				out[#out + 1] = ret_get
				out[#out + 1] = ret_ttl
				out[#out + 1] = i
			end
		end
		if #out == 0 then
			return {false, -2, 0}
		end
		return out
	]]
	local redis_keys = {}
	for i, key in ipairs(keys) do
		redis_keys[i] = rediskeys.ban(key, rediskeys.cluster_mode())
	end
	-- A migrating slot can refuse the multi-key script for longer than any retry budget.
	clusterstore.tryagain_retries = 0
	local data, script_err = clusterstore:call("eval", redis_script, #redis_keys, unpack(redis_keys))
	clusterstore.tryagain_retries = nil
	if
		not data
		and clusterstore.cluster_mode
		and type(script_err) == "string"
		and script_err:sub(1, 8) == "TRYAGAIN"
	then
		-- Single-key reads follow ASK/MOVED; retain every hit for the same scope/lease ranking below.
		data = {}
		for i, key in ipairs(redis_keys) do
			local value, get_err = clusterstore:call("get", key)
			if not value then
				data, script_err = nil, tostring(get_err)
				break
			end
			if value ~= null then
				local key_ttl, ttl_err = clusterstore:call("ttl", key)
				if type(key_ttl) ~= "number" then
					data, script_err = nil, tostring(ttl_err)
					break
				end
				-- A key that expired between GET and TTL is a miss.
				if key_ttl ~= -2 then
					data[#data + 1] = value
					data[#data + 1] = key_ttl
					data[#data + 1] = i
				end
			end
		end
		if data and #data == 0 then
			data = { null, -2, 0 }
		end
	end
	clusterstore:close()
	if not data then
		return nil, "redis call error: " .. script_err, nil, nil
	elseif data.err then
		return nil, "redis script error: " .. data.err, nil, nil
	elseif data[1] ~= null then
		-- Explicit bans rank before leases, as in the local pass: keep the first hit (service before
		-- global) unless it is a lease and a later hit is not.
		local reason, reason_data = decode_ban(data[1])
		local pick = 1
		for n = 4, #data, 3 do
			local next_reason, next_reason_data = decode_ban(data[n])
			if is_lease(reason, reason_data) and not is_lease(next_reason, next_reason_data) then
				pick, reason, reason_data = n, next_reason, next_reason_data
			end
		end
		data = { data[pick], data[pick + 1], data[pick + 2] }
		-- Cache locally with a short TTL so unbans propagate within BAN_LOCAL_CACHE_TTL seconds.
		-- For permanent bans (redis_ttl <= 0), also use BAN_LOCAL_CACHE_TTL to re-validate periodically.
		local redis_ttl = data[2]
		local cache_ttl = redis_ttl > 0 and math_min(redis_ttl, BAN_LOCAL_CACHE_TTL) or BAN_LOCAL_CACHE_TTL
		-- The script reports which key hit as an index into the keys it was given; never
		-- trust it blindly, a nil key would be written as the cache entry.
		local hit_key = keys[data[3]]
		if hit_key then
			local ok_cache, cache_err = datastore:set_with_retries(local_ban_key(hit_key), data[1], cache_ttl)
			if not ok_cache then
				logger:log(WARN, "datastore:set_with_retries() error: " .. cache_err)
			end
		else
			logger:log(WARN, "ban script returned an unknown key index: " .. tostring(data[3]))
		end

		return true, reason, math_max(redis_ttl, 0), reason_data
	end

	return banned, local_reason, ttl, local_reason_data
end

-- Local-only twin of the local half of is_banned, for the TLS ClientHello: shared dict reads
-- only (no Redis, no lock, no ngx.var), the same precedence. HTTP subsystem only.
-- Returns banned, reason, rank. banned is nil on a dict error, reason then holds the error.
utils.is_banned_local = function(ip, service)
	ip = ip_key(ip)
	local function read(key)
		local value, err = datastore:get(key)
		if value and err ~= "not found" then
			local reason, reason_data = value, nil
			local ok, ban_data = pcall(decode, value)
			if ok and type(ban_data) == "table" then
				reason = ban_data.reason or reason
				reason_data = ban_data.reason_data
			end
			return true, reason, reason_data
		elseif err ~= "not found" then
			return nil, "datastore:get() error: " .. tostring(err)
		end
		return false
	end

	local global_banned, global_reason, global_data = read("bans_ip_" .. ip)
	if global_banned == nil then
		return nil, global_reason, nil
	end
	local global_rank
	if global_banned then
		global_rank = is_lease(global_reason, global_data) and BAN_RANK.lease_global or BAN_RANK.explicit_global
	end
	if service then
		local banned, reason, reason_data = read("bans_service_" .. service .. "_ip_" .. ip)
		if banned == nil then
			return nil, reason, nil
		end
		if banned then
			local rank = is_lease(reason, reason_data) and BAN_RANK.lease_service or BAN_RANK.explicit_service
			if not global_rank or rank < global_rank then
				return true, reason, rank
			end
		end
	end
	if global_banned then
		return true, global_reason, global_rank
	end
	return false, "not banned", nil
end

-- The write behind utils.add_ban. keep_existing makes it insert-only; if_absent (which implies it) also takes back its
-- own local copy when Redis fails, because a ban Redis holds and this instance could not see must not be shadowed.
local function write_ban(ip, reason, ttl, service, country, ban_scope, reason_data, not_after, keep_existing, if_absent)
	-- The ban is stored under the canonical identity of the address, whatever spelling it came in
	ip = ipaddr.normalize(ip)
	if not ip then
		return false, "invalid IP address"
	end
	if ttl ~= nil then
		ttl = tonumber(ttl)
		if not ttl or ttl < 0 then
			return false, "invalid ban expiration"
		end
	end
	ban_scope = ban_scope == "service" and service and "service" or "global"

	if subsystem == "stream" then
		if if_absent then
			-- The API write that stream forwards to overwrites: it cannot honour an insert-only request
			return false, "if_absent is not supported from the stream subsystem"
		end
		return forward_stream_ban("/ban", {
			ip = ip,
			exp = ttl or 0,
			reason = reason,
			service = service or "unknown",
			country = country or "local",
			ban_scope = ban_scope,
			reason_data = reason_data or {},
		})
	end

	local ban_key = "bans_ip_" .. ip
	if ban_scope == "service" then
		ban_key = "bans_service_" .. service .. "_ip_" .. ip
	end
	local ban_data
	local use_redis, use_redis_err = utils.get_variable("USE_REDIS", false)
	local write_error
	local local_ok, local_err = with_ban_snapshot_lock(function()
		if not_after and wall_time() > not_after then
			return false, "ban mutation deadline expired"
		end
		if keep_existing then
			-- Cheap early exit that also keeps the ban epoch still; the NX add below is what is atomic.
			local existing, existing_err = datastore:get(ban_key)
			if existing and existing_err ~= "not found" then
				return true, "exists"
			end
		end
		local now = os.time()
		local expires_at = (not ttl or ttl == 0) and 0 or wall_time() + ttl
		local encoded_ok
		encoded_ok, ban_data = pcall(encode, {
			reason = reason,
			service = service or "unknown",
			date = now,
			country = country or "local",
			ban_scope = ban_scope,
			reason_data = reason_data or {},
			permanent = not ttl or ttl == 0,
			expires_at = expires_at,
		})
		if not encoded_ok then
			return false, "can't encode ban data : " .. tostring(ban_data)
		end
		local epoch, epoch_err = advance_ban_epoch()
		if not epoch then
			return false, epoch_err
		end
		local effective_ttl = (not ttl or ttl == 0) and nil or ttl
		if keep_existing then
			-- SET NX in the shared dict: an explicit ban written meanwhile by a writer that does not take
			-- this lock (the Redis cache fill of is_banned) still wins.
			local ok, err
			for _ = 1, 5 do
				ok, err = datastore.dict:add(ban_key, ban_data, effective_ttl)
				if ok or err ~= "no memory" then
					break
				end
			end
			if not ok then
				if err == "exists" then
					return true, "exists"
				end
				return false, "datastore.dict:add() error : " .. tostring(err)
			end
			return true, "success"
		end
		local ok, err = datastore:set_with_retries(ban_key, ban_data, effective_ttl)
		if not ok then
			write_error = "datastore:set_with_retries() error : " .. tostring(err)
			if use_redis ~= "yes" then
				return false, write_error
			end
			-- The other instances still need this ban: go on to Redis and report the local failure there.
			logger:log(WARN, write_error)
		end
		return true, "success"
	end)
	if not local_ok then
		return false, local_err
	end
	if local_err == "exists" then
		return true, "exists"
	end

	-- Takes back the copy written above, unless something replaced it meanwhile (an administrator's write stays).
	local function take_back_local_copy()
		with_ban_snapshot_lock(function()
			local current = datastore:get(ban_key)
			if current == ban_data and advance_ban_epoch() then
				datastore:delete(ban_key)
			end
			return true
		end)
	end

	if not use_redis then
		if if_absent then
			take_back_local_copy()
		end
		return nil, "can't get USE_REDIS variable : " .. tostring(use_redis_err)
	elseif use_redis ~= "yes" then
		return true, "success"
	end

	local error_prefix = write_error and write_error .. ". " or ""
	local clusterstore = require "bunkerweb.clusterstore":new()
	local ok, err = clusterstore:connect()
	if not ok then
		if if_absent then
			take_back_local_copy()
		end
		return false, error_prefix .. "can't connect to redis server : " .. err
	end
	local redis_key = rediskeys.ban(ban_key, rediskeys.cluster_mode())
	if not ttl or ttl == 0 then
		if keep_existing then
			ok, err = clusterstore:call("set", redis_key, ban_data, "NX")
		else
			ok, err = clusterstore:call("set", redis_key, ban_data)
		end
	elseif keep_existing then
		ok, err = clusterstore:call("set", redis_key, ban_data, "NX", "EX", ttl)
	else
		ok, err = clusterstore:call("set", redis_key, ban_data, "EX", ttl)
	end
	if not ok then
		clusterstore:close()
		if if_absent then
			take_back_local_copy()
		end
		return false, error_prefix .. "redis SET failed : " .. tostring(err), false
	end
	clusterstore:close()
	if keep_existing and ok == null then
		-- Redis already holds a ban for this key (another instance's, or an explicit one): it stands.
		take_back_local_copy()
		return true, "exists"
	end
	local published = ok == "OK" or ok == true
	if write_error then
		return false, error_prefix .. "Ban published to Redis", published
	end
	return true, "success", published
end

-- opts.keep_existing writes only when no ban of that key exists, in the shared dict and in Redis, and answers
-- true, "exists" otherwise. opts.if_absent is the same insert-only write under the contract plugins use: the first
-- result is "added", "exists" or "error" (then a message), and a Redis failure leaves no local copy. A table in the
-- deadline slot is the options. The third result reports the Redis SET acknowledgement, or nil if no ordinary SET was
-- attempted; with a Redis, a ban the local dict refused still reaches it and is reported as a failure with that status.
utils.add_ban = function(ip, reason, ttl, service, country, ban_scope, reason_data, not_after, opts)
	if type(not_after) == "table" then
		opts, not_after = not_after, nil
	end
	opts = type(opts) == "table" and opts or {}
	local if_absent = opts.if_absent == true
	local ok, msg, published = write_ban(
		ip,
		reason,
		ttl,
		service,
		country,
		ban_scope,
		reason_data,
		not_after,
		if_absent or opts.keep_existing == true,
		if_absent
	)
	if not if_absent then
		return ok, msg, published
	elseif ok == true then
		return msg == "exists" and "exists" or "added", msg
	end
	return "error", msg
end

-- Capability flag for plugins: add_ban accepts opts.if_absent
utils.ADD_BAN_IF_ABSENT = 1

utils.remove_ban = function(ip, service, ban_scope, not_after)
	-- Unban the canonical identity, whatever spelling the caller used
	ip = ipaddr.normalize(ip)
	if not ip then
		return false, "invalid IP address"
	end
	ban_scope = ban_scope == "service" and service and "service" or "global"

	-- True for the canonical key spelling and for any other spelling of the same address
	local function same_ip(spelling)
		return spelling == ip or (spelling:find(":", 1, true) ~= nil and ip_key(spelling) == ip)
	end

	-- A ban key (local spelling) of this address, global or service scope, in any spelling
	local function same_ban_key(key)
		if key:sub(1, 8) == "bans_ip_" then
			return same_ip(key:sub(9))
		end
		local _, spelling = key:match("^bans_service_(.*)_ip_(.+)$")
		return spelling ~= nil and same_ip(spelling)
	end

	if subsystem == "stream" then
		return forward_stream_ban("/unban", {
			ip = ip,
			service = service,
			ban_scope = ban_scope,
		})
	end

	local keys_to_delete
	local local_ok, local_err = with_ban_snapshot_lock(function()
		if not_after and wall_time() > not_after then
			return false, "unban mutation deadline expired"
		end
		local epoch, epoch_err = advance_ban_epoch()
		if not epoch then
			return false, epoch_err
		end

		keys_to_delete = {}
		if ban_scope == "service" then
			local key = "bans_service_" .. service .. "_ip_" .. ip
			keys_to_delete[#keys_to_delete + 1] = key
			datastore:delete(key)
			datastore:delete(BADBEHAVIOR_LOCAL_COUNTER_PREFIX .. service .. "_" .. ip)
			-- A ban an older version stored under another spelling of this address is the same ban
			local legacy_prefix = "bans_service_" .. service .. "_ip_"
			for _, k in ipairs(datastore:keys()) do
				if k:sub(1, #legacy_prefix) == legacy_prefix and k ~= key and same_ip(k:sub(#legacy_prefix + 1)) then
					keys_to_delete[#keys_to_delete + 1] = k
					datastore:delete(k)
				end
			end
		else
			local global_key = "bans_ip_" .. ip
			keys_to_delete[#keys_to_delete + 1] = global_key
			datastore:delete(global_key)

			local suffix = "_ip_" .. ip
			-- A global unban also clears every per-service counter, including the ones that never
			-- reached the threshold and therefore have no ban key of their own : state is state.
			-- The counter prefix already ends with "_", so the global counter key matches this
			-- suffix too and needs no separate delete.
			local counter_suffix = "_" .. ip
			-- datastore:keys() is get_keys(0), the whole zone with no 1024-key cap -- the same
			-- single pass the ban sweep above already pays for.
			for _, key in ipairs(datastore:keys()) do
				if key:sub(1, 8) == "bans_ip_" then
					-- Same ban stored by an older version under another spelling (expanded, upper case, mapped)
					if key ~= global_key and same_ip(key:sub(9)) then
						keys_to_delete[#keys_to_delete + 1] = key
						datastore:delete(key)
					end
				elseif key:sub(1, 13) == "bans_service_" and key:sub(-#suffix) == suffix then
					keys_to_delete[#keys_to_delete + 1] = key
					datastore:delete(key)
				elseif key:sub(1, 13) == "bans_service_" then
					-- Greedy: the IP never contains "_ip_", a service name might.
					local _, spelling = key:match("^bans_service_(.*)_ip_(.+)$")
					if spelling and same_ip(spelling) then
						keys_to_delete[#keys_to_delete + 1] = key
						datastore:delete(key)
					end
				elseif
					key:sub(1, #BADBEHAVIOR_LOCAL_COUNTER_PREFIX) == BADBEHAVIOR_LOCAL_COUNTER_PREFIX
					and key:sub(-#counter_suffix) == counter_suffix
				then
					datastore:delete(key)
				end
			end
		end
		return true, "success"
	end)
	if not local_ok then
		return false, local_err
	end

	local use_redis, err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		return nil, "can't get USE_REDIS variable : " .. err
	end
	if use_redis == "yes" then
		local clusterstore = require "bunkerweb.clusterstore":new()
		local ok, connect_err = clusterstore:connect()
		if not ok then
			logger:log(ERR, "can't connect to redis for unban: " .. connect_err)
			return false, "can't connect to redis for unban : " .. connect_err
		else
			local delete_err
			local cluster = rediskeys.cluster_mode()
			if ban_scope == "global" and cluster then
				-- Every ban key of the address, in any spelling an older version may have stored it under
				local found, scan_err = clusterstore:scan_primaries("bans_*ip_{*}", 100000)
				if not found then
					delete_err = "redis SCAN failed : " .. tostring(scan_err)
				else
					for _, key in ipairs(found) do
						local local_key = rediskeys.local_ban(key)
						if same_ban_key(local_key) then
							keys_to_delete[#keys_to_delete + 1] = local_key
						end
					end
				end
			elseif ban_scope == "global" then
				local cursor = "0"
				local seen_cursors = {}
				while true do
					local scanned, scan_err = clusterstore:call("scan", cursor, "MATCH", "bans_*ip_*", "COUNT", 100)
					local next_cursor = type(scanned) == "table" and tostring(scanned[1]) or nil
					if
						not scanned
						or type(scanned) ~= "table"
						or type(scanned[2]) ~= "table"
						or not next_cursor
						or not next_cursor:match("^%d+$")
					then
						delete_err = "redis SCAN failed : " .. tostring(scan_err)
						break
					end
					for _, key in ipairs(scanned[2]) do
						if same_ban_key(key) then
							keys_to_delete[#keys_to_delete + 1] = key
						end
					end
					cursor = next_cursor
					if cursor == "0" then
						break
					end
					if seen_cursors[cursor] then
						delete_err = "redis SCAN cursor did not advance"
						break
					end
					seen_cursors[cursor] = true
				end
			end
			-- Bad Behavior's counters ride the ban keys' DEL. No second SCAN : the service names
			-- come from the ban keys collected above, locally swept or SCANned out of Redis. That
			-- covers every service this IP was banned on and nothing else -- a per-service counter
			-- still under the threshold has no ban key to be named by, so it survives here and
			-- expires on its own COUNT_TIME. The local sweep above does not have that hole,
			-- because it walks the zone rather than the ban keys.
			if ban_scope == "service" and not ip:find(":", 1, true) then
				-- The mapped spelling an older version used for this client, the one key a service unban can name
				keys_to_delete[#keys_to_delete + 1] = "bans_service_" .. service .. "_ip_::ffff:" .. ip
			end
			local ban_key_count = #keys_to_delete
			if ban_scope == "service" then
				keys_to_delete[#keys_to_delete + 1] = rediskeys.badbehavior(ip, service, cluster)
			else
				keys_to_delete[#keys_to_delete + 1] = rediskeys.badbehavior(ip, nil, cluster)
				local seen_services = {}
				for index = 1, ban_key_count do
					local key = keys_to_delete[index]
					if key:sub(1, 13) == "bans_service_" and same_ban_key(key) then
						-- Greedy: the IP never contains "_ip_", a service name might.
						local name = key:match("^bans_service_(.*)_ip_.+$")
						if name and name ~= "" and not seen_services[name] then
							seen_services[name] = true
							keys_to_delete[#keys_to_delete + 1] = rediskeys.badbehavior(ip, name, cluster)
						end
					end
				end
			end
			for index = 1, ban_key_count do
				keys_to_delete[index] = rediskeys.ban(keys_to_delete[index], cluster)
			end
			-- One DEL for the whole key set instead of one round-trip per key. Per-key
			-- error attribution is lost, but it never worked : DEL on a missing key
			-- returns 0 and 0 is truthy in Lua, so the old test only ever fired on a
			-- real failure. Keep `not deleted` rather than `deleted == nil` -- call()
			-- returns nil on a socket error but `false` on a Redis RESP error, and both
			-- must be reported.
			-- ponytail: 512 keys per call, LuaJIT's unpack() argument ceiling is ~8000.
			-- Redis Cluster refuses (CROSSSLOT) a DEL whose keys sit on different slots, even when
			-- some of them do not exist. Every key of one IP shares its {ip} hash tag, but the
			-- IPv4-mapped legacy spelling is another tag, so delete per tag in cluster mode.
			local groups = { keys_to_delete }
			if cluster then
				local by_tag = {}
				groups = {}
				for _, key in ipairs(keys_to_delete) do
					local tag = key:match("{([^{}]+)}") or key
					if not by_tag[tag] then
						by_tag[tag] = {}
						groups[#groups + 1] = by_tag[tag]
					end
					by_tag[tag][#by_tag[tag] + 1] = key
				end
			end
			for _, group in ipairs(groups) do
				local total = #group
				local first = 1
				while first <= total and not delete_err do
					local last = math_min(first + 511, total)
					local deleted, call_err = clusterstore:call("del", unpack(group, first, last))
					if not deleted then
						delete_err = "redis DEL failed : " .. tostring(call_err)
					end
					first = last + 1
				end
				if delete_err then
					break
				end
			end
			clusterstore:close()
			if delete_err then
				return false, delete_err
			end
		end
	end
	return true, "success"
end

-- Removes one CrowdSec lease, and only while the key still holds that lease: reason "crowdsec" and
-- reason_data.lease_id equal to lease_id. It reads and deletes ONE key (bans_ip_<ip> for a global lease,
-- bans_service_<svc>_ip_<ip> for a service one), never the other scope, so a manual service ban on the
-- same IP survives a global lease removal -- remove_ban would take it along.
-- Returns "removed", "absent" or "changed" (the key now holds a newer lease or an explicit ban), or nil
-- and an error. Redis goes first, in one compare-and-delete EVAL (also valid in cluster mode: a single
-- key): deleting the shared copy before the local one means a request landing in between cannot cache
-- it back. The shared dict check runs under the ban snapshot lock like every ban mutation.
-- HTTP only: the stream VM has no lease keys to read and no reply channel for the three outcomes.
utils.remove_lease = function(ip, ban_scope, service, lease_id, not_after)
	if subsystem ~= "http" then
		return nil, "remove_lease is only available in the HTTP subsystem"
	end
	ip = ipaddr.normalize(ip)
	if not ip then
		return nil, "invalid IP address"
	end
	if type(lease_id) ~= "string" or #lease_id > 64 or not lease_id:match("^[%w_-]+$") then
		return nil, "invalid lease_id"
	end
	ban_scope = ban_scope == "service" and "service" or "global"
	if ban_scope == "service" and (type(service) ~= "string" or service == "") then
		return nil, "a service lease needs a service"
	end
	if not_after and wall_time() > not_after then
		return nil, "unban mutation deadline expired"
	end
	local ban_key = ban_scope == "service" and ("bans_service_" .. service .. "_ip_" .. ip) or ("bans_ip_" .. ip)

	local use_redis, err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		return nil, "can't get USE_REDIS variable : " .. tostring(err)
	end
	local redis_status, redis_err
	if use_redis == "yes" then
		local clusterstore = require "bunkerweb.clusterstore":new()
		local connected, connect_err = clusterstore:connect()
		if not connected then
			redis_err = "can't connect to redis for lease removal : " .. tostring(connect_err)
		else
			local reply, call_err = clusterstore:call(
				"eval",
				REMOVE_LEASE_SCRIPT,
				1,
				rediskeys.ban(ban_key, rediskeys.cluster_mode()),
				lease_id
			)
			clusterstore:close()
			if reply == "removed" or reply == "absent" or reply == "changed" then
				redis_status = reply
			else
				redis_err = "redis EVAL failed : " .. tostring(call_err or reply)
			end
		end
	end

	local shm_status, shm_err = with_ban_snapshot_lock(function()
		if not_after and wall_time() > not_after then
			return false, "unban mutation deadline expired"
		end
		local value, get_err = datastore:get(ban_key)
		if value and get_err ~= "not found" then
			local ok, data = pcall(decode, value)
			if
				ok
				and type(data) == "table"
				and data.reason == "crowdsec"
				and type(data.reason_data) == "table"
				and data.reason_data.lease_id == lease_id
			then
				local epoch, epoch_err = advance_ban_epoch()
				if not epoch then
					return false, epoch_err
				end
				datastore:delete(ban_key)
				return "removed"
			end
			return "changed"
		elseif get_err ~= "not found" then
			return false, "datastore:get() error : " .. tostring(get_err)
		end
		return "absent"
	end)
	if not shm_status then
		return nil, shm_err
	end
	if redis_err then
		return nil, redis_err
	end
	if shm_status == "changed" or redis_status == "changed" then
		return "changed"
	elseif shm_status == "removed" or redis_status == "removed" then
		return "removed"
	end
	return "absent"
end

utils.new_cachestore = function(ctx, pool)
	-- Check if redis is used
	local use_redis, err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		logger:log(ERR, "can't get USE_REDIS variable : " .. err)
		use_redis = false
	else
		use_redis = use_redis == "yes"
	end
	-- Instantiate
	return require "bunkerweb.cachestore":new(use_redis, ctx, pool == nil or pool)
end

local RELOG_INTERVAL = 3600
-- per worker, per subsystem; cache key -> { ts = <last logged>, err = <compile error> }
local bad_regexes = {}

-- os.time has no JIT recorder in LuaJIT (lib_os.c declares no LJLIB_REC), so calling it aborts
-- the enclosing trace. Keep it off the happy path: only the already-failed branches read it.
local os_time = os.time

local function log_bad_regex(regex, err, source)
	-- ngx.var is unavailable in init and init_worker and raises inside a timer. pcall guards the
	-- capability instead of enumerating phases, so a future caller in a new phase degrades to
	-- "-" rather than dying.
	local ok, server_name = pcall(function()
		return var.server_name
	end)
	-- %q escapes a newline as backslash plus a real newline, which would split this entry over
	-- two log lines; collapse it so the record stays parseable.
	local quoted = (("%q"):format(regex):gsub("\\\n", "\\n"))
	logger:log(
		ERR,
		("invalid regex for %s on server %s : %s (regex = %s)"):format(
			source or "an unidentified setting",
			(ok and server_name) or "-",
			err,
			quoted
		)
	)
end

local function relog_bad_regex(regex, bad, source)
	local now = os_time()
	if now - bad.ts >= RELOG_INTERVAL then
		bad.ts = now
		log_bad_regex(regex, bad.err, source)
	end
end

utils.regex_match = function(str, regex, options, source)
	local all_options = "o" .. (options or "")
	-- Compile validity depends on the flags, so the memo key includes them.
	local key = all_options .. "\0" .. regex
	local bad = bad_regexes[key]
	if bad then
		relog_bad_regex(regex, bad, source)
		return nil, bad.err
	end
	local match, err = re_match(str, regex, all_options)
	if err then
		-- ngx.re.match reports runtime failures through the same channel as compile failures,
		-- but a no-match returns nil with no error (lua-resty-core regex.lua:672-678), so an
		-- empty subject isolates compile failure exactly. Only that case is memoized.
		local _, probe_err = re_match("", regex, all_options)
		if probe_err then
			bad_regexes[key] = { ts = os_time(), err = probe_err }
		end
		log_bad_regex(regex, err, source)
		return nil, err
	end
	return match
end

utils.get_phases = function()
	return {
		"init",
		"init_worker",
		"set",
		"rewrite",
		"access",
		"content",
		"ssl_client_hello",
		"ssl_client_hello_default",
		"ssl_certificate",
		"ssl_certificate_default",
		"header",
		"log",
		"preread",
		"log_stream",
		"log_default",
		"timer",
		"init_workers",
	}
end

utils.is_cosocket_available = function()
	local phases = {
		"timer",
		"rewrite",
		"server_rewrite",
		"access",
		"content",
		"ssl_cert",
		"ssl_client_hello",
		"ssl_session_fetch",
		"preread",
	}
	local current_phase = get_phase()
	for _, phase in ipairs(phases) do
		if current_phase == phase then
			return true
		end
	end
	return false
end

-- A timeout counts as a connection error : the socket is either already dead (a read
-- timeout self-closes in lua-resty-redis) or has a half-written command in flight (a
-- send timeout does not), so it must never go back to the keepalive pool for the next
-- borrower to desync on. Callers use this to flip `healthy` off, which turns the next
-- close() into a hard close instead of a set_keepalive.
utils.is_connection_error = function(err)
	return err
		and (
			err:find("closed", 1, true)
			or err:find("broken pipe", 1, true)
			or err:find("connection reset", 1, true)
			or err:find("timeout", 1, true)
		)
end

-- A desynced reply stream: the bytes coming back no longer line up with the commands sent,
-- so nothing read off this socket can be trusted and it must not be reused as-is. Two shapes
-- reach callers. lua-resty-redis reports the wire form as `unknown prefix: "..."` -- the byte
-- it read where a RESP type marker belongs came from someone else's reply. clusterstore:call
-- reports the raising form as `redis client raised : ...` -- reading that same stream reached
-- string.byte with a non-string. is_connection_error matches neither by name, so callers that
-- only consult it recycle a poisoned socket (keepalive) or keep calling through it for the
-- rest of the cycle. Callers use this to condemn the socket and reconnect before retrying.
utils.is_protocol_error = function(err)
	return err ~= nil
		and (err:find("unknown prefix", 1, true) ~= nil or err:find("redis client raised", 1, true) ~= nil)
end

utils.is_oom_error = function(err)
	return err and err:find("OOM", 1, true) ~= nil
end

utils.kill_all_threads = function(threads)
	for _, thread in ipairs(threads) do
		local ok, err = kill(thread)
		if not ok then
			logger:log(ERR, "error while killing thread : " .. err)
		end
	end
end

utils.get_ctx_obj = function(obj, ctx)
	local vctx = ctx or ngx.ctx
	if vctx and vctx.bw then
		return vctx.bw[obj]
	end
	return nil
end

utils.read_files = function(files)
	local data = {}
	for _, file in ipairs(files) do
		local f, err = open(file, "r")
		if not f then
			return false, file .. " = " .. err
		end
		table.insert(data, f:read("*a"))
		f:close()
	end
	return true, data
end

utils.deduplicate_list = function(list)
	local seen = {}
	local deduped = {}
	for _, v in ipairs(list) do
		if not seen[v] then
			seen[v] = true
			table.insert(deduped, v)
		end
	end
	return deduped
end

return utils
