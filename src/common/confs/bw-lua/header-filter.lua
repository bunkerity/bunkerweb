-- header_filter phase of every HTTP service (server-http/header-lua.conf).
local clogger    = require "bunkerweb.logger"
local helpers    = require "bunkerweb.helpers"
local cdatastore = require "bunkerweb.datastore"

local ngx = ngx
local info_on = require("ngx.errlog").get_sys_filter_level() >= ngx.INFO
local ERR = ngx.ERR
local INFO = ngx.INFO
local fill_ctx = helpers.fill_ctx
local save_ctx = helpers.save_ctx
local require_plugin = helpers.require_plugin
local new_plugin = helpers.new_plugin
local call_plugin = helpers.call_plugin
local tostring = tostring

-- Start set phase
local logger     = clogger:new("HEADER")
local internalstore  = cdatastore:new(ngx.shared.internalstore)
if info_on then logger:log(INFO, "header phase started") end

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

local phase_order = get_phase_order(order, "header", ngx.var.server_name)

-- Call header() methods
if info_on then logger:log(INFO, "calling header() methods of plugins ...") end
for i, plugin_id in ipairs(phase_order) do
	-- Require call
	local plugin_lua, err = require_plugin(plugin_id)
	if plugin_lua == false then
		logger:log(ERR, err)
	elseif plugin_lua == nil then
		if info_on then logger:log(INFO, err) end
	else
		-- Check if plugin has header method
		if plugin_lua.header ~= nil then
			-- New call
			local ok, plugin_obj = new_plugin(plugin_lua, ctx)
			if not ok then
				logger:log(ERR, plugin_obj)
			else
				local ok, ret = call_plugin(plugin_obj, "header")
				if not ok then
					logger:log(ERR, ret)
				elseif not ret.ret then
					logger:log(ERR, plugin_id .. ":header() call failed : " .. ret.msg)
				else
					if info_on then logger:log(INFO, plugin_id .. ":header() call successful : " .. ret.msg) end
				end
			end
		else
			if info_on then logger:log(INFO, "skipped execution of " .. plugin_id .. " because method header() is not defined") end
		end
	end
end
if info_on then logger:log(INFO, "called header() methods of plugins") end

-- Save ctx
save_ctx(ctx)

return true
