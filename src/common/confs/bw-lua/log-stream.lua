-- log phase of every stream service (server-stream/log-stream-lua.conf).
local clogger    = require "bunkerweb.logger"
local helpers    = require "bunkerweb.helpers"
local cdatastore = require "bunkerweb.datastore"
local utils      = require "bunkerweb.utils"
local cjson      = require "cjson"

local ngx = ngx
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
local internalstore  = cdatastore:new(ngx.shared.internalstore_stream)
logger:log(INFO, "log phase started")

-- Fill ctx
logger:log(INFO, "filling ngx.ctx ...")
local ok, ret, errors, ctx = fill_ctx()
if not ok then
	logger:log(ERR, "fill_ctx() failed : " .. ret)
elseif errors then
	for i, error in ipairs(errors) do
		logger:log(ERR, "fill_ctx() error " .. tostring(i) .. " : " .. error)
	end
end
logger:log(INFO, "ngx.ctx filled (ret = " .. ret .. ")")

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

local phase_order = get_phase_order(order, "log_stream", ngx.var.server_name)

-- Call log_stream() methods
logger:log(INFO, "calling log_stream() methods of plugins ...")
for i, plugin_id in ipairs(phase_order) do
	-- Require call
	local plugin_lua, err = require_plugin(plugin_id)
	if plugin_lua == false then
		logger:log(ERR, err)
	elseif plugin_lua == nil then
		logger:log(INFO, err)
	else
		-- Check if plugin has log_stream method
		if plugin_lua.log_stream ~= nil then
			-- New call
			local ok, plugin_obj = new_plugin(plugin_lua, ctx)
			if not ok then
				logger:log(ERR, plugin_obj)
			else
				local ok, ret = call_plugin(plugin_obj, "log_stream")
				if not ok then
					logger:log(ERR, ret)
				elseif not ret.ret then
					logger:log(ERR, plugin_id .. ":log_stream() call failed : " .. ret.msg)
				else
					logger:log(INFO, plugin_id .. ":log_stream() call successful : " .. ret.msg)
				end
			end
		else
			logger:log(INFO, "skipped execution of " .. plugin_id .. " because method log_stream() is not defined")
		end
	end
end
logger:log(INFO, "called log_stream() methods of plugins")

-- Display reason at info level
local reason, reason_data = get_reason(ctx)
if reason then
	if is_whitelisted(ctx) then
		logger:log(INFO, "client was allowed with reason " .. reason .. " and data = " .. encode(reason_data))
	else
		logger:log(INFO, "client was denied with reason " .. reason .. " and data = " .. encode(reason_data))
	end
end

logger:log(INFO, "log phase ended")
