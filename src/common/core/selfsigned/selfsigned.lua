local class = require "middleclass"
local matching_pair = require "certificates.keypair"
local plugin = require "bunkerweb.plugin"
local ssl = require "ngx.ssl"
local utils = require "bunkerweb.utils"

local selfsigned = class("selfsigned", plugin)
-- A running worker takes its settings and new files in its cache directory: init() publishes everything afresh.
selfsigned.hot_apply = { cache = true }

local ngx = ngx
local ERR = ngx.ERR
local parse_pem_cert = ssl.parse_pem_cert
local parse_pem_priv_key = ssl.parse_pem_priv_key
local ssl_server_name = ssl.server_name
local get_variable = utils.get_variable
local get_multiple_variables = utils.get_multiple_variables
local has_variable = utils.has_variable
local read_files = utils.read_files

function selfsigned:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "selfsigned", ctx)
end

function selfsigned:set()
	local https_configured = self.variables["GENERATE_SELF_SIGNED_SSL"]
	if https_configured == "yes" then
		self.ctx.bw.https_configured = "yes"
	end
	return self:ret(true, "set https_configured to " .. https_configured)
end

function selfsigned:init()
	local ret_ok, ret_err = true, "success"
	-- One map per init(), written whole: a service that gave its certificate up is no longer in it.
	local certificates = {}
	if has_variable("GENERATE_SELF_SIGNED_SSL", "yes") then
		local multisite, err = get_variable("MULTISITE", false)
		if not multisite then
			return self:ret(false, "can't get MULTISITE variable : " .. err)
		end
		if multisite == "yes" then
			local vars
			vars, err = get_multiple_variables({ "GENERATE_SELF_SIGNED_SSL", "SERVER_NAME" })
			if not vars then
				return self:ret(false, "can't get GENERATE_SELF_SIGNED_SSL variables : " .. err)
			end
			for server_name, multisite_vars in pairs(vars) do
				if multisite_vars["GENERATE_SELF_SIGNED_SSL"] == "yes" and server_name ~= "global" then
					local check, data = read_files({
						"/var/cache/bunkerweb/selfsigned/" .. server_name .. "/cert.pem",
						"/var/cache/bunkerweb/selfsigned/" .. server_name .. "/key.pem",
					})
					if not check then
						self.logger:log(ERR, "error while reading files : " .. data)
						ret_ok = false
						ret_err = "error reading files"
					else
						check, err = self:load_data(data, multisite_vars["SERVER_NAME"], certificates)
						if not check then
							self.logger:log(ERR, "error while loading data : " .. err)
							ret_ok = false
							ret_err = "error loading data"
						end
					end
				end
			end
		else
			local server_name
			server_name, err = get_variable("SERVER_NAME", false)
			if not server_name then
				return self:ret(false, "can't get SERVER_NAME variable : " .. err)
			end
			-- Same guard, same reason as `customcert:init()` : a SERVER_NAME that reached the
			-- instance EMPTY is "", not nil, so the check above does not catch it and the match then
			-- yields nil, which aborts init() inside init_by_lua on the concatenation below.
			local first_server = server_name:match("%S+")
			if not first_server then
				self.logger:log(
					ERR,
					"GENERATE_SELF_SIGNED_SSL is enabled but SERVER_NAME is empty : no service certificate to load"
				)
				ret_ok = false
				ret_err = "no server name configured"
			else
				local check, data = read_files({
					"/var/cache/bunkerweb/selfsigned/" .. first_server .. "/cert.pem",
					"/var/cache/bunkerweb/selfsigned/" .. first_server .. "/key.pem",
				})
				if not check then
					self.logger:log(ERR, "error while reading files : " .. data)
					ret_ok = false
					ret_err = "error reading files"
				else
					check, err = self:load_data(data, server_name, certificates)
					if not check then
						self.logger:log(ERR, "error while loading data : " .. err)
						ret_ok = false
						ret_err = "error loading data"
					end
				end
			end
		end
	else
		ret_err = "self signed is not used"
	end
	local ok, err = self.internalstore:set("plugin_selfsigned_certificates", certificates, nil, true)
	if not ok then
		return self:ret(false, "error while caching self signed certificates : " .. err)
	end
	return self:ret(ret_ok, ret_err)
end

function selfsigned:ssl_certificate()
	local server_name, err = ssl_server_name()
	if not server_name then
		if err then
			return self:ret(false, "can't get server_name : " .. err)
		end
		return self:ret(true, "no SNI provided")
	end
	local certificates
	certificates, err = self.internalstore:get("plugin_selfsigned_certificates", true)
	if not certificates and err ~= "not found" then
		return self:ret(false, "error while getting plugin_selfsigned_certificates from internalstore : " .. err)
	end
	local data = certificates and certificates[server_name]
	if data then
		return self:ret(true, "certificate/key data found", data)
	end
	return self:ret(true, "self signed is not used")
end

-- luacheck: ignore 212
function selfsigned:load_data(data, server_name, certificates)
	-- Load certificate
	local cert_chain, err = parse_pem_cert(data[1])
	if not cert_chain then
		return false, "error while parsing pem cert : " .. err
	end
	-- Load key
	local priv_key, err = parse_pem_priv_key(data[2])
	if not priv_key then
		return false, "error while parsing pem priv key : " .. err
	end
	if not matching_pair(data[1], data[2]) then
		return false, "certificate and private key do not match"
	end
	-- Cache data
	for key in server_name:gmatch("%S+") do
		certificates[key] = { cert_chain, priv_key }
	end
	return true
end

return selfsigned
