local ngx = ngx
local banlease = require "bunkerweb.banlease"
local cdatastore = require "bunkerweb.datastore"
local clogger = require "bunkerweb.logger"
local ipaddr = require "bunkerweb.ipaddr"
local mmdb = require "bunkerweb.mmdb"
local rediskeys = require "bunkerweb.rediskeys"

local cjson = require "cjson"
local ipmatcher = require "resty.ipmatcher"
local random = require "resty.random"
local resolver = require "resty.dns.resolver"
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
local math_min = math.min
local math_max = math.max

local datastore = cdatastore:new()
local internalstore

-- Failed DNS lookups are remembered here for DNS_FAILURE_CACHE_TIME seconds. The dict is local to the instance and
-- kept apart from the cachestore on purpose: nothing in it is an answer, and it must not travel through Redis.
-- It is nil on an older template : lookups then behave as they did before the failure memory.
local dns_failures = shared[subsystem == "http" and "dns_failures" or "dns_failures_stream"]

if subsystem == "http" then
	internalstore = cdatastore:new(shared.internalstore)
else
	internalstore = cdatastore:new(shared.internalstore_stream)
end

-- Cross-subsystem datastore for ban synchronization:
-- When running in HTTP, try to access the stream datastore (and vice versa).
-- Will be nil if the other subsystem's shared dict is not accessible.
local other_dict = subsystem == "http" and shared.datastore_stream or shared.datastore
local other_datastore = other_dict and cdatastore:new(other_dict) or nil

-- All local ban writers share this per-IP lock. safe_add cannot evict a live ban to make room for a lock.
local ban_lock_dict = subsystem == "http" and shared.datastore or shared.datastore_stream
local BAN_LOCK_TTL = 1
local BAN_LOCK_WAIT = 0.05
local BAN_LOCK_SLEEP = 0.001
local BAN_LOCK_SPINS = 256
local BAN_LOCK_SLEEP_PHASES = {
	rewrite = true,
	access = true,
	content = true,
	timer = true,
	preread = true,
	ssl_cert = true,
	ssl_session_fetch = true,
	ssl_client_hello = true,
}

-- Returns the token, or nil after logging. No caller mutates local ban state without it:
--   "write"   ordinary writers fail with BAN_LOCK_UNAVAILABLE and write nothing (logged at ERROR);
--   "cleanup" the if_absent ownership cleanup skips its removal;
--   "cache"   the Redis-hit cache write is skipped; the next lookup reads Redis again.
local BAN_LOCK_UNAVAILABLE = "ban lock unavailable"
local BAN_LOCK_OUTCOMES = {
	write = { ERR, "; nothing written" },
	cleanup = { WARN, "; skipping if_absent cleanup, local copies expire with their ttl" },
	cache = { WARN, "; skipping the cache write" },
}
local function acquire_ban_lock(ip, kind)
	local token, err = banlease.new_incarnation()
	if not ban_lock_dict or not ban_lock_dict.safe_add then
		err = "datastore unavailable"
	elseif token then
		local can_sleep = BAN_LOCK_SLEEP_PHASES[get_phase()] == true
		local attempts = can_sleep and (BAN_LOCK_WAIT / BAN_LOCK_SLEEP + 1) or BAN_LOCK_SPINS
		local deadline = ngx.now() + BAN_LOCK_WAIT
		for attempt = 1, attempts do
			local ok
			ok, err = ban_lock_dict:safe_add("ban_lock_" .. ip, token, BAN_LOCK_TTL)
			if ok then
				return token
			end
			if err ~= "exists" or attempt == attempts then
				break
			end
			if can_sleep then
				if ngx.now() >= deadline then
					break
				end
				ngx.sleep(BAN_LOCK_SLEEP)
			end
		end
	end
	local outcome = BAN_LOCK_OUTCOMES[kind]
	logger:log(outcome[1], "can't acquire local ban lock for " .. ip .. " : " .. tostring(err) .. outcome[2])
end

local function release_ban_lock(ip, token)
	-- Never release a successor's lock after our own holder expired. Neither check nor delete yields.
	if token and ban_lock_dict:get("ban_lock_" .. ip) == token then
		ban_lock_dict:delete("ban_lock_" .. ip)
	end
end

-- Short TTL for locally cached bans so unbans propagate from Redis within this window
local BAN_LOCAL_CACHE_TTL = 30

-- Bad Behavior's local per-IP abuse counters, purged by remove_ban along with the ban they produced
-- (issue #3818). The Redis spelling of the same state is owned by rediskeys.badbehavior.
-- ponytail: hard-coded because Bad Behavior is currently the only plugin with an accumulated abuse
-- counter; move it to a plugin-declared registry as soon as a second one appears.
--
-- Known limitation: this purge cannot reach a Stream service's counter from the HTTP VM, so for a
-- stream service running without Redis issue #3818 is NOT fixed. Bad Behavior's timer runs in the
-- Stream VM too and keeps its own counter in `datastore_stream`, a zone the HTTP VM cannot address
-- (`other_datastore` is nil there), and an unban only ever reaches the HTTP VM (bwcli, API, UI). With
-- Redis it self-heals : the next hit overwrites the local counter with the Redis one.
local BADBEHAVIOR_LOCAL_COUNTER_PREFIX = "plugin_badbehavior_count_"
-- Redis keys (newline separated) an unban of one address and scope has not had acknowledged yet, see remove_ban
local PENDING_UNBAN_PREFIX = "pending_unban_"
local function split_lines(text)
	local lines = {}
	for line in (text or ""):gmatch("[^\n]+") do
		lines[#lines + 1] = line
	end
	return lines
end

-- Pending Redis keys of failed unbans, one shared-dict entry per IP so a global unban finds the service ones without a
-- scan. One line per key: "generation<TAB>scope<TAB>key", the scope being "global" or "service_<name>". Written under
-- the per-IP lock only.
local function parse_pending(text)
	local records = {}
	for _, line in ipairs(split_lines(text)) do
		local gen, scope, key = line:match("^([^\t]*)\t([^\t]*)\t(.+)$")
		if key then
			records[#records + 1] = { gen = gen, scope = scope, key = key }
		end
	end
	return records
end

local function store_pending(store, pending_key, records)
	if #records == 0 then
		return store:delete(pending_key)
	end
	local lines = {}
	for i, record in ipairs(records) do
		lines[i] = record.gen .. "\t" .. record.scope .. "\t" .. record.key
	end
	return store:set_with_retries(pending_key, table.concat(lines, "\n"))
end

local utils = {}

utils.parse_duration = require("bunkerweb.duration").parse_duration

math.randomseed(os.time())

utils.get_variable = function(variable, site_search, ctx)
	-- Default site search to true
	if site_search == nil then
		site_search = true
	end
	-- Get global value
	local variables, err = internalstore:get("variables", true)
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

utils.has_variable = function(variable, value)
	-- Get global variable
	local variables, err = internalstore:get("variables", true)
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
	local variables, err = internalstore:get("variables", true)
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
	local variables, err = internalstore:get("variables", true)
	if not variables then
		return nil, "can't access variables " .. table.concat(vars, ", ") .. " from internalstore : " .. err
	end
	local result = {}
	-- Loop on scoped vars
	for scope, scoped_vars in pairs(variables) do
		result[scope] = {}
		-- Loop on vars
		for variable, value in pairs(scoped_vars) do
			for _, tvar in ipairs(vars) do
				if variable:find("^" .. tvar .. "_?[0-9]*$") then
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

-- Canonical identity of a client address: RFC 5952 text for IPv6, plain IPv4 for an IPv4-mapped IPv6 address.
-- nil when `ip` is not an address. Every ban, lease, counter and rate-limit key goes through it.
utils.normalize_ip = ipaddr.normalize

utils.is_ipv6 = function(ip)
	return parse_ipv6(ip)
end

local reserved_ipmatcher

utils.ip_is_global = function(ip)
	-- An IPv4-mapped IPv6 address is judged as the IPv4 address it carries
	ip = ip_key(ip)
	if not reserved_ipmatcher then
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
			-- ::ffff:0:0/96 is absent: an IPv4-mapped address is judged as the IPv4 address it carries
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
		-- Instantiate ipmatcher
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
	local variables, err = internalstore:get("variables", true)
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

-- Matched request data comes straight from the request, so one report can carry the whole body
-- several times over. Bound each item and the item count to keep the metrics stores small.
local REASON_MAX_ITEM_SIZE = 512
local REASON_MAX_ITEMS = 32

local function bound_reason_item(item)
	if #item <= REASON_MAX_ITEM_SIZE then
		return item
	end
	local cut = REASON_MAX_ITEM_SIZE
	-- Step back to a character boundary: a UTF-8 continuation byte is 10xxxxxx.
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
	local body_rule_id = modsecurity_reason and modsecurity_reason:match("^modsecurity%-body%-(980020[0-4])$")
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
				reason_data[data_type.key] = {}
				-- Split by |separator| pattern
				local remaining = env_data
				while remaining and remaining ~= "" do
					local separator_pos = remaining:find("|" .. env_unique_id_separator .. "|", 1, true)
					if separator_pos then
						local item = remaining:sub(1, separator_pos - 1)
						if item and item ~= "" and #reason_data[data_type.key] < REASON_MAX_ITEMS then
							table.insert(reason_data[data_type.key], bound_reason_item(item))
						end
						remaining = remaining:sub(separator_pos + #separator_pattern)
					else
						-- Last item (no separator after)
						if remaining and remaining ~= "" and #reason_data[data_type.key] < REASON_MAX_ITEMS then
							table.insert(reason_data[data_type.key], bound_reason_item(remaining))
						end
						break
					end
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
	-- unknown BunkerWeb denial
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

-- opts.local_only is the ClientHello-safe mode: worker LRU and shared dict reads only, no ngx.var, and every error
-- is returned instead of falling through to the next step.
utils.is_ip_whitelisted = function(ip, server_name, opts)
	local local_only = opts and opts.local_only
	if not ip then
		return nil, "ip is nil"
	end
	ip = ip_key(ip)
	-- Allow caller to provide service name; otherwise use current server_name
	if not local_only and (not server_name or server_name == "") then
		server_name = var.server_name
	end

	local variables, variables_err = internalstore:get("variables", true)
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
	local variables, err = internalstore:get("variables", true)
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
	-- By default perform ipv6 lookups (only if USE_IPV6=yes)
	if ipv6 == nil then
		ipv6 = true
	end
	local query_aaaa = force_ipv6 == true
	if ipv6 and not query_aaaa then
		-- luacheck: ignore 421
		local use_ipv6, err = utils.get_variable("USE_IPV6", false)
		if not use_ipv6 then
			logger:log(ERR, "can't get USE_IPV6 variable " .. err)
		else
			query_aaaa = use_ipv6 == "yes"
		end
	end
	-- Cache entries must match the qtype set; A-only lookups cannot serve AAAA clients.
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
		else
			if answers.errcode then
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
-- Fail-closed: resolver errors are logged and return nil. Empty/non-matching forward results
-- cannot confirm the suffix and are logged as a possible spoof when a plugin logger is supplied.
-- When no suffix is confirmed and a forward lookup failed (including the record type of the client's own family),
-- the third value is true : the check is incomplete and the caller must not cache the negative verdict.
utils.rdns_forward_confirmed = function(rdns_list, suffix_list, ctx, remote_addr, plugin_logger)
	if not rdns_list or not suffix_list then
		return nil
	end
	remote_addr = ip_key(remote_addr)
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

utils.get_asn = function(ip)
	ip = ip_key(ip)
	-- Check if mmdp is loaded
	if not mmdb.asn_db then
		return false, "mmdb asn not loaded"
	end
	-- Perform lookup
	local ok, result, err = pcall(mmdb.asn_db.lookup, mmdb.asn_db, ip)
	if not ok then
		return nil, result
	end
	if not result then
		return nil, err
	end
	return result.autonomous_system_number, "success"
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
		local variables, err = internalstore:get("variables", true)
		if not variables then
			logger:log(ERR, "can't get variables from internalstore : " .. err)
			return HTTP_FORBIDDEN
		end
		return tonumber(variables["global"]["DENY_HTTP_STATUS"]) or HTTP_FORBIDDEN
	end
	return HTTP_CLOSE
end

utils.get_security_mode = function(ctx)
	local security_mode, _ = utils.get_variable("SECURITY_MODE", true, ctx)
	if not security_mode then
		return "block"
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

-- Keys in precedence order with their ranks: explicit service, explicit global, lease service, lease global.
-- The service keys are left out without a service, the lease keys unless the caller wants them.
local function ban_keys(ip, server_name, with_leases)
	local keys, ranks = {}, {}
	local function add(key, rank)
		keys[#keys + 1] = key
		ranks[#ranks + 1] = rank
	end
	if server_name then
		add("bans_service_" .. server_name .. "_ip_" .. ip, banlease.RANK.explicit_service)
	end
	add("bans_ip_" .. ip, banlease.RANK.explicit_global)
	if with_leases then
		if server_name then
			add(banlease.lease_key(ip, server_name), banlease.RANK.lease_service)
		end
		add(banlease.lease_key(ip), banlease.RANK.lease_global)
	end
	return keys, ranks
end

-- A lease copy only counts while it embeds the lease epoch currently stored for the IP. The stream VM has no
-- epochs (banlease.meta() is nil) and accepts the copy as is.
local function lease_copy_valid(ip, ban_data)
	if not banlease.meta() then
		return true
	end
	local epoch = banlease.lease_epoch(ip, false)
	return epoch ~= nil and type(ban_data) == "table" and ban_data.lease_epoch == epoch
end

-- A multi-key command refused while a Redis Cluster slot migrates ("TRYAGAIN Multiple keys request ...")
local function is_tryagain_error(err)
	return type(err) == "string" and err:sub(1, 8) == "TRYAGAIN"
end

-- Single-key twin of the lookup script, same reply shape. A Redis Cluster refuses the script (TRYAGAIN) while the
-- slot of the keys migrates, but a GET on one key follows ASK and MOVED. With leases on, the last key is the epoch.
local function read_ban_keys_singly(clusterstore, redis_keys, lease_on)
	local last, epoch = #redis_keys, nil
	if lease_on then
		last = last - 1
		local value, err = clusterstore:call("get", redis_keys[#redis_keys])
		if value == nil or value == false then
			return nil, tostring(err)
		end
		epoch = value
	end
	for i = 1, last do
		local value, err = clusterstore:call("get", redis_keys[i])
		if value == nil or value == false then
			return nil, tostring(err)
		end
		if value ~= null then
			local ttl, ttl_err = clusterstore:call("ttl", redis_keys[i])
			if type(ttl) ~= "number" then
				return nil, tostring(ttl_err)
			end
			-- -2: the key expired between the two reads, which is a miss
			if ttl ~= -2 then
				return { value, ttl, i, epoch }
			end
		end
	end
	return { null, -2, 0, epoch }
end

utils.is_banned = function(ip, server_name, ctx)
	ip = ip_key(ip)
	-- Get Redis config once
	local use_redis, err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		return nil, "can't get USE_REDIS variable: " .. err, nil, nil
	end
	use_redis = use_redis == "yes"

	-- Settings are read through a context that never falls back to ngx.var
	local vctx = ctx or { bw = { server_name = server_name } }
	local lease_on = false
	local refresh = utils.get_variable("CROWDSEC_BAN_REFRESH", true, vctx)
	refresh = refresh and utils.parse_duration(refresh, "s")
	if refresh and refresh > 0 then
		lease_on = true
	end
	-- Captured before any lookup, never created here
	local lease_before = lease_on and banlease.lease_epoch(ip, false) or nil
	-- Resolved markers only have a consumer when TLS drop is on, and only with Redis (without it the ClientHello
	-- check reads the local keys itself)
	local publish_service, publish_global = false, false
	if ctx and use_redis then
		publish_service = (utils.get_variable("BANS_TLS_DROP_REASONS", true, vctx) or "") ~= "" and server_name ~= nil
		publish_global = (utils.get_variable("BANS_TLS_DROP_REASONS", false) or "") ~= ""
	end
	local marker_before
	if publish_service or publish_global then
		marker_before = banlease.marker_epoch(ip, true)
	end
	if ctx and ctx.bw then
		ctx.bw.cs_lease_epoch_seen = true
	end

	-- Publish the resolved verdict for the ClientHello check, only when no ban mutation ran during the lookup.
	-- The marker never lives longer than the local copy the verdict came from.
	local function publish_marker(rank, reason, cap)
		local id = banlease.reason_id(reason)
		if not marker_before or not id or type(cap) ~= "number" or cap < 1 then
			return
		end
		if banlease.marker_epoch(ip, false) ~= marker_before then
			return
		end
		if publish_service then
			banlease.write_marker(server_name, ip, id, rank, marker_before, cap)
		end
		if publish_global and (rank == banlease.RANK.explicit_global or rank == banlease.RANK.lease_global) then
			banlease.write_marker("", ip, id, rank, marker_before, cap)
		end
	end

	-- Check local bans before opening a Redis connection.
	local function check_ban(key, rank)
		-- Check local datastore first
		local value
		value, err = datastore:get(key)
		if value and err ~= "not found" then
			local reason = value
			local reason_data
			local ok, ban_data = pcall(decode, value)
			if ok and type(ban_data) == "table" then
				reason = ban_data.reason or reason
				reason_data = ban_data.reason_data
			end

			-- A lease copy from an older epoch counts as absent
			if rank >= banlease.RANK.lease_service and not lease_copy_valid(ip, ok and ban_data or nil) then
				return false, "not banned", nil, nil
			end

			local ttl
			-- luacheck: ignore 311
			ok, ttl = datastore:ttl(key)

			-- Check if this is a permanent ban (ttl = 0)
			local is_permanent = false
			if ok and ban_data and ban_data.permanent then
				is_permanent = ban_data.permanent
			end

			-- If permanent, override ttl to 0 for consistency
			if is_permanent then
				ttl = 0
			end

			return true, reason, ttl or 0, reason_data
		elseif err ~= "not found" then
			return nil, "datastore:get() error: " .. tostring(err), nil, nil
		end

		return false, "not banned", nil, nil
	end

	local keys, ranks = ban_keys(ip, server_name, lease_on)
	local banned, local_reason, ttl, local_reason_data
	local local_rank
	local missing, missing_ranks = {}, {}
	for i, key in ipairs(keys) do
		banned, local_reason, ttl, local_reason_data = check_ban(key, ranks[i])
		if banned or banned == nil then
			local_rank = ranks[i]
			-- Earlier Redis misses must resolve before a lower-priority local verdict.
			break
		end
		missing[#missing + 1] = key
		missing_ranks[#missing_ranks + 1] = ranks[i]
	end
	-- Remaining validity of the local copy behind a local verdict, for the marker lifetime
	local function local_marker_cap()
		if type(ttl) ~= "number" then
			return nil
		end
		return ttl > 0 and math_min(ttl, BAN_LOCAL_CACHE_TTL) or BAN_LOCAL_CACHE_TTL
	end
	if not use_redis or #missing == 0 then
		if banned and use_redis then
			publish_marker(local_rank, local_reason, local_marker_cap())
		end
		return banned, local_reason, ttl, local_reason_data
	end
	keys = missing
	-- A local ban holds even when Redis cannot tell whether a higher-priority one exists.
	local function redis_failed(msg)
		if banned then
			return banned, local_reason, ttl, local_reason_data
		end
		return nil, msg, nil, nil
	end

	local clusterstore = require "bunkerweb.clusterstore":new()
	local connected, connect_err = clusterstore:connect(true)
	if not connected then
		return redis_failed("can't connect to redis: " .. connect_err)
	end
	-- With leases on, the epoch key rides along as the last KEY of the same slot
	local redis_script
	if lease_on then
		redis_script = [[
			local epoch = redis.pcall("GET", KEYS[#KEYS])
			if type(epoch) == "table" and epoch["err"] ~= nil then
				return {err = epoch["err"]}
			end
			for i = 1, #KEYS - 1 do
				local key = KEYS[i]
				local ret_get = redis.pcall("GET", key)
				if type(ret_get) == "table" and ret_get["err"] ~= nil then
					return {err = ret_get["err"]}
				end
				local ret_ttl = redis.pcall("TTL", key)
				if type(ret_ttl) == "table" and ret_ttl["err"] ~= nil then
					return {err = ret_ttl["err"]}
				end
				if ret_get ~= false then
					return {ret_get, ret_ttl, i, epoch}
				end
			end
			return {false, -2, 0, epoch}
		]]
	else
		redis_script = [[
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
					return {ret_get, ret_ttl, i}
				end
			end
			return {false, -2, 0}
		]]
	end
	-- Redis names may differ from the local ones (cluster hash tags); the hit index still
	-- points into the local keys list below.
	local cluster = rediskeys.cluster_mode()
	local redis_keys = {}
	for i, key in ipairs(keys) do
		redis_keys[i] = rediskeys.ban(key, cluster)
	end
	if lease_on then
		redis_keys[#redis_keys + 1] = rediskeys.cs_epoch(ip, cluster)
	end
	-- No TRYAGAIN retry for the script: a slot can stay migrating far longer than any retry budget, so the
	-- single-key twin below answers at once.
	clusterstore.tryagain_retries = 0
	local data, script_err = clusterstore:call("eval", redis_script, #redis_keys, unpack(redis_keys))
	if not data and clusterstore.cluster_mode and is_tryagain_error(script_err) then
		data, script_err = read_ban_keys_singly(clusterstore, redis_keys, lease_on)
	end
	clusterstore:close()
	if not data then
		return redis_failed("redis call error: " .. script_err)
	elseif data.err then
		return redis_failed("redis script error: " .. data.err)
	end
	if lease_on and ctx and ctx.bw then
		-- false means checked and absent, nil (never set) means Redis was not asked
		ctx.bw.cs_redis_epoch = (data[4] ~= null and data[4]) or false
	end
	if data[1] ~= null then
		-- Cache locally with a short TTL so unbans propagate within BAN_LOCAL_CACHE_TTL seconds.
		-- For permanent bans (redis_ttl <= 0), also use BAN_LOCAL_CACHE_TTL to re-validate periodically.
		local redis_ttl = data[2]
		local cache_ttl = redis_ttl > 0 and math_min(redis_ttl, BAN_LOCAL_CACHE_TTL) or BAN_LOCAL_CACHE_TTL
		-- The script reports which key hit as an index into the keys it was given; never
		-- trust it blindly, a nil key would be written as the cache entry.
		local hit_key = keys[data[3]]
		local hit_rank = missing_ranks[data[3]]
		-- The lock only guards the local cache write; every verdict below holds without it
		local lock_token = hit_key and acquire_ban_lock(ip, "cache")
		if hit_key then
			if hit_rank >= banlease.RANK.lease_service and banlease.meta() then
				-- The copy of a lease must embed an epoch that no removal moved while this lookup yielded
				local chosen = lease_before
				if banlease.lease_epoch(ip, false) ~= lease_before then
					release_ban_lock(ip, lock_token)
					return false, "not banned", nil, nil
				elseif chosen == nil then
					-- A failed create-only add means another worker created the epoch meanwhile, maybe a removal
					chosen = banlease.create_lease_epoch(ip)
					if chosen == nil then
						release_ban_lock(ip, lock_token)
						return false, "not banned", nil, nil
					end
				end
				local ok_lease, lease_data = pcall(decode, data[1])
				if lock_token and ok_lease and type(lease_data) == "table" then
					lease_data.lease_epoch = chosen
					local cache_value = encode(lease_data)
					local ok_cache, cache_err = datastore:set_with_retries(hit_key, cache_value, cache_ttl)
					if not ok_cache then
						logger:log(WARN, "datastore:set_with_retries() error: " .. cache_err)
					end
					-- Post-write fence: a removal that ran between the check and the write wins
					if banlease.lease_epoch(ip, false) ~= chosen then
						datastore:delete(hit_key)
						release_ban_lock(ip, lock_token)
						return false, "not banned", nil, nil
					end
				end
			elseif lock_token then
				local ok_cache, cache_err = datastore:set_with_retries(hit_key, data[1], cache_ttl)
				if not ok_cache then
					logger:log(WARN, "datastore:set_with_retries() error: " .. cache_err)
				end
			end
			release_ban_lock(ip, lock_token)
		else
			logger:log(WARN, "ban script returned an unknown key index: " .. tostring(data[3]))
		end

		-- Parse ban data to extract reason and optional reason_data
		local reason = data[1]
		local reason_data
		local ok, ban_data = pcall(decode, data[1])
		if ok and type(ban_data) == "table" then
			reason = ban_data.reason or reason
			reason_data = ban_data.reason_data
		end

		if hit_rank then
			publish_marker(hit_rank, reason, cache_ttl)
		end
		-- Redis TTL for permanent keys is -1; normalize to 0
		return true, reason, math_max(redis_ttl, 0), reason_data
	end

	if banned then
		publish_marker(local_rank, local_reason, local_marker_cap())
	end
	return banned, local_reason, ttl, local_reason_data
end

-- Local-only twin of is_banned for the ClientHello: same precedence and lease epoch rule, dict reads only.
-- Returns banned, reason, rank. banned is nil on a dict error, reason then holds the error.
utils.is_banned_local = function(ip, service)
	ip = ip_key(ip)
	local keys, ranks = ban_keys(ip, service, true)
	for i, key in ipairs(keys) do
		local value, err = datastore:get(key)
		if value and err ~= "not found" then
			local reason = value
			local ok, ban_data = pcall(decode, value)
			if ok and type(ban_data) == "table" then
				reason = ban_data.reason or reason
			end
			if ranks[i] < banlease.RANK.lease_service or lease_copy_valid(ip, ok and ban_data or nil) then
				return true, reason, ranks[i]
			end
		elseif err ~= "not found" then
			return nil, "datastore:get() error: " .. tostring(err), nil
		end
	end
	return false, "not banned", nil
end

-- Explicit ban mutations fence the resolved markers of the IP at start and at completion. The bump only happens when
-- a marker epoch already exists, so nothing is allocated while TLS drop is off.
local function bump_markers(ip)
	if type(ip) == "string" then
		banlease.bump_marker_epoch_if_present(ip)
	end
end

-- The key, the stored record and the local ttl of a ban. The ip is already canonical.
local function ban_record(ip, reason, ttl, service, country, ban_scope, reason_data)
	-- Determine ban key based on scope
	local ban_key = "bans_ip_" .. ip
	if ban_scope == "service" and service then
		ban_key = "bans_service_" .. service .. "_ip_" .. ip
	end

	local record = {
		reason = reason,
		ban_id = reason == "bad behavior" and type(reason_data) == "table" and reason_data.ban_id or nil,
		service = service or "unknown",
		date = os.time(),
		country = country or "local",
		ban_scope = ban_scope or "global",
		reason_data = reason_data or {},
		permanent = not ttl or ttl == 0,
	}

	-- Convert 0 TTL to nil for permanent bans in local datastore
	return ban_key, record, (not ttl or ttl == 0) and nil or ttl
end

local function add_ban(ip, reason, ttl, service, country, ban_scope, reason_data)
	-- Validate the address and store the ban under its canonical identity, whatever spelling it came in
	ip = ipaddr.normalize(ip)
	if not ip then
		return false, "invalid IP address"
	end

	local ban_key, record, effective_ttl = ban_record(ip, reason, ttl, service, country, ban_scope, reason_data)

	local ban_data = encode(record)
	local use_redis, setting_err = utils.get_variable("USE_REDIS", false)

	local lock_token = acquire_ban_lock(ip, "write")
	if not lock_token then
		return false, BAN_LOCK_UNAVAILABLE
	end
	local primary_ok, primary_err = datastore:set_with_retries(ban_key, ban_data, effective_ttl)
	local write_error
	if not primary_ok then
		write_error = "datastore:set_with_retries() error : " .. tostring(primary_err)
		if use_redis ~= "yes" then
			release_ban_lock(ip, lock_token)
			return false, write_error
		end
		-- Other nodes still need the ban. Report the local failure even if Redis accepts it.
		logger:log(WARN, write_error)
	end

	-- The other subsystem's copy is best effort when its datastore is visible.
	if other_datastore then
		local ok2, err2 = other_datastore:set_with_retries(ban_key, ban_data, effective_ttl)
		if not ok2 then
			local warning = "other datastore set_with_retries() error: " .. tostring(err2)
			logger:log(WARN, warning)
			write_error = write_error or warning
		end
	end

	release_ban_lock(ip, lock_token)

	-- Set on redis
	if not use_redis then
		return nil, "can't get USE_REDIS variable : " .. setting_err
	elseif use_redis ~= "yes" then
		return true, "success"
	end

	local error_prefix = write_error and write_error .. ". " or ""
	local clusterstore = require "bunkerweb.clusterstore":new()
	local ok, err = clusterstore:connect()
	if not ok then
		-- The configuration refuses Redis, so the local ban above is the whole ban.
		if clusterstore.config_error then
			return primary_ok, write_error or "success"
		end
		return false, error_prefix .. "can't connect to redis server : " .. err
	end

	-- For Redis, set without expiration if permanent, otherwise with EX and ttl
	if not ttl or ttl == 0 then
		ok, err = clusterstore:call("set", rediskeys.ban(ban_key, rediskeys.cluster_mode()), ban_data)
	else
		ok, err = clusterstore:call("set", rediskeys.ban(ban_key, rediskeys.cluster_mode()), ban_data, "EX", ttl)
	end

	clusterstore:close()
	if not ok then
		return false, error_prefix .. "redis SET failed : " .. err, false
	end
	return primary_ok, write_error and error_prefix .. "Ban published to Redis" or "success", ok == "OK" or ok == true
end

-- KEYS[1] ban key ; ARGV[1] the exact value one if_absent call wrote. The value carries that call's random id, so the
-- key is deleted only while it is still our own write: an administrator's SET over it is never removed.
local DELETE_OWN_BAN_SCRIPT = [[
	if redis.call("GET", KEYS[1]) == ARGV[1] then
		return redis.call("DEL", KEYS[1])
	end
	return 0
]]

-- Insert-only twin of add_ban: it never replaces a ban of either store and never leaves a local copy next to a Redis
-- ban it could not see. Returns "added" | "exists" | "error", then a message. In this order:
--   1. the primary local copy exists: "exists", nothing written;
--   2. Redis on: SET NX with a value that carries a random id; NX fails: "exists", nothing written locally; Redis
--      erroring or in an unknown state: "error", nothing written locally (Redis may hold a ban we could not see);
--   3. the primary local copy with the datastore's atomic add, then every other local copy with add too. When the add
--      finds the key filled since step 1 (an administrative write), our own Redis key is removed by a compare-and-
--      delete and the local value is left alone;
--   4. Redis on: recheck ownership after both adds; a changed/missing key or read error removes only our local copies.
-- Redis off: steps 1 and 3 only.
local function add_ban_if_absent(ip, reason, ttl, service, country, ban_scope, reason_data)
	ip = ipaddr.normalize(ip)
	if not ip then
		return "error", "invalid IP address"
	end
	local ban_key, record, effective_ttl = ban_record(ip, reason, ttl, service, country, ban_scope, reason_data)
	-- ban_record answers 0 for a permanent ban, which SET ... EX would refuse
	if not effective_ttl or effective_ttl <= 0 then
		effective_ttl = nil
	end

	local current, get_err = datastore:get(ban_key)
	if current ~= nil then
		return "exists", "a ban already exists"
	elseif get_err ~= "not found" then
		return "error", "datastore:get() error : " .. tostring(get_err)
	end

	local use_redis, redis_setting_err = utils.get_variable("USE_REDIS", false)
	if not use_redis then
		return "error", "can't get USE_REDIS variable : " .. tostring(redis_setting_err)
	end

	local clusterstore, redis_key
	if use_redis == "yes" then
		local id, id_err = banlease.new_incarnation()
		if not id then
			return "error", "can't draw a random id : " .. tostring(id_err)
		end
		record.nonce = id
	end
	local ban_data = encode(record)

	if use_redis == "yes" then
		clusterstore = require "bunkerweb.clusterstore":new()
		local connected, connect_err = clusterstore:connect()
		if not connected then
			return "error", "can't connect to redis server : " .. tostring(connect_err)
		end
		redis_key = rediskeys.ban(ban_key, rediskeys.cluster_mode())
		local reply, set_err
		if effective_ttl then
			reply, set_err = clusterstore:call("set", redis_key, ban_data, "NX", "EX", effective_ttl)
		else
			reply, set_err = clusterstore:call("set", redis_key, ban_data, "NX")
		end
		if reply == null then
			clusterstore:close()
			return "exists", "a ban already exists in redis"
		elseif reply ~= "OK" then
			clusterstore:close()
			return "error", "redis SET NX failed : " .. tostring(set_err)
		end
	end

	local lock_token = acquire_ban_lock(ip, "write")
	local ok, add_err
	if lock_token then
		ok, add_err = datastore:add_with_retries(ban_key, ban_data, effective_ttl)
	else
		-- No local copy without the lock: undo our Redis key below and report the failure
		add_err = BAN_LOCK_UNAVAILABLE
	end
	if not ok then
		release_ban_lock(ip, lock_token)
		if clusterstore then
			local reply, del_err = clusterstore:call("eval", DELETE_OWN_BAN_SCRIPT, 1, redis_key, ban_data)
			if reply == nil or reply == false then
				logger:log(
					WARN,
					"can't remove the redis ban of a rejected if_absent write, it expires with its ttl : "
						.. tostring(del_err)
				)
			end
			clusterstore:close()
		end
		if add_err == "exists" then
			return "exists", "a ban was written meanwhile"
		end
		return "error", "datastore:add_with_retries() error : " .. tostring(add_err)
	end
	-- The other subsystem's copy, create-only too: a copy an administrator wrote meanwhile stays
	if other_datastore then
		local ok2, err2 = other_datastore:add_with_retries(ban_key, ban_data, effective_ttl)
		if not ok2 and err2 ~= "exists" then
			logger:log(WARN, "other datastore add_with_retries() error: " .. tostring(err2))
		end
	end
	release_ban_lock(ip, lock_token)
	if clusterstore then
		local value, read_err = clusterstore:call("get", redis_key)
		clusterstore:close()
		if value ~= ban_data then
			-- The lock keeps a concurrent local administrator between our ownership read and delete from being erased.
			lock_token = acquire_ban_lock(ip, "cleanup")
			if not lock_token then
				return "exists", "local cleanup skipped because the ban lock is unavailable"
			end
			for _, store in ipairs({ datastore, other_datastore }) do
				if store:get(ban_key) == ban_data then
					store:delete(ban_key)
				end
			end
			release_ban_lock(ip, lock_token)
			if value == nil or value == false then
				return "error", "redis ownership GET failed : " .. tostring(read_err)
			end
			return "exists", "the redis ban changed meanwhile"
		end
	end
	return "added", "success"
end

-- opts.if_absent writes the ban only when no ban of that address and scope exists in either store and returns
-- "added" | "exists" | "error" (see add_ban_if_absent). Without it, the write still overwrites; only its local writes
-- take the per-IP lock. The third result reports Redis SET acknowledgement, or nil if no ordinary SET was attempted.
utils.add_ban = function(ip, reason, ttl, service, country, ban_scope, reason_data, opts)
	ip = ip_key(ip)
	bump_markers(ip)
	local ok, msg, published
	if opts and opts.if_absent then
		ok, msg = add_ban_if_absent(ip, reason, ttl, service, country, ban_scope, reason_data)
	else
		ok, msg, published = add_ban(ip, reason, ttl, service, country, ban_scope, reason_data)
	end
	bump_markers(ip)
	return ok, msg, published
end

-- Capability flag for plugins: add_ban accepts opts.if_absent
utils.ADD_BAN_IF_ABSENT = 1

local function remove_ban(ip, service, ban_scope)
	-- Validate the address and unban its canonical identity, whatever spelling it came in
	ip = ipaddr.normalize(ip)
	if not ip then
		return false, "invalid IP address"
	end

	-- Set default scope to global
	if not ban_scope then
		ban_scope = "global"
	end

	-- Local keys to delete, named by the sweeps below. The scans run outside the per-IP lock; the deletions all
	-- happen in one locked section, so a lock timeout fails the unban before anything is deleted, locally or in Redis.
	local local_keys = {}
	local seen_local_keys = {}
	local function delete_local(key)
		if not seen_local_keys[key] then
			seen_local_keys[key] = true
			local_keys[#local_keys + 1] = key
		end
	end

	-- Collect keys to delete, then remove them from local datastores FIRST.
	-- This ensures unbans take effect locally even if Redis is unreachable.
	local keys_to_delete = {}
	-- Services whose Bad Behavior Redis counter a global unban deletes, named by the swept ban keys and counters.
	local counter_services = {}
	local seen_counter_services = {}
	local function add_counter_service(name)
		if name ~= "" and not seen_counter_services[name] then
			seen_counter_services[name] = true
			counter_services[#counter_services + 1] = name
		end
	end
	-- Bans stored by an older version under another spelling of this address (expanded, upper case, mapped) are
	-- the same ban: the sweep below names them by what they normalize to, so they go too, locally and in Redis.
	-- A legacy spelling that only lives in Redis cannot be listed from here and stays until its TTL expires.
	local function same_ip(spelling)
		return spelling == ip or (spelling:find(":", 1, true) ~= nil and ip_key(spelling) == ip)
	end
	if ban_scope == "service" and service then
		local ban_key = "bans_service_" .. service .. "_ip_" .. ip
		keys_to_delete[#keys_to_delete + 1] = ban_key
		delete_local(ban_key)
		delete_local(BADBEHAVIOR_LOCAL_COUNTER_PREFIX .. service .. "_" .. ip)
		local service_prefix = "bans_service_" .. service .. "_ip_"
		local function sweep_service(store)
			for _, k in ipairs(store:keys()) do
				if
					k:sub(1, #service_prefix) == service_prefix
					and k ~= ban_key
					and same_ip(k:sub(#service_prefix + 1))
				then
					keys_to_delete[#keys_to_delete + 1] = k
					delete_local(k)
				end
			end
		end
		sweep_service(datastore)
		if other_datastore then
			sweep_service(other_datastore)
		end
	else
		-- Delete global ban
		local global_key = "bans_ip_" .. ip
		keys_to_delete[#keys_to_delete + 1] = global_key
		delete_local(global_key)

		-- Delete all service-specific bans for this IP. Bad Behavior counters go too, including the
		-- per-service ones that never reached the threshold and so have no ban key. The counter prefix
		-- ends with "_", so the global counter key matches counter_suffix as well.
		local counter_suffix = "_" .. ip
		local function sweep(store)
			for _, k in ipairs(store:keys()) do
				if k:sub(1, 8) == "bans_ip_" then
					if k ~= global_key and same_ip(k:sub(9)) then
						keys_to_delete[#keys_to_delete + 1] = k
						delete_local(k)
					end
				elseif k:sub(1, 13) == "bans_service_" then
					-- Greedy: the IP never contains "_ip_", a service name might.
					local name, spelling = k:match("^bans_service_(.*)_ip_(.+)$")
					if name and same_ip(spelling) then
						keys_to_delete[#keys_to_delete + 1] = k
						add_counter_service(name)
						delete_local(k)
					end
				elseif
					k:sub(1, #BADBEHAVIOR_LOCAL_COUNTER_PREFIX) == BADBEHAVIOR_LOCAL_COUNTER_PREFIX
					and k:sub(-#counter_suffix) == counter_suffix
				then
					-- Empty for the global counter key, which add_counter_service skips.
					add_counter_service(k:sub(#BADBEHAVIOR_LOCAL_COUNTER_PREFIX + 1, #k - #counter_suffix))
					delete_local(k)
				end
			end
		end
		sweep(datastore)
		if other_datastore then
			sweep(other_datastore)
		end
	end

	-- Redis keys this unban names. The pending records of its scope join them below, so a retry of the same unban
	-- deletes what the failed one could not; a global unban also takes the records of every service scope. A
	-- service-scoped unban never touches another scope's records: a ban renewed since that scope failed is not its to
	-- delete. A retry of the same scope does delete a renewed ban: the request still means "remove this ban".
	local use_redis, err = utils.get_variable("USE_REDIS", false)
	local redis_keys = {}
	local pending_key
	local scope = (ban_scope == "service" and service) and ("service_" .. service) or "global"
	if use_redis == "yes" then
		local cluster = rediskeys.cluster_mode()
		pending_key = PENDING_UNBAN_PREFIX .. ip
		for _, key in ipairs(keys_to_delete) do
			redis_keys[#redis_keys + 1] = rediskeys.ban(key, cluster)
		end
		-- Bad Behavior's Redis counters. A global unban names the services from the swept ban keys and
		-- local counters: increase() always writes the local counter, so a service still under the
		-- threshold, with no ban key, is named too.
		if ban_scope == "service" and service then
			redis_keys[#redis_keys + 1] = rediskeys.badbehavior(ip, service, cluster)
		else
			redis_keys[#redis_keys + 1] = rediskeys.badbehavior(ip, nil, cluster)
			for _, name in ipairs(counter_services) do
				redis_keys[#redis_keys + 1] = rediskeys.badbehavior(ip, name, cluster)
			end
		end
	end

	-- The pending entry is read and written under the per-IP lock. Every record this call adds or re-adds takes a
	-- new generation, its first lock token (unique per call); the acknowledgement below removes a record only if the
	-- generation it read is still the current one, so an unban that re-added the key meanwhile keeps its record.
	local lock_token = acquire_ban_lock(ip, "write")
	if not lock_token then
		return false, BAN_LOCK_UNAVAILABLE
	end
	for _, key in ipairs(local_keys) do
		datastore:delete(key)
		if other_datastore then
			other_datastore:delete(key)
		end
	end
	local read_gens = {}
	if pending_key then
		-- The local keys that named the Redis ones are gone: keep them until Redis acknowledges, as a retry could
		-- not find them again. Shared by every worker, so the retry may land on another one.
		local own = {}
		for _, key in ipairs(redis_keys) do
			own[key] = true
		end
		local records = {}
		local to_delete = {}
		local queued = {}
		for _, record in ipairs(parse_pending(datastore:get(pending_key))) do
			if record.scope ~= scope and scope ~= "global" then
				-- another scope's record: kept as it is, retried by its own scope or a global unban
				records[#records + 1] = record
			else
				if not queued[record.key] then
					queued[record.key] = true
					to_delete[#to_delete + 1] = record.key
				end
				if record.scope == scope and own[record.key] then
					-- re-added by this call: same place, new generation
					record.gen = lock_token
					own[record.key] = nil
				end
				read_gens[record.scope .. "\t" .. record.key] = record.gen
				records[#records + 1] = record
			end
		end
		for _, key in ipairs(redis_keys) do
			if own[key] then
				own[key] = nil
				read_gens[scope .. "\t" .. key] = lock_token
				records[#records + 1] = { gen = lock_token, scope = scope, key = key }
				if not queued[key] then
					queued[key] = true
					to_delete[#to_delete + 1] = key
				end
			end
		end
		redis_keys = to_delete
		local ok_set, set_err = store_pending(datastore, pending_key, records)
		if not ok_set then
			logger:log(ERR, "can't keep the redis keys of the unban of " .. ip .. " for a retry: " .. tostring(set_err))
		end
	end
	release_ban_lock(ip, lock_token)

	-- Now delete from Redis. The local unban is already applied, but a Redis failure is reported: the ban would
	-- come back on every instance within seconds, and a "success" would stop the operator from retrying.
	if not use_redis then
		return nil, "can't get USE_REDIS variable : " .. err
	end
	if pending_key then
		local acknowledged = {}
		local redis_failure
		local clusterstore = require "bunkerweb.clusterstore":new()
		local ok, connect_err = clusterstore:connect()
		if not ok then
			redis_failure = "can't connect to redis for unban: " .. tostring(connect_err)
		else
			for _, key in ipairs(redis_keys) do
				local res, del_err = clusterstore:call("del", key)
				if res then
					acknowledged[key] = true
				else
					redis_failure = redis_failure or ("can't delete " .. key .. " from redis: " .. tostring(del_err))
				end
			end
			clusterstore:close()
		end

		if next(acknowledged) then
			-- Drop only the records Redis acknowledged at the generation this call read. A lock timeout leaves the
			-- acknowledged records pending, which a later retry deletes again, harmlessly.
			lock_token = acquire_ban_lock(ip, "write")
			if lock_token then
				local remaining = {}
				for _, record in ipairs(parse_pending(datastore:get(pending_key))) do
					if
						not (acknowledged[record.key] and read_gens[record.scope .. "\t" .. record.key] == record.gen)
					then
						remaining[#remaining + 1] = record
					end
				end
				store_pending(datastore, pending_key, remaining)
				release_ban_lock(ip, lock_token)
			end
		end
		if redis_failure then
			logger:log(ERR, redis_failure)
			return false, redis_failure
		end
	end

	return true, "success"
end

utils.remove_ban = function(ip, service, ban_scope)
	ip = ip_key(ip)
	bump_markers(ip)
	local ok, msg = remove_ban(ip, service, ban_scope)
	bump_markers(ip)
	return ok, msg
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
		"ssl_certificate_default",
		"ssl_certificate",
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

utils.is_connection_error = function(err)
	return err
		and (err:find("closed", 1, true) or err:find("broken pipe", 1, true) or err:find("connection reset", 1, true))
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
