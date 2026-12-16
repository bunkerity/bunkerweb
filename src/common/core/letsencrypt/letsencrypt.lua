local acme = require "bunkerweb.acme"
local cjson = require "cjson"
local class = require "middleclass"
local env = require "resty.env"
local plugin = require "bunkerweb.plugin"
local ssl = require "ngx.ssl"
local utils = require "bunkerweb.utils"
local x509 = require "resty.openssl.x509"

local letsencrypt = class("letsencrypt", plugin)

local ngx = ngx
local ERR = ngx.ERR
local NOTICE = ngx.NOTICE
local OK = ngx.OK
local HTTP_NOT_FOUND = ngx.HTTP_NOT_FOUND
local HTTP_OK = ngx.HTTP_OK
local HTTP_BAD_REQUEST = ngx.HTTP_BAD_REQUEST
local HTTP_INTERNAL_SERVER_ERROR = ngx.HTTP_INTERNAL_SERVER_ERROR
local parse_pem_cert = ssl.parse_pem_cert
local parse_pem_priv_key = ssl.parse_pem_priv_key
local ssl_server_name = ssl.server_name
local raw_server_addr = ssl.raw_server_addr
local is_http_challenge = acme.is_http_challenge
local is_challenge_uri = acme.is_challenge_uri
local env_set = env.set
local get_variable = utils.get_variable
local get_multiple_variables = utils.get_multiple_variables
local has_variable = utils.has_variable
local read_files = utils.read_files
local open = io.open
local sub = string.sub
local match = string.match
local decode = cjson.decode
local execute = os.execute
local remove = os.remove
local insert = table.insert
local ipairs = ipairs
local pairs = pairs
local sort = table.sort
local lower = string.lower
local gsub = string.gsub
local byte = string.byte
local format = string.format
local tonumber = tonumber

-- Mirror certbot-new wildcard grouping so certificate identifiers stay in sync.
local function normalize_hostname(hostname)
	if not hostname then
		return nil
	end
	return lower(gsub(hostname, "%.$", ""))
end

local function sanitize_domain_labels(domain)
	if not domain or domain == "" then
		return nil
	end
	local explicit = domain:sub(1, 2) == "*."
	local cleaned = lower(gsub(domain, "^%*%.", ""))
	cleaned = gsub(cleaned, "%.+$", "")
	local labels = {}
	for label in cleaned:gmatch("[^.]+") do
		if label ~= "" then
			insert(labels, label)
		end
	end
	if #labels == 0 then
		return nil
	end
	return labels, explicit
end

local function determine_wildcard_bases(labels_list)
	local count = #labels_list
	if count == 0 then
		return {}
	end
	if count == 1 then
		local labels = labels_list[1]
		if #labels > 2 then
			return { table.concat(labels, ".", 2) }
		end
		return { table.concat(labels, ".") }
	end
	local min_len = #labels_list[1]
	for i = 2, count do
		if #labels_list[i] < min_len then
			min_len = #labels_list[i]
		end
	end
	local common_suffix = {}
	for idx = 1, min_len do
		local label = labels_list[1][#labels_list[1] - idx + 1]
		local match_all = true
		for j = 2, count do
			if labels_list[j][#labels_list[j] - idx + 1] ~= label then
				match_all = false
				break
			end
		end
		if not match_all then
			break
		end
		insert(common_suffix, 1, label)
	end
	if #common_suffix >= 2 and #common_suffix >= (min_len - 1) then
		for _, labels in ipairs(labels_list) do
			if #labels > #common_suffix + 1 then
				return {}
			end
		end
		return { table.concat(common_suffix, ".") }
	end
	local bases = {}
	local seen = {}
	for _, labels in ipairs(labels_list) do
		local base
		if #labels > 2 then
			base = table.concat(labels, ".", 2)
		else
			base = table.concat(labels, ".")
		end
		if base ~= "" and not seen[base] then
			seen[base] = true
			insert(bases, base)
		end
	end
	return bases
end

local function build_wildcard_groups(domains)
	local cleaned_labels = {}
	local explicit_bases = {}
	for _, domain in ipairs(domains) do
		local labels, explicit = sanitize_domain_labels(domain)
		if labels then
			insert(cleaned_labels, { labels = labels, explicit = explicit })
			if explicit then
				explicit_bases[table.concat(labels, ".")] = true
			end
		end
	end
	if #cleaned_labels == 0 then
		return {}
	end
	local groups = {}
	for base, _ in pairs(explicit_bases) do
		groups[base] = { ["*." .. base] = true, [base] = true }
	end
	local grouped = {}
	for _, entry in ipairs(cleaned_labels) do
		local labels = entry.labels
		local base = table.concat(labels, ".")
		if not entry.explicit and not explicit_bases[base] and not explicit_bases[table.concat(labels, ".", 2)] then
			local len = #labels
			local key
			if len >= 2 then
				key = labels[len - 1] .. "." .. labels[len]
			else
				key = labels[1]
			end
			grouped[key] = grouped[key] or {}
			insert(grouped[key], labels)
		end
	end
	for _, labels_list in pairs(grouped) do
		local bases = determine_wildcard_bases(labels_list)
		for _, base in ipairs(bases) do
			if base ~= "" then
				groups[base] = groups[base] or {}
				groups[base]["*." .. base] = true
				groups[base][base] = true
			end
		end
	end
	local result = {}
	for base, names_set in pairs(groups) do
		local names = {}
		for name, _ in pairs(names_set) do
			insert(names, name)
		end
		sort(names, function(a, b)
			local a_wildcard = sub(a, 1, 2) == "*."
			local b_wildcard = sub(b, 1, 2) == "*."
			if a_wildcard == b_wildcard then
				return a < b
			end
			return a_wildcard and not b_wildcard
		end)
		result[base] = names
	end
	return result
end

local function resolve_wildcard_base(host, bases)
	if not host or host == "" then
		return nil
	end
	for _, base in ipairs(bases) do
		if host == base then
			return base
		end
		local suffix = "." .. base
		if #host > #suffix and host:sub(-#suffix) == suffix then
			-- A wildcard covers a single label. A deeper name is not certified by *.base, so it
			-- must not be routed to it, whatever the base derivation produced.
			local label = host:sub(1, #host - #suffix)
			if not label:find(".", 1, true) then
				return base
			end
		end
	end
	return nil
end

local function is_ipv4(name)
	local a, b, c, d = match(name, "^(%d%d?%d?)%.(%d%d?%d?)%.(%d%d?%d?)%.(%d%d?%d?)$")
	if not a then
		return false
	end
	return tonumber(a) <= 255 and tonumber(b) <= 255 and tonumber(c) <= 255 and tonumber(d) <= 255
end

-- Set of the IPv4 addresses listed as iPAddress subject alternative names of the leaf certificate.
local function get_cert_ip_sans(cert_pem)
	local ips = {}
	local ok, err = pcall(function()
		local cert, new_err = x509.new(cert_pem)
		if not cert then
			error(new_err, 0)
		end
		local sans, san_err = cert:get_subject_alt_name()
		if san_err then
			error(san_err, 0)
		end
		if sans then
			for name_type, value in sans:each() do
				if name_type == "IP" and is_ipv4(value) then
					ips[value] = true
				end
			end
		end
	end)
	if not ok then
		return nil, tostring(err)
	end
	return ips
end

-- Add to the map (IP -> certificate identifier) the IPv4 names of a service that a loaded
-- certificate really carries as IP SAN.
local function collect_ip_names(self, server_list, ip_map)
	for _, part in ipairs(server_list) do
		local host = normalize_hostname(part)
		if is_ipv4(host) then
			local data, err = self.internalstore:get("plugin_letsencrypt_ipcert_" .. host, true)
			if data then
				ip_map[host] = data[3]
			elseif err ~= "not found" then
				self.logger:log(ERR, "can't get IP certificate of " .. host .. " : " .. err)
			end
		end
	end
end

-- A hostname entry counts as loaded whoever cached it. An IP identifier needs its own lineage :
-- a service that merely lists the IP caches the same key with its own, IP-less certificate.
local function lineage_loaded(self, ident)
	local data = self.internalstore:get("plugin_letsencrypt_" .. ident, true)
	if data and is_ipv4(ident) then
		return data[3] == ident
	end
	return data ~= nil
end

-- Convert the 4 bytes returned by ngx.ssl.raw_server_addr() to dotted form.
local function ipv4_from_raw(raw)
	if not raw or #raw ~= 4 then
		return nil
	end
	return format("%d.%d.%d.%d", byte(raw, 1, 4))
end

-- Pick the IP name whose certificate answers a handshake without SNI : the local address
-- if it has one, else the only IP certificate there is (NAT, Docker), else nothing.
local function select_ip_name(addr, ip_map)
	if ip_map[addr] then
		return addr
	end
	local only_id, only_ip
	for ip, id in pairs(ip_map) do
		if only_id and only_id ~= id then
			return nil
		end
		if not only_ip or ip < only_ip then
			only_ip = ip
		end
		only_id = id
	end
	return only_ip
end

function letsencrypt:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "letsencrypt", ctx)
end

-- A passed-through ACME challenge belongs to the backend that answers it, so no other check
-- runs on it: it is whitelisted, which also skips the ban check and ModSecurity, more than the
-- locally served token gets. That is why it is limited to one token-shaped segment (base64url,
-- RFC 8555 section 8.3) fetched with GET or HEAD, never a deeper backend route. Decided in the
-- set phase because the ModSecurity kill switch reads ENV:is_whitelisted in phase 1.
function letsencrypt:is_passthrough_challenge()
	if self.variables["LETS_ENCRYPT_PASSTHROUGH"] ~= "yes" or not is_challenge_uri(self.ctx) then
		return false
	end
	local method = self.ctx.bw.request_method
	if method ~= "GET" and method ~= "HEAD" then
		return false
	end
	-- The upstream receives the original request target, including any query.
	local uri = self.ctx.bw.uri
	return ngx.var.request_uri == uri and match(uri, "^/%.well%-known/acme%-challenge/[A-Za-z0-9_%-]+$") ~= nil
end

function letsencrypt:set()
	local https_configured = self.variables["AUTO_LETS_ENCRYPT"]
	if https_configured == "yes" then
		self.ctx.bw.https_configured = "yes"
	end
	if self:is_passthrough_challenge() then
		ngx.var.is_whitelisted = "yes"
		self.ctx.bw.is_whitelisted = "yes"
		env_set("is_whitelisted", "yes")
		-- The backend solver validates the challenge against the requested name, so a
		-- REVERSE_PROXY_CUSTOM_HOST must not replace it. Same condition as the reverseproxy
		-- template that declares $bw_reverse_proxy_host (literal hosts only): reading the
		-- variable itself would log an "uninitialized variable" warning on services that do
		-- not set it, and writing it where no server declares it raises an error.
		local custom_host = get_variable("REVERSE_PROXY_CUSTOM_HOST", true, self.ctx)
		if
			custom_host
			and custom_host ~= ""
			and not custom_host:find("$", 1, true)
			and get_variable("USE_REVERSE_PROXY", true, self.ctx) == "yes"
		then
			-- During a reload, a worker still running the previous configuration may not declare
			-- the variable yet: that request keeps the configured host.
			local ok, err = pcall(function()
				ngx.var.bw_reverse_proxy_host = ngx.var.host
			end)
			if not ok then
				if tostring(err):find("not found for writing", 1, true) then
					self.logger:log(
						NOTICE,
						"$bw_reverse_proxy_host not declared by this configuration, keeping REVERSE_PROXY_CUSTOM_HOST"
					)
				else
					self.logger:log(ERR, "can't override $bw_reverse_proxy_host : " .. tostring(err))
				end
			end
		end
		return self:ret(true, "ACME challenge passed through, whitelisted")
	end
	return self:ret(true, "set https_configured to " .. https_configured)
end

function letsencrypt:init()
	local ret_ok, ret_err = true, "success"
	local wildcard_servers = {}
	local wildcard_bases_set = {}
	local ip_set = {}

	if has_variable("AUTO_LETS_ENCRYPT", "yes") then
		local multisite, err = get_variable("MULTISITE", false)
		if not multisite then
			return self:ret(false, "can't get MULTISITE variable : " .. err)
		end
		if multisite == "yes" then
			local vars
			vars, err = get_multiple_variables({
				"AUTO_LETS_ENCRYPT",
				"LETS_ENCRYPT_CHALLENGE",
				"LETS_ENCRYPT_DNS_PROVIDER",
				"USE_LETS_ENCRYPT_WILDCARD",
				"SERVER_NAME",
			})
			if not vars then
				return self:ret(false, "can't get required variables : " .. err)
			end
			local credential_items
			credential_items, err = get_multiple_variables({ "LETS_ENCRYPT_DNS_CREDENTIAL_ITEM" })
			if not credential_items then
				return self:ret(false, "can't get credential items : " .. err)
			end
			for server_name, multisite_vars in pairs(vars) do
				if
					multisite_vars["AUTO_LETS_ENCRYPT"] == "yes"
					and server_name ~= "global"
					and (
						multisite_vars["LETS_ENCRYPT_CHALLENGE"] == "http"
						or (
							multisite_vars["LETS_ENCRYPT_CHALLENGE"] == "dns"
							and multisite_vars["LETS_ENCRYPT_DNS_PROVIDER"] ~= ""
							and credential_items[server_name]
						)
					)
				then
					local data
					local server_names = multisite_vars["SERVER_NAME"]
					local cert_identifier = server_names:match("%S+")
					local server_list = {}
					for part in server_names:gmatch("%S+") do
						insert(server_list, part)
					end

					if
						multisite_vars["LETS_ENCRYPT_CHALLENGE"] == "dns"
						and multisite_vars["USE_LETS_ENCRYPT_WILDCARD"] == "yes"
					then
						local wildcard_groups = build_wildcard_groups(server_list)
						local bases = {}
						for base, _ in pairs(wildcard_groups) do
							insert(bases, base)
							wildcard_bases_set[base] = true
							if wildcard_servers[base] == nil then
								wildcard_servers[base] = base
							end
						end
						sort(bases, function(a, b)
							if #a == #b then
								return a < b
							end
							return #a > #b
						end)
						for _, part in ipairs(server_list) do
							local host = normalize_hostname(part)
							-- A name of a service that uses Let's Encrypt maps to its wildcard base,
							-- or to itself. Only a service that does not use it maps to false.
							wildcard_servers[host] = resolve_wildcard_base(host, bases) or host
						end
						for _, base in ipairs(bases) do
							if not lineage_loaded(self, base) then
								local check
								check, data = read_files({
									"/var/cache/bunkerweb/letsencrypt/etc/live/" .. base .. "/fullchain.pem",
									"/var/cache/bunkerweb/letsencrypt/etc/live/" .. base .. "/privkey.pem",
								})
								if not check then
									self.logger:log(ERR, "error while reading files : " .. data)
									ret_ok = false
									ret_err = "error reading files"
								else
									check, err = self:load_data(data, base)
									if not check then
										self.logger:log(ERR, "error while loading data : " .. err)
										ret_ok = false
										ret_err = "error loading data"
									end
								end
							end
						end
					else
						for _, part in ipairs(server_list) do
							local host = normalize_hostname(part)
							wildcard_servers[host] = host
						end
						if lineage_loaded(self, normalize_hostname(cert_identifier)) then
							collect_ip_names(self, server_list, ip_set)
						else
							local check
							check, data = read_files({
								"/var/cache/bunkerweb/letsencrypt/etc/live/" .. cert_identifier .. "/fullchain.pem",
								"/var/cache/bunkerweb/letsencrypt/etc/live/" .. cert_identifier .. "/privkey.pem",
							})
							if not check then
								self.logger:log(ERR, "error while reading files : " .. data)
								ret_ok = false
								ret_err = "error reading files"
							else
								check, err = self:load_data(data, multisite_vars["SERVER_NAME"])
								if not check then
									self.logger:log(ERR, "error while loading data : " .. err)
									ret_ok = false
									ret_err = "error loading data"
								else
									collect_ip_names(self, server_list, ip_set)
								end
							end
						end
					end
				elseif server_name ~= "global" then
					-- The service does not use Let's Encrypt : its names must never resolve to
					-- another service's wildcard certificate.
					for part in (multisite_vars["SERVER_NAME"] or server_name):gmatch("%S+") do
						local host = normalize_hostname(part)
						wildcard_servers[host] = false
					end
				end
			end
		else
			local server_name
			server_name, err = get_variable("SERVER_NAME", false)
			if not server_name then
				return self:ret(false, "can't get SERVER_NAME variable : " .. err)
			end
			local use_wildcard
			use_wildcard, err = get_variable("USE_LETS_ENCRYPT_WILDCARD", false)
			if not use_wildcard then
				return self:ret(false, "can't get USE_LETS_ENCRYPT_WILDCARD variable : " .. err)
			end
			local challenge
			challenge, err = get_variable("LETS_ENCRYPT_CHALLENGE", false)
			if not challenge then
				return self:ret(false, "can't get LETS_ENCRYPT_CHALLENGE variable : " .. err)
			end
			local server_names = server_name
			local cert_identifier = server_names:match("%S+")
			local server_list = {}
			for part in server_names:gmatch("%S+") do
				insert(server_list, part)
			end
			local use_wildcard_mode = challenge == "dns" and use_wildcard == "yes"
			-- Keep publishing the shared certificate indexes below, even with no service roster.
			if not cert_identifier then
				self.logger:log(ERR, "AUTO_LETS_ENCRYPT is enabled but SERVER_NAME is empty : no certificate to load")
				ret_ok = false
				ret_err = "no server name configured"
			elseif use_wildcard_mode then
				local wildcard_groups = build_wildcard_groups(server_list)
				local bases = {}
				for base, _ in pairs(wildcard_groups) do
					insert(bases, base)
					wildcard_bases_set[base] = true
					if wildcard_servers[base] == nil then
						wildcard_servers[base] = base
					end
				end
				sort(bases, function(a, b)
					if #a == #b then
						return a < b
					end
					return #a > #b
				end)
				for _, part in ipairs(server_list) do
					local host = normalize_hostname(part)
					wildcard_servers[host] = resolve_wildcard_base(host, bases) or host
				end
				for _, base in ipairs(bases) do
					if not lineage_loaded(self, base) then
						local check, data = read_files({
							"/var/cache/bunkerweb/letsencrypt/etc/live/" .. base .. "/fullchain.pem",
							"/var/cache/bunkerweb/letsencrypt/etc/live/" .. base .. "/privkey.pem",
						})
						if not check then
							self.logger:log(ERR, "error while reading files : " .. data)
							ret_ok = false
							ret_err = "error reading files"
						else
							check, err = self:load_data(data, base)
							if not check then
								self.logger:log(ERR, "error while loading data : " .. err)
								ret_ok = false
								ret_err = "error loading data"
							end
						end
					end
				end
			else
				for _, part in ipairs(server_list) do
					local host = normalize_hostname(part)
					wildcard_servers[host] = host
				end
				local check, data = read_files({
					"/var/cache/bunkerweb/letsencrypt/etc/live/" .. cert_identifier .. "/fullchain.pem",
					"/var/cache/bunkerweb/letsencrypt/etc/live/" .. cert_identifier .. "/privkey.pem",
				})
				if not check then
					self.logger:log(ERR, "error while reading files : " .. data)
					ret_ok = false
					ret_err = "error reading files"
				else
					check, err = self:load_data(data, server_names)
					if not check then
						self.logger:log(ERR, "error while loading data : " .. err)
						ret_ok = false
						ret_err = "error loading data"
					else
						collect_ip_names(self, server_list, ip_set)
					end
				end
			end
		end
	else
		ret_err = "let's encrypt is not used"
	end

	local wildcard_bases = {}
	for base, _ in pairs(wildcard_bases_set) do
		insert(wildcard_bases, base)
	end
	sort(wildcard_bases, function(a, b)
		if #a == #b then
			return a < b
		end
		return #a > #b
	end)

	local ok, err = self.internalstore:set("plugin_letsencrypt_wildcard_bases", wildcard_bases, nil, true)
	if not ok then
		return self:ret(false, "error while setting wildcard bases into internalstore : " .. err)
	end

	ok, err = self.internalstore:set("plugin_letsencrypt_wildcard_servers", wildcard_servers, nil, true)
	if not ok then
		return self:ret(false, "error while setting wildcard servers into internalstore : " .. err)
	end

	ok, err = self.internalstore:set("plugin_letsencrypt_ip_names", ip_set, nil, true)
	if not ok then
		return self:ret(false, "error while setting IP names into internalstore : " .. err)
	end

	return self:ret(ret_ok, ret_err)
end

function letsencrypt:ssl_certificate_default()
	local server_name, err = ssl_server_name()
	if server_name then
		return self:ret(true, "SNI present, nothing to do")
	elseif err then
		return self:ret(false, "can't get server_name : " .. err)
	end
	local raw, addr_type
	raw, addr_type = raw_server_addr()
	local addr
	if addr_type == "inet" then
		addr = ipv4_from_raw(raw)
	end
	if not addr then
		return self:ret(true, "no IPv4 local address to match an IP certificate")
	end
	local ip_names
	ip_names, err = self.internalstore:get("plugin_letsencrypt_ip_names", true)
	if not ip_names then
		return self:ret(false, "can't get IP names : " .. err)
	end
	local name = select_ip_name(addr, ip_names)
	if not name then
		return self:ret(true, "no IP certificate for " .. addr)
	end
	local data
	data, err = self.internalstore:get("plugin_letsencrypt_ipcert_" .. name, true)
	if not data then
		return self:ret(
			false,
			"error while getting plugin_letsencrypt_ipcert_" .. name .. " from internalstore : " .. err
		)
	end
	return self:ret(true, "IP certificate " .. name .. " found for " .. addr, { data[1], data[2] })
end

function letsencrypt:ssl_certificate()
	local server_name, err = ssl_server_name()
	if not server_name then
		if err then
			return self:ret(false, "can't get server_name : " .. err)
		end
		return self:ret(true, "no SNI provided")
	end
	server_name = normalize_hostname(server_name)
	local wildcard_servers, err = self.internalstore:get("plugin_letsencrypt_wildcard_servers", true)
	if not wildcard_servers then
		return self:ret(false, "can't get wildcard servers : " .. err)
	end
	local wildcard_bases = {}
	local stored_bases, bases_err = self.internalstore:get("plugin_letsencrypt_wildcard_bases", true)
	if stored_bases then
		wildcard_bases = stored_bases
	elseif bases_err ~= "not found" then
		return self:ret(false, "can't get wildcard bases : " .. bases_err)
	end
	local alias = wildcard_servers[server_name]
	if type(alias) == "string" and alias ~= "" then
		server_name = alias
	elseif alias == false then
		-- The host belongs to a service that does not use Let's Encrypt : it must not be served
		-- another service's certificate, including one cached under its own name as a base.
		return self:ret(true, "let's encrypt is not used")
	else
		-- Only a host that belongs to no configured service may fall back to a wildcard base.
		for _, base in ipairs(wildcard_bases) do
			if server_name == base then
				break
			end
			local suffix = "." .. base
			if #server_name > #suffix and server_name:sub(-#suffix) == suffix then
				local label = server_name:sub(1, #server_name - #suffix)
				-- A wildcard covers a single label, so a.b.example.com is not example.com's
				if label ~= "" and not label:find(".", 1, true) then
					server_name = base
					break
				end
			end
		end
	end
	local data
	data, err = self.internalstore:get("plugin_letsencrypt_" .. server_name, true)
	if not data and err ~= "not found" then
		return self:ret(
			false,
			"error while getting plugin_letsencrypt_" .. server_name .. " from internalstore : " .. err
		)
	elseif data then
		return self:ret(true, "certificate/key data found", data)
	end
	return self:ret(true, "let's encrypt is not used")
end

function letsencrypt:load_data(data, server_name)
	-- Load certificate
	local cert_chain, err = parse_pem_cert(data[1])
	if not cert_chain then
		return false, "error while parsing pem cert : " .. err
	end
	-- Load key
	local priv_key
	priv_key, err = parse_pem_priv_key(data[2])
	if not priv_key then
		return false, "error while parsing pem priv key : " .. err
	end
	-- A failed SAN parsing lists no IP for this certificate, the domain names are unaffected
	local ip_sans
	ip_sans, err = get_cert_ip_sans(data[1])
	if not ip_sans then
		self.logger:log(ERR, "can't read the IP SANs of the certificate : " .. err)
		ip_sans = {}
	end
	-- Cache data
	local ident = normalize_hostname(server_name:match("%S+"))
	for key in server_name:gmatch("%S+") do
		local host = normalize_hostname(key)
		local ok
		ok, err = self.internalstore:set("plugin_letsencrypt_" .. host, { cert_chain, priv_key, ident }, nil, true)
		if not ok then
			return false, "error while setting data into internalstore : " .. err
		end
		if ip_sans[host] then
			ok, err =
				self.internalstore:set("plugin_letsencrypt_ipcert_" .. host, { cert_chain, priv_key, ident }, nil, true)
			if not ok then
				return false, "error while setting data into internalstore : " .. err
			end
		end
	end
	return true
end

function letsencrypt:access()
	if is_http_challenge(self.ctx) then
		self.logger:log(NOTICE, "got a visit from Let's Encrypt, let's whitelist it")
		return self:ret(true, "visit from LE", OK)
	end
	if self:is_passthrough_challenge() then
		self.logger:log(NOTICE, "ACME challenge passed through to the backend, skipping the other checks")
		return self:ret(true, "ACME challenge passed through", OK)
	end
	return self:ret(true, "success")
end

-- luacheck: ignore 212
function letsencrypt:api()
	if
		not match(self.ctx.bw.uri, "^/lets%-encrypt/challenge$")
		or (self.ctx.bw.request_method ~= "POST" and self.ctx.bw.request_method ~= "DELETE")
	then
		return self:ret(false, "success")
	end
	local acme_folder = "/var/tmp/bunkerweb/lets-encrypt/.well-known/acme-challenge/"
	local ngx_req = ngx.req
	ngx_req.read_body()
	local ret, data = pcall(decode, ngx_req.get_body_data())
	if not ret then
		return self:ret(true, "json body decoding failed", HTTP_BAD_REQUEST)
	end
	-- ACME HTTP-01 tokens are base64url ([A-Za-z0-9_-]+, RFC 8555 §8.3); reject
	-- anything else so an attacker-controlled token cannot escape acme_folder
	-- via "/", "\" or "..".
	if type(data) ~= "table" or type(data.token) ~= "string" or not match(data.token, "^[A-Za-z0-9_%-]+$") then
		return self:ret(true, "invalid challenge token", HTTP_BAD_REQUEST)
	end
	execute("mkdir -p " .. acme_folder)
	if self.ctx.bw.request_method == "POST" then
		if type(data.validation) ~= "string" then
			return self:ret(true, "invalid challenge validation", HTTP_BAD_REQUEST)
		end
		local file, err = open(acme_folder .. data.token, "w+")
		if not file then
			return self:ret(true, "can't write validation token : " .. err, HTTP_INTERNAL_SERVER_ERROR)
		end
		file:write(data.validation)
		file:close()
		return self:ret(true, "validation token written", HTTP_OK)
	elseif self.ctx.bw.request_method == "DELETE" then
		local ok, err = remove(acme_folder .. data.token)
		if not ok then
			return self:ret(true, "can't remove validation token : " .. err, HTTP_INTERNAL_SERVER_ERROR)
		end
		return self:ret(true, "validation token removed", HTTP_OK)
	end
	return self:ret(true, "unknown request", HTTP_NOT_FOUND)
end

-- Pure helpers, exposed for the plain lua check
letsencrypt.ipv4_from_raw = ipv4_from_raw
letsencrypt.select_ip_name = select_ip_name
letsencrypt.is_ipv4 = is_ipv4
letsencrypt.get_cert_ip_sans = get_cert_ip_sans
letsencrypt.collect_ip_names = collect_ip_names

return letsencrypt
