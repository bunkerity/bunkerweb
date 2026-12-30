local cjson = require "cjson"
local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local country = class("country", plugin)

country.hot_apply = {}

local get_deny_status = utils.get_deny_status
local regex_match = utils.regex_match
local match_header_rules = utils.match_header_rules
local decode = cjson.decode
local encode = cjson.encode
local WARN = ngx.WARN
local ERR = ngx.ERR

-- Helper function to convert space-separated string to a set
local function string_to_set(str, logger)
	local set = {}
	if str and str ~= "" then
		for item in str:gmatch("%S+") do
			local token = item:upper()
			if token:sub(1, 1) == "@" then
				-- Resource-group tokens (e.g. @EU) are expanded to flat country codes upstream
				-- during config generation. One reaching Lua means expansion didn't run for it
				-- (it could never match a 2-letter country code), so just log and skip it.
				if logger then
					logger:log(WARN, "unexpanded group token " .. token .. " in country setting")
				end
			else
				set[token] = true
			end
		end
	end
	return set
end

function country:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "country", ctx)

	-- Initialize whitelist and blacklist sets once
	self.whitelist = string_to_set(self.variables["WHITELIST_COUNTRY"], self.logger)
	self.blacklist = string_to_set(self.variables["BLACKLIST_COUNTRY"], self.logger)

	-- Initialize ignore URI list once
	self.ignore_uri = {}
	local ignore_uri_var = self.variables["COUNTRY_IGNORE_URI"]
	if ignore_uri_var and ignore_uri_var ~= "" then
		for pattern in ignore_uri_var:gmatch("%S+") do
			table.insert(self.ignore_uri, pattern)
		end
	end

	-- Only request phases have a server name to look the rules up with. Unlike the other list
	-- plugins this initialize() also runs during init_by_lua, where there is no ctx.bw.
	self.header_rules = {}
	if self.is_request then
		self.header_rules = self:load_header_rules("plugin_country_header_rules")
	end
end

-- COUNTRY_IGNORE_HEADER_NAME/_VALUE are numbered pairs : resolve them once here instead of
-- walking every scoped variable on every request.
function country:init()
	local ok, err = self:init_header_rules("COUNTRY_IGNORE_HEADER", "plugin_country_header_rules")
	if not ok then
		return self:ret(false, err)
	end
	return self:ret(true, "successfully loaded country ignore header rules")
end

function country:is_ignored_uri()
	local uri = self.ctx.bw.uri
	if not uri then
		return false
	end
	-- Only the normalized path is matched, alone and joined with the query string : the raw request
	-- path (//x, /%78, /./x) is routed like the normalized one but must not slip past a pattern.
	local query = (self.ctx.bw.request_uri or ""):match("%?(.*)$")
	local uri_query = query and (uri .. "?" .. query)
	for _, pattern in ipairs(self.ignore_uri) do
		if regex_match(uri, pattern, nil, "COUNTRY_IGNORE_URI") then
			return true, pattern
		end
		if uri_query and regex_match(uri_query, pattern, nil, "COUNTRY_IGNORE_URI") then
			return true, pattern
		end
	end
	return false
end

function country:access()
	-- Don't go further if nothing is enabled
	if self.variables["WHITELIST_COUNTRY"] == "" and self.variables["BLACKLIST_COUNTRY"] == "" then
		return self:ret(true, "country not activated")
	end

	-- Skip check if URI is ignored
	if #self.ignore_uri > 0 then
		local ignored, pattern = self:is_ignored_uri()
		if ignored then
			return self:ret(true, "URI " .. self.ctx.bw.uri .. " is ignored (pattern = " .. pattern .. ")")
		end
	end

	-- Header rules are matched per request and never cached : the cache is keyed by the client
	-- IP, so a cached hit would also cover later requests carrying no header at all.
	local ignored_header = match_header_rules(self.ctx, self.header_rules, "COUNTRY_IGNORE_HEADER_VALUE")
	if ignored_header then
		return self:ret(true, "header " .. ignored_header .. " is ignored")
	end

	-- Check if IP is in cache
	local _, data = self:is_in_cache(self.ctx.bw.remote_addr)
	if data then
		data = decode(data)
		if data.result == "ok" then
			return self:ret(
				true,
				"client IP "
					.. self.ctx.bw.remote_addr
					.. " is in country cache (not blacklisted, country = "
					.. data.country
					.. ")"
			)
		end
		self:set_metric("counters", "failed_country", 1)
		return self:ret(
			true,
			"client IP "
				.. self.ctx.bw.remote_addr
				.. " is in country cache (blacklisted, country = "
				.. data.country
				.. ")",
			get_deny_status(),
			nil,
			{
				id = "country",
				country = data.country,
			}
		)
	end

	-- Don't go further if IP is not global
	if not self.ctx.bw.ip_is_global then
		local ok, err = self:add_to_cache(self.ctx.bw.remote_addr, "unknown", "ok")
		if not ok then
			return self:ret(false, "error while adding ip to cache : " .. err)
		end
		return self:ret(true, "client IP " .. self.ctx.bw.remote_addr .. " is not global, skipping check")
	end

	-- Get the country of client (resolved once per request by fill_ctx())
	local country_data = self.ctx.bw.country
	local err
	if not country_data or country_data == "unknown" then
		local msg = "can't get country of client IP " .. self.ctx.bw.remote_addr
		if self.variables["WHITELIST_COUNTRY"] == "" then
			return self:ret(false, msg)
		end
		-- An allowlist admits only a listed country: an unreadable database or an unknown address must not lift
		-- it. Not cached, the next request looks the address up again.
		self:set_metric("counters", "failed_country", 1)
		return self:ret(true, msg, get_deny_status(), nil, {
			id = "country",
			country = "unknown",
		})
	end

	-- Process whitelist first
	if self.variables["WHITELIST_COUNTRY"] ~= "" then
		if self.whitelist[country_data] then
			local ok
			ok, err = self:add_to_cache(self.ctx.bw.remote_addr, country_data, "ok")
			if not ok then
				return self:ret(false, "error while adding item to cache : " .. err)
			end
			return self:ret(
				true,
				"client IP " .. self.ctx.bw.remote_addr .. " is whitelisted (country = " .. country_data .. ")"
			)
		end

		local ok
		ok, err = self:add_to_cache(self.ctx.bw.remote_addr, country_data, "ko")
		if not ok then
			self.logger:log(ERR, "error while adding item to cache : " .. err)
		end
		self:set_metric("counters", "failed_country", 1)
		return self:ret(
			true,
			"client IP " .. self.ctx.bw.remote_addr .. " is not whitelisted (country = " .. country_data .. ")",
			get_deny_status(),
			nil,
			{
				id = "country",
				country = country_data,
			}
		)
	end

	-- And then blacklist
	if self.variables["BLACKLIST_COUNTRY"] ~= "" then
		if self.blacklist[country_data] then
			local ok
			ok, err = self:add_to_cache(self.ctx.bw.remote_addr, country_data, "ko")
			if not ok then
				self.logger:log(ERR, "error while adding item to cache : " .. err)
			end
			self:set_metric("counters", "failed_country", 1)
			return self:ret(
				true,
				"client IP " .. self.ctx.bw.remote_addr .. " is blacklisted (country = " .. country_data .. ")",
				get_deny_status(),
				nil,
				{
					id = "country",
					country = country_data,
				}
			)
		end
	end

	-- Country IP is not in blacklist
	local ok, err = self:add_to_cache(self.ctx.bw.remote_addr, country_data, "ok")
	if not ok then
		return self:ret(false, "error while caching IP " .. self.ctx.bw.remote_addr .. " : " .. err)
	end
	return self:ret(
		true,
		"client IP " .. self.ctx.bw.remote_addr .. " is not blacklisted (country = " .. country_data .. ")"
	)
end

function country:preread()
	return self:access()
end

-- SERVER_NAME cannot contain "/", so the address cannot extend the service name.
function country:cache_key(ip)
	return "plugin_country_" .. self.ctx.bw.server_name .. "/" .. ip
end

function country:is_in_cache(ip)
	local ok, data = self.cachestore_local:get(self:cache_key(ip))
	if not ok then
		return false, data
	end
	return true, data
end

function country:add_to_cache(ip, country_data, result)
	local ok, err =
		self.cachestore_local:set(self:cache_key(ip), encode({ country = country_data, result = result }), 86400)
	if not ok then
		return false, err
	end
	return true
end

return country
