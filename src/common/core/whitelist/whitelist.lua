local class = require "middleclass"
local env = require "resty.env"
local ipmatcher = require "resty.ipmatcher"
local plugin = require "bunkerweb.plugin"
local segment_path = require "bunkerweb.segment_path"
local utils = require "bunkerweb.utils"

local whitelist = class("whitelist", plugin)

local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
local OK = ngx.OK
local get_phase = ngx.get_phase
local has_variable = utils.has_variable
local get_rdns = utils.get_rdns
local rdns_forward_confirmed = utils.rdns_forward_confirmed
local get_asn = utils.get_asn
local regex_match = utils.regex_match
local get_header_rules = utils.get_header_rules
local match_header_rules = utils.match_header_rules
local pick_header_rules = utils.pick_header_rules
local get_variable = utils.get_variable
local deduplicate_list = utils.deduplicate_list
local ipmatcher_new = ipmatcher.new
local tostring = tostring
local open = io.open
local env_set = env.set

-- Each reload creates new lists. Retire the matcher when the worker drops its list.
local ip_matchers = setmetatable({}, { __mode = "k" })

function whitelist:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "whitelist", ctx)
	-- Decode lists
	if get_phase() ~= "init" and self:is_needed() then
		local internalstore_lists, err =
			self.internalstore:get("plugin_whitelist_lists_" .. self.ctx.bw.server_name, true)
		if not internalstore_lists then
			self.logger:log(ERR, err)
			internalstore_lists = {}
		end
		self.ip_matcher = ip_matchers[internalstore_lists]
		-- Materialize a private list only for criteria a cache miss needs.
		local variables = self.variables
		self.lists = setmetatable({}, {
			__index = function(lists, kind)
				local entries = {}
				for i, entry in ipairs(internalstore_lists[kind] or {}) do
					entries[i] = entry
				end
				for entry in (variables["WHITELIST_" .. kind] or ""):gmatch("%S+") do
					table.insert(entries, entry)
				end
				lists[kind] = deduplicate_list(entries)
				return lists[kind]
			end,
		})
		local header_rules = self.internalstore:get("plugin_whitelist_header_rules", true)
		self.header_rules = pick_header_rules(header_rules, self.ctx.bw.server_name)
	end
end

function whitelist:is_needed()
	-- Loading case
	if self.is_loading then
		return false
	end
	-- Request phases (no default)
	if self.is_request and (self.ctx.bw.server_name ~= "_") then
		return self.variables["USE_WHITELIST"] == "yes"
	end
	-- Other cases : at least one service uses it
	local is_needed, err = has_variable("USE_WHITELIST", "yes")
	if is_needed == nil then
		self.logger:log(ERR, "can't check USE_WHITELIST variable : " .. err)
	end
	return is_needed
end

function whitelist:init()
	-- Check if init is needed
	if not self:is_needed() then
		return self:ret(true, "init not needed")
	end

	-- Read whitelists
	local whitelists = {
		["IP"] = {},
		["RDNS"] = {},
		["ASN"] = {},
		["USER_AGENT"] = {},
		["URI"] = {},
	}

	local server_name, err = get_variable("SERVER_NAME", false)
	if not server_name then
		return self:ret(false, "can't get SERVER_NAME variable : " .. err)
	end

	-- Iterate over each kind and server
	local i = 0
	for key in server_name:gmatch("%S+") do
		for kind, _ in pairs(whitelists) do
			-- The download job can leave retired files in a concurrent config push.
			local urls = get_variable("WHITELIST_" .. kind .. "_URLS", true, { bw = { server_name = key } })
			local f
			if urls and urls:match("%S") then
				f = open("/var/cache/bunkerweb/whitelist/" .. key .. "/" .. kind .. ".list", "r")
			end
			if f then
				for line in f:lines() do
					if line ~= "" then
						table.insert(whitelists[kind], line)
						i = i + 1
					end
				end
				f:close()
			end
			-- Merge the manually configured entries. The stored lists are what
			-- utils.is_ip_whitelisted and the default server read, and without this they
			-- only ever contain what the URL download job wrote.
			local setting = get_variable("WHITELIST_" .. kind, true, { bw = { server_name = key } })
			if setting then
				for data in setting:gmatch("%S+") do
					table.insert(whitelists[kind], data)
					i = i + 1
				end
			end
			whitelists[kind] = deduplicate_list(whitelists[kind])
		end

		ip_matchers[whitelists] = ipmatcher_new(whitelists.IP)

		-- Load service specific ones into internalstore
		local ok
		ok, err = self.internalstore:set("plugin_whitelist_lists_" .. key, whitelists, nil, true)
		if not ok then
			return self:ret(false, "can't store whitelist " .. key .. " list into internalstore : " .. err)
		end

		self.logger:log(
			INFO,
			"successfully loaded " .. tostring(i) .. " IP/network/rDNS/ASN/User-Agent/URI for the service: " .. key
		)

		i = 0
		whitelists = {
			["IP"] = {},
			["RDNS"] = {},
			["ASN"] = {},
			["USER_AGENT"] = {},
			["URI"] = {},
		}
	end
	local header_rules, header_err = get_header_rules("WHITELIST_HEADER")
	if not header_rules then
		return self:ret(false, header_err)
	end
	local header_ok, header_store_err = self.internalstore:set("plugin_whitelist_header_rules", header_rules, nil, true)
	if not header_ok then
		return self:ret(false, header_store_err)
	end
	return self:ret(true, "successfully loaded all IP/network/rDNS/ASN/User-Agent/URI")
end

function whitelist:set()
	local ngx_var = ngx.var
	-- Set default value
	ngx_var.is_whitelisted = "no"
	self.ctx.bw.is_whitelisted = "no"
	env_set("is_whitelisted", "no")
	-- Check if set is needed
	if not self:is_needed() then
		return self:ret(true, "whitelist not activated")
	end
	-- Check cache
	local whitelisted, err, already_cached = self:check_cache()
	if whitelisted == nil then
		return self:ret(false, err)
	elseif whitelisted then
		ngx_var.is_whitelisted = "yes"
		self.ctx.bw.is_whitelisted = "yes"
		env_set("is_whitelisted", "yes")
		return self:ret(true, err)
	end
	-- The ModSecurity kill switch tests ENV:is_whitelisted in phase 1, which runs before the
	-- access phase and freezes ENV for the whole transaction: a verdict taken in access() comes
	-- too late. The header decision is never cached, so it is taken here.
	local matched_header = match_header_rules(self.ctx, self.header_rules, "WHITELIST_HEADER_VALUE")
	if matched_header then
		ngx_var.is_whitelisted = "yes"
		self.ctx.bw.is_whitelisted = "yes"
		env_set("is_whitelisted", "yes")
		return self:ret(true, "header " .. matched_header .. " is whitelisted")
	end
	-- Cold cache : decide now what needs no cosocket (IP/network, ASN, URI, User-Agent), with the
	-- helpers access() uses. rDNS needs a DNS lookup that set_by_lua can't make, so it stays in
	-- access() and only applies from the next request. Only a positive verdict is cached here: a
	-- negative one would stop access() from checking rDNS for this client.
	for k, _ in pairs(already_cached) do
		if not already_cached[k] then
			local ok, verdict = self:is_whitelisted(k, true)
			if ok == nil then
				self.logger:log(ERR, "error while checking if " .. k .. " is whitelisted : " .. verdict)
			elseif verdict ~= "ok" then
				local added, add_err = self:add_to_cache(self:kind_to_ele(k), verdict)
				if not added then
					self.logger:log(ERR, "error while adding element to cache : " .. add_err)
				end
				ngx_var.is_whitelisted = "yes"
				self.ctx.bw.is_whitelisted = "yes"
				env_set("is_whitelisted", "yes")
				return self:ret(true, k .. " is whitelisted (info : " .. verdict .. ")")
			end
		end
	end
	return self:ret(true, "not in whitelist cache")
end

function whitelist:access()
	-- Check if access is needed
	if not self:is_needed() then
		return self:ret(true, "whitelist not activated")
	end
	-- Check cache
	local ngx_var = ngx.var
	local whitelisted, err, already_cached = self:check_cache()
	if whitelisted == nil then
		return self:ret(false, err)
	elseif whitelisted then
		ngx_var.is_whitelisted = "yes"
		self.ctx.bw.is_whitelisted = "yes"
		env_set("is_whitelisted", "yes")
		self:set_metric("counters", "passed_whitelist", 1)
		return self:ret(true, err, OK)
	end
	-- Header rules are matched per request and never cached : the cache is keyed by a client
	-- attribute, so a cached hit would also cover later requests carrying no header at all.
	local matched_header = match_header_rules(self.ctx, self.header_rules, "WHITELIST_HEADER_VALUE")
	if matched_header then
		ngx_var.is_whitelisted = "yes"
		self.ctx.bw.is_whitelisted = "yes"
		env_set("is_whitelisted", "yes")
		self:set_metric("counters", "passed_whitelist", 1)
		return self:ret(true, "header " .. matched_header .. " is whitelisted", OK)
	end
	-- Perform checks
	local ok
	for k, _ in pairs(already_cached) do
		if not already_cached[k] then
			local incomplete
			ok, whitelisted, incomplete = self:is_whitelisted(k)
			if ok == nil then
				self.logger:log(ERR, "error while checking if " .. k .. " is whitelisted : " .. whitelisted)
			else
				-- A negative verdict taken without the rDNS check (resolver error) is not cached: the next request retries it
				if whitelisted ~= "ok" or not incomplete then
					ok, err = self:add_to_cache(self:kind_to_ele(k), whitelisted)
					if not ok then
						self.logger:log(ERR, "error while adding element to cache : " .. err)
					end
				end
				if whitelisted ~= "ok" then
					ngx_var.is_whitelisted = "yes"
					self.ctx.bw.is_whitelisted = "yes"
					env_set("is_whitelisted", "yes")
					self:set_metric("counters", "passed_whitelist", 1)
					return self:ret(true, k .. " is whitelisted (info : " .. whitelisted .. ")", OK)
				end
			end
		end
	end
	-- Not whitelisted
	return self:ret(true, "not whitelisted")
end

function whitelist:preread()
	return self:access()
end

function whitelist:kind_to_ele(kind)
	if kind == "IP" then
		return "ip/" .. self.ctx.bw.remote_addr
	elseif kind == "UA" then
		return "ua/" .. self.ctx.bw.http_user_agent
	elseif kind == "URI" then
		-- The verdict covers both readings of the path. NGINX refuses a NUL in a path, so none can forge the separator.
		local segment = segment_path(self.ctx.bw)
		return "uri/" .. self.ctx.bw.uri .. (segment and "\0" .. segment or "")
	end
end

function whitelist:check_cache()
	-- Check the caches
	local checks = {
		["IP"] = "ip/" .. self.ctx.bw.remote_addr,
	}
	if self.ctx.bw.http_user_agent then
		checks["UA"] = "ua/" .. self.ctx.bw.http_user_agent
	end
	if self.ctx.bw.uri then
		checks["URI"] = self:kind_to_ele("URI")
	end
	local already_cached = {}
	for k, _ in pairs(checks) do
		already_cached[k] = false
	end
	for k, v in pairs(checks) do
		local ok, cached = self:is_in_cache(v)
		if not ok then
			self.logger:log(ERR, "error while checking cache : " .. cached)
		elseif cached and cached ~= "ok" then
			return true, k .. " is in cached whitelist (info : " .. cached .. ")"
		end
		if ok and cached then
			already_cached[k] = true
		end
	end
	-- Check lists
	if not self.lists then
		return nil, "lists is nil"
	end
	-- Not cached/whitelisted
	return false, "not cached/whitelisted", already_cached
end

function whitelist:is_in_cache(ele)
	local ok, data = self.cachestore_local:get("plugin_whitelist:" .. self.ctx.bw.server_name .. "/" .. ele)
	if not ok then
		return false, data
	end
	return true, data
end

function whitelist:add_to_cache(ele, value)
	local ok, err =
		self.cachestore_local:set("plugin_whitelist:" .. self.ctx.bw.server_name .. "/" .. ele, value, 86400)
	if not ok then
		return false, err
	end
	return true
end

function whitelist:is_whitelisted(kind, skip_rdns)
	if kind == "IP" then
		return self:is_whitelisted_ip(skip_rdns)
	elseif kind == "URI" then
		return self:is_whitelisted_uri()
	elseif kind == "UA" then
		return self:is_whitelisted_ua()
	end
	return false, "unknown kind " .. kind
end

function whitelist:is_whitelisted_ip(skip_rdns)
	-- Check if IP is in whitelist
	local ipm, err = self.ip_matcher
	if not ipm then
		ipm, err = ipmatcher_new(self.lists["IP"])
		if not ipm then
			return nil, err
		end
	end
	local match, err = ipm:match(self.ctx.bw.remote_addr)
	if err then
		return nil, err
	end
	if match then
		return true, "ip"
	end

	-- Check if rDNS is needed
	local rdns_failed = false
	local check_rdns = not skip_rdns and self.lists["RDNS"] and #self.lists["RDNS"] > 0
	if self.variables["WHITELIST_RDNS_GLOBAL"] == "yes" and not self.ctx.bw.ip_is_global then
		check_rdns = false
	end
	if check_rdns then
		-- Get rDNS
		-- luacheck: ignore 421
		local rdns_list, err, remembered = get_rdns(self.ctx.bw.remote_addr, self.ctx, true)
		-- Check if rDNS is in whitelist
		if rdns_list then
			local rdns_suffix, _, forward_failed =
				rdns_forward_confirmed(rdns_list, self.lists["RDNS"], self.ctx, self.ctx.bw.remote_addr, self.logger)
			if rdns_suffix then
				return true, "rDNS " .. rdns_suffix
			end
			-- A failed forward lookup leaves the rDNS check incomplete, like a failed rDNS lookup
			rdns_failed = forward_failed
		else
			rdns_failed = true
			-- A failure remembered from an earlier request is not logged as an error again
			self.logger:log(remembered and INFO or ERR, "error while getting rdns : " .. err)
		end
	end

	-- Check if ASN is in whitelist
	if self.ctx.bw.ip_is_global then
		local asn, err = get_asn(self.ctx.bw.remote_addr)
		if not asn then
			self.logger:log(ERR, "can't get ASN of IP " .. self.ctx.bw.remote_addr .. " : " .. err)
		else
			for _, bl_asn in ipairs(self.lists["ASN"]) do
				if bl_asn == tostring(asn) then
					return true, "ASN " .. bl_asn
				end
			end
		end
	end

	-- Not whitelisted (third value: the rDNS check could not run)
	return false, "ok", rdns_failed
end

-- The whitelist pattern that matches this reading of the path
function whitelist:match_uri(path)
	for _, uri in ipairs(self.lists["URI"]) do
		if regex_match(path, uri, nil, "WHITELIST_URI(_URLS)") then
			return uri
		end
	end
	return nil
end

function whitelist:is_whitelisted_uri()
	-- An exemption : every reading of the path must be listed
	local pattern = self:match_uri(self.ctx.bw.uri)
	if pattern then
		local segment = segment_path(self.ctx.bw)
		if not segment or self:match_uri(segment) then
			return true, "URI " .. pattern
		end
	end
	-- URI is not whitelisted
	return false, "ok"
end

function whitelist:is_whitelisted_ua()
	-- Check if UA is in whitelist
	for _, ua in ipairs(self.lists["USER_AGENT"]) do
		if regex_match(self.ctx.bw.http_user_agent, ua, nil, "WHITELIST_USER_AGENT(_URLS)") then
			return true, "UA " .. ua
		end
	end
	-- UA is not whiteklisted
	return false, "ok"
end

return whitelist
