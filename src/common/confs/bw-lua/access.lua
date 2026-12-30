-- access phase of every HTTP service (server-http/access-lua.conf).
local clogger       = require "bunkerweb.logger"
local helpers       = require "bunkerweb.helpers"
local utils         = require "bunkerweb.utils"
local cdatastore    = require "bunkerweb.datastore"
local ccachestore   = require "bunkerweb.cachestore"

local ngx = ngx
local info_on = require("ngx.errlog").get_sys_filter_level() >= ngx.INFO
local ngx_req = ngx.req
local is_internal = ngx_req.is_internal
local exit = ngx.exit
local ngx_redirect = ngx.redirect
local ERR = ngx.ERR
local INFO = ngx.INFO
local WARN = ngx.WARN
local NOTICE = ngx.NOTICE
local OK = ngx.OK
local HTTP_MOVED_TEMPORARILY = ngx.HTTP_MOVED_TEMPORARILY
local HTTP_BAD_REQUEST = ngx.HTTP_BAD_REQUEST
local HTTP_TOO_MANY_REQUESTS = ngx.HTTP_TOO_MANY_REQUESTS
local HTTP_NOT_ALLOWED = ngx.HTTP_NOT_ALLOWED
local reason_statuses = {
	[HTTP_BAD_REQUEST] = true,
	[HTTP_TOO_MANY_REQUESTS] = true,
	[HTTP_NOT_ALLOWED] = true,
}
local fill_ctx = helpers.fill_ctx
local save_ctx = helpers.save_ctx
local require_plugin = helpers.require_plugin
local new_plugin = helpers.new_plugin
local call_plugin = helpers.call_plugin
local is_whitelisted = utils.is_whitelisted
local is_ip_whitelisted = utils.is_ip_whitelisted
local is_banned = utils.is_banned
local set_reason = utils.set_reason
local get_deny_status = utils.get_deny_status
local save_session = utils.save_session
local get_security_mode = utils.get_security_mode
local tostring = tostring

-- Don't process internal requests, except a request that a custom config only rewrote : the
-- set phase ran on it before the rewrite (set-lua.conf is included first) and marked it, and
-- its access checks have not run yet. An internal redirect or a subrequest gets a fresh
-- ngx.ctx whose ctx.bw is rebuilt by the set phase's internal path without that mark.
local logger        = clogger:new("ACCESS")
local bw_ctx = ngx.ctx.bw
if is_internal() and not (bw_ctx and bw_ctx.access_pending) then
	if info_on then logger:log(INFO, "skipped access phase because request is internal") end
	return true
end

-- Start access phase
local internalstore = cdatastore:new(ngx.shared.internalstore)
if info_on then logger:log(INFO, "access phase started") end

-- Update cachestore (IPC poll requires ngx.sleep, only safe in access/rewrite/content/timer phases)
local cachestore = ccachestore:new(false)
local ok, err = cachestore:update()
if not ok then
	logger:log(ERR, "can't update cachestore : " .. err)
end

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

-- Get security mode
local security_mode = get_security_mode(ctx)
ctx.bw.access_pending = nil
ctx.bw.rewritten = is_internal()

-- Process bans as soon as possible
if not is_whitelisted(ctx) then
	local banned, reason, ttl, reason_data = is_banned(ctx.bw.remote_addr, ctx.bw.server_name)
	if banned == nil then
		logger:log(ERR, "can't check if IP " .. ctx.bw.remote_addr .. " is banned : " .. reason)
	elseif banned then
		-- The flag checked above only reflects the whitelist cache, and the sole code
		-- that fills it runs later in the plugin chain, which this branch exits before
		-- reaching. Without an authoritative re-check here, a banned IP could never be
		-- rescued by whitelisting it.
		local whitelisted, wl_info = is_ip_whitelisted(ctx.bw.remote_addr, ctx.bw.server_name)
		if whitelisted == nil then
			logger:log(ERR, "can't check whitelist for banned IP " .. ctx.bw.remote_addr .. " : " .. wl_info)
		end
		-- rDNS and composite rules are only evaluated by the plugin, which the set phase did not run
		if not whitelisted then
			local plugin_lua = require_plugin("whitelist")
			if plugin_lua and plugin_lua.access ~= nil then
				local ok, plugin_obj = new_plugin(plugin_lua, ctx)
				local ret
				if ok then
					ok, ret = call_plugin(plugin_obj, "access")
				end
				if not ok then
					logger:log(ERR, ret or plugin_obj)
				elseif is_whitelisted(ctx) then
					whitelisted, wl_info = true, ret.msg
				end
			end
		end
		if whitelisted then
			logger:log(WARN,
				"IP " .. ctx.bw.remote_addr .. " is banned with reason " .. reason .. " but is whitelisted (info : " .. wl_info .. "), ignoring the ban")
		else
			ctx.bw.is_banned = true
			set_reason(reason, reason_data, ctx, security_mode)
			save_ctx(ctx)
			if security_mode == "block" then
				logger:log(WARN,
					"IP " .. ctx.bw.remote_addr .. " is banned with reason " .. reason .. " (" .. tostring(ttl) .. "s remaining)")
				return exit(get_deny_status())
			end
			logger:log(WARN,
					"detected IP " .. ctx.bw.remote_addr .. " ban with reason " .. reason .. " (" .. tostring(ttl) .. "s remaining)")
			return exit(OK)
		end
	else
		if info_on then logger:log(INFO, "IP " .. ctx.bw.remote_addr .. " is not banned") end
	end
end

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

local phase_order = get_phase_order(order, "access", ngx.var.server_name)

-- Call access() methods
if info_on then logger:log(INFO, "calling access() methods of plugins ...") end
local status = nil
local redirect = nil
for i, plugin_id in ipairs(phase_order) do
	-- Require call
	local plugin_lua, err = require_plugin(plugin_id)
	if plugin_lua == false then
		logger:log(ERR, err)
	elseif plugin_lua == nil then
		if info_on then logger:log(INFO, err) end
	else
		-- Check if plugin has access method
		if plugin_lua.access ~= nil then
			-- New call
			local ok, plugin_obj = new_plugin(plugin_lua, ctx)
			if not ok then
				logger:log(ERR, plugin_obj)
			else
				local ok, ret = call_plugin(plugin_obj, "access")
				if not ok then
					logger:log(ERR, ret)
				elseif not ret.ret then
					logger:log(ERR, plugin_id .. ":access() call failed : " .. ret.msg)
				else
					if info_on then logger:log(INFO, plugin_id .. ":access() call successful : " .. ret.msg) end
				end
				if ret.status and not ret.redirect then
					local reason_status = ret.status == get_deny_status() or reason_statuses[ret.status]
					if security_mode == "detect" then
						if reason_status then
							-- Plugins that check the mode themselves (misc, limit, badbehavior,
							-- workflows) never reach this branch : they return no status at all in
							-- detect. The ones that do reach it (blacklist, country, dnsbl, greylist,
							-- reversescan) still need their reason recorded, otherwise the detection
							-- is logged and nothing else — no Reports row, despite _report_clause()
							-- keeping every security_mode = "detect" row precisely for this case.
							set_reason(plugin_id, ret.data, ctx, security_mode)
							if is_whitelisted(ctx) then
								logger:log(WARN, "detected allow access from " .. plugin_id .. " : " .. ret.msg)
							else
								logger:log(WARN, "detected deny access from " .. plugin_id .. " : " .. ret.msg)
							end
							break
						end
					elseif reason_status then
						set_reason(plugin_id, ret.data, ctx)
						-- The status is returned below whatever the whitelist flag says, and a plugin ordered
						-- before whitelist (mtls) can deny a client the flag already marks: the verdict is a denial.
						ctx.bw.access_denied = true
						logger:log(WARN, "denied access from " .. plugin_id .. " : " .. ret.msg)
					else
						logger:log(NOTICE, plugin_id .. " returned status " .. tostring(ret.status) .. " : " .. ret.msg)
					end
					status = ret.status
					break
				elseif ret.redirect then
					if ret.status then
						status = ret.status
					end
					logger:log(NOTICE, plugin_id .. " redirect to " .. ret.redirect .. " : " .. ret.msg)
					redirect = ret.redirect
					ctx.bw.location_header = redirect
					break
				end
			end
		else
			if info_on then logger:log(INFO, "skipped execution of " .. plugin_id .. " because method access() is not defined") end
		end
	end
end
if info_on then logger:log(INFO, "called access() methods of plugins") end

-- Keep the identity a plugin wrote to $auth_user (authbasic, PRO login plugins). The server-level
-- set directive some plugins ship for that variable runs again on an internal redirect (index,
-- try_files) and blanks it before the log phase, so core copies it into $bw_auth_user, declared
-- once by a map in http.conf, which no set directive touches. Every way out of the loop above,
-- a denial included, comes through here.
local auth_user = ngx.var.auth_user
if auth_user and auth_user ~= "" then
	ngx.var.bw_auth_user = auth_user
end

-- Save session
ok, err = save_session(ctx)
if ok then
	if info_on then logger:log(INFO, err) end
else
	logger:log(ERR, err)
end

-- Save ctx
save_ctx(ctx)

if info_on then logger:log(INFO, "access phase ended") end

-- Return status if needed
if status then
	return exit(status)
end

-- Redirect if needed
if redirect then
	return ngx_redirect(redirect, status or HTTP_MOVED_TEMPORARILY)
end

return true
