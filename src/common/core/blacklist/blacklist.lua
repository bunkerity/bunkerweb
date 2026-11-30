local class = require "middleclass"
local ipmatcher = require "resty.ipmatcher"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local blacklist = class("blacklist", plugin)

local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
local get_phase = ngx.get_phase
local has_variable = utils.has_variable
local get_deny_status = utils.get_deny_status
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

function blacklist:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "blacklist", ctx)
	-- Decode lists
	if get_phase() ~= "init" and self:is_needed() then
		local internalstore_lists, err =
			self.internalstore:get("plugin_blacklist_lists_" .. self.ctx.bw.server_name, true)
		if not internalstore_lists then
			self.logger:log(ERR, err)
			self.lists = {}
		else
			-- Outer table is per object; the stored arrays are shared and already deduplicated, so they are only ever read.
			self.lists = {}
			for kind, list in pairs(internalstore_lists) do
				self.lists[kind] = list
			end
		end
		local kinds = {
			["IP"] = {},
			["RDNS"] = {},
			["ASN"] = {},
			["USER_AGENT"] = {},
			["URI"] = {},
			["IGNORE_IP"] = {},
			["IGNORE_RDNS"] = {},
			["IGNORE_ASN"] = {},
			["IGNORE_USER_AGENT"] = {},
			["IGNORE_URI"] = {},
		}
		for kind, _ in pairs(kinds) do
			local stored = self.lists[kind] or {}
			local inline = {}
			for data in (self.variables["BLACKLIST_" .. kind] or ""):gmatch("%S+") do
				if data ~= "" then
					table.insert(inline, data)
				end
			end
			if #inline == 0 then
				self.lists[kind] = stored
			else
				-- Copy before merging: never mutate the shared stored array.
				local merged = {}
				for _, item in ipairs(stored) do
					table.insert(merged, item)
				end
				for _, item in ipairs(inline) do
					table.insert(merged, item)
				end
				self.lists[kind] = deduplicate_list(merged)
			end
		end
		local header_rules = self.internalstore:get("plugin_blacklist_header_rules", true)
		self.header_rules = pick_header_rules(header_rules, self.ctx.bw.server_name)
		local ignore_header_rules = self.internalstore:get("plugin_blacklist_ignore_header_rules", true)
		self.ignore_header_rules = pick_header_rules(ignore_header_rules, self.ctx.bw.server_name)
	end
end

function blacklist:is_needed()
	-- Loading case
	if self.is_loading then
		return false
	end
	-- Request phases (no default)
	if self.is_request and (self.ctx.bw.server_name ~= "_") then
		return self.variables["USE_BLACKLIST"] == "yes"
	end
	-- Other cases : at least one service uses it
	local is_needed, err = has_variable("USE_BLACKLIST", "yes")
	if is_needed == nil then
		self.logger:log(ERR, "can't check USE_BLACKLIST variable : " .. err)
	end
	return is_needed
end

function blacklist:init()
	-- Check if init is needed
	if not self:is_needed() then
		return self:ret(true, "init not needed")
	end

	-- Read blacklists
	local blacklists = {
		["IP"] = {},
		["RDNS"] = {},
		["ASN"] = {},
		["USER_AGENT"] = {},
		["URI"] = {},
		["IGNORE_IP"] = {},
		["IGNORE_RDNS"] = {},
		["IGNORE_ASN"] = {},
		["IGNORE_USER_AGENT"] = {},
		["IGNORE_URI"] = {},
	}

	local server_name, err = get_variable("SERVER_NAME", false)
	if not server_name then
		return self:ret(false, "can't get SERVER_NAME variable : " .. err)
	end

	-- Iterate over each kind and server
	local i = 0
	for key in server_name:gmatch("%S+") do
		for kind, _ in pairs(blacklists) do
			local file_path = "/var/cache/bunkerweb/blacklist/" .. key .. "/" .. kind .. ".list"
			local f = open(file_path, "r")
			if f then
				for line in f:lines() do
					if line ~= "" then
						table.insert(blacklists[kind], line)
						i = i + 1
					end
				end
				f:close()
			end
			blacklists[kind] = deduplicate_list(blacklists[kind])
		end

		-- Load service specific ones into internalstore
		local ok
		ok, err = self.internalstore:set("plugin_blacklist_lists_" .. key, blacklists, nil, true)
		if not ok then
			return self:ret(false, "can't store blacklist " .. key .. " list into internalstore : " .. err)
		end

		self.logger:log(
			INFO,
			"successfully loaded " .. tostring(i) .. " IP/network/rDNS/ASN/User-Agent/URI for the service: " .. key
		)

		i = 0
		blacklists = {
			["IP"] = {},
			["RDNS"] = {},
			["ASN"] = {},
			["USER_AGENT"] = {},
			["URI"] = {},
			["IGNORE_IP"] = {},
			["IGNORE_RDNS"] = {},
			["IGNORE_ASN"] = {},
			["IGNORE_USER_AGENT"] = {},
			["IGNORE_URI"] = {},
		}
	end
	local header_rules, header_err = get_header_rules("BLACKLIST_HEADER")
	if not header_rules then
		return self:ret(false, header_err)
	end
	local header_ok, header_store_err = self.internalstore:set("plugin_blacklist_header_rules", header_rules, nil, true)
	if not header_ok then
		return self:ret(false, header_store_err)
	end
	local ignore_rules, ignore_err = get_header_rules("BLACKLIST_IGNORE_HEADER")
	if not ignore_rules then
		return self:ret(false, ignore_err)
	end
	local ignore_ok, ignore_store_err =
		self.internalstore:set("plugin_blacklist_ignore_header_rules", ignore_rules, nil, true)
	if not ignore_ok then
		return self:ret(false, ignore_store_err)
	end
	return self:ret(true, "successfully loaded all IP/network/rDNS/ASN/User-Agent/URI")
end

function blacklist:access()
	-- Check if access is needed
	if not self:is_needed() then
		return self:ret(true, "access not needed")
	end
	-- An ignore header wins over everything, cached verdicts included.
	local ignored_header = match_header_rules(self.ctx, self.ignore_header_rules, "BLACKLIST_IGNORE_HEADER_VALUE")
	if ignored_header then
		return self:ret(true, "header " .. ignored_header .. " is ignored")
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
		elseif cached and cached ~= "ok" then
			local data = self:get_data(cached)
			self:set_metric("counters", "failed_" .. data.id, 1)
			return self:ret(
				true,
				k .. " is in cached blacklist (info : " .. cached .. ")",
				get_deny_status(),
				nil,
				data
			)
		end
		if ok and cached then
			already_cached[k] = true
		end
	end
	-- Header rules are matched per request and never cached : the cache is keyed by a client
	-- attribute, so a cached hit would also cover later requests carrying no header at all.
	local matched_header = match_header_rules(self.ctx, self.header_rules, "BLACKLIST_HEADER_VALUE")
	if matched_header then
		local header_data = self:get_data("header " .. matched_header)
		self:set_metric("counters", "failed_" .. header_data.id, 1)
		return self:ret(true, "header " .. matched_header .. " is blacklisted", get_deny_status(), nil, header_data)
	end
	-- Check lists
	if not self.lists then
		return self:ret(false, "lists is nil")
	end
	-- Perform checks
	for k, _ in pairs(checks) do
		if not already_cached[k] then
			local ok, blacklisted, incomplete = self:is_blacklisted(k)
			if ok == nil then
				self.logger:log(ERR, "error while checking if " .. k .. " is blacklisted : " .. blacklisted)
			else
				-- A verdict taken without the complete rDNS check (resolver error) is not cached: the next request retries it
				if not incomplete then
					-- luacheck: ignore 421
					local ok, err = self:add_to_cache(self:kind_to_ele(k), blacklisted)
					if not ok then
						self.logger:log(ERR, "error while adding element to cache : " .. err)
					end
				end
				if blacklisted ~= "ok" then
					local data = self:get_data(blacklisted)
					self:set_metric("counters", "failed_" .. data.id, 1)
					return self:ret(
						true,
						k .. " is blacklisted (info : " .. blacklisted .. ")",
						get_deny_status(),
						nil,
						data
					)
				end
			end
		end
	end

	-- Return
	return self:ret(true, "not blacklisted")
end

function blacklist:preread()
	return self:access()
end

function blacklist:kind_to_ele(kind)
	if kind == "IP" then
		return "ip" .. self.ctx.bw.remote_addr
	elseif kind == "UA" then
		return "ua" .. self.ctx.bw.http_user_agent
	elseif kind == "URI" then
		return "uri" .. self.ctx.bw.uri
	end
end

function blacklist:is_in_cache(ele)
	local ok, data = self.cachestore_local:get("plugin_blacklist_" .. self.ctx.bw.server_name .. ele)
	if not ok then
		return false, data
	end
	return true, data
end

function blacklist:add_to_cache(ele, value)
	local ok, err = self.cachestore_local:set("plugin_blacklist_" .. self.ctx.bw.server_name .. ele, value, 86400)
	if not ok then
		return false, err
	end
	return true
end

function blacklist:is_blacklisted(kind)
	if kind == "IP" then
		return self:is_blacklisted_ip()
	elseif kind == "URI" then
		return self:is_blacklisted_uri()
	elseif kind == "UA" then
		return self:is_blacklisted_ua()
	end
	return false, "unknown kind " .. kind
end

function blacklist:is_blacklisted_ip()
	-- Check if IP is in ignore list
	local ipm, err = ipmatcher_new(self.lists["IGNORE_IP"])
	if not ipm then
		return nil, err
	end
	local match, err = ipm:match(self.ctx.bw.remote_addr)
	if err then
		return nil, err
	end
	if not match then
		-- Check if IP is in blacklist
		ipm, err = ipmatcher.new(self.lists["IP"])
		if not ipm then
			return nil, err
		end
		match, err = ipm:match(self.ctx.bw.remote_addr)
		if err then
			return nil, err
		end
		if match then
			return true, "ip"
		end
	end

	-- Check if rDNS is needed
	local rdns_failed = false
	local check_rdns = self.lists["RDNS"] and #self.lists["RDNS"] > 0
	if self.variables["BLACKLIST_RDNS_GLOBAL"] == "yes" and not self.ctx.bw.ip_is_global then
		check_rdns = false
	end
	if check_rdns then
		-- Get rDNS
		-- luacheck: ignore 421
		local rdns_list, err, remembered = get_rdns(self.ctx.bw.remote_addr, self.ctx, true)
		if rdns_list then
			-- Check if rDNS is in ignore list (forward-confirmed before honoring the bypass, fail-closed)
			local ignore_suffix, _, forward_failed = rdns_forward_confirmed(
				rdns_list,
				self.lists["IGNORE_RDNS"],
				self.ctx,
				self.ctx.bw.remote_addr,
				self.logger
			)
			-- Check if rDNS is in blacklist
			if ignore_suffix == nil then
				for _, rdns in ipairs(rdns_list) do
					for _, suffix in ipairs(self.lists["RDNS"]) do
						if rdns:sub(-#suffix) == suffix then
							-- Still denied when the ignore could not be confirmed, but the verdict is incomplete : not cached
							return true, "rDNS " .. suffix, forward_failed
						end
					end
				end
			end
		else
			rdns_failed = true
			-- A failure remembered from an earlier request is not logged as an error again
			self.logger:log(remembered and INFO or ERR, "error while getting rdns : " .. err)
		end
	end

	-- Check if ASN is in ignore list
	if self.ctx.bw.ip_is_global then
		local asn, err = get_asn(self.ctx.bw.remote_addr)
		if not asn then
			self.logger:log(ngx.ERR, "can't get ASN of IP " .. self.ctx.bw.remote_addr .. " : " .. err)
		else
			local ignore = false
			for _, ignore_asn in ipairs(self.lists["IGNORE_ASN"]) do
				if ignore_asn == tostring(asn) then
					ignore = true
					break
				end
			end
			-- Check if ASN is in blacklist
			if not ignore then
				for _, bl_asn in ipairs(self.lists["ASN"]) do
					if bl_asn == tostring(asn) then
						return true, "ASN " .. bl_asn
					end
				end
			end
		end
	end

	-- Not blacklisted (third value: the rDNS check could not run)
	return false, "ok", rdns_failed
end

function blacklist:is_blacklisted_uri()
	-- Check if URI is in ignore list
	local ignore = false
	for _, ignore_uri in ipairs(self.lists["IGNORE_URI"]) do
		if regex_match(self.ctx.bw.uri, ignore_uri, nil, "BLACKLIST_IGNORE_URI(_URLS)") then
			ignore = true
			break
		end
	end
	-- Check if URI is in blacklist
	if not ignore then
		for _, uri in ipairs(self.lists["URI"]) do
			if regex_match(self.ctx.bw.uri, uri, nil, "BLACKLIST_URI(_URLS)") then
				return true, "URI " .. uri
			end
		end
	end
	-- URI is not blacklisted
	return false, "ok"
end

function blacklist:is_blacklisted_ua()
	-- Check if UA is in ignore list
	local ignore = false
	for _, ignore_ua in ipairs(self.lists["IGNORE_USER_AGENT"]) do
		if regex_match(self.ctx.bw.http_user_agent, ignore_ua, nil, "BLACKLIST_IGNORE_USER_AGENT(_URLS)") then
			ignore = true
			break
		end
	end
	-- Check if UA is in blacklist
	if not ignore then
		for _, ua in ipairs(self.lists["USER_AGENT"]) do
			if regex_match(self.ctx.bw.http_user_agent, ua, nil, "BLACKLIST_USER_AGENT(_URLS)") then
				return true, "UA " .. ua
			end
		end
	end
	-- UA is not blacklisted
	return false, "ok"
end

-- luacheck: ignore 212
function blacklist:get_data(blacklisted)
	local data = {}
	if blacklisted:lower() == "ip" then
		data["id"] = "ip"
	else
		local id, value = blacklisted:match("^(%w+) (.+)$")
		if id and value then
			id = id:lower()
			data["id"] = id
			data[id] = value
		end
	end
	return data
end

return blacklist
