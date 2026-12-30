local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local clientcache = class("clientcache", plugin)

clientcache.hot_apply = {}

function clientcache:initialize(ctx)
	plugin.initialize(self, "clientcache", ctx)
end

function clientcache:set()
	-- The http map has always used the global policy, even for sites with an override.
	-- Populate it before custom return directives. NGINX still matches the final URI in its header filter.
	if ngx.var.bw_client_cache_control ~= "" then
		return self:ret(true, "the map holds the policy")
	end
	local policy, err = utils.get_variable("CLIENT_CACHE_CONTROL", false)
	if not policy then
		return self:ret(false, err)
	end
	ngx.var.bw_client_cache_control = policy
	return self:ret(true, "set client cache policy")
end

return clientcache
