local class = require "middleclass"
local plugin = require "bunkerweb.plugin"
local utils = require "bunkerweb.utils"

local redirect = class("redirect", plugin)

redirect.hot_apply = {}

local get_variable = utils.get_variable

-- Called only by the matching location, before access, just like NGINX's return directive.
function redirect.static.send(suffix)
	local target = get_variable("REDIRECT_TO" .. suffix)
	if not target or target == "" then
		return ngx.exit(ngx.HTTP_INTERNAL_SERVER_ERROR)
	end
	if get_variable("REDIRECT_TO_REQUEST_URI" .. suffix) == "yes" then
		target = target .. ngx.var.request_uri
	end
	local status = get_variable("REDIRECT_TO_STATUS_CODE" .. suffix)
	return ngx.redirect(target, tonumber(status) or 301)
end

return redirect
