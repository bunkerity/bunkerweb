local banlease = require("bunkerweb.banlease")
local cache_partition = require("crowdsec.cache_partition")
local load_config = require("crowdsec.lib.plugins.crowdsec.config").loadConfig
local class = require("middleclass")
local plugin = require("bunkerweb.plugin")
local utils = require("bunkerweb.utils")

local crowdsec = class("crowdsec", plugin)

local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
local HTTP_INTERNAL_SERVER_ERROR = ngx.HTTP_INTERNAL_SERVER_ERROR
local HTTP_OK = ngx.HTTP_OK
local has_variable = utils.has_variable
local get_variable = utils.get_variable
local get_multiple_variables = utils.get_multiple_variables
local get_deny_status = utils.get_deny_status
local get_security_mode = utils.get_security_mode
local parse_duration = utils.parse_duration
local get_country = utils.get_country
local open = io.open
local pairs = pairs
local ipairs = ipairs
local insert = table.insert
local sort = table.sort
local concat = table.concat
local json = require("cjson.safe")

local USER_AGENT = "crowdsec-bunkerweb-bouncer/v1.8"
local CACHE_PATH = "/var/cache/bunkerweb/crowdsec/"
local CONF_NAME = "crowdsec.conf"
local BOUNCER_MODULE = "crowdsec.lib.crowdsec"
local GLOBAL_SCOPE = "global"

-- The vendored bouncer keeps its whole configuration in a single module-level
-- runtime table, so per-service API and AppSec endpoints need one private copy of
-- the module per distinct configuration. A "current service" pointer swapped at
-- request time would race : csmod.Allow() yields on cosockets for both the LAPI
-- live query and the AppSec call, so interleaved requests on the same worker would
-- read a pointer another request moved. These instances are built once in the init
-- phase (init_by_lua, master process) and inherited by every worker on fork, so a
-- request only ever reads them.
local bouncers = {}
local challenge_prefixes = {}
local failed_scopes = {}

local function connection_id(scope, bouncer)
	local info = bouncer.ConnectionInfo()
	return cache_partition.hash(scope .. "\0" .. (info.lapi_url or "") .. "\0" .. (info.appsec_url or ""))
end

local function read_control_body()
	ngx.req.read_body()
	local body = ngx.req.get_body_data()
	if not body and ngx.req.get_body_file() then
		local file = open(ngx.req.get_body_file(), "r")
		if file then
			body = file:read(65537)
			file:close()
		end
	end
	if not body or #body > 65536 then
		return nil
	end
	local value = json.decode(body)
	if type(value) ~= "table" then
		return nil
	end
	return value
end

local function read_file(path)
	local file = open(path, "r")
	if not file then
		return nil
	end
	local content = file:read("*a")
	file:close()
	return content
end

-- require() caches by module name and would hand back one shared instance, so drop
-- the cache entry around the call to force a fresh chunk with its own runtime table.
-- Nothing else requires the bouncer, so leaving the entry cleared is safe.
local function new_bouncer()
	package.loaded[BOUNCER_MODULE] = nil
	local ok, instance = pcall(require, BOUNCER_MODULE)
	package.loaded[BOUNCER_MODULE] = nil
	if not ok then
		return nil, "can't load " .. BOUNCER_MODULE .. " : " .. tostring(instance)
	end
	return instance
end

function crowdsec:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "crowdsec", ctx)
end

function crowdsec:is_needed()
	-- Loading case
	if self.is_loading then
		return false
	end
	-- Request phases (no default)
	if self.is_request and (self.ctx.bw.server_name ~= "_") then
		return self.variables["USE_CROWDSEC"] == "yes"
	end
	-- Other cases : at least one service uses it
	local is_needed, err = has_variable("USE_CROWDSEC", "yes")
	if is_needed == nil then
		self.logger:log(ERR, "can't check USE_CROWDSEC variable : " .. err)
	end
	return is_needed
end

-- List the scopes that have CrowdSec enabled. In multisite that is one entry per
-- activated service, otherwise the single "global" scope. USE_CROWDSEC is read
-- across every scope here because the init phase resolves a multisite setting to
-- its global value, which would hide per-service activation.
local function get_scopes()
	local multisite, err = get_variable("MULTISITE", false)
	if not multisite then
		return nil, "can't get MULTISITE variable : " .. err
	end
	local variables, vars_err = get_multiple_variables({ "USE_CROWDSEC" })
	if not variables then
		return nil, "can't get USE_CROWDSEC variables : " .. vars_err
	end
	local scopes = {}
	if multisite ~= "yes" then
		if variables[GLOBAL_SCOPE] and variables[GLOBAL_SCOPE]["USE_CROWDSEC"] == "yes" then
			insert(scopes, GLOBAL_SCOPE)
		end
		return scopes
	end
	for scope, scope_variables in pairs(variables) do
		if scope ~= GLOBAL_SCOPE and scope_variables["USE_CROWDSEC"] == "yes" then
			insert(scopes, scope)
		end
	end
	-- Keep init logs stable across reloads
	sort(scopes)
	return scopes
end

function crowdsec:init()
	-- Check if init is needed
	if not self:is_needed() then
		return self:ret(true, "init not needed")
	end

	local scopes, err = get_scopes()
	if not scopes then
		bouncers, challenge_prefixes, failed_scopes = {}, {}, {}
		return self:ret(false, err)
	end

	-- Read every configuration first : whether the decision cache has to be partitioned
	-- depends on all of them, not on any single one.
	local failed = {}
	local loaded = {}
	local api_urls = {}
	local configs = {}
	local failed_fingerprints = {}
	for _, scope in ipairs(scopes) do
		local conf_file = CACHE_PATH .. (scope == GLOBAL_SCOPE and "" or (scope .. "/")) .. CONF_NAME
		local content = read_file(conf_file)
		if not content then
			insert(failed, scope)
			self.logger:log(
				ERR,
				"missing CrowdSec configuration " .. conf_file .. " for service " .. scope .. ", it will not be checked"
			)
		else
			local api_url = cache_partition.api_url(content)
			insert(loaded, { scope = scope, file = conf_file, content = content, api_url = api_url })
			insert(api_urls, api_url)
			local conf = load_config(conf_file, true)
			if conf then
				insert(configs, conf)
			else
				failed_fingerprints[cache_partition.normalize(api_url)] = true
				self.logger:log(
					ERR,
					"can't load CrowdSec configuration " .. conf_file .. "; using raw configuration fingerprint"
				)
			end
		end
	end
	local fingerprints = cache_partition.fingerprints(configs)
	-- A later bouncer load may succeed; every sibling must still receive one shared fingerprint.
	for endpoint in pairs(failed_fingerprints) do
		local hashes, seen = {}, {}
		for _, entry in ipairs(loaded) do
			if cache_partition.normalize(entry.api_url) == endpoint and not seen[entry.content] then
				insert(hashes, cache_partition.hash(entry.content))
				seen[entry.content] = true
			end
		end
		sort(hashes)
		fingerprints[endpoint] = cache_partition.hash("raw:" .. concat(hashes))
	end

	local prefixes, distinct_apis = cache_partition.prefixes(api_urls)
	if not prefixes then
		-- Reset every module-level table so a later health check cannot report stale services.
		bouncers, challenge_prefixes, failed_scopes = {}, {}, {}
		return self:ret(false, distinct_apis)
	end

	-- Services whose rendered configuration is byte-identical share one instance
	local by_conf = {}
	local aliases = {}
	for _, entry in ipairs(loaded) do
		local endpoint = cache_partition.normalize(entry.api_url)
		aliases[endpoint] = aliases[endpoint] or {}
		insert(aliases[endpoint], entry.file)
	end
	local resolved = {}
	local challenges = {}
	local instances = 0
	for _, entry in ipairs(loaded) do
		if by_conf[entry.content] then
			resolved[entry.scope] = by_conf[entry.content]
		else
			local bouncer, bouncer_err = new_bouncer()
			if not bouncer then
				insert(failed, entry.scope)
				self.logger:log(ERR, "can't create bouncer for service " .. entry.scope .. " : " .. bouncer_err)
			else
				local called, ok, init_err = pcall(
					bouncer.init,
					entry.file,
					USER_AGENT,
					prefixes[entry.api_url],
					fingerprints[cache_partition.normalize(entry.api_url)],
					aliases[cache_partition.normalize(entry.api_url)]
				)
				if not called or not ok then
					insert(failed, entry.scope)
					self.logger:log(
						ERR,
						"error while initializing bouncer for service "
							.. entry.scope
							.. " : "
							.. tostring(called and init_err or ok)
					)
				else
					by_conf[entry.content] = bouncer
					resolved[entry.scope] = bouncer
					instances = instances + 1
				end
			end
		end
		if resolved[entry.scope] then
			challenges[entry.scope] =
				cache_partition.challenge_prefix(entry.scope, entry.content, resolved[entry.scope].GetCaptchaTemplate())
		end
	end

	bouncers = resolved
	challenge_prefixes = challenges
	failed_scopes = failed

	if instances == 0 then
		return self:ret(false, "no CrowdSec configuration could be loaded for service(s) " .. concat(failed, ", "))
	end
	-- A service that failed to load is skipped at request time, not fatal for the rest
	local msg = instances .. " bouncer(s) initialized for " .. (#scopes - #failed) .. " service(s)"
	if distinct_apis > 1 then
		msg = msg .. ", decision cache partitioned across " .. distinct_apis .. " local API(s)"
	end
	if #failed > 0 then
		msg = msg .. ", skipping service(s) " .. concat(failed, ", ")
	end
	return self:ret(true, msg)
end

function crowdsec:init_workers()
	-- Check if init_workers is needed
	if not self:is_needed() then
		return self:ret(true, "init_workers not needed")
	end

	local completed = 0
	local failed = {}
	local seen = {}
	for _, bouncer in pairs(bouncers) do
		if not seen[bouncer] then
			seen[bouncer] = true
			if bouncer.SetupStream then
				local ok, _, err = bouncer.SetupStream()
				if ok == true and err then
					self.logger:log(ERR, "error while setting up CrowdSec stream poller : " .. tostring(err))
					insert(failed, tostring(err))
				else
					completed = completed + 1
				end
			end
			-- Usage metrics: one timer per worker, the workers elect the one that sends (see SetupMetrics)
			if bouncer.SetupMetrics then
				local ok, _, err = bouncer.SetupMetrics()
				if ok == true and err then
					-- Not a reason to fail the worker: the decisions do not depend on the metrics
					self.logger:log(ERR, "error while setting up CrowdSec usage metrics : " .. tostring(err))
				end
			end
		end
	end

	if #failed > 0 then
		return self:ret(false, "error while setting up CrowdSec stream poller(s) : " .. concat(failed, "; "))
	end
	return self:ret(true, completed .. " CrowdSec bouncer stream setup call(s) completed")
end

-- Whether a CrowdSec deny may become a short BunkerWeb ban. Pure, so the rules are testable on their own.
-- A stream connection that stopped synchronizing never renews bans: its cached decisions may already be stale.
local function should_promote(params)
	if not params.refresh or params.refresh <= 0 then
		return false, "CROWDSEC_BAN_REFRESH is 0"
	end
	if params.security_mode ~= "block" then
		return false, "security mode is not block"
	end
	if params.exclude_location then
		return false, "the service has excluded locations"
	end
	if params.mode == "stream" then
		local last, frequency = params.last_successful_sync, params.update_frequency
		if not last or not frequency or params.now - last > 2 * frequency then
			return false, "the stream synchronization is stale"
		end
	end
	return true
end
crowdsec._should_promote = should_promote

function crowdsec:promote(bouncer, scope, evidence, refresh, lease_epoch)
	local info = bouncer.ConnectionInfo()
	local now = ngx.time()
	local promote, why = should_promote({
		refresh = refresh,
		security_mode = get_security_mode(self.ctx),
		exclude_location = bouncer.HasExcludedLocations(),
		mode = info.mode,
		last_successful_sync = info.last_successful_sync,
		update_frequency = info.update_frequency,
		now = now,
	})
	if not promote then
		return self.logger:log(INFO, "no CrowdSec ban lease : " .. why)
	end
	local ttl, reason_data = banlease.build_lease(evidence, now, refresh)
	if not ttl then
		return self.logger:log(INFO, "no CrowdSec ban lease : " .. tostring(reason_data))
	end
	local country = get_country(self.ctx.bw.remote_addr) or "unknown"
	local global = scope == GLOBAL_SCOPE
	local ok, status = banlease.promote_lease(
		self.ctx.bw.remote_addr,
		not global and scope or nil,
		global and "global" or "service",
		ttl,
		reason_data,
		country,
		{ lease_epoch = lease_epoch, redis_epoch = self.ctx.bw.cs_redis_epoch }
	)
	self.logger:log(INFO, "CrowdSec ban lease " .. (ok and "promoted" or "not promoted") .. " : " .. tostring(status))
end

function crowdsec:access()
	-- Check if CS is activated
	if not self:is_needed() then
		return self:ret(true, "CrowdSec plugin not enabled")
	end
	-- Pick the bouncer of this service, falling back to the singlesite one
	local scope = bouncers[self.ctx.bw.server_name] and self.ctx.bw.server_name or GLOBAL_SCOPE
	local bouncer = bouncers[scope]
	if not bouncer then
		-- init() already logged why. Fail open rather than take the service down.
		return self:ret(true, "no CrowdSec bouncer loaded for this service")
	end
	-- The lease epoch is captured before the bouncer yields, so a refresh_ip or an unban that lands while this
	-- request waits on the Local API or AppSec invalidates the lease this request may write afterwards.
	local refresh = parse_duration(self.variables["CROWDSEC_BAN_REFRESH"], "s") or 0
	local lease_epoch
	if refresh > 0 then
		lease_epoch = banlease.lease_epoch(self.ctx.bw.remote_addr, true)
	end
	-- Do the check
	local ok, err, banned, evidence = bouncer.Allow(self.ctx.bw.remote_addr, challenge_prefixes[scope])
	if not ok then
		if err == nil then
			-- The bouncer sent its challenge page and returns nothing: the request is answered
			return self:ret(true, "CrowdSec challenge served", HTTP_OK)
		end
		return self:ret(false, "Error while executing CrowdSec bouncer : " .. tostring(err))
	end
	if banned then
		if type(evidence) == "table" then
			evidence.connection = connection_id(scope, bouncer)
			evidence.service_scope = scope
			evidence.instance = ngx.var.hostname
			-- Promotion never changes the deny: a failure only means no lease
			if lease_epoch then
				local promoted, promote_err = pcall(self.promote, self, bouncer, scope, evidence, refresh, lease_epoch)
				if not promoted then
					self.logger:log(ERR, "can't promote the CrowdSec ban to a lease : " .. tostring(promote_err))
				end
			end
		end
		return self:ret(true, "CrowdSec bouncer denied request", get_deny_status(), nil, evidence)
	end

	return self:ret(true, "Not denied by CrowdSec bouncer")
end

function crowdsec:api()
	local operation = self.ctx.bw.uri:match("^/crowdsec/([%a_]+)$")
	if
		self.ctx.bw.request_method == "POST"
		and (
			operation == "connections"
			or operation == "decisions"
			or operation == "alerts"
			or operation == "unban"
			or operation == "allowlists"
			or operation == "allowlistcheck"
			or operation == "refresh_ip"
		)
	then
		if operation == "connections" then
			local params = read_control_body() or {}
			local wanted = params.connection
			if wanted ~= nil and (type(wanted) ~= "string" or #wanted ~= 64) then
				return self:ret(true, "Invalid CrowdSec connection", 400)
			end
			local connections, checked = setmetatable({}, json.array_mt), {}
			for scope, bouncer in pairs(bouncers) do
				local info = bouncer.ConnectionInfo()
				info.id = connection_id(scope, bouncer)
				info.node = ngx.var.hostname
				if not wanted or info.id == wanted then
					info.services = { scope }
					-- Configuration errors must not echo user information embedded in URLs.
					for _, key in ipairs({ "lapi_url", "appsec_url" }) do
						info[key] = (info[key] or ""):gsub("(https?://)[^/]*@", "%1[redacted]@")
					end
					if not checked[bouncer] then
						local healthy = bouncer.Health()
						checked[bouncer] = { status = healthy and "success" or "error" }
					end
					info.status = checked[bouncer].status
					if info.status == "error" then
						info.error = "Authenticated Local API check failed"
					end
					info.sync_status = info.last_successful_sync and "current" or "not_synchronized"
					if
						info.mode == "stream"
						and info.last_successful_sync
						and ngx.time() - info.last_successful_sync > math.max(30, 2 * (info.update_frequency or 10))
					then
						info.sync_status = "stale"
					end
					insert(connections, info)
				end
			end
			if not wanted then
				for _, scope in ipairs(failed_scopes) do
					insert(
						connections,
						{ services = { scope }, status = "error", error = "CrowdSec configuration is not loaded" }
					)
				end
			end
			if wanted and #connections == 0 then
				return self:ret(true, "CrowdSec connection is no longer configured", 404)
			end
			sort(connections, function(a, b)
				return a.services[1] < b.services[1]
			end)
			return self:ret(true, "CrowdSec connections", HTTP_OK, nil, { connections = connections })
		end
		local params = read_control_body()
		if not params or type(params.connection) ~= "string" or #params.connection ~= 64 then
			return self:ret(true, "A configured CrowdSec connection is required", 400)
		end
		for scope, bouncer in pairs(bouncers) do
			if connection_id(scope, bouncer) == params.connection then
				local data, err, status = bouncer.Control(operation, params)
				return self:ret(true, err or "CrowdSec operation completed", status or 502, nil, data)
			end
		end
		return self:ret(true, "CrowdSec connection is no longer configured", 404)
	end
	if self.ctx.bw.uri == "/crowdsec/ping" and self.ctx.bw.request_method == "POST" then
		-- The API vhost's settings do not describe the services being checked.
		local enabled, enable_err = has_variable("USE_CROWDSEC", "yes")
		if enabled == nil then
			return self:ret(
				true,
				"Can't check CrowdSec enablement : " .. tostring(enable_err),
				HTTP_INTERNAL_SERVER_ERROR
			)
		end
		if not enabled then
			return self:ret(true, "CrowdSec plugin is not enabled", HTTP_OK)
		end

		-- Services can point at different endpoints, so there is no single connection
		-- to test : ping every distinct bouncer and report the first failure.
		local tested = {}
		local checked = 0
		local checked_lapis = 0
		local bouncer_failure
		for scope, bouncer in pairs(bouncers) do
			if not tested[bouncer] then
				tested[bouncer] = true
				checked = checked + 1
				local ok, err, checked_lapi = bouncer.Health()
				if not ok then
					bouncer_failure = "Error while executing CrowdSec bouncer for service " .. scope .. " : " .. err
					break
				end
				if checked_lapi then
					checked_lapis = checked_lapis + 1
				end
			end
		end
		-- Report a missing configuration and an unreachable Local API together, so fixing
		-- one does not hide the other until the next reload.
		if #failed_scopes > 0 then
			local message = "No CrowdSec configuration loaded for service(s) "
				.. concat(failed_scopes, ", ")
				.. "; their requests bypass CrowdSec until the next reload"
			if bouncer_failure then
				message = message .. ". " .. bouncer_failure
			end
			return self:ret(true, message, HTTP_INTERNAL_SERVER_ERROR)
		end
		if bouncer_failure then
			return self:ret(true, bouncer_failure, HTTP_INTERNAL_SERVER_ERROR)
		end
		if checked == 0 then
			return self:ret(true, "No CrowdSec bouncer loaded", HTTP_INTERNAL_SERVER_ERROR)
		end
		if checked_lapis == 0 then
			return self:ret(
				true,
				"CrowdSec configuration loaded; no Local API configured; AppSec health is not checked",
				HTTP_OK
			)
		end
		return self:ret(true, "Authenticated Local API checks succeeded; AppSec health is not checked", HTTP_OK)
	end
	return self:ret(false, "success")
end

return crowdsec
