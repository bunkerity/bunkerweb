-- log phase of every HTTP service (server-http/log-lua.conf).
local clogger    = require "bunkerweb.logger"
local helpers    = require "bunkerweb.helpers"
local cdatastore = require "bunkerweb.datastore"
local utils      = require "bunkerweb.utils"
local cjson		 = require "cjson"

local ngx = ngx
local info_on = require("ngx.errlog").get_sys_filter_level() >= ngx.INFO
local ERR = ngx.ERR
local INFO = ngx.INFO
local fill_ctx = helpers.fill_ctx
local get_reason = utils.get_reason
local is_whitelisted = utils.is_whitelisted
local require_plugin = helpers.require_plugin
local new_plugin = helpers.new_plugin
local call_plugin = helpers.call_plugin
local tostring = tostring
local encode = cjson.encode

-- Start log phase
local logger     = clogger:new("LOG")
local internalstore  = cdatastore:new(ngx.shared.internalstore)
if info_on then logger:log(INFO, "log phase started") end

-- Fill ctx
if info_on then logger:log(INFO, "filling ngx.ctx ...") end
local ok, ret, errors, ctx = fill_ctx()
if not ok then
	logger:log(ERR, "fill_ctx() failed : " .. ret)
elseif errors then
	for i, error in ipairs(errors) do
		logger:log(ERR, "fill_ctx() error " .. tostring(i) .. " : " .. error)
	end
end
if info_on then logger:log(INFO, "ngx.ctx filled (ret = " .. ret .. ")") end

-- Get plugins order
local order, err = internalstore:get("plugins_order", true)
if not order then
	logger:log(ERR, "can't get plugins order from internalstore : " .. err)
	return
end

local function get_phase_order(ord, phase, server_name)
	if ord.per_site and server_name and ord.per_site[server_name] and ord.per_site[server_name][phase] then
		return ord.per_site[server_name][phase]
	elseif ord.global and ord.global[phase] then
		return ord.global[phase]
	end
	return ord[phase]
end

local phase_order = get_phase_order(order, "log", ngx.var.server_name)

-- Call log() methods
if info_on then logger:log(INFO, "calling log() methods of plugins ...") end
for i, plugin_id in ipairs(phase_order) do
	-- Require call
	local plugin_lua, err = require_plugin(plugin_id)
	if plugin_lua == false then
		logger:log(ERR, err)
	elseif plugin_lua == nil then
		if info_on then logger:log(INFO, err) end
	else
		-- Check if plugin has log method
		if plugin_lua.log ~= nil then
			-- New call
			local ok, plugin_obj = new_plugin(plugin_lua, ctx)
			if not ok then
				logger:log(ERR, plugin_obj)
			else
				local ok, ret = call_plugin(plugin_obj, "log")
				if not ok then
					logger:log(ERR, ret)
				elseif not ret.ret then
					logger:log(ERR, plugin_id .. ":log() call failed : " .. ret.msg)
				else
					if info_on then logger:log(INFO, plugin_id .. ":log() call successful : " .. ret.msg) end
				end
			end
		else
			if info_on then logger:log(INFO, "skipped execution of " .. plugin_id .. " because method log() is not defined") end
		end
	end
end
if info_on then logger:log(INFO, "called log() methods of plugins") end

-- Display reason at info level
local reason, reason_data, security_mode = get_reason(ctx)
if reason then
	-- A served challenge (antibot, or CrowdSec's captcha delegated to it) or a workflow redirect
	-- answers the request itself instead of blocking it -- set_reason() records that as
	-- reason_data.action == "challenge"/"captcha" (antibot.lua:set_challenge_reason,
	-- crowdsec.lua) or "redirect" (workflows.lua:apply). Logging any of the three as "denied"
	-- reads as a false block to anyone tailing the log; the client got a page or a 30x, not a
	-- block. Same three-value set bans.py's report filter uses for the same reason.
	local answered_not_blocked = type(reason_data) == "table"
		and (reason_data.action == "challenge" or reason_data.action == "captcha" or reason_data.action == "redirect")
	if security_mode == "block" then
		-- A reason the access phase answered with a deny status is a denial even for a whitelisted client;
		-- otherwise the flag says whether the whitelist rescued a request that a ban or reason would have refused.
		if is_whitelisted(ctx) and not (ctx and ctx.bw and ctx.bw.access_denied) then
			if info_on then logger:log(INFO, "client was allowed with reason " .. reason .. " and data = " .. encode(reason_data)) end
		elseif answered_not_blocked then
			if info_on then logger:log(INFO, "client was challenged or redirected with reason " .. reason .. " and data = " .. encode(reason_data)) end
		else
			if info_on then logger:log(INFO, "client was denied with reason " .. reason .. " and data = " .. encode(reason_data)) end
		end
	else
		if is_whitelisted(ctx) then
			if info_on then logger:log(INFO, "detected client allow with reason " .. reason .. " and data = " .. encode(reason_data)) end
		elseif answered_not_blocked then
			if info_on then logger:log(INFO, "detected client challenge or redirect with reason " .. reason .. " and data = " .. encode(reason_data)) end
		else
			if info_on then logger:log(INFO, "detected client deny with reason " .. reason .. " and data = " .. encode(reason_data)) end
		end
	end
end

if info_on then logger:log(INFO, "log phase ended") end
