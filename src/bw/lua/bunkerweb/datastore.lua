local ngx = ngx
local class = require "middleclass"
local clogger = require "bunkerweb.logger"
local lrucache = require "resty.lrucache"
local datastore = class("datastore")

local logger = clogger:new("DATASTORE")

local ERR = ngx.ERR
local WARN = ngx.WARN
local subsystem = ngx.config.subsystem
local shared = ngx.shared
local match = string.match
local get_phase = ngx.get_phase
local coroutine_running = coroutine.running

-- Bootstrap slot count for the per-worker LRU shared by all datastore instances, and the floor
-- ensure_lru_sized never shrinks below. The effective size is the DATASTORE_LRU_SIZE global setting
-- (default 10k in settings.json), applied on the first worker-LRU read/write once the variables
-- store has been populated (lazy: utils.get_variable depends on this very module so resolution is
-- deferred to first call). Not the setting's default: raising this would silently grow an
-- explicit smaller value.
local DEFAULT_DATASTORE_LRU = 1000

-- Setting that sizes each shared dict, so an eviction warning can name the knob to turn: this
-- module serves zones sized by three different settings and "the zone size" names none of them.
-- Built by identity, skipping the dicts the running subsystem does not declare, so an absent one
-- cannot be matched by a nil lookup.
local DICT_SIZE_SETTING = {}
for name, setting in pairs({
	metrics_datastore = "METRICS_MEMORY_SIZE",
	metrics_datastore_stream = "METRICS_MEMORY_SIZE",
	metrics_stream_reports = "METRICS_MEMORY_SIZE",
	metrics_stream_reports_stream = "METRICS_MEMORY_SIZE",
	internalstore = "INTERNALSTORE_MEMORY_SIZE",
	internalstore_stream = "INTERNALSTORE_MEMORY_SIZE",
}) do
	if shared[name] then
		DICT_SIZE_SETTING[shared[name]] = setting
	end
end

local lru, err_lru = lrucache.new(DEFAULT_DATASTORE_LRU)
if not lru then
	logger:log(ERR, "failed to instantiate LRU cache : " .. err_lru)
end

-- Settings applied without a reload (hotapply.lua). The keys rewritten since the last reload live in an overlay read
-- before the worker LRU, which is never modified: a swap is one assignment, and a request that started before it keeps
-- the table it started with. `staging` is the overlay being built, seen only by the coroutine that builds it.
local overlay, staging, staging_co

-- Stamped when the master loads this module and inherited at fork: tells these workers from those of another
-- configuration cycle.
datastore.static.cycle = ngx.now and ngx.now() or 0

local function view()
	if staging and coroutine_running() == staging_co then
		return staging
	end
	-- nil until a first hot apply, so nothing below runs on an instance that never had one (nor in the init phase,
	-- where ngx.ctx does not exist).
	if not overlay or get_phase() == "init" then
		return nil
	end
	local bw = ngx.ctx.bw
	-- helpers.fill_ctx pins the request: false means "the configuration of the last reload".
	if bw and bw.config ~= nil then
		return bw.config or nil
	end
	return overlay
end

datastore.static.current = function()
	return overlay
end

datastore.static.generation = function()
	local config = view()
	return config and config.generation
end

-- What a plugin's code reads and writes in the worker store while it starts, by coroutine (helpers records it): a hot
-- apply runs init() again, or reloads, when one of those settings changes. A record holds setting names, "*" for a read
-- of the whole table, "@key" for another store key read and ">key" for one written.
local recording, recorders = {}, 0

-- Records into `into` from here on, until the function returned is called.
datastore.static.record = function(into)
	local co = coroutine_running() or "main"
	local previous = recording[co]
	recording[co], recorders = into, recorders + 1
	return function()
		recording[co], recorders = previous, recorders - 1
	end
end

local function note(name)
	local into = recording[coroutine_running() or "main"]
	if into then
		into[name] = true
	end
end

-- The settings a read of the variables table is for: one name, a list, or all of them when the caller does not say. A
-- Lua pattern instead of a name can match any setting.
local function note_settings(names)
	if type(names) ~= "table" then
		names = { names or "*" }
	end
	for _, name in ipairs(names) do
		note(name:find("^[%w_]+$") and name or "*")
	end
end

-- A hot apply's build lets requests run between two slices of its work.
local function breathe()
	if staging and staging.rest and coroutine_running() == staging_co then
		staging.rest()
	end
end

datastore.static.stage = function(generation, rest)
	local copy = {}
	for key, value in pairs(overlay or {}) do
		copy[key] = value
	end
	copy.generation, copy.rest = generation, rest
	staging, staging_co = copy, coroutine_running()
	return copy
end

datastore.static.unstage = function()
	staging, staging_co = nil, nil
end

datastore.static.commit = function(config)
	overlay = config
end

-- Parse a count value with optional SI shorthand suffix: "1000", "1k", "10K", "1m".
-- k/K = x1000, m/M = x1_000_000. Returns the integer count, or nil if value is
-- missing or unparsable.
local function parse_count(value)
	if value == nil or value == "" then
		return nil
	end
	local num_str, suffix = match(tostring(value), "^(%d+)([kKmM]?)$")
	if not num_str then
		return nil
	end
	local num = tonumber(num_str)
	if not num then
		return nil
	end
	if suffix == "k" or suffix == "K" then
		return num * 1000
	elseif suffix == "m" or suffix == "M" then
		return num * 1000000
	end
	return num
end

-- Migrate every live entry from the old LRU into a freshly-sized one, preserving
-- per-entry user_flags. The only entries present at resize time are the permanent
-- bootstrap keys (variables/plugins/plugin_*/plugins_order) written during
-- init_by_lua before any request-time TTL cache exists, so re-inserting with
-- ttl=nil keeps them permanent. get_keys/get are direct lrucache calls (no
-- datastore re-entry), so the lru_configuring guard is unaffected.
local function migrate_lru(old_lru, new_lru)
	for _, key in ipairs(old_lru:get_keys(0)) do
		local value, _, flags = old_lru:get(key)
		if value ~= nil then
			new_lru:set(key, value, nil, flags)
		end
	end
	return new_lru
end

-- Keys the init phase writes once and every later read depends on. `plugins_order` used to be
-- rewritable at runtime, so a plugin could recompute the phase order from its own init() and
-- silently override the operator's PLUGINS_ORDER_<PHASE> (PRO acme did exactly that). Once the
-- init phase has stored the key it calls datastore.seal() on it and every later mutation is
-- refused : set, set_with_retries and delete return an error, delete_all skips the key and
-- flush_lru preserves it. A reload builds a fresh Lua VM, so the seal is per-configuration and
-- never outlives the order it protects. The seal is keyed by key NAME, shared by every datastore
-- instance and therefore by every zone -- deliberately, since the key is written and read through
-- the per-worker LRU those instances share.
local sealed_keys = {}

-- A key can only be sealed once it actually holds a value. Plugin chunks run unsandboxed during
-- init_by_lua (they are `require`d before the order is computed), so an unconditional setter would
-- let one seal `plugins_order` ahead of init's own write, make that write fail and leave the
-- instance with no order at all -- fail-open. This is an anti-footgun, not a trust boundary: the
-- same plugin code can already call os.execute in this phase.
datastore.static.seal = function(key)
	if lru and lru:get(key) ~= nil then
		sealed_keys[key] = true
		return true
	end
	return false
end

-- The caller's plugin id, when the stack reaches a plugin's Lua half : those are required as
-- `<id>/<id>.lua` (helpers.require_plugin), which is what the back-reference matches. Core code
-- and anonymous chunks yield nil and the key is named instead.
local function caller_plugin_id()
	for level = 2, 12 do
		-- Guarded : this is the only debug.getinfo in src/bw/lua, and it sits on the refusal path.
		-- A stripped or sandboxed `debug` must not turn a refusal into a raised error.
		local info = debug and debug.getinfo(level, "S")
		if not info then
			return nil
		end
		local id = info.source and info.source:match("/([%w_-]+)/%1%.lua$")
		if id then
			return id
		end
	end
	return nil
end

local function refuse_if_sealed(key, action)
	if not sealed_keys[key] then
		return false
	end
	local who = caller_plugin_id()
	logger:log(
		ERR,
		"refused post-init "
			.. action
			.. " of "
			.. key
			.. " by "
			.. (who and ("plugin " .. who) or "an unidentified caller")
			.. " : the key is sealed once the init phase has computed it"
	)
	return true
end

local lru_configured = false
local lru_configuring = false
local function ensure_lru_sized()
	if lru_configured or lru_configuring then
		return
	end
	lru_configuring = true
	-- The engine's own read, not one of the plugin that happens to be starting.
	local noting = recorders
	recorders = 0
	-- Lazy require to avoid circular load (utils requires this module at the top).
	local ok_utils, utils = pcall(require, "bunkerweb.utils")
	if not ok_utils or type(utils.get_variable) ~= "function" then
		lru_configuring, recorders = false, noting
		return
	end
	-- utils.get_variable reads internalstore via the worker LRU, which re-enters
	-- this module; the lru_configuring guard short-circuits the recursion.
	local value = utils.get_variable("DATASTORE_LRU_SIZE", false)
	lru_configuring, recorders = false, noting
	if value == nil then
		-- Variables not yet populated; retry on next call.
		return
	end
	lru_configured = true
	local size = parse_count(value)
	-- Only ever grow the shared bootstrap LRU. A size at or below the default could
	-- LRU-evict the init-time bootstrap entries (variables/plugins/...) and deadlock
	-- startup (bug #3618), so sizes <= default keep the safe default-sized cache.
	if not size or size <= DEFAULT_DATASTORE_LRU then
		return
	end
	local new_lru, err = lrucache.new(size)
	if not new_lru then
		logger:log(ERR, "failed to resize datastore LRU to " .. size .. " : " .. err)
		return
	end
	-- Carry existing entries over before swapping so init-time bootstrap data
	-- (written into the old LRU during init_by_lua) survives the resize.
	lru = lru and migrate_lru(lru, new_lru) or new_lru
end

function datastore:initialize(dict)
	if dict then
		self.dict = dict
	elseif subsystem == "http" then
		self.dict = shared.datastore
	else
		self.dict = shared.datastore_stream
	end
	self.size_setting = (self.dict and DICT_SIZE_SETTING[self.dict]) or "DATASTORE_MEMORY_SIZE"
end

-- The table of the last reload, whatever was applied since: what every worker of this cycle was forked with.
datastore.static.base = function(key)
	return lru and lru:get(key)
end

datastore.breathe = breathe

-- `settings`: for the variables table, the names the caller reads out of it (see note_settings).
function datastore:get(key, worker, settings)
	-- luacheck: ignore 431
	local value, err
	if worker then
		ensure_lru_sized()
		if key == "variables" then
			breathe()
		end
		if recorders > 0 then
			if key == "variables" then
				note_settings(settings)
			else
				note("@" .. key)
			end
		end
		if not lru then
			return nil, "lru is not instantiated"
		end
		local config = view()
		if config and config[key] ~= nil then
			return config[key], "success"
		end
		-- lru:get returns value, stale_value, flags : an expired entry is a miss, and its
		-- stale value must not be returned as the error (callers concatenate it).
		value = lru:get(key)
		if value == nil then
			return nil, "not found"
		end
		return value, "success"
	end
	value, err = self.dict:get(key)
	if not value and not err then
		err = "not found"
	end
	return value, err
end

function datastore:set(key, value, exptime, worker)
	if refuse_if_sealed(key, "write") then
		return false, "key " .. key .. " is sealed after init"
	end
	if worker then
		ensure_lru_sized()
		if not lru then
			return false, "lru is not instantiated"
		end
		-- misc_*: values the engine memoises for whoever asks first, not something one plugin builds.
		if recorders > 0 and not key:find("^misc_") then
			note(">" .. key)
		end
		if staging and coroutine_running() == staging_co then
			staging[key] = value
			return true, "success"
		end
		-- Same convention as the shared dict below : no exptime, zero or a negative one means no
		-- expiry. Zero has to be normalised too : the shared dict reads it as no expiry, while
		-- lrucache reads it as already expired, so passing it through would make the very next
		-- get() a miss.
		if exptime and exptime <= 0 then
			exptime = nil
		end
		lru:set(key, value, exptime)
		return true, "success"
	end
	if exptime == nil or exptime < 0 then
		return self.dict:safe_set(key, value)
	else
		return self.dict:safe_set(key, value, exptime)
	end
end

-- Last time an eviction warning was emitted, per zone. A zone that has reached capacity
-- force-evicts on every single write, and the metrics zone is written for every live key on
-- every timer tick, so anything finer than per-zone turns a saturated zone into a permanent
-- log stream. The zone size is the only fix, so the zone is also the only useful granularity.
local forcible_warned = {}
local FORCIBLE_WARN_INTERVAL = 60

local function warn_forcible(setting, key)
	local now = ngx.time()
	local last = forcible_warned[setting]
	if last and now - last < FORCIBLE_WARN_INTERVAL then
		return
	end
	forcible_warned[setting] = now
	logger:log(WARN, "shared dict is full : writing " .. key .. " evicted an unexpired entry, raise " .. setting)
end

function datastore:set_with_retries(key, value, exptime, max_retries)
	if refuse_if_sealed(key, "write") then
		return false, "key " .. key .. " is sealed after init"
	end
	max_retries = max_retries or 5
	local success, err, forcible
	-- Try multiple times if we need to make room for the new value
	for _ = 1, max_retries do
		if exptime == nil or exptime < 0 then
			success, err, forcible = self.dict:set(key, value)
		else
			success, err, forcible = self.dict:set(key, value, exptime)
		end
		-- Ok case
		if success then
			-- The write succeeded by evicting an unexpired entry. This zone also holds active
			-- bans, so a silent eviction can drop one; the caller only ever sees success, hence
			-- the warning here. Throttled per zone: a zone at capacity force-evicts on every
			-- write, and its size is the only thing the operator can act on.
			if forcible then
				warn_forcible(self.size_setting, key)
			end
			return true, "success"
		end
		-- Unknown error, can't do nothing
		if err ~= "no memory" then
			return false, err
		end
	end
	return false, err or "max retries reached"
end

-- Add one to a counter that lives `exptime` seconds from its first hit, in one step : workers counting the same key
-- lose no hit. A full zone is handled as in set_with_retries. A string value answers "not a number".
function datastore:incr_with_retries(key, exptime, max_retries)
	if refuse_if_sealed(key, "write") then
		return nil, "key " .. key .. " is sealed after init"
	end
	local value, err, forcible
	for _ = 1, max_retries or 5 do
		value, err, forcible = self.dict:incr(key, 1, 0, exptime)
		if value then
			if forcible then
				warn_forcible(self.size_setting, key)
			end
			return value, "success"
		end
		if err ~= "no memory" then
			break
		end
	end
	return nil, err
end

function datastore:delete(key, worker)
	if refuse_if_sealed(key, "delete") then
		return false, "key " .. key .. " is sealed after init"
	end
	if worker then
		if not lru then
			return false, "lru is not instantiated"
		end
		lru:delete(key)
		return true, "success"
	end
	self.dict:delete(key)
	return true, "success"
end

function datastore:keys(worker)
	if worker then
		if not lru then
			return false, "lru is not instantiated"
		end
		return lru:get_keys(0)
	end
	return self.dict:get_keys(0)
end

function datastore:ttl(key, worker)
	if worker then
		return false, "not supported by LRU"
	end
	-- luacheck: ignore 431
	local ttl, err = self.dict:ttl(key)
	if err then
		return false, err
	end
	if not ttl then
		return true, 0
	end
	return true, ttl
end

function datastore:delete_all(pattern, worker)
	local keys
	if worker then
		if not lru then
			return false, "lru is not instantiated"
		end
		keys = lru:get_keys(0)
	else
		keys = self.dict:get_keys(0)
	end
	for _, key in ipairs(keys) do
		-- A sealed key is skipped rather than refused : delete_all is a pattern sweep, so a
		-- caller that matches one by accident must not lose the whole sweep over it.
		if key:match(pattern) and not sealed_keys[key] then
			if worker then
				lru:delete(key)
			else
				self.dict:delete(key)
			end
		end
	end
	return true, "success"
end

-- luacheck: ignore 212
function datastore:flush_lru()
	if not lru then
		return false, "lru is not instantiated"
	end
	-- Sealed keys survive the flush. `plugins_order` lives only in this LRU, and every phase
	-- runner bails out of its whole phase when the read misses (server-http/access-lua.conf:110),
	-- so losing it fails OPEN -- a flush would be a wider hole than the write the seal refuses.
	-- The init confs call this before anything is sealed, so it is a no-op there.
	-- Re-inserted with ttl = nil, i.e. permanent. Inert today : the only sealed key is
	-- plugins_order and it is written without an expiry (init-lua.conf), like every bootstrap key.
	local kept = {}
	for key in pairs(sealed_keys) do
		local value, _, flags = lru:get(key)
		if value ~= nil then
			kept[key] = { value = value, flags = flags }
		end
	end
	lru:flush_all()
	for key, entry in pairs(kept) do
		lru:set(key, entry.value, nil, entry.flags)
	end
	return true, "success"
end

function datastore:safe_rpush(key, value)
	local length, err = self.dict:rpush(key, value)
	-- Dict is full : evict this key's oldest entries one by one and retry, up to 5 times.
	local i = 0
	while not length and err == "no memory" and i < 5 do
		local val
		val, err = self.dict:lpop(key)
		if not val then
			-- lpop returns nil, nil on an empty or absent list
			return nil, err or "no memory (dict is full and key has nothing to evict)"
		end
		length, err = self.dict:rpush(key, value)
		i = i + 1
	end
	return length, err
end

function datastore:lpop(key)
	return self.dict:lpop(key)
end

function datastore:llen(key)
	return self.dict:llen(key)
end

return datastore
