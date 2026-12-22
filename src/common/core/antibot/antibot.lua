local base64 = require "base64"
local captcha = require "antibot.captcha"
local cjson = require "cjson"
local class = require "middleclass"
local http = require "resty.http"
local ipmatcher = require "resty.ipmatcher"
local plugin = require "bunkerweb.plugin"
local sha256 = require "resty.sha256"
local str = require "resty.string"
local utils = require "bunkerweb.utils"

local ngx = ngx
local subsystem = ngx.config.subsystem
local HTTP_INTERNAL_SERVER_ERROR = ngx.HTTP_INTERNAL_SERVER_ERROR
local OK = ngx.OK
local HTTP_OK = ngx.HTTP_OK or 200
local ERR = ngx.ERR
local INFO = ngx.INFO
local get_phase = ngx.get_phase
local tonumber = tonumber
local tostring = tostring
local get_session = utils.get_session
local get_deny_status = utils.get_deny_status
local parse_duration = utils.parse_duration
local set_reason = utils.set_reason
local rand = utils.rand
local now = ngx.now
local captcha_new = captcha.new
local base64_encode = base64.encode
local to_hex = str.to_hex
local http_new = http.new
local decode = cjson.decode
local encode = cjson.encode
local get_rdns = utils.get_rdns
local rdns_forward_confirmed = utils.rdns_forward_confirmed
local regex_match = utils.regex_match
local match_header_rules = utils.match_header_rules
local ipmatcher_new = ipmatcher.new
local upper = string.upper

local template
local render = nil
if subsystem == "http" then
	template = require "resty.template"
	render = template.render
end

local antibot = class("antibot", plugin)
local CACHE_PREFIX = "plugin_antibot:"
-- Asset-like extensions used to avoid redirecting clients back to static files after solving the challenge
local STATIC_EXTENSIONS = {
	["avif"] = true,
	["css"] = true,
	["gif"] = true,
	["ico"] = true,
	["jpeg"] = true,
	["jpg"] = true,
	["js"] = true,
	["map"] = true,
	["mjs"] = true,
	["otf"] = true,
	["png"] = true,
	["svg"] = true,
	["ttf"] = true,
	["webm"] = true,
	["webp"] = true,
	["woff"] = true,
	["woff2"] = true,
}

local function normalize_host(host)
	if not host or host == "" then
		return nil
	end
	return host:match("^([^:]+)")
end

local function is_static_like(uri)
	if not uri or uri == "" then
		return false
	end
	local path = uri:match("^[^?]+") or uri
	if path == "/favicon.ico" then
		return true
	end
	local ext = path:match("%.([%w]+)$")
	if not ext then
		return false
	end
	return STATIC_EXTENSIONS[ext:lower()] == true
end

-- Accept only a same-origin relative redirect target; nil otherwise.
local function is_safe_relative_path(p, antibot_uri)
	if not p or type(p) ~= "string" or p == "" then
		return nil
	end
	if p:sub(1, 1) ~= "/" then
		return nil
	end
	-- Block protocol-relative "//host" and "/\host"
	if p:sub(1, 2) == "//" or p:sub(1, 2) == "/\\" then
		return nil
	end
	-- Block embedded scheme and control bytes (CRLF/NUL/...)
	if p:find("://", 1, true) then
		return nil
	end
	if p:find("[%z\1-\31\127]") then
		return nil
	end
	-- No self-referential loop to the challenge
	local path = p:match("^[^?]+") or p
	if path == antibot_uri then
		return nil
	end
	-- Compare the decoded, normalized path so aliases cannot redirect back to the challenge.
	path = p:match("^[^?#]+")
		:gsub("%%(%x%x)", function(hex)
			return string.char(tonumber(hex, 16))
		end)
		:gsub("\\", "/")
	local segments = {}
	for segment in path:gmatch("[^/]+") do
		if segment == ".." then
			table.remove(segments)
		elseif segment ~= "." then
			table.insert(segments, segment)
		end
	end
	local normalized = "/" .. table.concat(segments, "/")
	if #segments > 0 and (path:sub(-1) == "/" or path:match("/%.%.?$")) then
		normalized = normalized .. "/"
	end
	if normalized == antibot_uri then
		return nil
	end
	return p
end

-- Normalize a POST/GET arg to a plain string: take the first value of a repeated
-- arg (table) and reject any non-string shape (e.g. boolean from a bare flag), so
-- a malformed field can never crash a string op downstream.
local function first_value(v)
	if type(v) == "table" then
		v = v[1]
	end
	if type(v) ~= "string" then
		return nil
	end
	return v
end

local LEGACY_POW_DIFFICULTY = 16

local function javascript_difficulty(variables)
	return tonumber(variables["ANTIBOT_JAVASCRIPT_DIFFICULTY"]) or LEGACY_POW_DIFFICULTY
end

-- The settings a provider's verifier is built from: a solved session is only valid while they stay as they were.
local POLICY_SETTINGS = {
	captcha = { "CAPTCHA_ALPHABET" },
	recaptcha = {
		"RECAPTCHA_SITEKEY",
		"RECAPTCHA_SECRET",
		"RECAPTCHA_CLASSIC",
		"RECAPTCHA_SCORE",
		"RECAPTCHA_PROJECT_ID",
		"RECAPTCHA_API_KEY",
		"RECAPTCHA_JA3",
		"RECAPTCHA_JA4",
	},
	hcaptcha = { "HCAPTCHA_SITEKEY", "HCAPTCHA_SECRET" },
	turnstile = { "TURNSTILE_SITEKEY", "TURNSTILE_SECRET" },
	mcaptcha = { "MCAPTCHA_SITEKEY", "MCAPTCHA_SECRET", "MCAPTCHA_URL" },
	capjs = { "CAPJS_SITEKEY", "CAPJS_SECRET", "CAPJS_FRONTEND_URL", "CAPJS_BACKEND_URL" },
}

local function challenge_policy(variables, provider)
	local settings = POLICY_SETTINGS[provider]
	if not settings then
		return nil
	end
	-- Keep credentials and verifier addresses out of the session. Array order is stable across workers.
	local values = {}
	for i, setting in ipairs(settings) do
		values[i] = variables["ANTIBOT_" .. setting] or ""
	end
	local hash = sha256:new()
	hash:update(encode(values))
	return to_hex(hash:final())
end

-- Count bits, not hex digits: targets need not be multiples of four.
local function leading_zero_bits(digest)
	local bits = 0
	for i = 1, #digest do
		local byte = digest:byte(i)
		if byte ~= 0 then
			while byte < 128 do
				bits = bits + 1
				byte = byte * 2
			end
			return bits
		end
		bits = bits + 8
	end
	return bits
end

-- Drop the query so the URL-borne "next" never leaks secrets; full URI stays in the session.
local function path_only(p)
	if not p then
		return nil
	end
	return p:match("^[^?]+") or p
end

local function get_uri_cache_ele(ctx)
	local uri = ctx.bw.uri
	local request_uri = ctx.bw.request_uri
	if request_uri and request_uri ~= "" and request_uri ~= uri then
		local hash = sha256:new()
		hash:update(request_uri)
		return "uri#" .. to_hex(hash:final())
	end
	return "uri" .. uri
end

local function get_http_client()
	local httpc, err = http_new()
	if not httpc then
		return nil, "can't instantiate http object: " .. err
	end
	httpc:set_timeouts(5000, 5000, 5000)
	return httpc
end

function antibot:initialize(ctx)
	-- Call parent initialize
	plugin.initialize(self, "antibot", ctx)
	self.use_antibot = self.variables["USE_ANTIBOT"] or "no"
	self.country_ignore = {}
	self.country_only = {}
	self.country_ignore_active = false
	self.country_only_active = false
	self.country_filter_enabled = false
	-- Decode lists only once
	if get_phase() ~= "init" and self.use_antibot ~= "no" then
		self.lists = {}
		for _, list in ipairs({
			"IGNORE_URI",
			"INCLUDE_URI",
			"IGNORE_IP",
			"IGNORE_RDNS",
			"IGNORE_ASN",
			"IGNORE_USER_AGENT",
		}) do
			self.lists[list] = {}
			local list_var = self.variables["ANTIBOT_" .. list]
			if list_var then
				for data in list_var:gmatch("%S+") do
					if data ~= "" then
						table.insert(self.lists[list], data)
					end
				end
			end
		end
		local ignore_country = self.variables["ANTIBOT_IGNORE_COUNTRY"]
		if ignore_country and ignore_country ~= "" then
			for code in ignore_country:gmatch("%S+") do
				self.country_ignore[upper(code)] = true
			end
			self.country_ignore_active = next(self.country_ignore) ~= nil
		end
		local only_country = self.variables["ANTIBOT_ONLY_COUNTRY"]
		if only_country and only_country ~= "" then
			for code in only_country:gmatch("%S+") do
				self.country_only[upper(code)] = true
			end
			self.country_only_active = next(self.country_only) ~= nil
		end
		self.country_filter_enabled = self.country_ignore_active or self.country_only_active
		-- Header rules, resolved once in init() : the numeric NAME/VALUE suffixes and the PCRE
		-- compilation never run on the request path.
		self.header_rules = self:load_header_rules("plugin_antibot_header_rules")
	end
end

-- ANTIBOT_IGNORE_HEADER_NAME/_VALUE are numbered pairs : resolve them once here instead of
-- walking every scoped variable on every request.
function antibot:init()
	local ok, err = self:init_header_rules("ANTIBOT_IGNORE_HEADER", "plugin_antibot_header_rules")
	if not ok then
		return self:ret(false, err)
	end
	return self:ret(true, "successfully loaded antibot ignore header rules")
end

function antibot:header()
	-- No USE_ANTIBOT gate here : a workflow rule can request a challenge on a service whose
	-- setting is "no", and every branch below already depends on state that only a live
	-- access() produces (the session data, the nonces, the display flag).
	-- Check if antibot uri
	if self.ctx.bw.uri ~= self.variables["ANTIBOT_URI"] then
		return self:ret(true, "not antibot uri")
	end

	-- Get session data
	self.session_data = self.ctx.bw.antibot_session_data
	if not self.session_data then
		-- Reaching the challenge path without access() having run is not an error, just
		-- nothing to do : answering 500 would turn a stray request into an incident.
		return self:ret(true, "no antibot session data")
	end

	-- Don't go further if client resolved the challenge. The header_filter phase
	-- cannot issue a redirect (access() already did); this arg is informational
	-- only, so keep it side-effect-free and don't run get_success_uri() here.
	if self.session_data.resolved then
		return self:ret(
			true,
			"client already resolved the challenge",
			nil,
			is_safe_relative_path(self.session_data.original_uri, self.variables["ANTIBOT_URI"]) or "/"
		)
	end

	-- Don't go further if content is not being displayed (e.g. HEAD requests)
	if not self.ctx.bw.antibot_nonce_script or not self.ctx.bw.antibot_nonce_style then
		return self:ret(true, "no nonces available, skipping CSP header override")
	end

	-- Don't override CSP on error responses (the default error page has its own inline styles)
	if not self.ctx.bw.antibot_display_content then
		return self:ret(true, "not overriding CSP on error response")
	end

	local hdr = ngx.header

	-- Per-request CSP nonces and per-session challenge state must not be cached by browsers or intermediaries.
	hdr["Cache-Control"] = "no-store"

	-- Override CSP header
	local csp_directives = {
		["default-src"] = "'none'",
		["base-uri"] = "'none'",
		["img-src"] = "'self' data:",
		["font-src"] = "'self' data:",
		["script-src"] = "http: https: 'unsafe-inline' 'strict-dynamic' 'nonce-"
			.. self.ctx.bw.antibot_nonce_script
			.. "'",
		["style-src"] = "'self' 'nonce-" .. self.ctx.bw.antibot_nonce_style .. "'",
		["frame-ancestors"] = "'none'",
		["require-trusted-types-for"] = "'script'",
	}
	if self.session_data.type == "recaptcha" then
		csp_directives["script-src"] = csp_directives["script-src"]
			.. "  https://www.google.com/recaptcha/ https://www.gstatic.com/recaptcha/"
		csp_directives["frame-src"] = "https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/"
		csp_directives["frame-ancestors"] = "https://www.google.com/"
		csp_directives["connect-src"] = "https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/"
	elseif self.session_data.type == "hcaptcha" then
		csp_directives["script-src"] = csp_directives["script-src"] .. "  https://hcaptcha.com https://*.hcaptcha.com"
		csp_directives["frame-src"] = "https://hcaptcha.com https://*.hcaptcha.com"
		csp_directives["style-src"] = csp_directives["style-src"] .. " https://hcaptcha.com https://*.hcaptcha.com"
		csp_directives["connect-src"] = "https://hcaptcha.com https://*.hcaptcha.com"
	elseif self.session_data.type == "turnstile" then
		csp_directives["script-src"] = csp_directives["script-src"] .. "  https://challenges.cloudflare.com"
		csp_directives["frame-src"] = "https://challenges.cloudflare.com"
		-- Remove the picture-in-picture directive from the Permissions Policy header if it is present
		if hdr["Permissions-Policy"] then
			local policy = hdr["Permissions-Policy"]
			if type(policy) == "table" then
				policy = table.concat(policy, ", ")
			end
			if policy then
				local directives = {}
				for directive in policy:gmatch("[^,]+") do
					if not directive:match("^%s*picture%-in%-picture=%(%)") then
						table.insert(directives, directive:match("^%s*(.-)%s*$"))
					end
				end
				local updated = table.concat(directives, ", ")
				hdr["Permissions-Policy"] = #updated > 0 and updated or nil
			end
		end
	elseif self.session_data.type == "mcaptcha" then
		csp_directives["frame-src"] = self.variables["ANTIBOT_MCAPTCHA_URL"]
	elseif self.session_data.type == "capjs" then
		local capjs_url = self.variables["ANTIBOT_CAPJS_FRONTEND_URL"]
		csp_directives["style-src"] = "'self' 'nonce-" .. self.ctx.bw.antibot_nonce_style .. "'"
		if ngx.var.arg_capjs_frame == "1" then
			-- Isolated widget document: confines 'unsafe-eval' (instrumentation runs
			-- server-supplied JS via eval) and wasm-unsafe-eval here, away from the parent.
			-- Trusted types off (widget uses innerHTML); inline style/script are nonced.
			csp_directives["script-src"] = "'nonce-"
				.. self.ctx.bw.antibot_nonce_script
				.. "' "
				.. capjs_url
				.. " 'wasm-unsafe-eval' 'unsafe-eval'"
			csp_directives["connect-src"] = capjs_url
			csp_directives["frame-src"] = capjs_url
			csp_directives["worker-src"] = "blob: " .. capjs_url
			csp_directives["frame-ancestors"] = "'self'"
			csp_directives["require-trusted-types-for"] = nil
		else
			-- Parent: strict, eval-free; only embeds the same-origin widget iframe.
			csp_directives["script-src"] = "'nonce-" .. self.ctx.bw.antibot_nonce_script .. "'"
			csp_directives["frame-src"] = "'self'"
		end
	end
	if self.session_data.type == "javascript" then
		csp_directives["worker-src"] = "blob:"
	end
	local csp_content = ""
	for directive, value in pairs(csp_directives) do
		csp_content = csp_content .. directive .. " " .. value .. "; "
	end

	hdr["Content-Security-Policy"] = csp_content

	local ssl = (self.ctx.bw and self.ctx.bw.scheme == "https") or ngx.var.scheme == "https"
	if ssl then
		hdr["Content-Security-Policy"] = hdr["Content-Security-Policy"] .. " upgrade-insecure-requests;"
	end

	return self:ret(true, "successfully overridden CSP header")
end

-- Record "a challenge page was served" as the request's reason, so it reaches the Reports page.
--
-- Antibot answers the request itself: access() ends on ngx.OK and the content phase renders the
-- challenge, so the origin is never reached and the row's status is the challenge page's own 200.
-- The dispatcher only calls set_reason() for a status in its reason_statuses set
-- (confs/server-http/access-lua.conf: the deny status, 400, 405, 429), and ngx.OK is not one of
-- them, so without this call metrics:log() buffers nothing at all -- get_reason() is what gates
-- the buffer (metrics.lua), not the status. Same pattern as crowdsec:access() on its served
-- remediation and workflows:apply() on its redirect. The "antibot" reason is in the report
-- allowlist on both halves of the filter (is_report() in core/metrics/metrics.lua,
-- _SELF_SERVED_REASONS in db_methods/metrics.py); dropping it from either makes these rows
-- invisible again.
--
-- http_status is the status the challenge page is served with, not ngx.status read here: during
-- the access phase nothing has been sent yet, so ngx.status is still the default and reading it
-- would record noise. The content phase renders the page without touching the status, hence 200.
function antibot:set_challenge_reason()
	-- Never overwrite a reason another plugin already recorded for the SAME remediation. CrowdSec
	-- delegates a `captcha` decision to this plugin (crowdsec.lua) and records why -- the LAPI
	-- scenario, or the AppSec verdict -- before handing over; set_reason() overwrites
	-- unconditionally (utils.lua), so without this the Reports row would lose the decision and read
	-- as a bare "antibot" challenge nobody asked for. Matched on the recorded remediation and not on
	-- the plugin id: any plugin that records "this request is being challenged" and lets the chain
	-- continue owns that reason. That includes a workflow challenge rule observed under
	-- SECURITY_MODE=detect, which records `action = "challenge"` and lets the chain continue
	-- (workflows.lua) -- the rule is the cause, so it keeps the row and this call adds nothing.
	-- A reason recorded for a DIFFERENT remediation -- the same detect branch on a `redirect` or a
	-- block rule -- is not about this challenge and is still replaced by it.
	local recorded = self.ctx.bw.reason and self.ctx.bw.reason_data
	local recorded_action = type(recorded) == "table" and recorded.action
	if recorded_action == "captcha" or recorded_action == "challenge" then
		return
	end
	set_reason(self.id, {
		source = "antibot",
		provider = self.provider,
		action = "challenge",
		http_status = HTTP_OK,
	}, self.ctx)
end

-- Which setting a provider cannot run without. Without its keys the challenge page renders and
-- then fails for every visitor, so the request is denied up front and the log names the settings.
local function provider_configured(mode, variables)
	if
		mode ~= "recaptcha"
		and mode ~= "hcaptcha"
		and mode ~= "turnstile"
		and mode ~= "mcaptcha"
		and mode ~= "capjs"
	then
		return true
	end

	local invalid = {}
	local prefix = "ANTIBOT_" .. upper(mode) .. "_"
	local function required(name)
		local value = variables[name]
		if type(value) ~= "string" or not value:find("%S") then
			table.insert(invalid, name)
		end
	end

	required(prefix .. "SITEKEY")
	if mode == "recaptcha" then
		if not tonumber(variables.ANTIBOT_RECAPTCHA_SCORE) then
			table.insert(invalid, "ANTIBOT_RECAPTCHA_SCORE")
		end
		if variables.ANTIBOT_RECAPTCHA_CLASSIC == "yes" then
			required(prefix .. "SECRET")
		elseif variables.ANTIBOT_RECAPTCHA_CLASSIC == "no" then
			required("ANTIBOT_RECAPTCHA_PROJECT_ID")
			required("ANTIBOT_RECAPTCHA_API_KEY")
		else
			table.insert(invalid, "ANTIBOT_RECAPTCHA_CLASSIC")
		end
	else
		required(prefix .. "SECRET")
		if mode == "mcaptcha" then
			required("ANTIBOT_MCAPTCHA_URL")
		elseif mode == "capjs" then
			required("ANTIBOT_CAPJS_FRONTEND_URL")
		end
	end
	if #invalid > 0 then
		return false, table.concat(invalid, ", ")
	end
	return true
end

function antibot:access()
	-- Effective provider : an explicit workflow rule wins over the service setting, so a
	-- service with USE_ANTIBOT=no still challenges when a policy says so.
	self.provider = self.ctx.bw.workflow_antibot_provider or self.variables["USE_ANTIBOT"]
	-- Still nothing to do, unless this is the challenge path itself — which must be answered
	-- rather than silently served (see the guard after the session is loaded).
	if self.provider == "no" and self.ctx.bw.uri ~= self.variables["ANTIBOT_URI"] then
		return self:ret(true, "antibot not activated")
	end

	-- The ignore lists are the service's own policy about the *global* antibot. A workflow
	-- rule that explicitly asks for a challenge overrides them: the exclusions it wants are
	-- expressed in its own condition tree.
	if not self.ctx.bw.workflow_antibot_provider then
		-- Ignore headers are matched per request and never cached : the cache is keyed by a
		-- client attribute, so a cached hit would exempt later requests that carry no header at
		-- all. Inside the workflow guard on purpose -- it is one more entry in the service's own
		-- ignore policy, and a workflow rule that explicitly asks for a challenge must still win.
		local ignored_header = match_header_rules(self.ctx, self.header_rules, "ANTIBOT_IGNORE_HEADER_VALUE")
		if ignored_header then
			return self:ret(true, "header " .. ignored_header .. " is ignored")
		end

		-- Check the caches and ignore lists
		local checks = {
			["IP"] = "ip" .. self.ctx.bw.remote_addr,
		}
		if self.country_filter_enabled then
			checks["COUNTRY"] = "country" .. self.ctx.bw.remote_addr
		end
		if self.ctx.bw.http_user_agent then
			checks["UA"] = "ua" .. self.ctx.bw.http_user_agent
		end
		if self.ctx.bw.uri then
			checks["URI"] = self:kind_to_ele("URI")
		end
		local already_cached = {
			["IP"] = false,
			["URI"] = false,
			["UA"] = false,
		}
		if self.country_filter_enabled then
			already_cached["COUNTRY"] = false
		end
		for k, v in pairs(checks) do
			local ok, cached = self:is_in_cache(v)
			if not ok then
				self.logger:log(ERR, "error while checking cache : " .. cached)
			elseif cached and cached ~= "ko" then
				return self:ret(true, k .. " is in cached antibot ignored (info : " .. cached .. ")")
			end
			if ok and cached then
				already_cached[k] = true
			end
		end

		if self.lists then
			-- Perform checks
			for k, _ in pairs(checks) do
				-- Skip URI ignore checks if current path is the challenge URI
				if not already_cached[k] and not (k == "URI" and self.ctx.bw.uri == self.variables["ANTIBOT_URI"]) then
					local ok, ignored, incomplete = self:is_ignored(k)
					if ok == nil then
						self.logger:log(ERR, "error while checking if " .. k .. " is ignored : " .. ignored)
					else
						-- A verdict taken without the complete rDNS check (resolver error) is not cached: the next request retries it
						if ignored ~= "ko" or not incomplete then
							-- luacheck: ignore 421
							local ok, err = self:add_to_cache(self:kind_to_ele(k), ignored)
							if not ok then
								self.logger:log(ERR, "error while adding element to cache : " .. err)
							end
						end
						if ignored ~= "ko" then
							return self:ret(true, k .. " is ignored (info : " .. ignored .. ")")
						end
					end
				end
			end
		end
	end

	local configured, invalid = provider_configured(self.provider, self.variables)
	if not configured then
		local message = "invalid or missing " .. upper(self.provider) .. " settings"
		self.logger:log(ERR, message .. ": " .. invalid)
		return self:ret(true, message, get_deny_status())
	end

	-- Get session data
	local session, err = get_session(self.ctx)
	if not session then
		-- Without a status the dispatcher would let the request through unchallenged.
		return self:ret(false, "can't get session : " .. err, HTTP_INTERNAL_SERVER_ERROR)
	end
	self.session = session
	self.session_data = session:get("antibot") or {}
	self.ctx.bw.antibot_session_data = self.session_data

	if self.provider == "no" then
		if not self.session_data.prepared then
			-- The challenge path on a service with antibot off and nothing pending. Denying
			-- here protects nothing : the location is only rendered when the service has
			-- antibot or a challenge rule, and content() refuses without a prepared session
			-- anyway. It would, however, break an application legitimately serving this path
			-- and file a security report against a plugin that is disabled.
			return self:ret(true, "antibot not activated")
		end
		-- A workflow challenge started earlier in this session : keep serving it.
		self.provider = self.session_data.type
	end

	-- Check if session is valid
	local msg = self:check_session()
	self.logger:log(INFO, "check_session returned : " .. msg)

	-- Don't go further if client resolved the challenge
	if self.session_data.resolved then
		if self.ctx.bw.uri == self.variables["ANTIBOT_URI"] then
			return self:ret(
				true,
				"client already resolved the challenge",
				nil,
				self:get_success_uri()
					or is_safe_relative_path(self.session_data.original_uri, self.variables["ANTIBOT_URI"])
					or "/"
			)
		end
		return self:ret(true, "client already resolved the challenge")
	end

	-- Prepare challenge if needed
	self:prepare_challenge()

	-- A redirect loses the method and the body, so a workflow-driven challenge answers a
	-- POST, an API call or a preflight with the deny status instead of bouncing it to a
	-- page it could never complete. Scoped to the workflow override on purpose: the global
	-- antibot keeps its historical redirect-everything behaviour.
	if
		self.ctx.bw.workflow_antibot_provider
		and not self.session_data.resolved
		and self.ctx.bw.uri ~= self.variables["ANTIBOT_URI"]
		and not self:is_navigation_request()
	then
		return self:ret(true, "non-navigation request cannot be challenged", get_deny_status(), nil, {
			id = "antibot-nonavigation",
			method = self.ctx.bw.request_method,
		})
	end

	-- Redirect to challenge page
	if self.ctx.bw.uri ~= self.variables["ANTIBOT_URI"] then
		local target = self.variables["ANTIBOT_URI"]
		-- Carry the destination (path only) in the URL so it survives a cookie race.
		local nxt = path_only(is_safe_relative_path(self:get_original_uri(), target))
		if nxt and nxt ~= "/" then
			target = target .. "?next=" .. ngx.escape_uri(nxt)
		end
		-- This 302 sets the session cookie; keep caches from storing it.
		ngx.header["Cache-Control"] = "no-store"
		return self:ret(true, "redirecting client to the challenge uri", nil, target)
	end

	-- Cookie case : don't display challenge page
	if self.session_data.resolved then
		return self:ret(
			true,
			"client already resolved the challenge",
			nil,
			self:get_success_uri()
				or is_safe_relative_path(self.session_data.original_uri, self.variables["ANTIBOT_URI"])
				or "/"
		)
	end

	-- Display challenge needed
	if self.ctx.bw.request_method == "GET" then
		self.ctx.bw.antibot_display_content = true
		self:set_challenge_reason()
		return self:ret(true, "displaying challenge to client", ngx.OK)
	end

	-- Check challenge
	if self.ctx.bw.request_method == "POST" then
		-- luacheck: ignore 421
		local ok, err, redirect = self:check_challenge()
		if ok == nil then
			return self:ret(false, "check challenge error : " .. err, HTTP_INTERNAL_SERVER_ERROR)
		elseif not ok then
			self:set_metric("counters", "failed_challenges", 1)
			self.logger:log(ngx.WARN, "client failed challenge : " .. err)
		end
		if redirect then
			return self:ret(true, "check challenge redirect : " .. redirect, nil, redirect)
		end
		self:prepare_challenge()
		self.ctx.bw.antibot_display_content = true
		self:set_challenge_reason()
		return self:ret(true, "displaying challenge to client", OK)
	end

	-- Method is suspicious, let's deny the request
	local data = {}
	data["id"] = "suspicious-method"
	data["method"] = self.ctx.bw.request_method
	return self:ret(true, "unsupported HTTP method for antibot", get_deny_status(), nil, data)
end

function antibot:content()
	-- No USE_ANTIBOT gate here either : antibot_display_content and session_data.prepared
	-- below are both set only by a live access(), so a service with the setting off and no
	-- workflow challenge still falls straight through.
	-- Check if display content is needed
	if not self.ctx.bw.antibot_display_content then
		return self:ret(true, "display content not needed", nil, "/")
	end

	-- Get session data
	self.session_data = self.ctx.bw.antibot_session_data
	if not self.session_data then
		return self:ret(false, "missing session data", HTTP_INTERNAL_SERVER_ERROR)
	end

	-- Direct access without session
	if not self.session_data.prepared then
		return self:ret(true, "no session", nil, "/")
	end

	self.ctx.bw.antibot_nonce_script = rand(32)
	self.ctx.bw.antibot_nonce_style = rand(32)

	-- Display content
	local ok, err = self:display_challenge()
	if not ok then
		return self:ret(false, "display challenge error : " .. err)
	end
	return self:ret(true, "content displayed")
end

function antibot:check_session()
	-- Get values
	local time_resolve = self.session_data.time_resolve
	local time_valid = self.session_data.time_valid
	-- Not resolved and not prepared
	if not time_resolve and not time_valid then
		self.session_data = {}
		self:set_session_data()
		return "not prepared"
	end
	-- A session only stays valid while it matches the provider now in effect : a solved
	-- captcha must not satisfy a rule that asks for turnstile. Immunity is keyed on the
	-- provider, so rules requesting the same one deliberately share it in v1.
	if self.provider and self.session_data.type and self.session_data.type ~= self.provider then
		self.session_data = {}
		self:set_session_data()
		return "provider changed"
	end
	-- A solved challenge belongs to the service, the provider and the settings that issued it: the
	-- session cookie can be shared across services, and a changed verifier must be solved again.
	-- A session without these fields was issued before they were recorded and solves once more.
	local session_type = self.session_data.type
	if
		self.session_data.service == nil
		or self.session_data.service ~= self.ctx.bw.server_name
		or (session_type == "javascript" and self.session_data.difficulty ~= javascript_difficulty(self.variables))
		or self.session_data.policy ~= challenge_policy(self.variables, session_type)
	then
		self.session_data = {}
		self:set_session_data()
		return "challenge scope changed"
	end
	-- Check if still valid
	local time = now()
	local resolved = self.session_data.resolved
	if
		resolved
		and (time_valid > time or time - time_valid > parse_duration(self.variables["ANTIBOT_TIME_VALID"], "s"))
	then
		self.session_data = {}
		self:set_session_data()
		return "need new resolve"
	end
	-- Check if new prepare is needed
	if
		not resolved
		and (time_resolve > time or time - time_resolve > parse_duration(self.variables["ANTIBOT_TIME_RESOLVE"], "s"))
	then
		self.session_data = {}
		self:set_session_data()
		return "need new prepare"
	end
	return "valid"
end

function antibot:set_session_data()
	self.session:set("antibot", self.session_data)
	self.ctx.bw.antibot_session_data = self.session_data
	self.ctx.bw.sessions_updated = true
end

function antibot:prepare_challenge()
	if not self.session_data.prepared then
		-- Only real navigations may seed original_uri (speculative sub-resource hits
		-- would poison it to "/"). The challenge endpoint and the transparent "cookie"
		-- type are exempt.
		if
			self.ctx.bw.uri ~= self.variables["ANTIBOT_URI"]
			and (self.provider or self.variables["USE_ANTIBOT"]) ~= "cookie"
			and not self:is_navigation_request()
		then
			-- uri is decoded (may hold CR/LF); strip control bytes to avoid log injection.
			local safe_uri = (self.ctx.bw.uri or "?"):gsub("[%z\1-\31\127]", "?")
			self.logger:log(INFO, "skipping challenge prepare for non-navigation request : " .. safe_uri)
			return
		end
		local original_uri = self:get_original_uri()
		-- Set all session data at once instead of multiple individual assignments
		local now_time = now()
		local session_update = {
			prepared = true,
			time_resolve = now_time,
			-- The session records the provider actually served, which is what every later
			-- phase (CSP, template, verification) dispatches on — never the setting.
			type = self.provider or self.variables["USE_ANTIBOT"],
			service = self.ctx.bw.server_name,
			resolved = false,
			original_uri = original_uri,
		}

		-- Set type-specific fields
		if session_update.type == "cookie" then
			session_update.resolved = true
			session_update.time_valid = now_time
		elseif session_update.type == "javascript" then
			session_update.random = rand(20)
			session_update.difficulty = javascript_difficulty(self.variables)
		elseif session_update.type == "captcha" then
			session_update.captcha = rand(6, true, self.variables["ANTIBOT_CAPTCHA_ALPHABET"])
		end

		session_update.policy = challenge_policy(self.variables, session_update.type)

		-- Update session data with all changes at once
		for k, v in pairs(session_update) do
			self.session_data[k] = v
		end

		self:set_session_data()
	end
end

function antibot:display_challenge()
	-- Check if prepared
	if not self.session_data.prepared then
		return false, "challenge not prepared"
	end

	-- Common variables for templates
	local template_vars = {
		antibot_uri = self.variables["ANTIBOT_URI"],
		nonce_script = self.ctx.bw.antibot_nonce_script,
		nonce_style = self.ctx.bw.antibot_nonce_style,
		-- Hidden "next" field (path only); query is restored from the session on solve.
		next = path_only(is_safe_relative_path(self.session_data.original_uri, self.variables["ANTIBOT_URI"])) or "/",
	}

	-- Javascript case
	if self.session_data.type == "javascript" then
		template_vars.random = self.session_data.random
		template_vars.antibot_difficulty = self.session_data.difficulty or LEGACY_POW_DIFFICULTY
	end

	-- Captcha case
	if self.session_data.type == "captcha" then
		local chall_captcha = captcha_new()
		chall_captcha:font("/usr/share/bunkerweb/core/antibot/files/font.ttf")
		chall_captcha:string(self.session_data.captcha)
		chall_captcha:generate()
		template_vars.captcha = base64_encode(chall_captcha:jpegStr(70))
	end

	-- reCAPTCHA case
	if self.session_data.type == "recaptcha" then
		template_vars.recaptcha_sitekey = self.variables["ANTIBOT_RECAPTCHA_SITEKEY"]
		template_vars.recaptcha_classic = self.variables["ANTIBOT_RECAPTCHA_CLASSIC"] == "yes"
	end

	-- hCaptcha case
	if self.session_data.type == "hcaptcha" then
		template_vars.hcaptcha_sitekey = self.variables["ANTIBOT_HCAPTCHA_SITEKEY"]
	end

	-- Turnstile case
	if self.session_data.type == "turnstile" then
		template_vars.turnstile_sitekey = self.variables["ANTIBOT_TURNSTILE_SITEKEY"]
	end

	-- mCaptcha case
	if self.session_data.type == "mcaptcha" then
		template_vars.mcaptcha_sitekey = self.variables["ANTIBOT_MCAPTCHA_SITEKEY"]
		template_vars.mcaptcha_url = self.variables["ANTIBOT_MCAPTCHA_URL"]
	end

	-- Cap.js case
	local template_name = self.session_data.type .. ".html"
	if self.session_data.type == "capjs" then
		template_vars.capjs_url = self.variables["ANTIBOT_CAPJS_FRONTEND_URL"]
		template_vars.capjs_sitekey = self.variables["ANTIBOT_CAPJS_SITEKEY"]
		-- Serve the widget in an isolated same-origin iframe (relaxed CSP, see header()).
		if ngx.var.arg_capjs_frame == "1" then
			template_name = "capjs_frame.html"
		end
	end

	-- Render content
	render(template_name, template_vars)

	return true, "displayed challenge"
end

function antibot:check_challenge()
	-- Check if prepared
	if not self.session_data.prepared then
		return nil, "challenge not prepared"
	end

	local ngx_req = ngx.req
	local read_body = ngx_req.read_body
	local get_post_args = ngx_req.get_post_args
	self.session_data.prepared = false
	self.session_updated = true

	-- Javascript case
	if self.session_data.type == "javascript" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["challenge"] = first_value(args["challenge"])
		if err == "truncated" or not args["challenge"] then
			return false, "missing or invalid challenge arg"
		end
		local hash = sha256:new()
		hash:update(self.session_data.random .. args["challenge"])
		local zero_bits = leading_zero_bits(hash:final())
		if zero_bits < (self.session_data.difficulty or LEGACY_POW_DIFFICULTY) then
			if zero_bits >= LEGACY_POW_DIFFICULTY then
				return false, "solution below configured difficulty, challenge page may be outdated"
			end
			return false, "wrong value"
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- Captcha case
	if self.session_data.type == "captcha" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["captcha"] = first_value(args["captcha"])
		if err == "truncated" or not args["captcha"] then
			return false, "missing or invalid challenge arg", nil
		end
		if self.session_data.captcha ~= args["captcha"] then
			return false, "wrong value", nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- reCAPTCHA case
	if self.session_data.type == "recaptcha" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["token"] = first_value(args["token"])
		if err == "truncated" or not args["token"] then
			return false, "missing or invalid challenge arg", nil
		end
		local httpc, err = get_http_client()
		if not httpc then
			return nil, err, nil, nil
		end
		local res

		if self.variables["ANTIBOT_RECAPTCHA_CLASSIC"] == "yes" then
			local body_params = {
				secret = self.variables["ANTIBOT_RECAPTCHA_SECRET"],
				response = args["token"],
				remoteip = self.ctx.bw.remote_addr,
			}
			local body_parts = {}
			for k, v in pairs(body_params) do
				table.insert(body_parts, k .. "=" .. ngx.escape_uri(v))
			end
			local body = table.concat(body_parts, "&")
			res, err = httpc:request_uri("https://www.google.com/recaptcha/api/siteverify", {
				method = "POST",
				body = body,
				headers = {
					["Content-Type"] = "application/x-www-form-urlencoded",
				},
			})
		else
			local body_params = {
				event = {
					token = args["token"],
					expectedAction = "CAPTCHA",
					siteKey = self.variables["ANTIBOT_RECAPTCHA_SITEKEY"],
					userIpAddress = self.ctx.bw.remote_addr,
				},
			}
			if (self.ctx.bw.http_user_agent or "") ~= "" then
				body_params.event.userAgent = self.ctx.bw.http_user_agent
			end
			if self.variables["ANTIBOT_RECAPTCHA_JA3"] ~= "" then
				body_params.event.ja3 = self.variables["ANTIBOT_RECAPTCHA_JA3"]
			end
			if self.variables["ANTIBOT_RECAPTCHA_JA4"] ~= "" then
				body_params.event.ja4 = self.variables["ANTIBOT_RECAPTCHA_JA4"]
			end
			local body = encode(body_params)
			res, err = httpc:request_uri(
				"https://recaptchaenterprise.googleapis.com/v1/projects/"
					.. self.variables["ANTIBOT_RECAPTCHA_PROJECT_ID"]
					.. "/assessments?key="
					.. self.variables["ANTIBOT_RECAPTCHA_API_KEY"],
				{
					method = "POST",
					body = body,
					headers = {
						["Content-Type"] = "application/json; charset=utf-8",
					},
				}
			)
		end
		httpc:close()
		if not res then
			return nil, "can't send request to reCAPTCHA API : " .. (err or "unknown error"), nil
		end
		local ok, rdata = pcall(decode, res.body)
		if not ok then
			return nil, "error while decoding JSON from reCAPTCHA API : " .. rdata, nil
		end
		local success, score, reason
		if self.variables["ANTIBOT_RECAPTCHA_CLASSIC"] == "yes" then
			success = rdata.success
			score = rdata.score or 1
		else
			success = rdata.tokenProperties and rdata.tokenProperties.valid
			score = rdata.riskAnalysis and rdata.riskAnalysis.score or 0
			reason = rdata.riskAnalysis and rdata.riskAnalysis.invalidReason
		end
		if not success then
			return false, "client failed challenge", nil
		end
		if score < tonumber(self.variables["ANTIBOT_RECAPTCHA_SCORE"]) then
			return false,
				"client failed challenge with score " .. tostring(score) .. (reason and " : " .. reason or ""),
				nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- hCaptcha case
	if self.session_data.type == "hcaptcha" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["token"] = first_value(args["token"])
		if err == "truncated" or not args["token"] then
			return false, "missing or invalid challenge arg", nil
		end
		local httpc, err = get_http_client()
		if not httpc then
			return nil, err, nil, nil
		end
		local res, err = httpc:request_uri("https://hcaptcha.com/siteverify", {
			method = "POST",
			body = "secret="
				.. ngx.escape_uri(self.variables["ANTIBOT_HCAPTCHA_SECRET"])
				.. "&response="
				.. ngx.escape_uri(args["token"])
				.. "&remoteip="
				.. ngx.escape_uri(self.ctx.bw.remote_addr),
			headers = {
				["Content-Type"] = "application/x-www-form-urlencoded",
			},
		})
		httpc:close()
		if not res then
			return nil, "can't send request to hCaptcha API : " .. err, nil
		end
		local ok, hdata = pcall(decode, res.body)
		if not ok then
			return nil, "error while decoding JSON from hCaptcha API : " .. hdata, nil
		end
		if not hdata.success then
			return false, "client failed challenge", nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- Turnstile case
	if self.session_data.type == "turnstile" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["token"] = first_value(args["token"])
		if err == "truncated" or not args["token"] then
			return false, "missing or invalid challenge arg", nil
		end
		local httpc, err = get_http_client()
		if not httpc then
			return nil, err, nil, nil
		end
		local res, err = httpc:request_uri("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
			method = "POST",
			body = "secret="
				.. ngx.escape_uri(self.variables["ANTIBOT_TURNSTILE_SECRET"])
				.. "&response="
				.. ngx.escape_uri(args["token"])
				.. "&remoteip="
				.. ngx.escape_uri(self.ctx.bw.remote_addr),
			headers = {
				["Content-Type"] = "application/x-www-form-urlencoded",
			},
		})
		httpc:close()
		if not res then
			return nil, "can't send request to Turnstile API : " .. err, nil
		end
		local ok, tdata = pcall(decode, res.body)
		if not ok then
			return nil, "error while decoding JSON from Turnstile API : " .. tdata, nil
		end
		if not tdata.success then
			return false, "client failed challenge", nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- mCaptcha case
	if self.session_data.type == "mcaptcha" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["mcaptcha__token"] = first_value(args["mcaptcha__token"])
		if err == "truncated" or not args["mcaptcha__token"] then
			return false, "missing or invalid challenge arg", nil
		end
		local httpc, err = get_http_client()
		if not httpc then
			return nil, err, nil, nil
		end
		local payload = {
			token = args["mcaptcha__token"],
			key = self.variables["ANTIBOT_MCAPTCHA_SITEKEY"],
			secret = self.variables["ANTIBOT_MCAPTCHA_SECRET"],
		}
		local json_payload = encode(payload)
		local res, err = httpc:request_uri(self.variables["ANTIBOT_MCAPTCHA_URL"] .. "/api/v1/pow/siteverify", {
			method = "POST",
			body = json_payload,
			headers = {
				["Content-Type"] = "application/json",
			},
		})
		httpc:close()
		if not res then
			return nil, "can't send request to mCaptcha API : " .. err, nil
		end
		local ok, mdata = pcall(decode, res.body)
		if not ok then
			return nil, "error while decoding JSON from mCaptcha API : " .. mdata, nil
		end
		if not mdata.valid then
			return false, "client failed challenge", nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	-- Cap.js case
	if self.session_data.type == "capjs" then
		read_body()
		local args, err = get_post_args(8)
		args = args or {}
		args["token"] = first_value(args["token"])
		if err == "truncated" or not args["token"] then
			return false, "missing or invalid challenge arg", nil
		end
		local httpc, err = get_http_client()
		if not httpc then
			return nil, err, nil, nil
		end
		local capjs_backend = self.variables["ANTIBOT_CAPJS_BACKEND_URL"]
		if not capjs_backend or capjs_backend == "" then
			capjs_backend = self.variables["ANTIBOT_CAPJS_FRONTEND_URL"]
		end
		capjs_backend = capjs_backend:gsub("/+$", "")
		local capjs_verify_url = capjs_backend .. "/" .. self.variables["ANTIBOT_CAPJS_SITEKEY"] .. "/siteverify"
		local res, err = httpc:request_uri(capjs_verify_url, {
			method = "POST",
			body = "secret="
				.. ngx.escape_uri(self.variables["ANTIBOT_CAPJS_SECRET"])
				.. "&response="
				.. ngx.escape_uri(args["token"]),
			headers = {
				["Content-Type"] = "application/x-www-form-urlencoded",
			},
		})
		httpc:close()
		if not res then
			return nil, "can't send request to Cap.js API : " .. err, nil
		end
		local ok, cdata = pcall(decode, res.body)
		if not ok then
			return nil, "error while decoding JSON from Cap.js API : " .. cdata, nil
		end
		if not cdata.success then
			return false, "client failed challenge", nil
		end
		self.session_data.resolved = true
		self.session_data.time_valid = now()
		self:set_session_data()
		return true, "resolved", self:resolve_redirect_target(args)
	end

	return nil, "unknown", nil
end

-- True for a top-level document navigation (vs a speculative sub-resource fetch).
function antibot:is_navigation_request()
	local mode = ngx.var.http_sec_fetch_mode
	local dest = ngx.var.http_sec_fetch_dest
	if mode or dest then
		return mode == "navigate" or dest == "document"
	end
	-- No Sec-Fetch metadata: fall back to the Accept header.
	local accept = self.ctx.bw.http_accept or ngx.var.http_accept
	if accept and accept:find("text/html", 1, true) then
		return true
	end
	return false
end

function antibot:get_referer_path()
	local referer = self.ctx.bw.http_referer or ngx.var.http_referer
	if not referer or referer == "" then
		return nil
	end
	if referer:sub(1, 1) == "/" then
		return referer
	end
	local host, path = referer:match("^https?://([^/]+)(/.*)$")
	if not host or not path then
		return nil
	end
	local current_host = normalize_host(self.ctx.bw.http_host or self.ctx.bw.server_name)
	local referer_host = normalize_host(host)
	if current_host and referer_host and current_host == referer_host then
		return path
	end
	return nil
end

function antibot:get_original_uri()
	local antibot_uri = self.variables["ANTIBOT_URI"]
	if self.ctx.bw.uri == antibot_uri then
		-- Prepared at the challenge endpoint: recover the target from the ?next= hint.
		local next_arg = first_value((ngx.req.get_uri_args() or {})["next"])
		-- The challenge form POSTs without ?next=, so a re-prepare on a failed solve reads the hidden field.
		if not next_arg and self.ctx.bw.request_method == "POST" then
			ngx.req.read_body()
			next_arg = first_value((ngx.req.get_post_args(8) or {})["next"])
			local session_uri = is_safe_relative_path(self.session_data.original_uri, antibot_uri)
			if session_uri and next_arg and path_only(session_uri) == path_only(next_arg) then
				next_arg = session_uri
			end
		end
		return is_safe_relative_path(next_arg, antibot_uri) or "/"
	end
	local request_uri = self.ctx.bw.request_uri or "/"
	local uri_path = self.ctx.bw.uri or request_uri

	-- Validate at the source so a poisoned request URI / Referer never reaches a redirect.
	if not is_static_like(uri_path) then
		return is_safe_relative_path(request_uri, antibot_uri) or "/"
	end

	local referer_path = self:get_referer_path()
	if referer_path and not is_static_like(referer_path) then
		return is_safe_relative_path(referer_path, antibot_uri) or "/"
	end

	return "/"
end

-- Optional fixed post-solve destination. When ANTIBOT_SUCCESS_URI holds a safe
-- same-origin relative path, every solved / already-resolved redirect lands there
-- instead of the originally requested page. Empty keeps the original-URI behavior.
-- Validated through the same open-redirect guard as every other redirect target,
-- so a bad value fails closed to nil (falls back to the original behavior).
function antibot:get_success_uri()
	local success_uri = self.variables["ANTIBOT_SUCCESS_URI"]
	if not success_uri or success_uri == "" then
		return nil
	end
	local safe = is_safe_relative_path(success_uri, self.variables["ANTIBOT_URI"])
	if not safe then
		-- Set but unusable (protocol-relative, embedded scheme, control bytes, or equal
		-- to ANTIBOT_URI): fall back to the original destination and tell the operator why.
		-- The raw value is not echoed to avoid log injection from an already-suspect string.
		self.logger:log(
			ngx.WARN,
			"ignoring unsafe ANTIBOT_SUCCESS_URI, redirecting to the original destination instead"
		)
	end
	return safe
end

-- Post-solve target: honor a configured success URI, else prefer the POSTed
-- "next", restoring the query from the session.
function antibot:resolve_redirect_target(args)
	local antibot_uri = self.variables["ANTIBOT_URI"]
	local forced = self:get_success_uri()
	if forced then
		return forced
	end
	local session_full = is_safe_relative_path(self.session_data.original_uri, antibot_uri)
	local posted
	if args and args["next"] then
		posted = args["next"]
		if type(posted) == "table" then
			posted = posted[1]
		end
		posted = path_only(is_safe_relative_path(posted, antibot_uri))
	end
	if posted then
		-- Same path as the session: restore its query; otherwise use the path only.
		if session_full and path_only(session_full) == posted then
			return session_full
		end
		return posted
	end
	return session_full or "/"
end

function antibot:kind_to_ele(kind)
	if kind == "IP" then
		return "ip" .. self.ctx.bw.remote_addr
	elseif kind == "UA" then
		return "ua" .. self.ctx.bw.http_user_agent
	elseif kind == "URI" then
		return get_uri_cache_ele(self.ctx)
	elseif kind == "COUNTRY" then
		return "country" .. self.ctx.bw.remote_addr
	end
end

function antibot:is_in_cache(ele)
	local cache_key = CACHE_PREFIX .. self.ctx.bw.server_name .. "/" .. ele
	local ok, data = self.cachestore_local:get(cache_key)
	if not ok then
		return false, data
	end
	return true, data
end

function antibot:add_to_cache(ele, value)
	local cache_key = CACHE_PREFIX .. self.ctx.bw.server_name .. "/" .. ele
	local ok, err = self.cachestore_local:set(cache_key, value, 86400)
	if not ok then
		return false, err
	end
	return true
end

function antibot:is_ignored(kind)
	if kind == "IP" then
		return self:is_ignored_ip()
	elseif kind == "URI" then
		return self:is_ignored_uri()
	elseif kind == "UA" then
		return self:is_ignored_ua()
	elseif kind == "COUNTRY" then
		return self:is_ignored_country()
	end
	return false, "unknown kind " .. kind
end

function antibot:is_ignored_country()
	if not self.country_filter_enabled then
		return false, "ko"
	end
	if not self.ctx.bw.ip_is_global then
		if self.country_only_active then
			return true, "country local-ip"
		end
		return false, "ko"
	end
	local country_code = self.ctx.bw.country
	if not country_code or country_code == "unknown" then
		self.logger:log(ERR, "can't get country for IP " .. self.ctx.bw.remote_addr)
		return false, "ko"
	end
	country_code = upper(country_code)
	if self.country_ignore_active and self.country_ignore[country_code] then
		return true, "country " .. country_code
	end
	if self.country_only_active and not self.country_only[country_code] then
		return true, "country " .. country_code
	end
	return false, "ko"
end

function antibot:is_ignored_ip()
	-- Use a pre-compiled IP matcher during initialization
	if not self.ip_matcher then
		local ipm, err = ipmatcher_new(self.lists["IGNORE_IP"])
		if not ipm then
			return nil, err
		end
		self.ip_matcher = ipm
	end

	-- Fast path check
	local match, err = self.ip_matcher:match(self.ctx.bw.remote_addr)
	if err then
		return nil, err
	end
	if match then
		return true, "ip"
	end

	-- Check if rDNS is needed
	local rdns_failed = false
	local check_rdns = self.lists["IGNORE_RDNS"] and #self.lists["IGNORE_RDNS"] > 0
	if self.variables["ANTIBOT_RDNS_GLOBAL"] == "yes" and not self.ctx.bw.ip_is_global then
		check_rdns = false
	end
	if check_rdns then
		-- Get rDNS
		-- luacheck: ignore 421
		local rdns_list, err, remembered = get_rdns(self.ctx.bw.remote_addr, self.ctx, true)
		if rdns_list then
			-- Check if rDNS is in ignore list (forward-confirmed before ignoring)
			local rdns_suffix, _, forward_failed = rdns_forward_confirmed(
				rdns_list,
				self.lists["IGNORE_RDNS"],
				self.ctx,
				self.ctx.bw.remote_addr,
				self.logger
			)
			if rdns_suffix then
				return true, "rDNS " .. rdns_suffix
			end
			-- A failed forward lookup leaves the rDNS check incomplete, like a failed rDNS lookup
			rdns_failed = forward_failed
		else
			rdns_failed = true
			-- A failure remembered from an earlier request is not logged as an error again
			self.logger:log(remembered and INFO or ERR, "error while getting rdns : " .. err)
		end
	end

	-- Check if ASN is in ignore list
	if self.ctx.bw.ip_is_global then
		local asn = self.ctx.bw.asn_number
		if not asn then
			self.logger:log(ngx.ERR, "can't get ASN of IP " .. self.ctx.bw.remote_addr)
		else
			for _, ignore_asn in ipairs(self.lists["IGNORE_ASN"]) do
				if ignore_asn == tostring(asn) then
					return true, "ASN " .. ignore_asn
				end
			end
		end
	end

	-- Not ignored (third value: the rDNS check could not run)
	return false, "ko", rdns_failed
end

function antibot:is_ignored_uri()
	-- Check if URI is in ignore list
	-- Only the normalized path is matched, alone and joined with the query string : the raw request
	-- path (//x, /%78, /./x) is routed like the normalized one but must not slip past a pattern.
	local uri = self.ctx.bw.uri
	local query = (self.ctx.bw.request_uri or ""):match("%?(.*)$")
	local uri_query = query and (uri .. "?" .. query)
	for _, ignore_uri in ipairs(self.lists["IGNORE_URI"]) do
		if regex_match(uri, ignore_uri, nil, "ANTIBOT_IGNORE_URI") then
			return true, "URI " .. ignore_uri
		end
		if uri_query and regex_match(uri_query, ignore_uri, nil, "ANTIBOT_IGNORE_URI") then
			return true, "URI " .. ignore_uri
		end
	end
	local include_uris = self.lists["INCLUDE_URI"]
	if include_uris and #include_uris > 0 then
		for _, include_uri in ipairs(include_uris) do
			local matched, err = regex_match(uri, include_uri, nil, "ANTIBOT_INCLUDE_URI")
			-- Fail closed on regex errors; the shared helper logs and throttles bad patterns.
			if matched or err then
				return false, "ko"
			end
			if uri_query then
				matched, err = regex_match(uri_query, include_uri, nil, "ANTIBOT_INCLUDE_URI")
				if matched or err then
					return false, "ko"
				end
			end
		end
		return true, "URI not included in ANTIBOT_INCLUDE_URI"
	end
	-- URI is not ignored
	return false, "ko"
end

function antibot:is_ignored_ua()
	-- Check if UA is in ignore list
	for _, ignore_ua in ipairs(self.lists["IGNORE_USER_AGENT"]) do
		if regex_match(self.ctx.bw.http_user_agent, ignore_ua, nil, "ANTIBOT_IGNORE_USER_AGENT") then
			return true, "UA " .. ignore_ua
		end
	end
	-- UA is not ignored
	return false, "ko"
end

return antibot
