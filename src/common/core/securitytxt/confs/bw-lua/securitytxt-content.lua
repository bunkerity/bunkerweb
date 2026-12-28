-- security.txt of every service that publishes one (server-http/securitytxt.conf).
local logger   = require "bunkerweb.logger":new("SECURITYTXT")
local helpers  = require "bunkerweb.helpers"

local ngx      = ngx
local ERR      = ngx.ERR
local INFO     = ngx.INFO
local fill_ctx = helpers.fill_ctx
local save_ctx = helpers.save_ctx
local tostring = tostring

local ok, ret, errors, ctx = fill_ctx()
if not ok then
	logger:log(ERR, "fill_ctx() failed : " .. ret)
elseif errors then
	for i, error in ipairs(errors) do
		logger:log(ERR, "fill_ctx() error " .. tostring(i) .. " : " .. error)
	end
end
local securitytxt  = require "securitytxt.securitytxt":new(ctx)
local ret          = securitytxt:content()
if not ret.ret then
	logger:log(ERR, "securitytxt:content() failed : " .. ret.msg)
else
	logger:log(INFO, "securitytxt:content() success : " .. ret.msg)
end
save_ctx(ctx)
