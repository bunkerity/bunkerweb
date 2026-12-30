local class = require "middleclass"
local ipmatcher = require "resty.ipmatcher"
local plugin = require "bunkerweb.plugin"
local rules = require "bunkerweb.rules"
local utils = require "bunkerweb.utils"

local greylist = class("greylist", plugin)

greylist.hot_apply = { cache = true }

local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
local WARN = ngx.WARN
local has_variable = utils.has_variable
local get_deny_status = utils.get_deny_status
local get_rdns = utils.get_rdns
local rdns_forward_confirmed = utils.rdns_forward_confirmed
local regex_match = utils.regex_match
local match_header_rules = utils.match_header_rules
local get_variable = utils.get_variable
local get_multiple_variables = utils.get_multiple_variables
local deduplicate_list = utils.deduplicate_list
local ipmatcher_new = ipmatcher.new
local tostring = tostring
local open = io.open

function greylist:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "greylist", ctx)
	-- Decode lists
	-- Hot apply also constructs the plugin in a worker timer, without a request.
	if self.ctx and self:is_needed() then
		local internalstore_lists, err =
			self.internalstore:get("plugin_greylist_lists_" .. self.ctx.bw.server_name, true)
		if not internalstore_lists then
			self.logger:log(ERR, err)
			self.lists = {}
		else
			-- Create a deep copy to avoid modifying the shared internalstore reference
			self.lists = {}
			for kind, list in pairs(internalstore_lists) do
				self.lists[kind] = {}
				for _, item in ipairs(list) do
					table.insert(self.lists[kind], item)
				end
			end
		end
		local kinds = {
			["IP"] = {},
			["RDNS"] = {},
			["ASN"] = {},
			["USER_AGENT"] = {},
			["URI"] = {},
		}
		for kind, _ in pairs(kinds) do
			if not self.lists[kind] then
				self.lists[kind] = {}
			end
			for data in (self.variables["GREYLIST_" .. kind] or ""):gmatch("%S+") do
				if data ~= "" then
					table.insert(self.lists[kind], data)
				end
			end
			self.lists[kind] = deduplicate_list(self.lists[kind])
		end
		-- Composite rules, parsed once in init(). for_server() merges the scopes the way
		-- utils.get_variable does: a global rule holds unless the service declared that key.
		self.rules = {}
		local all_rules, rules_err = self.internalstore:get("plugin_greylist_rules", true)
		if not all_rules then
			-- Throttled: the key is missing only when init() did not run for this subsystem,
			-- which is a per-request condition, not a per-request event.
			self:log_throttled(ERR, "missing_rules", "can't get greylist rules : " .. rules_err)
		else
			self.rules = rules.for_server(all_rules, self.ctx.bw.server_name)
		end
		-- Header rules, resolved once in init() the same way : the numeric NAME/VALUE suffixes
		-- and the PCRE compilation never run on the request path.
		self.header_rules = self:load_header_rules("plugin_greylist_header_rules")
	end
end

function greylist:is_needed()
	-- Loading case
	if self.is_loading then
		return false
	end
	-- Request phases (no default)
	if self.is_request and (self.ctx.bw.server_name ~= "_") then
		return self.variables["USE_GREYLIST"] == "yes"
	end
	-- Other cases : at least one service uses it
	local is_needed, err = has_variable("USE_GREYLIST", "yes")
	if is_needed == nil then
		self.logger:log(ERR, "can't check USE_GREYLIST variable : " .. err)
	end
	return is_needed
end

function greylist:init()
	-- Check if init is needed
	local needed = self:is_needed()
	if not needed and ngx.get_phase() == "init" then
		return self:ret(true, "init not needed")
	end

	-- Read greylists
	local greylists = {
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

	-- A hot apply inherits the previous worker tables. Mask them when the last service opts out.
	if not needed then
		local keys = { "rules", "header_rules" }
		for key in server_name:gmatch("%S+") do
			table.insert(keys, "lists_" .. key)
		end
		for _, suffix in ipairs(keys) do
			local ok, store_err = self.internalstore:set("plugin_greylist_" .. suffix, {}, nil, true)
			if not ok then
				return self:ret(false, store_err)
			end
		end
		return self:ret(true, "init not needed")
	end

	-- Iterate over each kind and server
	local i = 0
	for key in server_name:gmatch("%S+") do
		for kind, _ in pairs(greylists) do
			-- <KIND>.list is written by greylist-download.py out of GREYLIST_<KIND>_URLS and by
			-- nothing else, so the setting is what makes the file meaningful -- not its presence on
			-- disk. Loading it unconditionally kept a *withdrawn* list enforced: the job cache
			-- directory is shared between push-configs and the download jobs, both dispatched in
			-- the same batch, so a push that tars the directory while the download job is still
			-- retiring the file ships the retired list to every instance and the next reload reads
			-- it back. Bind the file to the setting that produced it and the debris is inert.
			local urls = get_variable("GREYLIST_" .. kind .. "_URLS", true, { bw = { server_name = key } })
			local f = nil
			if urls and urls:match("%S") then
				f = open("/var/cache/bunkerweb/greylist/" .. key .. "/" .. kind .. ".list", "r")
			end
			if f then
				for line in f:lines() do
					if line ~= "" then
						table.insert(greylists[kind], line)
						i = i + 1
					end
				end
				f:close()
			end
			greylists[kind] = deduplicate_list(greylists[kind])
		end

		-- Load service specific ones into internalstore
		local ok
		ok, err = self.internalstore:set("plugin_greylist_lists_" .. key, greylists, nil, true)
		if not ok then
			return self:ret(false, "can't store greylist " .. key .. " list into internalstore : " .. err)
		end

		self.logger:log(
			INFO,
			"successfully loaded " .. tostring(i) .. " IP/network/rDNS/ASN/User-Agent/URI for the service: " .. key
		)

		i = 0
		greylists = {
			["IP"] = {},
			["RDNS"] = {},
			["ASN"] = {},
			["USER_AGENT"] = {},
			["URI"] = {},
		}
	end

	-- Composite rules : parsed here, once per configuration load, never per request.
	local ok, rules_err = self:init_rules()
	if not ok then
		return self:ret(false, rules_err)
	end

	-- Header rules : same deal, resolved once here rather than per request.
	local header_ok, header_err = self:init_header_rules("GREYLIST_HEADER", "plugin_greylist_header_rules")
	if not header_ok then
		return self:ret(false, header_err)
	end

	return self:ret(true, "successfully loaded all IP/network/rDNS/ASN/User-Agent/URI")
end

-- Parse the GREYLIST_RULE_<n> family for every scope and store it in the internalstore.
-- A rule that does not parse is dropped with an error : the others still apply, and refusing
-- to load the whole configuration over one bad row would take the service down.
function greylist:init_rules()
	local variables, err = get_multiple_variables({ "GREYLIST_RULE" })
	if variables == nil then
		return false, err
	end
	local data = {}
	local count = 0
	for scope, scoped_vars in pairs(variables) do
		local parsed, errors = rules.parse_family(scoped_vars, "GREYLIST_RULE")
		for _, parse_err in ipairs(errors) do
			self.logger:log(ERR, "invalid greylist rule for " .. scope .. " : " .. parse_err)
		end
		for _, warning in ipairs(rules.warnings(parsed)) do
			self.logger:log(WARN, "greylist rule for " .. scope .. " : " .. warning)
		end
		if #parsed > 0 then
			data[scope] = parsed
			count = count + #parsed
		end
	end
	local ok
	ok, err = self.internalstore:set("plugin_greylist_rules", data, nil, true)
	if not ok then
		return false, "can't store greylist rules into internalstore : " .. err
	end
	if count > 0 then
		self.logger:log(INFO, "successfully loaded " .. tostring(count) .. " greylist rule(s)")
	end
	return true
end

function greylist:access()
	-- Check if access is needed
	if not self:is_needed() then
		return self:ret(true, "access not needed")
	end
	-- Header rules are matched per request and never cached : the cache is keyed by a client
	-- attribute, so a cached hit would also cover later requests carrying no header at all.
	local matched_header = match_header_rules(self.ctx, self.header_rules, "GREYLIST_HEADER_VALUE")
	if matched_header then
		return self:ret(true, "header " .. matched_header .. " is in greylist")
	end
	-- Check the caches
	local checks = {
		["IP"] = "ip" .. self.ctx.bw.remote_addr,
	}
	if self.ctx.bw.http_user_agent then
		checks["UA"] = "ua" .. self.ctx.bw.http_user_agent
	end
	if self.ctx.bw.uri then
		checks["URI"] = "uri" .. self.ctx.bw.uri
	end
	local already_cached = {
		["IP"] = false,
		["URI"] = false,
		["UA"] = false,
	}
	for k, v in pairs(checks) do
		local ok, cached = self:is_in_cache(v)
		if not ok then
			self.logger:log(ERR, "error while checking cache : " .. cached)
		elseif cached and cached ~= "ko" then
			return self:ret(true, k .. " is in cached greylist (info : " .. cached .. ")")
		end
		if ok and cached then
			already_cached[k] = true
		end
	end
	-- Check lists
	if not self.lists then
		return self:ret(false, "lists is nil")
	end
	-- Perform checks
	for k, _ in pairs(checks) do
		if not already_cached[k] then
			local ok, greylisted, incomplete = self:is_greylisted(k)
			if ok == nil then
				self.logger:log(ERR, "error while checking if " .. k .. " is greylisted : " .. greylisted)
			else
				-- A verdict taken without the complete rDNS check (resolver error) is not cached: the next request retries it
				if greylisted ~= "ko" or not incomplete then
					-- luacheck: ignore 421
					local ok, err = self:add_to_cache(self:kind_to_ele(k), greylisted)
					if not ok then
						self.logger:log(ERR, "error while adding element to cache : " .. err)
					end
				end
				if greylisted ~= "ko" then
					return self:ret(true, k .. " is in greylist")
				end
			end
		end
	end

	-- Composite rules, after the flat pass : the flat lists are cheaper and already cached,
	-- and a rule can only ever add a match (rules are OR'd with the lists and with each other).
	local matched = self:match_rules()
	if matched then
		return self:ret(true, "rule " .. matched.id .. " matched (" .. matched.text .. ")")
	end

	-- Return
	self:set_metric("counters", "failed_greylist", 1)
	return self:ret(true, "not in greylist", get_deny_status())
end

-- Fold the composite rules over this request. Term truths go through the same cachestore the
-- flat pass uses, under their own `rule_term:` namespace : a term's truth is cached, a rule's
-- verdict never is, so two rules disagreeing over one term cannot poison each other.
function greylist:match_rules()
	if not self.rules or #self.rules == 0 then
		return nil
	end
	return rules.evaluate(self.rules, {
		ctx = self.ctx,
		logger = self.logger,
		rdns_global = self.variables["GREYLIST_RDNS_GLOBAL"] == "yes",
		rdns_forward_confirm = true,
		cache_get = function(key)
			local ok, cached = self:is_in_cache(key)
			if not ok then
				self.logger:log(ERR, "error while checking rule term cache : " .. cached)
				return nil
			elseif cached == "1" then
				return true
			elseif cached == "0" then
				return false
			end
			return nil
		end,
		cache_set = function(key, truth)
			local ok, err = self:add_to_cache(key, truth and "1" or "0")
			if not ok then
				self.logger:log(ERR, "error while caching rule term : " .. err)
			end
		end,
	})
end

function greylist:preread()
	return self:access()
end

function greylist:kind_to_ele(kind)
	if kind == "IP" then
		return "ip" .. self.ctx.bw.remote_addr
	elseif kind == "UA" then
		return "ua" .. self.ctx.bw.http_user_agent
	elseif kind == "URI" then
		return "uri" .. self.ctx.bw.uri
	end
end

function greylist:is_greylisted(kind)
	if kind == "IP" then
		return self:is_greylisted_ip()
	elseif kind == "URI" then
		return self:is_greylisted_uri()
	elseif kind == "UA" then
		return self:is_greylisted_ua()
	end
	return false, "unknown kind " .. kind
end

function greylist:is_greylisted_ip()
	-- Check if IP is in greylist
	local ipm, err = ipmatcher_new(self.lists["IP"])
	if not ipm then
		return nil, err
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
	local check_rdns = self.lists["RDNS"] and #self.lists["RDNS"] > 0
	if self.variables["GREYLIST_RDNS_GLOBAL"] == "yes" and not self.ctx.bw.ip_is_global then
		check_rdns = false
	end
	if check_rdns then
		-- Get rDNS
		-- luacheck: ignore 421
		local rdns_list, err, remembered = get_rdns(self.ctx.bw.remote_addr, self.ctx, true)
		-- Check if rDNS is in greylist (forward-confirmed before granting)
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

	-- Check if ASN is in greylist
	if self.ctx.bw.ip_is_global then
		local asn = self.ctx.bw.asn_number
		if not asn then
			self.logger:log(ERR, "can't get ASN of IP " .. self.ctx.bw.remote_addr)
		else
			for _, bl_asn in ipairs(self.lists["ASN"]) do
				if bl_asn == tostring(asn) then
					return true, "ASN " .. bl_asn
				end
			end
		end
	end

	-- Not greylisted (third value: the rDNS check could not run)
	return false, "ko", rdns_failed
end

function greylist:is_greylisted_uri()
	-- Check if URI is in greylist
	for _, uri in ipairs(self.lists["URI"]) do
		if regex_match(self.ctx.bw.uri, uri, nil, "GREYLIST_URI(_URLS)") then
			return true, "URI " .. uri
		end
	end
	-- URI is not greylisted
	return false, "ko"
end

function greylist:is_greylisted_ua()
	-- Check if UA is in greylist
	for _, ua in ipairs(self.lists["USER_AGENT"]) do
		if regex_match(self.ctx.bw.http_user_agent, ua, nil, "GREYLIST_USER_AGENT(_URLS)") then
			return true, "UA " .. ua
		end
	end
	-- UA is not greylisted
	return false, "ko"
end

-- A service name cannot hold "/" (SERVER_NAME regex), so the first "/" ends it and the element, user agent
-- and URI included, can never be read as part of another service's name.
function greylist:cache_key(ele)
	return "plugin_greylist:" .. self.ctx.bw.server_name .. "/" .. ele
end

function greylist:is_in_cache(ele)
	local ok, data = self.cachestore_local:get(self:cache_key(ele))
	if not ok then
		return false, data
	end
	return true, data
end

function greylist:add_to_cache(ele, value)
	local ok, err = self.cachestore_local:set(self:cache_key(ele), value, 86400)
	if not ok then
		return false, err
	end
	return true
end

return greylist
