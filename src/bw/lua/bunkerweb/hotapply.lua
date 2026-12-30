-- Settings applied without a reload (POST /reload?hot=yes), when a push changed nothing but variables.env, the
-- cache files of plugins that declare `cache` and files only ModSecurity rules include (modsec.lua).
--
-- The coordinator (apply(), in the HTTP worker that holds the swap lock) loads the new variables.env and writes what
-- differs from the last reload into `hot.target`. Every worker of this cycle, HTTP and stream, builds its tables from
-- it and acks "ready". Only then is the file renamed to `hot.applied`, and every worker swaps. HTTP and stream are
-- separate Lua VMs without a common shared dict, hence files. Any doubt answers false, and the caller reloads. After
-- the rename that answer also says the change is committed: workers run it, whatever becomes of the reload.
--
-- ModSecurity rule sets are built by each HTTP worker before "ready" and swapped in the same turn as the settings. The
-- state files list the rules files changed since the last reload: a worker forked later has those of the master, and
-- it refuses the requests ModSecurity inspects until it has built the live ones. They also hold the digest of every
-- file the rules read, and a worker builds only from files that have those: disk may hold what was not applied.
local datastore = require "bunkerweb.datastore"
local helpers = require "bunkerweb.helpers"
local logger = require "bunkerweb.logger":new("HOTAPPLY")
local modsec = require "bunkerweb.modsec"

local ngx = ngx
local ERR = ngx.ERR
local WARN = ngx.WARN
local NOTICE = ngx.NOTICE
local subsystem = ngx.config.subsystem
local shared = ngx.shared
local open = io.open
local rename = os.rename
local remove = os.remove

local hotapply = {}

-- A plugin whose settings a running worker can take says so on its class: `<plugin>.hot_apply = {}`. Without it, a
-- change of its settings reloads (external and PRO plugins included). Optional fields:
--   reload = { SETTING = true }  settings of this plugin that still need a reload
--   with = { SETTING = true }    settings of others (or global ones) its init() reads: init() runs again for them
--   cache = true                 init() reads the files under /var/cache/bunkerweb/<plugin id>/, only this plugin
--                                reads them at start and nothing NGINX loads includes them: new files there need
--                                init() again, not a reload. ModSecurity rules that read one are loaded again too
-- init() then also runs in a worker timer (no self.ctx, no cosocket, no shared dict write). An optional swapped()
-- method runs in each worker right after the swap, for what init() cannot keep in the worker store. When it fails, that
-- worker acknowledges a failure and the caller reloads; in a worker started after the apply it is only logged.
--
-- What each plugin reads of the settings while it starts is recorded (helpers.start_reads), so nothing is taken on
-- trust: a setting read by init() runs that init() again when the plugin declares hot_apply and reloads otherwise,
-- one read at require or by init_worker(s) reloads unless the plugin declares hot_apply and is the setting's owner or
-- has swapped().
local function declaration(plugin_id)
	local plugin_lua = helpers.require_plugin(plugin_id)
	return plugin_lua and type(plugin_lua.hot_apply) == "table" and plugin_lua.hot_apply or nil
end

-- Settings of no Lua plugin that no running worker keeps: read per request, by jobs or the control plane only. What a
-- template renders from them changes a file, which reloads by itself, unless only ModSecurity rules include that file:
-- then the rules are loaded again. Anything else without a declaration reloads.
local LIVE = {}
for name in
	([[
	SECURITY_MODE BANS_TLS_DROP_REASONS DNS_FAILURE_CACHE_TIME
	KEEP_CONFIG_ON_RESTART CUSTOM_CONFIGS_DRIFT BUNKERWEB_INSTANCES USE_TEMPLATE JOBS_DAILY_TIME JOBS_WEEKLY_DAY
	USE_BACKUP BACKUP_SCHEDULE BACKUP_ROTATION BACKUP_ROTATION_STRATEGY BACKUP_DIRECTORY
	DATABASE_URI DATABASE_URI_READONLY DATABASE_LOG_LEVEL DATABASE_MAX_JOBS_RUNS DATABASE_MAX_SESSION_AGE_DAYS
	DATABASE_POOL_SIZE DATABASE_POOL_MAX_OVERFLOW DATABASE_POOL_TIMEOUT DATABASE_POOL_RECYCLE DATABASE_POOL_PRE_PING
	DATABASE_POOL_RESET_ON_RETURN DATABASE_RETRY_TIMEOUT DATABASE_CONNECT_TIMEOUT DATABASE_READ_TIMEOUT
	DATABASE_REQUEST_RETRY_ATTEMPTS DATABASE_REQUEST_RETRY_DELAY
	MAXMIND_LICENSE_KEY MAXMIND_ACCOUNT_ID GEOIP_CITY GEOIP_COUNTRY_MMDB GEOIP_ASN_MMDB GEOIP_CITY_MMDB
	EXTERNAL_TEMPLATE_URLS PRO_LICENSE_KEY REAL_IP_FROM_URLS MODSECURITY_CRS_PLUGINS
	USE_MODSECURITY_CRS USE_MODSECURITY_CRS_PLUGINS MODSECURITY_CRS_VERSION MODSECURITY_SEC_RULE_ENGINE
	MODSECURITY_SEC_AUDIT_ENGINE MODSECURITY_SEC_AUDIT_LOG_PARTS MODSECURITY_SEC_AUDIT_LOG_TYPE
	MODSECURITY_SEC_AUDIT_LOG_FORMAT MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR MODSECURITY_SEC_AUDIT_LOG
	MODSECURITY_REQ_BODY_NO_FILES_LIMIT MODSECURITY_SEC_REQUEST_BODY_LIMIT MODSECURITY_SEC_REQUEST_BODY_LIMIT_ACTION
]]):gmatch("%S+")
do
	LIVE[name] = true
end

local DIR = "/var/tmp/bunkerweb/"
local TARGET = DIR .. "hot.target"
local APPLIED = DIR .. "hot.applied"
local STARTED = DIR .. "hot.started"
local POLL = 0.1
-- Between two attempts of a worker that cannot take a committed generation: init() can be heavy.
local RETRY = 5
-- A worker that does not answer costs a reload, not an error. Every worker has to take the new configuration up within
-- PICKUP and to have built it within WAIT: what a refused apply takes from the caller's read budget.
local PICKUP = 2
local WAIT = 5
-- The work done between two requests while a configuration is compared or built.
local SLICE = 0.005
local HASH_WAIT = 30
-- The files a reload loads besides variables.env, and their fingerprint taken before the last confirmed one. The live
-- files are read, not what an upload brings: on Linux and all-in-one the jobs write the instance's cache directory
-- themselves, so an upload there can equal what is on disk and still not be what runs.
local TREES = "/etc/nginx /etc/bunkerweb/configs /etc/bunkerweb/plugins /etc/bunkerweb/pro/plugins /var/cache/bunkerweb"
local CACHE = "/var/cache/bunkerweb/"
-- The jobs of this host write and ship the cache under it (src/common/utils/jobs.py).
local PUBLICATION_LOCK = CACHE .. ".bw-cache-publish.lock"
local MANIFEST = DIR .. "hot.manifest"
-- What a reload runs on the instance before it signals NGINX (api.lua check_audit_storage): the live path must not
-- skip it, the rules it loads may write to a Concurrent audit storage that does not exist yet.
local AUDIT = "bash -c '. /usr/share/bunkerweb/helpers/utils.sh && "
	.. 'exec "$(get_python_bin)" /usr/share/bunkerweb/utils/modsecurity_audit.py "$1"'
	.. "' bash"
local AUDIT_OK = "ModSecurity audit preflight successful\n"
local AUDIT_WAIT = 5
-- Run over a list of folders ($0: a file written just before the rules were read), in one traversal: what changed there
-- since (bare paths), and the digests of what is there now, in the manifest's format.
local CHECK = [[xargs -0 sh -c 'exec find -L "$@" -maxdepth 1 \( ! -cnewer "$0" -o -print \) -type f ]]
	.. [[! -name variables.env ! -name "*.bw-tmp" ! -path "*/.bw-*" -exec sha256sum {} +' ]]
-- The first line of a state file.
local HEADER = "^(%d+) (%S+) (%S+) (%S+) (%S+)$"
-- Key of the http internalstore: the last cycle in which a change was committed. It outlives the state file.
local COMMITTED = "hot_committed_cycle"

local CYCLE = string.format("%.3f", datastore.cycle)

local ffi_loaded, ffi = pcall(require, "ffi")
if ffi_loaded then
	-- Each may already be declared by another module, with the same meaning.
	pcall(ffi.cdef, "int open(const char *pathname, int flags, ...);")
	pcall(ffi.cdef, "int flock(int fd, int operation);")
	pcall(ffi.cdef, "int close(int fd);")
end

local sliced = 0
-- Lets the requests of this worker run once SLICE has passed, where the phase allows it. Called per line, per service
-- and per setting read: reading the clock costs far less than what is done between two calls.
local function rest()
	local phase = ngx.get_phase()
	-- The instance API runs in the access phase (confs/api.conf).
	if phase ~= "timer" and phase ~= "access" and phase ~= "content" then
		return
	end
	ngx.update_time()
	if ngx.now() - sliced >= SLICE then
		ngx.sleep(0)
		ngx.update_time()
		sliced = ngx.now()
	end
end

local function store()
	return datastore:new(subsystem == "http" and shared.internalstore or shared.internalstore_stream)
end

-- The fingerprint of the variables.env the tables of this cycle were loaded from (the init confs keep it).
local function base_digest()
	return package.loaded["bunkerweb.env_digest"] or "-"
end

-- Generation this worker serves since its cycle began, the one staged and not yet committed, the one last tried.
local running = 0
-- Generation whose ModSecurity rules it serves: ahead of `running` when a plugin failed to initialize.
local ruled = 0
local staged
local attempted = 0
local retry_at = 0
-- Plugins to initialize again: their settings are live here already, so nothing differs any more.
local owed = {}
-- The worker's own turn with a state file is running.
local busy = false

local function read_file(path, format)
	local file = open(path, "r")
	if not file then
		return nil
	end
	local content = file:read(format or "*a")
	file:close()
	return content
end

-- `private`: the content holds settings, secrets among them, so only the nginx workers may read it, whatever their
-- umask.
local function write_file(path, content, private)
	local tmp = path .. ".tmp." .. subsystem .. "." .. ngx.worker.pid()
	local file, err = open(tmp, "w")
	if not file then
		return false, err
	end
	if private then
		local done = os.execute("chmod 600 '" .. tmp .. "'")
		if done ~= 0 and done ~= true then
			file:close()
			remove(tmp)
			return false, "can't restrict " .. tmp
		end
	end
	local written, write_err = file:write(content)
	local closed, close_err = file:close()
	if not written or not closed then
		remove(tmp)
		return false, write_err or close_err
	end
	return rename(tmp, path)
end

local function ack_path(sub, pid)
	return DIR .. "hot.ack." .. sub .. "." .. pid
end

local function write_ack(generation, state, reason)
	local ok, err = write_file(
		ack_path(subsystem, ngx.worker.pid()),
		CYCLE .. " " .. generation .. " " .. state .. " " .. (reason or ""):gsub("\n", " ") .. "\n"
	)
	if not ok then
		logger:log(ERR, "can't write the hot apply acknowledgement : " .. tostring(err))
	end
end

local function read_ack(sub, pid)
	local line = read_file(ack_path(sub, pid), "*l")
	if not line then
		return nil
	end
	local cycle, generation, state, reason = line:match("^(%S+) (%d+) (%S+) ?(.*)$")
	if not cycle then
		return nil
	end
	return { cycle = cycle, generation = tonumber(generation), state = state, reason = reason }
end

-- The header of a state file, when it is meant for the workers of this cycle. `dirty`: the plugins whose cache files
-- changed since the last reload, with the generation that last saw it. The body is the delta, then one line per rules
-- file changed since the last reload: "\tgeneration\tpath" (no scope is empty).
local function read_header(path)
	local line = read_file(path, "*l")
	if not line then
		return nil
	end
	local generation, http, stream, digest, caches = line:match(HEADER)
	if not generation or (subsystem == "http" and http or stream) ~= CYCLE then
		return nil
	end
	local dirty = {}
	for id, seen in caches:gmatch("([^:,]+):(%d+)") do
		dirty[id] = tonumber(seen)
	end
	return { generation = tonumber(generation), digest = digest, dirty = dirty }
end

-- The new variables.env against the tables of the last reload, one line per difference: "scope\tsetting\tbase64", or
-- "scope\tsetting" for a setting it no longer has.
local function delta_of(content)
	local plugins, err = store():get("plugins", true)
	local base = datastore.base("variables")
	if not plugins or not base then
		return nil, "can't read the running configuration : " .. tostring(err)
	end
	local ok, variables = helpers.load_variables(helpers.parse_variables(content, rest), plugins, rest)
	if not ok then
		return nil, "can't load the new variables : " .. tostring(variables)
	end
	for scope in pairs(base) do
		if not variables[scope] then
			return nil, "the list of services changed"
		end
	end
	local lines = {}
	for scope, values in pairs(variables) do
		local old = base[scope]
		if not old then
			return nil, "the list of services changed"
		end
		for setting, value in pairs(values) do
			if old[setting] ~= value then
				lines[#lines + 1] = scope .. "\t" .. setting .. "\t" .. ngx.encode_base64(value) .. "\n"
			end
		end
		for setting in pairs(old) do
			if values[setting] == nil then
				lines[#lines + 1] = scope .. "\t" .. setting .. "\n"
			end
		end
		rest()
	end
	return table.concat(lines)
end

-- The tables of the last reload with a delta on top. A scope without a difference stays the same table.
local function patch(delta)
	local base = datastore.base("variables")
	local variables, copied = {}, {}
	for scope, values in pairs(base) do
		variables[scope] = values
	end
	for line in delta:gmatch("([^\n]+)\n") do
		-- A line without a scope names a rules file (rules_of).
		local scope, setting, sep, value = line:match("^([^\t]+)\t([^\t]+)(\t?)(.*)$")
		if scope then
			if not copied[scope] then
				local copy = {}
				for key, old in pairs(base[scope]) do
					copy[key] = old
				end
				variables[scope], copied[scope] = copy, true
			end
			variables[scope][setting] = sep ~= "" and ngx.decode_base64(value) or nil
		end
		rest()
	end
	return variables
end

-- What require and init_worker(s) read: this VM's own record, and the one of the worker that ran init_worker().
local function once_reads()
	local all = {}
	local function add(id, name)
		all[id] = all[id] or {}
		all[id][name] = true
	end
	for id, reads in pairs(helpers.start_reads.once) do
		for name in pairs(reads) do
			add(id, name)
		end
	end
	local content = read_file(STARTED .. "." .. subsystem)
	if content and content:match("^[^\n]*") == CYCLE then
		for line in content:sub(#CYCLE + 2):gmatch("[^\n]+") do
			local id = line:match("^[^\t]+")
			for name in line:sub(#id + 2):gmatch("[^\t]+") do
				add(id, name)
			end
		end
	end
	return all
end

-- The first of `names` a start record holds.
local function read_one_of(reads, names)
	for name in pairs(names) do
		if reads[name] or reads["*"] then
			return name
		end
	end
	return nil
end

-- The plugins whose init() has to run again for this worker to run `variables`, or nil plus the reason when one
-- difference with what it runs needs a reload.
local function judge(variables)
	local internalstore = store()
	local plugins, plugins_err = internalstore:get("plugins", true)
	local current, current_err = internalstore:get("variables", true)
	if not plugins or not current then
		return nil, "can't read the running configuration : " .. tostring(plugins_err or current_err)
	end
	local owners = {}
	for _, plugin in ipairs(plugins) do
		for setting, data in pairs(plugin.settings or {}) do
			owners[setting] = { id = plugin.id, name = setting, multiple = data.multiple }
		end
	end
	local changed, names = {}, {}
	local function check(setting)
		local owner = owners[setting]
		if not owner then
			local base = owners[setting:match("^(.+)_%d+$") or ""]
			owner = base and base.multiple and base
		end
		local name = owner and owner.name or setting
		if not LIVE[name] then
			if not owner then
				return false
			end
			-- The HTTP coordinator has decided for both subsystems: an HTTP-only plugin may not load in the stream one.
			if subsystem == "http" then
				local declared = declaration(owner.id)
				if not declared or (declared.reload and declared.reload[name]) then
					return false
				end
			end
			changed[owner.id] = true
		end
		names[name], names[setting] = true, true
		return true
	end
	for scope, values in pairs(variables) do
		local old = current[scope]
		if not old then
			return nil, "the list of services changed"
		end
		if old ~= values then
			for setting, value in pairs(values) do
				if old[setting] ~= value and not check(setting) then
					return nil, "setting " .. setting .. " needs a reload"
				end
			end
			for setting in pairs(old) do
				if values[setting] == nil and not check(setting) then
					return nil, "setting " .. setting .. " needs a reload"
				end
			end
		end
		rest()
	end
	local once = once_reads()
	for id, reads in pairs(once) do
		local declared = declaration(id)
		local swaps = declared and helpers.require_plugin(id).swapped
		for name in pairs(names) do
			local owned = declared and owners[name] and owners[name].id == id
			if reads[name] or reads["*"] then
				if swaps then
					changed[id] = true
				elseif not owned then
					return nil, "setting " .. name .. " needs a reload: " .. id .. " read it when it started"
				end
			end
		end
	end
	for id, reads in pairs(helpers.start_reads.init) do
		local name = read_one_of(reads, names)
		if name then
			if not declaration(id) then
				return nil, "setting " .. name .. " needs a reload: init() of " .. id .. " reads it"
			end
			changed[id] = true
		end
	end
	for _, plugin in ipairs(plugins) do
		local declared = not changed[plugin.id]
			and (subsystem == "http" or plugin.stream ~= "no")
			and declaration(plugin.id)
		for setting in pairs(declared and declared.with or {}) do
			changed[plugin.id] = changed[plugin.id] or names[setting]
		end
	end
	-- A plugin that read at start what another one builds then would keep the old one.
	local writers = {}
	for _, records in ipairs({ helpers.start_reads.init, once }) do
		for id, reads in pairs(records) do
			for name in pairs(reads) do
				if name:sub(1, 1) == ">" then
					writers[name:sub(2)] = id
				end
			end
		end
	end
	for _, records in ipairs({ helpers.start_reads.init, once }) do
		for id, reads in pairs(records) do
			for name in pairs(reads) do
				local writer = name:sub(1, 1) == "@" and writers[name:sub(2)]
				if writer and writer ~= id and changed[writer] then
					return nil, id .. " reads at start what " .. writer .. " builds"
				end
			end
		end
	end
	return changed
end

-- What a plugin keeps outside the worker store follows the swap. The settings are already live: every plugin gets its
-- turn, and what failed is logged and returned.
local function run_swapped(changed)
	local failed = {}
	for plugin_id in pairs(changed) do
		local plugin_lua = helpers.require_plugin(plugin_id)
		if plugin_lua and plugin_lua.swapped ~= nil then
			local ok, plugin_obj = helpers.new_plugin(plugin_lua)
			local called, ret = ok, plugin_obj
			if ok then
				called, ret = helpers.call_plugin(plugin_obj, "swapped")
			end
			if not called or not ret.ret then
				local reason = plugin_id .. ":swapped() failed : " .. tostring(called and ret.msg or ret)
				logger:log(ERR, reason)
				failed[#failed + 1] = reason
			end
		end
	end
	if failed[1] then
		return false, table.concat(failed, "; ")
	end
	return true
end

-- `committed`: other workers already run the configuration. A plugin that fails then costs its own tables, as in a
-- reload, never the whole configuration. Returns true plus the first such failure.
local function run_init(changed, committed)
	local problem
	local order, err = store():get("plugins_order", true)
	if not order then
		return false, "can't get the plugins order : " .. tostring(err)
	end
	for _, plugin_id in ipairs(order.init) do
		if changed[plugin_id] then
			datastore.breathe()
			local plugin_lua, init_err = helpers.require_plugin(plugin_id)
			local ok = plugin_lua ~= false
			if ok and plugin_lua and plugin_lua.init ~= nil then
				local made, plugin_obj = helpers.new_plugin(plugin_lua)
				local called, ret = made, plugin_obj
				if made then
					called, ret = helpers.call_plugin(plugin_obj, "init")
				end
				ok = called and ret.ret
				init_err = not ok and (called and plugin_id .. ":init() call failed : " .. tostring(ret.msg) or ret)
			end
			if not ok then
				if not committed then
					return false, init_err
				end
				problem = problem or tostring(init_err)
			end
		end
	end
	return true, problem
end

local function body(content)
	return content:sub(content:find("\n", 1, true) + 1)
end

-- The rules files a state file lists, each with the generation that last changed it.
local function rules_of(content)
	local rules = {}
	for seen, path in content:gmatch("\n\t(%d+)\t([^\n]+)") do
		rules[path] = tonumber(seen)
	end
	return rules
end

-- The rules files this worker has to load again: those changed after what it serves. Only HTTP has ModSecurity.
local function rules_behind(rules)
	local roots = {}
	if subsystem == "http" then
		for path, seen in pairs(rules) do
			if seen > ruled then
				roots[#roots + 1] = path
			end
		end
		table.sort(roots)
	end
	return roots
end

local function drop_staged()
	if staged and staged.rules then
		modsec.abort()
	end
	staged = nil
end

local function files_of(manifest)
	local files = {}
	for digest, path in manifest:gmatch("(%x+)  ([^\n]+)") do
		files[path] = digest
	end
	return files
end

-- nil when what the rules read is as recorded and nothing in those folders changed since `mark` was written.
local function not_applied(record, mark)
	local list = DIR .. "hot.folders." .. subsystem .. "." .. ngx.worker.pid()
	local ok, err = write_file(list, table.concat(modsec.folders(record), "\0") .. "\0")
	if not ok then
		return "can't list the folders of the rules : " .. tostring(err)
	end
	-- init_worker cannot yield: the worker waits for this, the CRS of the image not being part of it.
	local pipe = io.popen("{ " .. CHECK .. "'" .. mark .. "' < '" .. list .. "'; echo END; } 2>/dev/null")
	local out = pipe and pipe:read("*a")
	if pipe then
		pipe:close()
	end
	remove(list)
	if not out or out:sub(-4) ~= "END\n" then
		return "can't check the files of the rules"
	end
	local path = modsec.differs(record, files_of(out))
	if path then
		return path .. " is not what was applied"
	end
	local changed = out:match("^(/[^\n]*)") or out:match("\n(/[^\n]*)")
	if changed then
		return changed .. " changed while the rules were read"
	end
	return nil
end

-- Stages the rule sets of `roots` from the applied files only: compared before they are read and after, as one may be
-- replaced meanwhile.
local function stage_rules(content, roots, most)
	local record = modsec.recorded(content)
	if not next(record.paths) then
		return false, "the state file does not say what was applied"
	end
	local mark = DIR .. "hot.mark." .. subsystem .. "." .. ngx.worker.pid()
	local written, err = write_file(mark, "")
	if not written then
		return false, "can't write " .. mark .. " : " .. tostring(err)
	end
	local why = not_applied(record, mark)
	if not why then
		local staged_ok, stage_err = modsec.stage(roots, most, rest)
		why = not staged_ok and stage_err or not_applied(record, mark)
	end
	remove(mark)
	return not why, why
end

-- Builds the tables and rule sets of a generation beside the running ones, which stay untouched whatever happens here.
-- `committed`: other workers already run it, the rules are loaded whatever they cost.
local function build(state, content, committed)
	drop_staged()
	-- The worker serves between slices of this: what it costs is worth a line.
	ngx.update_time()
	local started = ngx.now()
	if state.digest ~= base_digest() then
		return false, "this worker loaded another variables.env"
	end
	local variables = patch(body(content))
	local changed, reason = judge(variables)
	if not changed then
		return false, reason
	end
	for id, seen in pairs(state.dirty) do
		if seen > running then
			changed[id] = true
		end
	end
	for id in pairs(owed) do
		changed[id] = true
	end
	if subsystem == "stream" then
		for _, plugin in ipairs(store():get("plugins", true)) do
			if plugin.stream == "no" then
				changed[plugin.id] = nil
			end
		end
	end
	local config = datastore.stage(state.generation, rest)
	config.variables = variables
	local ran, ok, err = pcall(run_init, changed, committed)
	datastore.unstage()
	if not ran then
		return false, ok
	end
	if not ok then
		return false, err
	end
	local problem = err
	local roots = rules_behind(rules_of(content))
	if #roots > 0 then
		local most = not committed and modsec.most(ngx.worker.count()) or nil
		ran, ok, err = pcall(stage_rules, content, roots, most)
		if not ran or not ok then
			modsec.abort()
			return false, ran and err or ok
		end
	end
	staged =
		{ generation = state.generation, config = config, changed = changed, problem = problem, rules = #roots > 0 }
	ngx.update_time()
	logger:log(
		NOTICE,
		"generation " .. state.generation .. " loaded in " .. math.floor((ngx.now() - started) * 1000 + 0.5) .. " ms"
	)
	return true
end

-- A worker without the live rules starts no ModSecurity transaction: the module answers 503 to every request it would
-- inspect, wherever it lands, until the worker has them. Only HTTP ever finds rules to load.
local refusing = false
local function deny_without_rules(deny)
	if deny == refusing then
		return
	end
	modsec.refuse(deny)
	refusing = deny
	if deny then
		logger:log(ERR, "refusing the requests ModSecurity inspects until this worker has loaded the applied rules")
	else
		logger:log(NOTICE, "this worker has loaded the applied rules, answering again")
	end
end

-- A worker that has taken nothing and finds no state serves the master's rules. Right only when no change was committed
-- in this cycle: the file may be unreadable, damaged or removed (cleanup of /var/tmp).
local function state_lost()
	if subsystem ~= "http" or not modsec.available() then
		return false
	end
	local cycle = shared.internalstore:get(COMMITTED)
	if cycle then
		-- Read again: the first commit of a cycle may have come between.
		return cycle == CYCLE and not read_header(APPLIED)
	end
	local file, _, errno = open(APPLIED, "r")
	if not file then
		-- 2: ENOENT.
		return errno ~= 2
	end
	local line = file:read("*l")
	file:close()
	return not (line and line:match(HEADER))
end

local function tick_once()
	local state = read_header(APPLIED)
	if not state and ruled == 0 then
		deny_without_rules(state_lost())
	end
	if state and state.generation > running then
		local generation = state.generation
		if attempted == generation and ngx.now() < retry_at then
			return
		end
		if not staged or staged.generation ~= generation then
			local content = read_file(APPLIED)
			if not content then
				deny_without_rules(subsystem == "http" and ruled == 0 and modsec.available())
				return
			end
			if #rules_behind(rules_of(content)) > 0 then
				deny_without_rules(true)
			end
			local ok, err = build(state, content, true)
			if not ok then
				retry_at = ngx.now() + RETRY
				-- Tried again later: this worker is behind the others until it succeeds or a reload.
				if attempted ~= generation then
					attempted = generation
					logger:log(ERR, "can't take the applied configuration : " .. tostring(err))
				end
				return
			end
		end
		-- Settings and rules in one turn of the event loop: no request sees one without the other.
		if staged.rules then
			modsec.commit()
		end
		datastore.commit(staged.config)
		ruled = generation
		deny_without_rules(false)
		if staged.problem then
			retry_at = ngx.now() + RETRY
			if attempted ~= generation then
				attempted = generation
				logger:log(ERR, "applied without what failed, trying again : " .. staged.problem)
			end
			-- Built again later until every plugin loads: `running` does not move.
			owed, staged = staged.changed, nil
			return
		end
		local swapped, swap_err = run_swapped(staged.changed)
		running, staged, owed = generation, nil, {}
		-- A coordinator that waits reads "failed" and reloads. A worker started after the apply has nobody waiting and
		-- cannot ask for a reload: it serves the new settings, and what swapped() was to update stays as it started.
		write_ack(running, swapped and "applied" or "failed", swap_err)
		return
	end
	state = read_header(TARGET)
	-- What was staged and will not be committed: its rule sets are private memory. APPLIED is read again, the target
	-- may have been renamed to it since.
	if staged and (not state or state.generation ~= staged.generation) then
		local applied = read_header(APPLIED)
		if not applied or applied.generation < staged.generation then
			drop_staged()
		end
	end
	if not state or state.generation <= running or state.generation == attempted then
		return
	end
	local content = read_file(TARGET)
	if not content then
		return
	end
	attempted = state.generation
	write_ack(attempted, "building")
	local ok, err = build(state, content)
	if not ok then
		logger:log(WARN, "not applying without a reload : " .. tostring(err))
	end
	write_ack(state.generation, ok and "ready" or "failed", not ok and tostring(err) or nil)
end

local function tick(premature)
	if premature or busy then
		return
	end
	busy = true
	local ok, err = pcall(tick_once)
	busy = false
	if not ok then
		datastore.unstage()
		logger:log(ERR, "hot apply failed : " .. tostring(err))
	end
end

-- From init_worker: a worker forked after an apply takes it before it serves, then watches for the next one.
function hotapply.start_worker()
	write_ack(running, "applied")
	tick()
	local ok, err = ngx.timer.every(POLL, tick)
	if not ok then
		logger:log(ERR, "can't watch for hot applies, this worker will not acknowledge them : " .. tostring(err))
	end
end

-- From init_worker, once the init_worker() methods ran: only this worker knows what they read.
function hotapply.started()
	local lines = { CYCLE }
	for id, reads in pairs(helpers.start_reads.once) do
		local names = {}
		for name in pairs(reads) do
			names[#names + 1] = name
		end
		lines[#lines + 1] = id .. "\t" .. table.concat(names, "\t")
	end
	local ok, err = write_file(STARTED .. "." .. subsystem, table.concat(lines, "\n") .. "\n")
	if not ok then
		logger:log(ERR, "can't record what the plugins read at start, settings will reload : " .. tostring(err))
	end
end

-- Workers of the current cycle acknowledge `generation` with one of `states`. Those of an older cycle still draining do
-- not count.
local function wait_for(generation, states, cycles, deadline)
	local count = ngx.worker.count()
	while true do
		local missing
		for sub, cycle in pairs(cycles) do
			local done = 0
			for _, pid in ipairs(ngx.worker.pids()) do
				local ack = read_ack(sub, pid)
				if ack and ack.cycle == cycle and ack.generation == generation then
					if ack.state == "failed" then
						return false, "a " .. sub .. " worker failed : " .. ack.reason
					end
					if states[ack.state] then
						done = done + 1
					end
				end
			end
			if done < count then
				missing = done .. "/" .. count .. " " .. sub .. " workers " .. (states.applied and "applied" or "ready")
			end
		end
		if not missing then
			return true
		end
		if ngx.now() >= deadline then
			return false, "timed out with " .. missing
		end
		ngx.sleep(0.01)
		ngx.update_time()
	end
end

-- The stream VM of this configuration loaded its modules after the HTTP one, in the same parse.
local function participants()
	local cycles = { http = CYCLE }
	local newest
	for _, pid in ipairs(ngx.worker.pids()) do
		local ack = read_ack("stream", pid)
		if
			ack
			and tonumber(ack.cycle) >= tonumber(CYCLE)
			and (not newest or tonumber(ack.cycle) > tonumber(newest))
		then
			newest = ack.cycle
		end
	end
	cycles.stream = newest
	return cycles
end

-- A configuration with a stream service or a default stream port has stream workers, and they must answer.
local function expects_stream(variables)
	for _, values in pairs(variables) do
		if values.SERVER_TYPE == "stream" or (values.DEFAULT_SERVER_STREAM_PORTS or "") ~= "" then
			return true
		end
	end
	return false
end

-- Every worker that ever started left one ack file: drop those of processes that are gone.
local function prune_acks()
	local live = {}
	for _, pid in ipairs(ngx.worker.pids()) do
		live[tostring(pid)] = true
	end
	local files = io.popen("ls " .. DIR)
	if not files then
		return
	end
	for name in files:lines() do
		local pid = name:match("^hot%.ack%.%a+%.(%d+)$")
		if pid and not live[pid] then
			remove(DIR .. name)
		end
	end
	files:close()
end

-- Runs `command` in a background shell, which leaves what it wrote in `result`, and lets the worker answer its requests
-- until then. nil after `seconds`.
local function in_background(command, result, seconds)
	remove(result)
	os.execute("( " .. command .. " ) </dev/null >/dev/null 2>&1 &")
	ngx.update_time()
	local deadline = ngx.now() + seconds
	while ngx.now() < deadline do
		local content = read_file(result)
		if content then
			remove(result)
			return content
		end
		ngx.sleep(0.01)
		ngx.update_time()
	end
	return nil
end

-- One line per file, or nil when it cannot be told (then the change is reloaded). Left out: pushswap's own entries, the
-- jobs' temporaries, and the generator's Jinja bytecode (jinja_cache), which nothing on an instance loads.
local function fingerprint()
	-- Hashing the trees takes a while, and ngx.pipe needs a patched NGINX: a background shell writes the result to a
	-- file and the worker answers its requests until it is there.
	local result = DIR .. "hot.fingerprint." .. ngx.worker.pid()
	local command = "{ set --; for t in "
		.. TREES
		.. '; do [ -e "$t" ] && set -- "$@" "$t"; done; [ $# -gt 0 ] && '
		.. [[files=$(find -L "$@" -type f ! -name variables.env ! -name '*.bw-tmp' ! -path '*/.bw-*' ]]
		.. [[! -path '*/jinja_cache/*' ]]
		.. [[-exec sha256sum {} +) && printf '%s\n' "$files" | sort > ]]
		.. result
		.. ".new && mv "
		.. result
		.. ".new "
		.. result
		.. "; } || : > "
		.. result
	local manifest = in_background(command, result, HASH_WAIT)
	return manifest ~= "" and manifest or nil
end

local function audit_preflight(variables_path)
	local result = DIR .. "hot.audit." .. ngx.worker.pid()
	local command = AUDIT
		.. " '"
		.. variables_path
		.. "' > "
		.. result
		.. ".new 2>&1; mv "
		.. result
		.. ".new "
		.. result
	return in_background(command, result, AUDIT_WAIT)
end

-- The plugins whose cache files differ from what was last loaded, the changed files that ModSecurity rules may include
-- and the changed files of those plugins, which rules may read too; or nil plus a file that only a reload loads.
local function dirty_caches(known, manifest)
	local dirty, rules, cached = {}, {}, {}
	if known == manifest then
		return dirty, nil, rules, cached
	end
	local before, after = files_of(known), files_of(manifest)
	local function judged(path)
		if before[path] == after[path] then
			return true
		end
		if modsec.rules_only(path) then
			-- Once per path: the second pass meets the modified files again.
			before[path] = after[path]
			rules[#rules + 1] = path
			return true
		end
		local id = path:sub(1, #CACHE) == CACHE and path:sub(#CACHE + 1):match("^([^/]+)/")
		local declared = id and declaration(id)
		if not declared or not declared.cache then
			return false
		end
		dirty[id] = true
		before[path] = after[path]
		cached[#cached + 1] = path
		return true
	end
	for _, files in ipairs({ before, after }) do
		for path in pairs(files) do
			if not judged(path) then
				return nil, path
			end
		end
	end
	return dirty, nil, rules, cached
end

-- The rules files to load again for the `changed` files and the `cached` ones they read, plus what all of them read,
-- or false plus why only a reload will do.
local function rules_files(changed, cached, manifest, variables_path)
	if #changed == 0 and #cached == 0 then
		return {}
	end
	local unavailable = "the ModSecurity module of this image can't change rules without a reload"
	if #changed > 0 and not modsec.available() then
		return false, unavailable
	end
	local trees = {}
	for tree in TREES:gmatch("%S+") do
		trees[#trees + 1] = tree
	end
	-- The second value: what the rules read, or why it can't be told.
	local roots, record = modsec.affected(changed, files_of(manifest), trees, rest, cached)
	if not roots then
		return false, record
	end
	if #roots == 0 then
		return roots, record
	end
	-- Rules that read a cache file, on an image whose rules only a reload changes.
	if not modsec.available() then
		return false, unavailable
	end
	-- A worker has one stage at a time: the count below would drop the one it is building.
	if busy then
		return false, "this worker is still loading an earlier configuration"
	end
	drop_staged()
	local fit, fit_err = modsec.fits(roots, modsec.most(ngx.worker.count()))
	if not fit then
		return false, fit_err
	end
	local audit = audit_preflight(variables_path)
	if audit ~= AUDIT_OK then
		return false, "the ModSecurity audit preflight failed : " .. tostring(audit)
	end
	return roots, record
end

-- Holds the jobs' publication lock, shared: no job of this host rewrites the cache while init() reads it. Returns the
-- function that releases it, or nil when a job keeps it.
local function hold_cache()
	if not ffi_loaded then
		return function() end
	end
	local file, err, errno = open(PUBLICATION_LOCK, "r")
	if not file then
		if errno == 2 then
			-- No job ever wrote on this host.
			return function() end
		end
		return nil, "can't open " .. tostring(err)
	end
	file:close()
	local fd = ffi.C.open(PUBLICATION_LOCK, 0)
	if fd < 0 then
		return nil, "can't open " .. PUBLICATION_LOCK
	end
	for _ = 1, 20 do
		-- LOCK_SH + LOCK_NB
		if ffi.C.flock(fd, 5) == 0 then
			return function()
				-- LOCK_UN: a command started meanwhile may hold a copy of the descriptor.
				ffi.C.flock(fd, 8)
				ffi.C.close(fd)
			end
		end
		ngx.sleep(0.05)
	end
	ffi.C.close(fd)
	return nil, "a job is writing the cache"
end

-- Before a reload is signalled: what changes on disk from here on is a change to the next apply. The function returned
-- is called once the reload is confirmed. Instances whose callers never ask for a hot apply pay nothing.
function hotapply.snapshot(asked)
	if not asked and not read_file(MANIFEST, 1) then
		return function() end
	end
	local manifest = fingerprint()
	-- Until this reload is confirmed nothing says what runs: a request that follows has to reload.
	remove(MANIFEST)
	return function()
		if not manifest or not write_file(MANIFEST, manifest) then
			remove(MANIFEST)
		end
		prune_acks()
	end
end

local PICKED = { building = true, ready = true }
local READY = { ready = true }
local DONE = { applied = true }

-- Set once the target is renamed: from there on workers take the new settings.
local committed = false

local function apply_held(variables_path, known)
	if subsystem == "http" and read_file(STARTED .. "." .. subsystem, "*l") ~= CYCLE then
		return false, "the init_worker() methods of this configuration have not finished"
	end
	local content = read_file(variables_path)
	if not content then
		return false, "can't read " .. variables_path
	end
	local delta, delta_err = delta_of(content)
	if not delta then
		return false, delta_err
	end
	local variables = patch(delta)
	local changed, reason = judge(variables)
	if not changed then
		return false, reason
	end
	local manifest = fingerprint()
	if not manifest then
		return false, "can't fingerprint the files"
	end
	local dirty, differs, changed_rules, cached = dirty_caches(known, manifest)
	if not dirty then
		return false, "files other than variables.env differ from what was last loaded : " .. differs
	end
	-- `record`: the reason when there are no roots, what the rules read otherwise (nil when no file of theirs changed).
	local roots, record = rules_files(changed_rules, cached, manifest, variables_path)
	if not roots then
		return false, record
	end
	local generation, incr_err = shared.internalstore:incr("hot_generation", 1, 0)
	if not generation then
		return false, "can't number the configuration : " .. tostring(incr_err)
	end
	local previous = read_header(APPLIED)
	if previous then
		local applied = read_file(APPLIED)
		previous.rules, previous.record = rules_of(applied), modsec.recorded(applied)
	elseif shared.internalstore:get(COMMITTED) == CYCLE then
		-- Writing a new one would forget the rules files that changed earlier.
		return false, "the record of what was applied is lost"
	end
	local caches = previous and previous.dirty or {}
	for id in pairs(dirty) do
		caches[id], changed[id] = generation, true
	end
	local rules = previous and previous.rules or {}
	for _, path in ipairs(roots) do
		rules[path] = generation
	end
	local rule_lines = {}
	for path, seen in pairs(rules) do
		rule_lines[#rule_lines + 1] = "\t" .. seen .. "\t" .. path .. "\n"
	end
	-- What the workers that load them compare the disk with: the files of this manifest.
	if next(rules) then
		rule_lines[#rule_lines + 1] = modsec.record(record or previous.record, files_of(manifest))
	end
	-- Whether a worker's init() is about to read cache files.
	local reads_cache = false
	for id in pairs(changed) do
		local declared = declaration(id)
		reads_cache = reads_cache or (declared and declared.cache)
	end
	local listed = {}
	for id, seen in pairs(caches) do
		listed[#listed + 1] = id .. ":" .. seen
	end
	local cycles = participants()
	if expects_stream(variables) and not cycles.stream then
		return false, "no stream worker of this configuration answers"
	end
	local header = table.concat({
		generation,
		cycles.http,
		cycles.stream or "-",
		base_digest(),
		#listed > 0 and table.concat(listed, ",") or "-",
	}, " ") .. "\n"
	local ok, err = write_file(TARGET, header .. delta .. table.concat(rule_lines), true)
	if not ok then
		return false, "can't write " .. TARGET .. " : " .. tostring(err)
	end
	ngx.update_time()
	local asked = ngx.now()
	ok, err = wait_for(generation, PICKED, cycles, asked + PICKUP)
	if ok then
		ok, err = wait_for(generation, READY, cycles, asked + WAIT)
	end
	-- Each worker read the files on its own: they read the same ones only if nothing moved.
	if ok and (reads_cache or #roots > 0) and fingerprint() ~= manifest then
		ok, err = false, "the files changed while they were read"
	end
	if not ok then
		remove(TARGET)
		return false, err
	end
	ok, err = rename(TARGET, APPLIED)
	if not ok then
		remove(TARGET)
		return false, "can't commit : " .. tostring(err)
	end
	committed = true
	if subsystem == "http" then
		shared.internalstore:set(COMMITTED, CYCLE)
	end
	-- What runs from here on was read from these files.
	if manifest ~= known and not write_file(MANIFEST, manifest) then
		remove(MANIFEST)
	end
	ngx.update_time()
	ok, err = wait_for(generation, DONE, cycles, math.max(asked + WAIT, ngx.now() + PICKUP))
	if not ok then
		return false, err
	end
	prune_acks()
	logger:log(NOTICE, "settings applied without a reload (generation " .. generation .. ")")
	return true
end

-- To be called with the swap lock held, so that no push and no reload runs beside it. true when every worker runs the
-- configuration of `variables_path`; false plus the reason when the caller has to reload, plus true when the change was
-- already committed.
function hotapply.apply(variables_path)
	committed = false
	-- A request that queued behind a reload can run in a worker of the older cycle: it has nobody to wait for.
	if ngx.worker.exiting() then
		return false, "this worker is being replaced"
	end
	local known = read_file(MANIFEST)
	if not known then
		return false, "no confirmed reload has recorded the files yet"
	end
	-- Compared with what this worker runs now, not with what the request was pinned to when it came in: it may have
	-- queued behind another apply.
	local bw = ngx.ctx and ngx.ctx.bw
	if bw then
		bw.config = nil
	end
	local release, held_err = hold_cache()
	if not release then
		return false, held_err
	end
	local ran, applied, reason = pcall(apply_held, variables_path, known)
	release()
	if not ran then
		return false, applied, committed
	end
	return applied, reason, committed
end

return hotapply
