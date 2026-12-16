local class = require "middleclass"
local plugin = require "bunkerweb.plugin"

local authuser = class("authuser", plugin)

function authuser:initialize(ctx)
	plugin.initialize(self, "authuser", ctx)
end

-- What a released PRO login plugin does: write the variable in the access phase, nothing else.
-- The name comes from a request header so a test can pick it.
function authuser:access()
	if self.variables["USE_AUTHUSER"] ~= "yes" then
		return self:ret(true, "disabled")
	end
	local user = ngx.req.get_headers()["x-test-user"]
	if user and user ~= "" then
		ngx.var.auth_user = user
	end
	return self:ret(true, "ok")
end

return authuser
