-- Challenge page of every service with antibot (server-http/antibot.conf).
local logger   = require "bunkerweb.logger":new("ANTIBOT")
local helpers  = require "bunkerweb.helpers"

local ngx = ngx
local ERR = ngx.ERR
local INFO = ngx.INFO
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
local antibot  = require "antibot.antibot":new(ctx)
local ret      = antibot:content()
if not ret.ret then
    logger:log(ERR, "antibot:content() failed : " .. ret.msg)
else
    logger:log(INFO, "antibot:content() success : " .. ret.msg)
end
save_ctx(ctx)
