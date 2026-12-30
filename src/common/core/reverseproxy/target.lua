local store = require("bunkerweb.datastore"):new(ngx.shared.internalstore)

-- Both arguments come from the rendered location, including the service id even when it has aliases.
return function(scope, key)
	local variables = store:get("variables", true)
	local settings = variables and variables[scope]
	local target = settings and settings[key]
	if type(target) ~= "string" or target == "" or target:find("[$\\]") then
		ngx.log(ngx.ERR, "missing or invalid backend setting ", key, " for ", scope)
		return ""
	end
	return target
end
