local ngx = ngx
local ngx_req = ngx.req
local shared = ngx.shared
local bit = require "bit"
local ffi_loaded, ffi = pcall(require, "ffi")
if ffi_loaded then
	-- May already be declared by another module, with the same meaning.
	pcall(ffi.cdef, "int kill(int pid, int sig);")
end
local cdatastore = require "bunkerweb.datastore"
local cjson = require "cjson"
local class = require "middleclass"
local clogger = require "bunkerweb.logger"
local helpers = require "bunkerweb.helpers"
local process = require "ngx.process"
local pushswap = require "bunkerweb.pushswap"
local rsignal = require "resty.signal"
local upload = require "resty.upload"
local utils = require "bunkerweb.utils"

local api = class("api")

local datastore = cdatastore:new()
local internalstore = cdatastore:new(shared.internalstore)
local logger = clogger:new("API")

local get_country = utils.get_country
local get_variable = utils.get_variable
local is_ip_in_networks = utils.is_ip_in_networks
local normalize_ip = utils.normalize_ip

local RESERVED_SERVICE_NAMES = {
	["unknown"] = true,
	["Web UI"] = true,
	["bwcli"] = true,
	["default server"] = true,
	[""] = true,
}
-- local run = shell.run
local NOTICE = ngx.NOTICE
local ERR = ngx.ERR
local WARN = ngx.WARN
local HTTP_OK = ngx.HTTP_OK
local HTTP_INTERNAL_SERVER_ERROR = ngx.HTTP_INTERNAL_SERVER_ERROR
local HTTP_BAD_REQUEST = ngx.HTTP_BAD_REQUEST
local HTTP_NOT_FOUND = ngx.HTTP_NOT_FOUND
-- Literal: lua-nginx-module has no ngx.HTTP_PRECONDITION_FAILED constant.
local HTTP_PRECONDITION_FAILED = 412
local HTTP_SERVICE_UNAVAILABLE = ngx.HTTP_SERVICE_UNAVAILABLE
-- Held while POST /confs replaces a destination tree, waited on by POST /reload : the swap is a
-- `rm -rf dest/* && cp -R staging/. dest/`, so a reload landing in the middle of it makes NGINX
-- read a half-written tree.
local SWAP_LOCK_KEY = "api_swap_in_progress"
-- A worker killed while holding it is noticed by the next caller (free_dead_swap_lock); the TTL is the backstop for
-- what that cannot tell (its pid reused), and since a push now TAKES this key it is
-- also the ceiling on how long exclusivity lasts: the critical section is a `cp -R` of the whole
-- destination, a `tar xzf` and a rename sequence, and on the first push after a container start a
-- copy of whatever overlayfs refuses to rename out of the image layer. A `/var/cache/bunkerweb`
-- carrying the GeoIP databases, the CRS and the blocklists outruns two minutes, and an expiry
-- reached MID-SWAP is not a stale key: the next push extracts into the running swap's staging
-- directory and its cleanup deletes that push's backup. No caller measures the swap, so this is a
-- ceiling and not a derivation -- dev picked 900 for the same reason. Overshooting costs
-- availability only after a worker was actually killed holding it: pushes and reloads answer 503
-- while the instance keeps serving the configuration it already has.
local SWAP_LOCK_TTL = 900
-- DEV-2b6. How long POST /reload queues for the swap key before it answers 503. It has to stay well
-- UNDER the read budget of whoever called it, because a refusal is only useful if the caller is
-- still listening for it. Every caller that declares one declares `RELOAD_TIMEOUT = (5, 30)`
-- (`src/worker/tasks.py`, `src/api/app/routers/instances.py`, `src/ui/app/models/instance.py`,
-- `src/common/core/jobs/jobs/push-configs.py`, and both `letsencrypt` certbot jobs, which used to
-- pass no timeout at all and inherit `send_to_apis`' 10 s default -- exactly this wait, i.e. no
-- margin). A caller that declares none inherits that default, so it is the floor to respect, not
-- the 30 s the constants above happen to say. `tests/unit/common/test_api_lock_wait_budgets.py`
-- holds both sides together.
-- Waiting the full 30 s did not buy patience: the sleep loop plus the ERR log overshoot the
-- client's 30 s read budget every time, so the caller saw a ReadTimeout with no status,
-- ApiCaller's busy retry never fired (it keys on the 503) and push-configs treated a busy
-- instance as a failed reload and restored a failover snapshot over a healthy fleet. At 10 s the
-- 503 lands with 20 s to spare and is retried three times two seconds apart, which is 34 s of real
-- patience instead of one 30 s wait that ends in a timeout. Now that a reload TAKES the key rather
-- than polling it, two reloads contend with each other as well, which is the normal case
-- (`ApiCaller.py`: the worker's debounced round plus a job asking for a reload).
local SWAP_WAIT_TIMEOUT = 10
-- How long POST /confs queues behind a swap already in progress before it answers 503. Same value as
-- the reload wait and for the same reason: the 503 has to arrive inside the caller's read budget,
-- and the scheduler retries a 503 three times two seconds apart (ApiCaller BUSY_ATTEMPTS), so a
-- loser is not reported as a failed push.
local PUSH_LOCK_WAIT = 10
-- A publication (the uploads of one push, then its reload) names itself with `?publication=<token>`. The instance
-- keeps the name of the last one that uploaded and refuses any other reload as busy, so nothing loads half a
-- publication. The hold ends with the publisher's own reload answer, POST /publication/release, or the TTL: the bound
-- for a publisher that died or lost the network, counted from its last upload. It has to outlast the gap between two of
-- its uploads, and one upload can take about 3 minutes (ApiCaller: three attempts of 60 s). Nothing ever waits for it,
-- and uploads are never refused.
-- shortcut: a fleet push slower than the TTL between two uploads to one instance loses the hold (reloads as before);
-- renew it from the publisher if large fleets hit that.
local PUBLICATION_KEY = "api_publication_hold"
local PUBLICATION_TTL = 300
-- Starts with the swap-busy text on purpose: an older controller reads that prefix as "busy", not as a refused
-- configuration.
local PUBLICATION_BUSY = "a configuration swap is still in progress: a configuration push is running, try again"
-- How long confirm_reload() waits for the new workers to publish readiness, counted from the HUP.
-- Readiness comes from a short timer of the new workers (init-worker-lua.conf), after which ONE worker
-- runs every plugin's init_worker() under a lock the others queue on. Measured on a loaded 16-worker host
-- (2026-11-20, bw17), when that timer waited five seconds: 7 to 9 s for a normal reload, and 10.3, 12.4,
-- 14.3 and 30.5 s for four slow ones.
-- At 10 s a normal reload had one second of margin and three of those four were reported as failures
-- although nginx had switched to the new configuration. 20 s covers all but the 30 s outlier.
-- The ceiling is the callers' 30 s read budget (see SWAP_WAIT_TIMEOUT above): a verdict written after the
-- caller stopped reading is a ReadTimeout with no status, which push-configs answers with a restore.
-- RELOAD_ANSWER_BUDGET is what the WHOLE handler may spend, counted from the request's start: lock queue,
-- preflight (ModSecurity check, `nginx -t`) and confirmation share it, and it leaves 5 s of the 30 for the
-- response. The preflight is bounded so that RELOAD_CONFIRM_RESERVE seconds are always left for the
-- confirmation; the confirmation then waits the shorter of RELOAD_CONFIRM_TIMEOUT and what is left of the
-- budget. A reserve is not a floor on the wait: a floor that overrode the budget answered after 31 s once a
-- preflight had taken 21.
local RELOAD_CONFIRM_TIMEOUT = 20
local RELOAD_ANSWER_BUDGET = 25
local RELOAD_CONFIRM_RESERVE = 10
-- A caller may declare its read timeout with `?read_timeout=<seconds>` and the answer budget becomes that minus
-- RELOAD_RESPONSE_MARGIN, so a slow `nginx -t` (31 to 35 s at 200 services with ModSecurity) is not refused
-- while the caller is still willing to wait. The range is the worker's own: its floor is the 30 s of
-- RELOAD_TIMEOUT and its ceiling is MAX_RELOAD_READ_TIMEOUT (120). Anything else, or no argument, is the default.
-- The reserve and the confirmation wait do not scale: the extra time goes to the preflight.
local RELOAD_RESPONSE_MARGIN = 5
local RELOAD_READ_TIMEOUT_MIN = 30
local RELOAD_READ_TIMEOUT_MAX = 120
-- A preflight command is killed this long after its budget ends (`timeout -k`).
local PREFLIGHT_KILL_GRACE = 1
-- The FreeBSD service fallback only signals the master, which takes well under a second; it gets at most this long.
local SIGNAL_FALLBACK_LIMIT = 5
local kill = rsignal.kill
local get_master_pid = process.get_master_pid
local execute = os.execute
local open = io.open
local remove = os.remove
local rename = os.rename
-- Written by the entrypoint when this instance redeems its enrollment code, and rewritten by
-- POST /credential when the control plane rotates it. Its presence is what makes this instance
-- refuse the shared API_TOKEN: an enrolled instance answers to its own credential and nothing else.
local INSTANCE_CREDENTIAL_PATH = "/var/lib/bunkerweb/instance-credential.json"
-- io.open's third return value. Only "no such file" may be read as "this instance never enrolled".
local ENOENT = 2
-- Set by the entrypoint when a restart kept its configuration: the instance serves and enforces
-- normally but still owes the scheduler a fresh push. Cleared by POST /confs.
local NEEDS_CONFIG_PATH = "/var/tmp/bunkerweb/needs_config"
-- The file init_by_lua loads the internalstore from (init-lua.conf:114). Named here because the
-- control plane has to be able to fall back to it; see control_plane_variables_from_disk() below.
local VARIABLES_PATH = "/etc/nginx/variables.env"
local read_body = ngx_req.read_body
local get_body_data = ngx_req.get_body_data
local get_body_file = ngx_req.get_body_file
local decode = cjson.decode
local encode = cjson.encode
local match = string.match
local require_plugin = helpers.require_plugin
local new_plugin = helpers.new_plugin
local call_plugin = helpers.call_plugin

-- DEV-2b5. Port of dev 32a2985ab: a push must take the swap lock too, not just set it. Two pushes to the
-- same destination were never excluded from each other -- the lock only ever made /reload wait --
-- so a scheduler retrying a push while the first attempt was still running, or a second scheduler
-- and the UI reaching the same instance, ran two rename sequences over one tree and left it
-- neither the old one nor the new one.
--
-- `safe_add` on the shared dict, never get-then-set: two workers that both find the key free
-- would otherwise both proceed, which is the race this closes. `safe_add` rather than `add` for
-- the reason `datastore:set` uses `safe_set` -- a lock is not worth evicting an unexpired entry
-- from the zone for. The TTL stays the backstop for a worker killed mid-swap.
-- DEV-2b5 residual 9. The value written here used to be `tostring(ngx.now())` and was never read
-- back, so every release deleted the key whoever held it. After a TTL expiry mid-swap -- the case
-- the TTL exists for -- worker A's late release drops worker B's FRESH lock and re-opens the exact
-- concurrent-swap window this key closes, with both workers believing they hold it. The value has
-- to identify THIS acquisition: worker pid plus a per-worker counter plus the clock, the same shape
-- the upload's temporary name uses, and unique even for two acquisitions inside one clock tick.
local swap_lock_seq = 0
local function new_swap_token()
	swap_lock_seq = swap_lock_seq + 1
	return tostring(ngx.worker.pid()) .. ":" .. tostring(swap_lock_seq) .. ":" .. tostring(ngx.now())
end

local function read_reload_marker()
	local file = open("/var/tmp/bunkerweb/reloading", "r")
	if not file then
		return nil
	end
	local token = file:read("*a")
	file:close()
	return token
end

-- A worker killed while it held the swap key never releases it. Its token starts with its pid and only NGINX workers
-- take the key, so once no process has that pid nobody will. A pid taken by another process reads as alive (EPERM
-- included) and the TTL stays. Two things outlive the worker and keep the key held until they end:
--  * the shell commands of a push (cp, tar, rm), which would write under the next one;
--  * a reload it signalled, which is still reading the tree: its marker, for as long as the worker itself would have
--    waited for it.
-- One caller per dead token deletes the key (safe_add on a name made of the token), so a key taken since is safe.
local function free_dead_swap_lock()
	-- Without ffi nothing tells whether a process exists: the TTL stays.
	if not ffi_loaded then
		return
	end
	local token = shared.internalstore:get(SWAP_LOCK_KEY)
	local pid = type(token) == "string" and token:match("^(%d+):")
	-- 3: ESRCH
	if not pid or ffi.C.kill(tonumber(pid), 0) == 0 or ffi.errno() ~= 3 then
		return
	end
	local signaller, signalled = (read_reload_marker() or ""):match("^(%d+):%d+:([%d.]+)$")
	if signaller == pid and ngx.now() - tonumber(signalled) < RELOAD_CONFIRM_TIMEOUT then
		return
	end
	-- The brackets keep the search from finding itself. /proc on Linux, pgrep where there is none (FreeBSD).
	local found = execute(
		"p='/var/tmp/bunkerweb/(api|backup)[_]|/[.]bw-(staging|trash|rescue)'; "
			.. 'grep -qsE "$p" /proc/[0-9]*/cmdline || pgrep -f "$p" >/dev/null 2>&1'
	)
	if found == 0 then
		return
	end
	local freed, err = shared.internalstore:safe_add(SWAP_LOCK_KEY .. ":" .. token, true, SWAP_LOCK_TTL)
	if freed then
		logger:log(ERR, "the worker holding the swap lock is gone (pid " .. pid .. "), releasing it")
		internalstore:delete(SWAP_LOCK_KEY)
	elseif err ~= "exists" then
		logger:log(ERR, "can't release the swap lock of a dead worker : " .. tostring(err))
	end
end

-- Whether a push never finished on some destination (POST /confs names its backup so while it swaps): that tree may be
-- half applied and must not be loaded. A check that cannot run answers yes.
local function half_swapped()
	return execute('set -- /var/tmp/bunkerweb/backup_*.unfinished; test ! -e "$1"') ~= 0
end

-- Returns: token           the key is ours -- hand it to release_swap_lock(), never delete blind
--          nil, "held"     another swap held the key for the whole wait: the caller answers 503
--          nil, "memory", err  the zone could not hold the key at all (see below)
local function take_swap_lock(wait)
	local deadline = ngx.now() + wait
	while true do
		local token = new_swap_token()
		local ok, err = shared.internalstore:safe_add(SWAP_LOCK_KEY, token, SWAP_LOCK_TTL)
		if ok then
			return token
		end
		-- DEV-2b5 residual 10. `safe_add` refuses for two unrelated reasons and both used to be
		-- reported as "a configuration swap is in progress". A saturated internalstore zone then
		-- sends an operator hunting a swap that does not exist -- and unlike a real one it never
		-- ends, because no swap is running that could finish and free the key. "exists" is the
		-- contended case; anything else ("no memory") is the zone, and waiting on it is pointless.
		if err ~= "exists" then
			return nil, "memory", err
		end
		free_dead_swap_lock()
		if ngx.now() >= deadline then
			return nil, "held"
		end
		ngx.sleep(0.1)
	end
end

-- Release the key only while it is still the one we took.
--
-- `ngx.shared.DICT` has no compare-and-delete, so this is a get, a compare and a delete, and one
-- half of that window cannot be closed: if the key still reads as OURS and our TTL expires before
-- the delete lands, a successor's `safe_add` can slip in and we drop their key. That residue is
-- microseconds wide and reachable only in the TTL-expiry-mid-swap case, where the unconditional
-- delete it replaces was open for the successor's WHOLE swap -- minutes, on the copy fallback this
-- 900 s TTL was sized for. Closing it completely needs a second key taken with `safe_add`, i.e. a
-- lock on the lock with its own leak and its own TTL, and that is a worse trade than the residue.
--
-- The OTHER half is closed here, and it is the reachable one. A miss means our TTL has ALREADY
-- expired and nobody has taken the key since; deleting an absent key is a no-op, so that delete can
-- only ever do harm -- a successor's `safe_add` landing between this get and it would be dropped,
-- which is precisely the outcome this function exists to prevent. Return instead.
local function release_swap_lock(token)
	local current = internalstore:get(SWAP_LOCK_KEY)
	if not current then
		logger:log(ERR, "the swap lock expired while this request held it : nothing to release")
		return false
	end
	if current ~= token then
		logger:log(
			ERR,
			"the swap lock expired while this request held it and another swap has taken it since : leaving it alone"
		)
		return false
	end
	internalstore:delete(SWAP_LOCK_KEY)
	return true
end

local function publication_token(args)
	local token = args.publication
	if type(token) == "string" and #token <= 128 and token:match("^[%w_-]+$") then
		return token
	end
	return nil
end

local function held_by_another(token)
	local held = shared.internalstore:get(PUBLICATION_KEY)
	return held ~= nil and held ~= token
end

local function claim_publication(token)
	if token then
		local ok, err = shared.internalstore:safe_set(PUBLICATION_KEY, token, PUBLICATION_TTL)
		if not ok then
			logger:log(
				ERR,
				"can't hold this instance for the configuration push, a reload may interleave : " .. tostring(err)
			)
		end
	end
end

-- Only the holder's name releases: a newer publication that uploaded since keeps its own.
local function release_publication(token)
	if token and shared.internalstore:get(PUBLICATION_KEY) == token then
		shared.internalstore:delete(PUBLICATION_KEY)
	end
end

local function file_exists(path)
	local file = open(path, "r")
	if file then
		file:close()
		return true
	end
	return false
end

local function get_nginx_bin()
	local candidates = { "/usr/sbin/nginx", "/usr/local/sbin/nginx", "/usr/bin/nginx", "/usr/local/bin/nginx" }
	for _, candidate in ipairs(candidates) do
		if file_exists(candidate) then
			return candidate
		end
	end
	return "nginx"
end

local function get_nginx_conf()
	local candidates = { "/etc/nginx/nginx.conf", "/usr/local/etc/nginx/nginx.conf" }
	for _, candidate in ipairs(candidates) do
		if file_exists(candidate) then
			return candidate
		end
	end
	return "/etc/nginx/nginx.conf"
end

local EXIT_MARK = "BW-EXIT:"
local timeout_available = nil
local timeout_missing_until = 0
-- A hit stays cached for the life of the worker. A miss only holds for this many seconds: installing the command
-- must take effect without recycling the workers, and every reload asked in between answers "not attempted" anyway.
local TIMEOUT_MISS_RECHECK = 30

local function have_timeout()
	if timeout_available == false and os.time() >= timeout_missing_until then
		timeout_available = nil
	end
	if timeout_available == nil then
		local rc = execute("command -v timeout >/dev/null 2>&1")
		timeout_available = (rc == 0 or rc == true)
		if not timeout_available then
			timeout_missing_until = os.time() + TIMEOUT_MISS_RECHECK
		end
	end
	return timeout_available
end

-- Run a shell command with a time limit. Returns its output, whether the limit killed it, and its exit status.
-- A command that exceeds the limit is killed (`timeout`: coreutils on Linux and in the images, the FreeBSD base
-- system), so a preflight can no longer hold the request past the answer budget. Without a limit (nil) the command
-- runs unbounded, as the upload path wants. WITH a limit it is never run unbounded: a host without `timeout`
-- cannot honour the limit, so nothing is run and the caller reads "cannot run".
local function run_bounded(command, seconds)
	local wrapped = command
	if seconds then
		if not have_timeout() then
			return nil, false, nil
		end
		wrapped = "timeout -k " .. PREFLIGHT_KILL_GRACE .. " " .. math.max(1, math.floor(seconds)) .. " " .. command
	end
	local handle = io.popen("( " .. wrapped .. ' ) ; echo "' .. EXIT_MARK .. '$?"')
	if not handle then
		return nil, false, nil
	end
	local result = handle:read("*a") or ""
	handle:close()
	local output, status = result:match("^(.*)BW%-EXIT:(%d+)\n?$")
	if not output then
		return result, false, nil
	end
	status = tonumber(status)
	return output, status == 124 or status == 137, status
end

-- Run `nginx -t` and report whether the configuration on disk is loadable, plus its raw output.
-- Third result: the time limit killed it, so the configuration was neither accepted nor refused.
local function test_nginx_conf(seconds)
	local command = get_nginx_bin() .. " -t -e /var/log/bunkerweb/error.log -c " .. get_nginx_conf() .. " 2>&1"
	local result, timed_out = run_bounded(command, seconds)
	if not result then
		return false, "cannot run nginx -t"
	end
	if timed_out then
		return false, result, true
	end

	-- Check for success message in output regardless of exit code
	if string.match(result, "configuration file .+ test is successful") then
		return true, result
	end
	if
		string.match(result, "syntax is ok")
		and string.match(result, "Permission denied")
		and (string.match(result, "nginx.pid") or string.match(result, "/var/log/nginx/error.log"))
	then
		logger:log(NOTICE, "Nginx configuration syntax is valid (non-root permission warnings ignored)")
		return true, result
	end
	return false, result
end

local function clear_reload_marker(token)
	if read_reload_marker() == token then
		remove("/var/tmp/bunkerweb/reloading")
	end
end

-- init_by_lua runs only once nginx has parsed the configuration, which can outlast confirm_reload() and the marker it
-- removes. The token is therefore also kept in the shared dict, where init-lua.conf finds it: "<time> <token>" lines,
-- newest first, so a cycle that was already parsing when a later reload was asked still finds its own.
local function keep_reload_ticket(token)
	ngx.update_time()
	local tickets = shared.internalstore:get("reload_ticket") or ""
	local ticket = string.format("%.3f %s\n", ngx.now(), token)
	local stored, err = shared.internalstore:set("reload_ticket", ticket .. tickets:sub(1, 512))
	if not stored then
		-- Without a ticket init reads the marker, as it did before there was one: never leave an older ticket behind.
		shared.internalstore:delete("reload_ticket")
		logger:log(
			ERR,
			"can't keep the reload token, a reload slower than its confirmation stays unconfirmed : " .. tostring(err)
		)
	end
end

-- Neither worker rotation nor nginx -t proves this reload's init_by_lua succeeded.
--
-- `started` is when the request began (before the swap lock queue). The wait ends when RELOAD_CONFIRM_TIMEOUT is
-- spent or when the answer budget (started + RELOAD_ANSWER_BUDGET) is, whichever comes first, so the answer still
-- fits the caller's read budget. Without `started` the wait is the full RELOAD_CONFIRM_TIMEOUT.
--
-- Ready new workers do not mean the old ones stopped accepting: the master signals them 100 ms after it forked ALL new
-- ones. `previous` is the generation serving when the reload was asked, and its workers report that they were told to
-- stop (init-worker-lua.conf). Not this worker's own exiting(): a reload queued behind another runs in a worker that
-- the first one already stopped. A report that never comes delays the answer to the deadline, it does not refuse it.
local function confirm_reload(token, started, answer_budget, previous)
	ngx.update_time()
	local limit = RELOAD_CONFIRM_TIMEOUT
	if started then
		limit = math.min(limit, started + (answer_budget or RELOAD_ANSWER_BUDGET) - ngx.now())
	end
	limit = math.max(limit, 0)
	local deadline = ngx.now() + limit
	local ready_key = "misc_ready_" .. token
	local retired_key = previous and "retired_generation_" .. previous
	while true do
		local ready = shared.internalstore:get(ready_key) == "ok"
		if not ready and read_reload_marker() ~= token then
			-- Readiness can land between the first read and the marker's removal.
			ready = shared.internalstore:get(ready_key) == "ok"
			if not ready then
				return false, "initialization did not confirm readiness"
			end
		end
		if ready and (not retired_key or shared.internalstore:get(retired_key) == "ok") then
			return true, "new workers confirmed readiness"
		end
		if ngx.now() >= deadline then
			if ready then
				logger:log(WARN, "the replaced workers did not report that they are stopping")
				return true, "new workers confirmed readiness"
			end
			return false, "timed out waiting for new workers after " .. math.floor(limit + 0.5) .. "s"
		end
		ngx.sleep(0.05)
	end
end

api.global = { GET = {}, POST = {}, PUT = {}, DELETE = {} }

-- Constant-time string comparison to mitigate timing attacks
local function secure_compare(a, b)
	if not a or not b then
		return false
	end
	if #a ~= #b then
		return false
	end
	local diff = 0
	for i = 1, #a do
		diff = bit.bor(diff, bit.bxor(a:byte(i), b:byte(i)))
	end
	return diff == 0
end

-- Read this instance's own credential.
--
-- Returns the credential, or nil plus a second value saying WHY there is none. "absent" means the
-- instance was never enrolled and the historical API_TOKEN behaviour applies. Anything else means
-- the file is there but unusable, and that must NOT fall back to the shared token: an enrolled
-- instance whose file turns unreadable (permissions, a truncated write, a half-restored volume)
-- would otherwise silently start accepting the one key enrollment exists to take away from it.
local function read_instance_credential()
	-- luacheck: ignore 211
	local file, open_err, errno = open(INSTANCE_CREDENTIAL_PATH, "r")
	if not file then
		-- Only ENOENT means "never enrolled". io.open answers nil for EVERY failure, so treating
		-- them all as absent is the fail-open this function exists to prevent: a credential file
		-- the worker cannot read (a volume restored root-owned, an SELinux relabel, a Linux arm
		-- where run_as_nginx did not take) would send an enrolled instance straight back to
		-- accepting the shared API_TOKEN, silently.
		if errno == ENOENT then
			return nil, "absent"
		end
		logger:log(
			ERR,
			"can't read the stored instance credential ("
				.. tostring(open_err)
				.. "), refusing every token until it is repaired"
		)
		return nil, "unreadable"
	end
	local content = file:read("*a")
	file:close()
	if not content or content == "" then
		logger:log(ERR, "the stored instance credential file is empty, refusing every token until it is repaired")
		return nil, "unreadable"
	end
	local ok, decoded = pcall(decode, content)
	if not ok or type(decoded) ~= "table" or type(decoded.credential) ~= "string" or decoded.credential == "" then
		logger:log(ERR, "the stored instance credential is unreadable, refusing every token until it is repaired")
		return nil, "unreadable"
	end
	return decoded.credential, decoded.code_fingerprint
end

-- Replace the stored credential, keeping the fingerprint of the code it was first minted from so a
-- restart carrying that same code still does not try to redeem it again. Written to a temp file
-- and renamed: a torn write here would leave the instance unable to authenticate anything at all.
local function write_instance_credential(credential)
	local _, fingerprint = read_instance_credential()
	local payload = { credential = credential }
	-- `fingerprint` only carries a value on the success return; the failure returns put the reason
	-- string there, and neither is a fingerprint worth keeping.
	if type(fingerprint) == "string" and fingerprint ~= "absent" and fingerprint ~= "unreadable" then
		payload.code_fingerprint = fingerprint
	end
	-- Per-writer temp name: two concurrent rotations sharing one ".tmp" would interleave their
	-- writes and rename a spliced file into place.
	local tmp_path = INSTANCE_CREDENTIAL_PATH
		.. "."
		.. tostring(ngx.worker.pid())
		.. "."
		.. tostring(ngx.now())
		.. ".tmp"
	-- Narrow the window before any content exists: the worker umask would otherwise create it
	-- world-readable and only the chmod below would close it, with the credential already written.
	execute("umask 077; : > " .. tmp_path)
	local file, err = open(tmp_path, "w")
	if not file then
		return "can't open " .. tmp_path .. " : " .. (err or "unknown error")
	end
	file:write(encode(payload))
	file:close()
	if not execute("chmod 600 " .. tmp_path) then
		remove(tmp_path)
		return "can't restrict the permissions of " .. tmp_path
	end
	local ok, rename_err = rename(tmp_path, INSTANCE_CREDENTIAL_PATH)
	if not ok then
		remove(tmp_path)
		return "can't replace " .. INSTANCE_CREDENTIAL_PATH .. " : " .. (rename_err or "unknown error")
	end
	return nil
end

-- The bearer token the request carries, or nil.
local function presented_token()
	local headers = ngx_req.get_headers(tonumber((get_variable("MAX_HEADERS", false))) or 100)
	local auth = headers["authorization"] or headers["Authorization"]
	return auth and auth:match("^[Bb]earer%s+(.+)$") or nil
end

function api:is_allowed_token()
	-- A credential file that exists but cannot be read is NOT "never enrolled": falling back to
	-- API_TOKEN there would hand the shared key back to the one instance that had it taken away.
	if self.instance_credential_state == "unreadable" then
		return false, "instance credential unreadable"
	end
	-- An enrolled instance answers to its own credential and to nothing else: the shared
	-- API_TOKEN stops being a key to it, which is the entire point of enrollment (PO ruling
	-- 2026-09-02). Rows that never enrolled keep the historical behaviour below.
	local expected = self.instance_credential or self.api_token
	-- If no token configured, allow
	if not expected or expected == "" then
		return true, "ok"
	end
	local provided = presented_token()
	if not provided then
		return false, "missing API token"
	end
	if not secure_compare(provided, expected) then
		return false, "invalid API token"
	end
	return true, "ok"
end

-- Last-resort read of a control-plane setting straight out of the rendered configuration.
--
-- init_by_lua loads VARIABLES_PATH into the per-worker LRU, and that LRU belongs to the Lua VM
-- (datastore.lua:39). A reload builds a NEW VM, so init-lua.conf:116's "keeping previous LRU data"
-- branch keeps nothing at all: a reload that ran while the file was missing -- a push rendering
-- into the live tree, a half-restored volume, a truncated write -- leaves every worker of the new
-- cycle with an empty internalstore. is_allowed_ip() below then fails closed on every request,
-- POST /confs included, and POST /confs is the only thing that can put the variables back. The
-- instance answers `ping`, serves nothing, and never recovers on its own (CI run 34576775876:
-- five minutes of 444 after one badly-timed reload).
--
-- Reading the file here is not a second source of truth: it is the same file init_by_lua reads,
-- and it is whole again by the time a push arrives. Nothing else in the request path falls back --
-- only the two settings that gate the control plane, and only when the store has nothing.
local function control_plane_variables_from_disk()
	local file = open(VARIABLES_PATH, "r")
	if not file then
		return {}
	end
	local found = {}
	-- One pass for both settings: api.conf builds this object twice per request, so a read per
	-- setting would scan a variables.env carrying every service's PEM blocks four times over.
	-- Last occurrence wins and the pattern is character-for-character init-lua.conf:121-126, so a
	-- value recovered here is the value that init_by_lua would have stored.
	local first_line = true
	local decode_values = false
	for line in file:lines() do
		if first_line then
			first_line = false
			-- Only a file the writers generated (src/common/utils/env_file.py ENV_FORMAT_MARKER) holds bw-b64:<base64>
			-- values; any other file keeps such text as written. Like Python, one "\r" is dropped.
			decode_values = line:gsub("\r$", "") == "#bw-env-format:2"
		end
		-- file:lines() ends a line at "\n" only. Python drops one "\r" per record of a marked file, so do the same here.
		if decode_values then
			line = line:gsub("\r$", "")
		end
		local key, raw = line:match("^([^=]+)=(.*)$")
		if key == "API_WHITELIST_IP" or key == "API_TOKEN" then
			local encoded = decode_values and raw:match("^bw%-b64:(.*)$")
			if encoded then
				local decoded = ngx.decode_base64(encoded)
				if decoded then
					raw = decoded
				else
					logger:log(
						ERR,
						"the value of "
							.. key
							.. " in "
							.. VARIABLES_PATH
							.. " is not valid base64, keeping it as written"
					)
				end
			end
			found[key] = raw
		end
	end
	file:close()
	return found
end

function api:initialize(ctx)
	self.ctx = ctx
	local data, err = get_variable("API_WHITELIST_IP", false)
	local recovered = nil
	-- API_WHITELIST_IP is written on every render (Templator dumps the whole resolved config), so
	-- a miss here means the store itself is unreadable, not that the setting is unset. That makes
	-- it the discriminator for the whole fallback: a healthy instance never reaches the file.
	if not data then
		recovered = control_plane_variables_from_disk()
		data = recovered.API_WHITELIST_IP
		if data then
			logger:log(
				ERR,
				"API_WHITELIST_IP is missing from the internalstore ("
					.. tostring(err)
					.. "), falling back to "
					.. VARIABLES_PATH
					.. " so a configuration push can repair this instance"
			)
		end
	end
	self.ips = {}
	self.api_token = nil
	if not data then
		logger:log(ERR, "can't get API_WHITELIST_IP variable : " .. tostring(err))
	else
		for ip in data:gmatch("%S+") do
			table.insert(self.ips, ip)
		end
	end

	-- Load optional API token (from internalstore variables, same pattern as whitelist)
	local tok = get_variable("API_TOKEN", false)
	-- It falls back with the whitelist, and it has to: is_allowed_token() above treats "no token
	-- configured" as "allow", so repairing only the whitelist would turn a control plane that is
	-- merely DEAD into one that accepts any bearer from a whitelisted IP. The two reads are one
	-- fix, and they come from the one file pass above.
	if not tok and recovered then
		tok = recovered.API_TOKEN
	end
	if tok and tok ~= "" then
		self.api_token = tok
	end

	-- Read straight from disk rather than caching in a shared dict: this runs only for
	-- control-plane requests, and a per-worker cache would need cross-worker invalidation the
	-- moment POST /credential rewrites the file.
	self.instance_credential, self.instance_credential_state = read_instance_credential()
	if self.instance_credential then
		self.instance_credential_state = "enrolled"
	end
end

-- luacheck: ignore 212
function api:log_cmd(cmd, status, stdout, stderr)
	local level = NOTICE
	local prefix = "success"
	if status ~= 0 then
		level = ERR
		prefix = "error"
	end
	logger:log(level, prefix .. " while running command " .. cmd)
	logger:log(level, "stdout = " .. stdout)
	logger:log(level, "stdout = " .. stderr)
end

-- TODO : use this if we switch to OpenResty
function api:cmd(cmd)
	-- Non-blocking command
	-- luacheck: ignore 113
	local ok, stdout, stderr, reason, status = run(cmd, nil, 10000)
	self:log_cmd(cmd, status, stdout, stderr)
	-- Timeout
	if ok == nil then
		return nil, reason
	end
	-- Other cases : exit 0, exit !0 and killed by signal
	return status == 0, reason, status
end

-- luacheck: ignore 212
function api:response(http_status, api_status, msg)
	local resp = {}
	resp["status"] = api_status
	resp["msg"] = msg
	return http_status, resp
end

api.global.GET["^/ping$"] = function(self)
	return self:response(HTTP_OK, "success", "pong")
end

api.global.GET["^/health$"] = function(self)
	local function waiting(state)
		local status, body = self:response(HTTP_OK, "success", state)
		-- An IP-only caller can read the state but must not be able to track restarts.
		if self.instance_credential or self.api_token then
			-- Workers share this key across reloads. Only return the stored winner, never a
			-- per-request value when the zone is full or another worker won the race.
			local dict = shared.internalstore
			body.boot = dict:get("health_boot")
			if not body.boot then
				local bytes = require("resty.random").bytes(16, true)
				if bytes then
					dict:safe_add("health_boot", ngx.encode_base64(bytes))
					body.boot = dict:get("health_boot")
				end
			end
		end
		return status, body
	end

	-- Loading state must have priority (startup-like behavior)
	local data, err = get_variable("IS_LOADING", false)
	if not data then
		-- "loading" is a claim that the instance serves nothing yet, and the scheduler acts on it (it pushes the
		-- configuration again). The control plane does NOT use it to decide whether to push without a recovery copy: the
		-- worker decides that from its own disk alone and never asks the instance. An unreadable datastore proves nothing
		-- of the kind, so it gets its own answer: still 200, the instance is reachable, and the scheduler leaves it alone.
		logger:log(ERR, "can't get IS_LOADING variable : " .. err)
		return self:response(HTTP_OK, "success", "unreadable")
	end
	if data == "yes" then
		return waiting("loading")
	end

	-- Check if reload indicator file exists
	local f = open("/var/tmp/bunkerweb/reloading", "r")
	if f then
		f:close()
		return self:response(HTTP_OK, "success", "reloading")
	end

	-- A restart that kept its configuration is serving it, and still enforcing every plugin --
	-- `is_loading` is what gates those, and it is deliberately not set here. It does still want a
	-- fresh configuration from the scheduler, which is what this state asks for. Reported after
	-- `reloading` so a push already landing does not earn a second one.
	f = open(NEEDS_CONFIG_PATH, "r")
	if f then
		f:close()
		return waiting("needs_config")
	end

	return self:response(HTTP_OK, "success", "ok")
end

-- Runs the ModSecurity audit preflight (utils/modsecurity_audit.py) against a variables.env: it
-- refuses an invalid Concurrent audit configuration and creates the missing storage directory as
-- this user, which is the user the nginx workers run as. Only valid when the script prints exactly
-- its success line: an empty read or a traceback must never read as "go ahead".
-- Only called with VARIABLES_PATH or the staging path built from a fixed destination.
local function check_audit_storage(variables_path, seconds)
	-- A native package may have no `python3`, and an upgraded host still runs the nginx.conf of its old version:
	-- the interpreter is looked up like bwcli does, without anything from the loaded configuration.
	local result, timed_out = run_bounded(
		"bash -c '. /usr/share/bunkerweb/helpers/utils.sh && "
			.. 'exec "$(get_python_bin)" /usr/share/bunkerweb/utils/modsecurity_audit.py "$1"'
			.. "' bash '"
			.. variables_path
			.. "' 2>&1",
		seconds
	)
	if not result then
		return false, "cannot run ModSecurity audit preflight"
	end
	if timed_out then
		return false, result, true
	end
	return result == "ModSecurity audit preflight successful\n", result
end

-- The body returns the response triple instead of sending it, so the wrapper below has ONE place
-- to release the swap lock whichever way the reload ends (dev 32a2985ab's `reload_locked` split,
-- on this tree's primitive). A fourth value, the reload's generation token, is returned once nginx
-- was signalled: it names the generation GET /reload/generation can be asked about afterwards.
--
-- ONE deadline governs the request: `started + RELOAD_ANSWER_BUDGET`. The preflight may use what is left of it
-- minus RELOAD_CONFIRM_RESERVE, and a preflight that does not finish in that time is killed and answers 503
-- ("reload not attempted"): nothing was signalled, the instance still runs its old generation, and the caller
-- treats the answer as "busy" (no verdict, retry) instead of restoring a snapshot over it.
-- `ApiCaller` sends it again at once only when the reason names the swap lock wait: a preflight that had the whole
-- budget to itself would run out of it again, so that refusal is answered to the caller after one try.
local function reload_locked(test_arg, started, answer_budget)
	answer_budget = answer_budget or RELOAD_ANSWER_BUDGET
	local function preflight_seconds()
		if not started then
			return nil
		end
		ngx.update_time()
		return started + answer_budget - RELOAD_CONFIRM_RESERVE - ngx.now()
	end
	local after_wait = started and ngx.now() - started >= 1 and " after the swap lock wait" or ""
	local function not_attempted(reason)
		logger:log(ERR, "reload not attempted : " .. reason)
		return HTTP_SERVICE_UNAVAILABLE, "error", "reload not attempted: " .. reason
	end

	local seconds = preflight_seconds()
	if seconds and seconds < 1 then
		return not_attempted("the swap lock wait left no time for the preflight (" .. answer_budget .. "s budget)")
	end
	-- Every command before the signal has to be bounded. Without `timeout` none can be, and running them anyway
	-- is what the deadline exists to prevent: answer that nothing was attempted instead.
	if seconds and not have_timeout() then
		return not_attempted("the `timeout` command is not installed, so the preflight cannot be bounded")
	end
	local valid, validation_error, audit_timed_out = check_audit_storage(VARIABLES_PATH, seconds)
	if audit_timed_out then
		return not_attempted(
			"the ModSecurity audit preflight did not finish inside the " .. answer_budget .. "s budget" .. after_wait
		)
	end
	if not valid then
		return HTTP_INTERNAL_SERVER_ERROR, "error", validation_error
	end
	if test_arg ~= "no" then
		-- Check Nginx configuration
		logger:log(NOTICE, "Checking Nginx configuration")
		seconds = preflight_seconds()
		if seconds and seconds < 1 then
			return not_attempted(
				"the ModSecurity audit preflight left no time for nginx -t ("
					.. answer_budget
					.. "s budget)"
					.. after_wait
			)
		end
		local ok, result, test_timed_out = test_nginx_conf(seconds)
		if test_timed_out then
			return not_attempted("nginx -t did not finish inside the " .. answer_budget .. "s budget" .. after_wait)
		end
		if not ok then
			return HTTP_INTERNAL_SERVER_ERROR, "error", "config check failed: " .. result
		end
		logger:log(NOTICE, "Nginx configuration is valid")
	end

	-- Init captures this token before the new workers fork; old workers cannot confirm it.
	local token = new_swap_token()
	local file, ferr = open("/var/tmp/bunkerweb/reloading", "w")
	if not file then
		return HTTP_INTERNAL_SERVER_ERROR, "error", "reload failed: can't create reload marker: " .. tostring(ferr)
	end
	local written, write_err = file:write(token)
	local closed, close_err = file:close()
	if not written or not closed then
		clear_reload_marker(token)
		return HTTP_INTERNAL_SERVER_ERROR,
			"error",
			"reload failed: can't write reload marker: " .. tostring(write_err or close_err)
	end

	-- Before the signal: the cycle it starts must find the ticket, and is recognised by beginning after it.
	keep_reload_ticket(token)

	-- Read before the signal: afterwards the record names the new generation.
	local serving = shared.internalstore:get("serving_generation")
	local previous = type(serving) == "string" and serving:match("^(%d+)\t") or nil

	-- Reload Nginx
	logger:log(NOTICE, "Reloading Nginx")
	-- Send HUP signal to master process
	local ok, err = kill(get_master_pid(), "HUP")
	if not ok then
		-- FreeBSD package mode runs nginx master as root; fallback to sudo-managed rc reload.
		-- Under the same deadline as the rest of the request: the command is killed when it overruns, and what
		-- it is given never exceeds what is left of the answer budget.
		local signalled, signal_timed_out = false, false
		if err == "Operation not permitted" then
			local limit = SIGNAL_FALLBACK_LIMIT
			if started then
				ngx.update_time()
				limit = math.min(limit, started + answer_budget - ngx.now() - PREFLIGHT_KILL_GRACE)
			end
			if limit < 1 then
				signal_timed_out = true
			else
				local _, killed, status =
					run_bounded("sudo -n /usr/sbin/service bunkerweb reload >/dev/null 2>&1", limit)
				signalled, signal_timed_out = status == 0, killed
			end
		end
		if not signalled then
			clear_reload_marker(token)
			if signal_timed_out then
				return HTTP_INTERNAL_SERVER_ERROR,
					"error",
					"reload failed: the service reload did not finish inside the " .. answer_budget .. "s budget"
			end
			return HTTP_INTERNAL_SERVER_ERROR, "error", "err = " .. tostring(err)
		end
	end

	-- The signal landing says nothing about the reload succeeding : see confirm_reload().
	local reloaded, detail = confirm_reload(token, started, answer_budget, previous)
	if not reloaded then
		clear_reload_marker(token)
		logger:log(ERR, "Nginx reload was not confirmed : " .. detail)
		return HTTP_INTERNAL_SERVER_ERROR, "error", "reload failed: " .. detail, token
	end
	logger:log(NOTICE, "Nginx reloaded (" .. detail .. ")")

	return HTTP_OK, "success", "reload successful", token
end

-- The answer budget a caller's `?read_timeout=` declares: its value minus RELOAD_RESPONSE_MARGIN. `raw` is what
-- ngx.req.get_uri_args() gave (a string, or a table when the argument is repeated): only a plain decimal integer
-- inside [RELOAD_READ_TIMEOUT_MIN, RELOAD_READ_TIMEOUT_MAX] counts, anything else is the default budget.
local function declared_answer_budget(raw)
	local declared = type(raw) == "string" and raw:match("^%d+$") and tonumber(raw)
	if declared and declared >= RELOAD_READ_TIMEOUT_MIN and declared <= RELOAD_READ_TIMEOUT_MAX then
		return declared - RELOAD_RESPONSE_MARGIN, declared
	end
	return RELOAD_ANSWER_BUDGET, nil
end

api.global.POST["^/reload"] = function(self)
	-- Get test argument
	local args = ngx.req.get_uri_args()
	local test_arg = args.test or "yes"
	local answer_budget, declared = declared_answer_budget(args.read_timeout)
	if declared then
		logger:log(NOTICE, "reload answer budget " .. answer_budget .. "s (caller read timeout " .. declared .. "s)")
	end

	-- Never reload on top of a half-replaced configuration. A push writes the tree file by file,
	-- so a reload that overlaps it either fails its own `nginx -t` or, worse, succeeds and runs
	-- init_by_lua against a truncated variables.env : the plugins then keep whatever rules they
	-- could build from that partial read until something reloads them again, which is how a
	-- service kept serving traffic with its rate limit silently absent.
	--
	-- TAKE the key, do not merely wait for it to look free. Waiting and then proceeding unlocked
	-- was survivable only while a second push BARGED IN with `set` and kept the key continuously
	-- present; now that a push queues on the same key at the same cadence, a reload that polls a
	-- just-released key first would proceed while the queued push acquires it and starts renaming
	-- underneath -- the exact overlap this wait exists to prevent, on a systematic schedule.
	-- Waiting is still deliberate: answering 503 immediately would make the caller treat the push
	-- as failed and roll it back.
	-- Asked before the lock queue to answer at once, and again under the lock, where a publication claims.
	local publication = publication_token(args)
	local function push_running()
		logger:log(NOTICE, "a configuration push is running, refusing to reload")
		return self:response(HTTP_SERVICE_UNAVAILABLE, "error", PUBLICATION_BUSY)
	end
	if held_by_another(publication) then
		return push_running()
	end
	-- Before the lock queue, so the confirmation wait can be capped by what the whole request may spend.
	local started = ngx.now()
	local token, lock_err, add_err = take_swap_lock(SWAP_WAIT_TIMEOUT)
	if not token then
		-- DEV-2b5 residual 10. A full zone is not a busy instance: say so, at ERR, with the reason
		-- the dict gave. The status stays 503 -- `ApiCaller`'s busy retry keys on the status, and
		-- retrying is right either way -- but the operator gets the zone, not a phantom swap.
		if lock_err == "memory" then
			logger:log(ERR, "the internalstore zone cannot hold the swap lock (" .. tostring(add_err) .. ")")
			return self:response(HTTP_SERVICE_UNAVAILABLE, "error", "cannot take the swap lock: " .. tostring(add_err))
		end
		logger:log(
			ERR,
			"a configuration swap is still in progress after " .. SWAP_WAIT_TIMEOUT .. "s, refusing to reload"
		)
		return self:response(HTTP_SERVICE_UNAVAILABLE, "error", "a configuration swap is still in progress")
	end

	if held_by_another(publication) then
		release_swap_lock(token)
		return push_running()
	end

	-- Under the lock no push is running, so a backup still named unfinished is a swap that was cut short. A new push to
	-- that destination repairs it.
	if half_swapped() then
		release_publication(publication)
		release_swap_lock(token)
		logger:log(ERR, "reload not attempted : a configuration push never finished, push the configuration again")
		return self:response(
			HTTP_SERVICE_UNAVAILABLE,
			"error",
			"reload not attempted: a configuration push never finished, push the configuration again"
		)
	end

	-- A push that changed settings only may be taken by the running workers. Anything short of every worker
	-- confirming it falls through to the reload below, in this same request. Loaded here and under pcall: whatever
	-- happens to it, a reload still works.
	local loaded, hotapply = pcall(require, "bunkerweb.hotapply")
	local reload_reason, committed
	if loaded and args.hot == "yes" then
		local ran, applied, reason, done = pcall(hotapply.apply, VARIABLES_PATH)
		if ran and applied then
			release_publication(publication)
			release_swap_lock(token)
			return self:response(HTTP_OK, "success", "settings applied without a reload")
		end
		reload_reason = tostring(ran and reason or applied)
		committed = ran and done
		logger:log(NOTICE, "reloading, settings not applied without it : " .. reload_reason)
	end

	-- pcall so an error inside the section still releases the key: leaving it held costs every
	-- later push and reload until the TTL expires, which is now 15 minutes.
	local snapshot_ran, confirmed = false, nil
	if loaded then
		snapshot_ran, confirmed = pcall(hotapply.snapshot, args.hot == "yes")
	end
	local ran, status, level, message, generation = pcall(reload_locked, test_arg, started, answer_budget)
	if snapshot_ran and ran and status == HTTP_OK then
		pcall(confirmed)
	end
	-- The publication's reload has answered, whatever it said. A put-back that follows claims again.
	release_publication(publication)
	release_swap_lock(token)
	if not ran then
		logger:log(ERR, "the reload raised: " .. tostring(status))
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "reload failed: " .. tostring(status))
	end
	-- Workers already run the new settings: "not attempted" would have the publisher put the old files back without a
	-- reload. It reads this prefix as unconfirmed (reload_outcome.py) and puts them back with one.
	if committed and status == HTTP_SERVICE_UNAVAILABLE then
		status = HTTP_INTERNAL_SERVER_ERROR
		message = "reload failed: timed out waiting for new workers to take the settings applied without a reload, and "
			.. message
	end
	local http_status, resp = self:response(status, level, message)
	-- Named so a caller whose confirmation timed out can ask whether THIS generation became ready afterwards.
	resp["generation"] = generation
	resp["reload_reason"] = reload_reason and reload_reason:sub(1, 200)
	return http_status, resp
end

-- A publication that ends without a reload (a failed push, a put-back, an unreached instance) says so here.
api.global.POST["^/publication/release$"] = function(self)
	release_publication(publication_token(ngx.req.get_uri_args()))
	return self:response(HTTP_OK, "success", "released")
end

-- Whether the generation a reload answered with has published readiness. The workers of a generation that was
-- accepted but slow to initialise publish `misc_ready_<token>` when they are done, after the reload already
-- answered; this is the one place that reads it back. "pending" covers a generation nginx never accepted, one
-- whose init aborted and one still starting: the caller tells them apart by waiting, not by this answer.
api.global.GET["^/reload/generation$"] = function(self)
	local token = ngx.req.get_uri_args().token
	if type(token) ~= "string" or token == "" or #token > 128 or not token:match("^[%w:._-]+$") then
		return self:response(HTTP_BAD_REQUEST, "error", "missing or invalid generation token")
	end
	-- Two facts, both read from the shared dict so every worker answers alike, a draining one included, and both kept
	-- under names the `^misc_` wipe of init-lua.conf does not match (a failed init cannot lose them):
	-- `serving_generation` = "<seq>\t<token>": the generation whose workers claimed the serving place
	--   (init-worker-lua.conf); claims only ever move to a higher <seq>, the counter init-lua.conf mints once per init;
	-- `serving_ready_<seq>`: that generation's own workers published readiness.
	-- "ready" needs both, so an old token cannot be vouched for once a newer generation serves, a late worker of an
	-- older generation cannot take the place back, and a generation that never forked workers can neither take it
	-- nor lose it.
	local record = shared.internalstore:get("serving_generation")
	local seq, serving_token
	if type(record) == "string" then
		seq, serving_token = record:match("^(%d+)\t(.*)$")
	end
	if seq and serving_token == token and shared.internalstore:get("serving_ready_" .. seq) == "ok" then
		return self:response(HTTP_OK, "success", "ready")
	end
	return self:response(HTTP_OK, "success", "pending")
end

api.global.POST["^/stop$"] = function(self)
	-- Send QUIT signal to master process
	local ok, err = kill(get_master_pid(), "QUIT")
	if not ok then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "err = " .. err)
	end
	return self:response(HTTP_OK, "success", "stop successful")
end

-- Whether this push is the scheduler on this host sending back its own copy of the destination. The rule lives in
-- pushswap.is_local_self_push; the inputs are read here. The caller wraps this in pcall: a verdict that cannot be
-- read is a refusal.
local function is_local_self_push(ctx)
	if ctx.bw.uri ~= "/custom_configs" then
		return false
	end
	return pushswap.is_local_self_push(
		ctx.bw.uri,
		utils.get_integration(ctx),
		file_exists(pushswap.SCHEDULER_MARKER),
		ngx.var.realip_remote_addr
	)
end

api.global.POST["^/confs$"] = function(self)
	-- The upload runs BEFORE the swap lock is taken, so the archive name is the one thing here
	-- that concurrency reaches. Built from the URI alone it is shared by every push to that URI,
	-- and two of them then write into one file: the scheduler retries a push while the first
	-- attempt may still be uploading, and a second scheduler or the UI reaches the same instance
	-- on its own. Worker pid plus connection number is unique for as long as the file exists.
	-- (Staging and backup are created under the lock below, so they keep their fixed names.)
	local tmp = "/var/tmp/bunkerweb/api_"
		.. self.ctx.bw.uri:sub(2)
		.. "."
		.. tostring(ngx.worker.pid())
		.. "."
		.. tostring(ngx.var.connection)
		.. ".tar.gz"
	local destination = "/usr/share/bunkerweb/" .. self.ctx.bw.uri:sub(2)
	if self.ctx.bw.uri == "/confs" then
		destination = "/etc/nginx"
	elseif self.ctx.bw.uri == "/data" then
		destination = "/data"
	elseif self.ctx.bw.uri == "/cache" then
		destination = "/var/cache/bunkerweb"
	elseif self.ctx.bw.uri == "/custom_configs" then
		destination = "/etc/bunkerweb/configs"
	elseif self.ctx.bw.uri == "/plugins" then
		destination = "/etc/bunkerweb/plugins"
	elseif self.ctx.bw.uri == "/pro_plugins" then
		destination = "/etc/bunkerweb/pro/plugins"
	end
	local form, err = upload:new(4096)
	if not form then
		return self:response(HTTP_BAD_REQUEST, "error", err)
	end
	form:set_timeout(1000)
	local file, err = open(tmp, "w+")
	if not file then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", err)
	end
	while true do
		-- luacheck: ignore 421
		local typ, res, err = form:read()
		if not typ then
			-- A body that stops mid-upload leaves a partial archive under a name only this
			-- request uses, so nothing later truncates or reuses it: it has to go now, or every
			-- aborted push adds one file to the directory NGINX also writes its client bodies to.
			file:close()
			remove(tmp)
			return self:response(HTTP_BAD_REQUEST, "error", err)
		end
		if typ == "eof" then
			break
		end
		if typ == "body" then
			file:write(res)
		end
	end
	file:flush()
	file:close()
	-- Staging lives INSIDE the destination, and that is load-bearing rather than tidy : every entry
	-- leaves it via rename(2), and rename(2) across filesystems fails with EXDEV. /var/tmp and the
	-- destination are routinely different mounts, so staging outside would send every single rename
	-- down the copy fallback -- the swap would stop being atomic while looking exactly the same.
	-- Do NOT "align" this with the /var/tmp convention used elsewhere in this file.
	local staging = destination .. "/" .. pushswap.RESERVED_PREFIX .. "staging"
	-- The backup is a copy, never a rename, so it has no such constraint and stays out of the tree.
	local backup = "/var/tmp/bunkerweb/backup_" .. self.ctx.bw.uri:sub(2)

	-- Hold the swap lock across everything destructive -- backup, extract, swap AND any restore.
	-- The upload above never touches the destination. Releasing between a failed swap and the
	-- restore would open a reload window onto a half-undone tree. The TTL is the backstop for a
	-- worker that dies mid-swap : without it a lost unlock would block every reload for good.
	local token, lock_err, add_err = take_swap_lock(PUSH_LOCK_WAIT)
	if not token then
		remove(tmp)
		-- DEV-2b5 residual 10, same distinction as POST /reload above.
		if lock_err == "memory" then
			logger:log(ERR, "the internalstore zone cannot hold the swap lock (" .. tostring(add_err) .. ")")
			return self:response(HTTP_SERVICE_UNAVAILABLE, "error", "cannot take the swap lock: " .. tostring(add_err))
		end
		logger:log(ERR, "another configuration swap is in progress, refusing to push to " .. destination)
		return self:response(HTTP_SERVICE_UNAVAILABLE, "error", "another configuration swap is in progress")
	end

	-- Claimed before anything on disk changes, and under the lock, where POST /reload looks.
	claim_publication(publication_token(ngx.req.get_uri_args()))

	-- The pre-swap backup carries this name from just before the swap until the tree is whole again. Finding it here
	-- means an earlier push never got that far (NGINX worker killed mid-swap): the live tree may be half applied, so
	-- that backup, not a copy of the tree, is this push's recovery point.
	local unfinished = backup .. ".unfinished"
	local inherited = execute("test -e " .. unfinished) == 0
	-- Renamed away before it is removed: a removal cut short must not leave a partial tree under the recovery name.
	local function discard_recovery_point()
		pushswap.remove_tree(backup)
		if execute("mv " .. unfinished .. " " .. backup) ~= 0 then
			logger:log(ERR, "can't retire the pre-swap backup " .. unfinished)
		end
		pushswap.remove_tree(backup)
	end

	local function fail(message, keep_backup)
		pushswap.remove_tree(staging)
		if not keep_backup then
			pushswap.remove_tree(backup)
		end
		remove(tmp)
		release_swap_lock(token)
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", message)
	end

	-- Backup BEFORE extracting : staging now lives inside the destination, so backing up after it
	-- exists would copy the incoming tree into the backup as well -- doubling the copy and making
	-- the "pre-swap state" contain the post-swap payload.
	--
	-- The backup is the only complete pre-swap tree, and after an incomplete rollback it is the
	-- only recovery there is, so a push that cannot establish its recovery point must not proceed
	-- to the destructive part. Refusing to start beats failing halfway through a config swap.
	-- (dev suppresses both the reason and the failure here with `2>/dev/null; true`.)
	-- What an earlier push left may hold read-only directories, which the `rm -rf` of the
	-- two commands below cannot empty.
	-- The upload of a worker killed mid-request is never removed by that request, and it can hold private keys. An hour
	-- without a write is far beyond any request still using it.
	execute("find /var/tmp/bunkerweb/ -maxdepth 1 -name 'api_*.tar.gz' -mmin +60 -exec rm -f {} +")
	pushswap.remove_tree(staging)
	if inherited then
		logger:log(
			ERR,
			"an earlier push to "
				.. destination
				.. " never finished : its pre-swap backup "
				.. unfinished
				.. " stays until a push succeeds"
		)
	else
		pushswap.remove_tree(backup)
		if
			execute(
				"rm -rf "
					.. backup
					.. " && mkdir -p "
					.. backup
					.. " && cp -R "
					.. destination
					.. "/. "
					.. backup
					.. "/"
			) ~= 0
		then
			return fail("cannot create the pre-swap backup, refusing to push")
		end
	end

	-- Extract next : it validates the archive before any consumer-visible entry is touched.
	if
		execute("rm -rf " .. staging .. " && mkdir -p " .. staging .. " && tar xzf " .. tmp .. " -C " .. staging) ~= 0
	then
		return fail("cannot extract archive")
	end

	-- The staged variables.env is what the NEXT reload will run on: judge it before it replaces the live
	-- one, so a push naming an unusable audit storage is refused and the running configuration stays.
	if destination == "/etc/nginx" then
		local ran_check, audit_valid, audit_error = pcall(check_audit_storage, staging .. "/variables.env")
		if not ran_check or not audit_valid then
			return fail(ran_check and audit_error or tostring(audit_valid))
		end
	end

	-- pcall so an error inside the swap still reaches `fail()`, which releases the key: with a
	-- 15-minute TTL, leaking it would answer 503 to every push and reload on this instance for the
	-- rest of that window.
	-- Only the local scheduler's own push of unchanged custom configs may leave an entry in place; any doubt or error
	-- reading the verdict swaps every entry as before.
	local read_verdict, local_push = pcall(is_local_self_push, self.ctx)
	-- Private from here: it holds the whole destination, keys included, and a kill leaves it on disk.
	if not inherited and execute("chmod 700 " .. backup .. " && mv " .. backup .. " " .. unfinished) ~= 0 then
		return fail("cannot create the pre-swap backup, refusing to push")
	end
	local ran, swapped, swap_err, rollback_incomplete =
		pcall(pushswap.swap, destination, staging, { skip_unchanged = read_verdict and local_push == true })
	if not ran then
		-- A raise says nothing about how far the swap went: put the tree back like after an incomplete rollback.
		swapped, swap_err, rollback_incomplete = false, "the swap raised: " .. tostring(swapped), true
	end
	if not swapped then
		if not rollback_incomplete then
			-- The ordered undo put the tree back to its pre-swap state. Restoring on top of that
			-- could only make it worse, so the backup goes unused. An inherited one stays: the pre-swap state
			-- of this push is the half-applied tree.
			if not inherited then
				discard_recovery_point()
			end
			return fail("cannot swap configuration : " .. tostring(swap_err))
		end
		-- Last resort. Clear before replacing : the restore is a `cp -R`, which merges into an
		-- existing directory rather than replacing it, and the destination is now a mix of old and
		-- new entries. Merging over that would leave a directory holding the new files PLUS every
		-- old file the new version deleted -- worse than either state alone.
		-- pushswap.clear() deletes the non-reserved entries by name; it is used instead of
		-- `rm -rf <destination>/*` so that keeping the parked originals in .bw-trash does not
		-- depend on the unstated fact that a shell glob skips dotfiles.
		-- DEV-2b5 residual 8. pcall, for the same reason `pushswap.swap` above is wrapped: this is
		-- the one post-lock call into that module that was bare, and it runs on the recovery path,
		-- where the tree is already half applied. A raise here -- a concatenation against a
		-- nil, anything in its directory listing -- would unwind past `fail()` and leak the key,
		-- and every push and reload on this instance would then answer 503 for the rest of the 900 s TTL, on top of a
		-- configuration that is neither old nor new.
		local ran_clear, cleared, clear_err = pcall(pushswap.clear, destination)
		if not ran_clear then
			-- pcall's second return is the error; `clear_err` never got one.
			cleared, clear_err = false, "the clear raised: " .. tostring(cleared)
		end
		local restored = cleared and execute("cp -R " .. unfinished .. "/. " .. destination .. "/") == 0
		if not restored then
			-- The backup is now the only complete pre-swap tree, so it moves to a name the next push does not start by
			-- removing. Two per destination bound the disk use: the first, because the pushes after it back up a tree that
			-- is already half applied, and the latest.
			-- shortcut: a `.first` nobody removed after an old incident still holds that slot; track incidents apart if
			-- operators leave them there.
			local kept = backup .. ".first"
			if execute("test -e " .. kept) == 0 then
				kept = backup .. ".last"
				if execute("test -e " .. kept) == 0 then
					logger:log(ERR, "replacing the kept pre-swap backup " .. kept)
					pushswap.remove_tree(kept)
				end
			end
			-- It holds the whole destination, private keys included, and now outlives the push.
			local note = ", pre-swap backup kept at " .. kept
			if execute("test ! -e " .. kept .. " && mv " .. unfinished .. " " .. kept) ~= 0 then
				note = ", pre-swap backup kept at " .. unfinished .. " until a push succeeds"
			end
			logger:log(
				ERR,
				"restore from backup FAILED after an incomplete rollback at "
					.. destination
					.. " : "
					.. tostring(clear_err or "copy failed")
					-- NOT ".bw-trash": an incomplete rollback renames the whole trash aside to
					-- .bw-rescue.<epoch> (pushswap row 19) and names that path in its own error,
					-- per entry, including the degraded case where the rename itself failed. This
					-- line used to send the operator to a directory that no longer exists.
					.. " -- where the originals were kept is in the swap error: "
					.. tostring(swap_err)
					.. note
			)
			return fail(
				"swap failed and the restore failed too : "
					.. tostring(swap_err)
					.. " (restore: "
					.. tostring(clear_err or "copy failed")
					.. ")"
					.. note,
				true
			)
		end
		logger:log(
			ERR,
			"swap rolled back incompletely at " .. destination .. ", restored from backup : " .. tostring(swap_err)
		)
		discard_recovery_point()
		return fail("cannot swap configuration, restored from backup : " .. tostring(swap_err))
	end

	discard_recovery_point()
	remove(tmp)

	-- DEV-2b5 residual 2. Reap the rescue directories a stuck rollback left behind, and ONLY here:
	-- on every failure path a rescue may be the tree's only copy of an entry, and the push that just
	-- failed is the one that may have created it. A success is the one moment the destination is
	-- known good.
	--
	-- UNDER THE LOCK, and that is not tidiness. The next push opens with
	-- `cp -R <destination>/. <backup>/`, which descends into every `.bw-rescue.*`; a reaper running
	-- after the release deletes a directory that copy is walking, `cp` exits non-zero on the vanished
	-- entry, and the backup guard above turns that into "cannot create the pre-swap backup, refusing
	-- to push" -- a 500 that `push-configs.py` reads as a failed push and answers with a failover
	-- restore over a fleet that is fine. The added lock time is one directory listing, next to the
	-- `rm -rf` of the whole backup two lines up.
	--
	-- pcall because housekeeping must not turn a push that landed into a 500, and -- here, before
	-- the release -- because a raise would otherwise leak the key: the failure mode residual 8 is
	-- about.
	local swept, reaped = pcall(pushswap.reap_rescues, destination)
	if not swept then
		logger:log(ERR, "the rescue sweep raised: " .. tostring(reaped))
	elseif reaped > 0 then
		-- A rescue can be the only surviving copy of an entry, so its removal is not silent.
		logger:log(
			NOTICE,
			"removed "
				.. reaped
				.. " rescue directories older than "
				.. pushswap.RESCUE_MAX_AGE
				.. "s from "
				.. destination
		)
	end

	release_swap_lock(token)

	-- The configuration tree itself has landed, so a restart that was waiting for one is served.
	-- Only /confs clears it: /cache, /data, /plugins and friends reuse this handler but carry
	-- something else, and clearing on those would stop the scheduler re-pushing the configuration
	-- this instance is actually missing.
	if self.ctx.bw.uri == "/confs" then
		-- Check the result: a marker this user cannot unlink stays for good. A
		-- silent failure here means the instance keeps asking for a configuration it already has,
		-- and the scheduler keeps pushing the whole fleet, forever.
		local ok, err = remove(NEEDS_CONFIG_PATH)
		if not ok and err and not err:find("No such file") then
			logger:log(ERR, "can't remove " .. NEEDS_CONFIG_PATH .. " : " .. err)
		end
	end

	return self:response(HTTP_OK, "success", "saved data at " .. destination)
end

api.global.POST["^/data$"] = api.global.POST["^/confs$"]

api.global.POST["^/cache$"] = api.global.POST["^/confs$"]

api.global.POST["^/custom_configs$"] = api.global.POST["^/confs$"]

api.global.POST["^/plugins$"] = api.global.POST["^/confs$"]

api.global.POST["^/pro_plugins$"] = api.global.POST["^/confs$"]

-- Second phase of a credential rotation. The control plane mints the new credential, hands it over
-- here authenticated with the OLD one, and only writes it to its own database once this answered
-- 200 -- so a failure leaves both sides on the old credential rather than locking the instance out.
-- Reached through the same dispatcher as every other route, hence behind the same IP whitelist and
-- the same token check.
api.global.POST["^/credential$"] = function(self)
	read_body()
	local data = get_body_data()
	if not data then
		local data_file = get_body_file()
		if data_file then
			local file, err = open(data_file)
			if not file then
				return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", err)
			end
			data = file:read("*a")
			file:close()
		end
	end
	if not data then
		return self:response(HTTP_BAD_REQUEST, "error", "missing body")
	end

	local ok, payload = pcall(decode, data)
	if not ok then
		return self:response(HTTP_BAD_REQUEST, "error", "can't decode JSON : " .. tostring(payload))
	end
	if type(payload) ~= "table" or type(payload.credential) ~= "string" or payload.credential == "" then
		return self:response(HTTP_BAD_REQUEST, "error", "missing credential")
	end

	local err = write_instance_credential(payload.credential)
	if err then
		logger:log(ERR, "could not store the rotated credential : " .. err)
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "could not store the credential")
	end

	logger:log(NOTICE, "stored a rotated instance credential")
	return self:response(HTTP_OK, "success", "credential updated")
end

api.global.POST["^/unban$"] = function(self)
	read_body()
	local data = get_body_data()
	if not data then
		local data_file = get_body_file()
		if data_file then
			local file, err = open(data_file)
			if not file then
				return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", err)
			end
			data = file:read("*a")
			file:close()
		end
	end
	local ok, ip = pcall(decode, data)
	if not ok then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "can't decode JSON : " .. ip)
	end

	-- Validate the address and keep its canonical spelling: one address is one ban
	local canonical_ip = type(ip) == "table" and normalize_ip(ip["ip"])
	if not canonical_ip then
		return self:response(HTTP_BAD_REQUEST, "error", "invalid IP address")
	end
	ip["ip"] = canonical_ip

	local ban_scope = ip["ban_scope"] or "global"
	local service = ip["service"]
	local not_after
	if self.ctx.bw.remote_addr == "unix:" and ip["not_after"] ~= nil then
		not_after = ip["not_after"]
		if type(not_after) ~= "number" or not_after <= 0 or not_after ~= not_after or not_after == math.huge then
			return self:response(HTTP_BAD_REQUEST, "error", "not_after must be a finite positive number")
		end
	end
	local response_msg = "ip " .. ip["ip"] .. " unbanned"

	-- Validate ban scope
	if ban_scope ~= "global" and ban_scope ~= "service" then
		logger:log(ERR, "Invalid ban scope: " .. ban_scope .. ", defaulting to global")
		ban_scope = "global"
	end

	-- For service-specific unbans, validate the service
	if ban_scope == "service" then
		if not service or RESERVED_SERVICE_NAMES[service] then
			logger:log(ERR, "Invalid service name for service-specific unban, defaulting to global unban")
			ban_scope = "global"
			service = nil
		else
			response_msg = response_msg .. " for service " .. service
		end
	end

	-- A CrowdSec lease is removed through its lease_id, one key and only while it is still that
	-- lease: the generic unban below would also take the manual service bans of the IP.
	if ip["lease_id"] ~= nil then
		local lease_id = ip["lease_id"]
		if type(lease_id) ~= "string" or lease_id == "" then
			return self:response(HTTP_BAD_REQUEST, "error", "invalid lease_id")
		end
		local result, lease_err = utils.remove_lease(ip["ip"], ban_scope, service, lease_id, not_after)
		if not result then
			return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "failed to remove lease: " .. tostring(lease_err))
		end
		-- result is removed, absent or changed: the caller decides what each means for its flow
		local lease_status, lease_response = self:response(HTTP_OK, "success", "lease " .. result)
		lease_response.result = result
		return lease_status, lease_response
	end

	-- Use utils.remove_ban to remove the ban(s)
	local ok, err = utils.remove_ban(ip["ip"], service, ban_scope, not_after)
	if not ok then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "failed to remove ban: " .. err)
	end

	return self:response(HTTP_OK, "success", response_msg)
end

api.global.POST["^/ban$"] = function(self)
	read_body()
	local data = get_body_data()
	if not data then
		local data_file = get_body_file()
		if data_file then
			local file, err = open(data_file)
			if not file then
				return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", err)
			end
			data = file:read("*a")
			file:close()
		end
	end
	local ok, ip = pcall(decode, data)
	if not ok then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "can't decode JSON : " .. ip)
	end
	if type(ip) ~= "table" then
		return self:response(HTTP_BAD_REQUEST, "error", "request body must be a JSON object")
	end
	local not_after
	if self.ctx.bw.remote_addr == "unix:" and ip["not_after"] ~= nil then
		not_after = ip["not_after"]
		if type(not_after) ~= "number" or not_after <= 0 or not_after ~= not_after or not_after == math.huge then
			return self:response(HTTP_BAD_REQUEST, "error", "not_after must be a finite positive number")
		end
	end
	local ban = {
		ip = "",
		exp = 86400,
		reason = "manual",
		service = "unknown",
		country = "local",
		ban_scope = "global", -- Default to global for consistency
		reason_data = {},
	}

	-- Copy values from request
	ban.ip = ip["ip"]
	if ip["exp"] then
		ban.exp = ip["exp"]
	end
	if ip["reason"] then
		ban.reason = ip["reason"]
	end
	if ip["service"] then
		ban.service = ip["service"]
	end
	if ip["ban_scope"] then
		ban.ban_scope = ip["ban_scope"]
	end
	if type(ip["reason_data"]) == "table" then
		ban.reason_data = ip["reason_data"]
	end

	-- Validate the address and keep its canonical spelling: one address is one ban
	ban.ip = normalize_ip(ban.ip)
	if not ban.ip then
		return self:response(HTTP_BAD_REQUEST, "error", "invalid IP address")
	end
	ip["ip"] = ban.ip

	-- Validate expiration
	if ban.exp and (type(ban.exp) ~= "number" or ban.exp < 0) then
		return self:response(HTTP_BAD_REQUEST, "error", "exp must be a non-negative number")
	end

	-- Validate ban scope
	if ban.ban_scope ~= "global" and ban.ban_scope ~= "service" then
		logger:log(ERR, "Invalid ban scope: " .. ban.ban_scope .. ", defaulting to global")
		ban.ban_scope = "global"
	end

	-- Validate service name for service-specific bans
	if ban.ban_scope == "service" then
		if not ban.service or RESERVED_SERVICE_NAMES[ban.service] then
			logger:log(ERR, "Invalid service name: " .. ban.service .. ", defaulting to global ban")
			ban.ban_scope = "global"
			ban.service = "unknown"
		end
	end

	local country, err = get_country(ban["ip"])
	if not country then
		country = "unknown"
		logger:log(ERR, "can't get country code " .. err)
	end
	ban.country = country

	-- Use utils.add_ban to ensure ban is applied to datastore and Redis
	local ok, err =
		utils.add_ban(ban.ip, ban.reason, ban.exp, ban.service, ban.country, ban.ban_scope, ban.reason_data, not_after)
	if not ok then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "failed to add ban: " .. err)
	end

	-- Create a more informative response message
	local scope_text = ban.ban_scope == "global" and "globally" or ("for service " .. ban.service)
	local duration_text = not ban["exp"] and "permanently" or ("for " .. ban["exp"] .. " seconds")
	return self:response(HTTP_OK, "success", "ip " .. ip["ip"] .. " banned " .. scope_text .. " " .. duration_text)
end

api.global.GET["^/bans$"] = function(self)
	local status, response = utils.with_ban_snapshot_lock(function()
		local snapshot_time = os.time()
		-- Every coherent read receives a new epoch. This also orders snapshots
		-- whose local Redis cache changed through expiry or lazy refresh.
		local generation_epoch, epoch_err = utils.next_ban_snapshot_epoch()
		if generation_epoch == nil then
			return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", epoch_err)
		end

		local data = {}
		for _, key in ipairs(datastore:keys()) do
			local service, ip = key:match("^bans_service_(.-)_ip_(.+)$")
			local scope = service and "service" or "global"
			ip = ip or key:match("^bans_ip_(.+)$")
			if ip then
				local result, err = datastore:get(key)
				if result then
					local ttl_ok, ttl = datastore:ttl(key)
					if not ttl_ok then
						return self:response(
							HTTP_INTERNAL_SERVER_ERROR,
							"error",
							"can't access ttl " .. key .. " : " .. ttl
						)
					end
					local decoded, ban_data = pcall(decode, result)
					if not decoded or type(ban_data) ~= "table" then
						ban_data = { reason = result, service = service or "unknown", date = 0 }
					end

					local permanent = ban_data.permanent == true
					local expires_at = 0
					if not permanent then
						expires_at = tonumber(ban_data.expires_at) or (snapshot_time + math.floor(ttl))
					end
					if permanent or (ttl > 0 and expires_at > snapshot_time) then
						table.insert(data, {
							ip = ip,
							reason = ban_data.reason,
							service = service or ban_data.service,
							date = ban_data.date,
							country = ban_data.country,
							ban_scope = scope,
							exp = permanent and 0 or math.max(math.floor(expires_at - snapshot_time), 0),
							expires_at = expires_at,
							permanent = permanent,
							reason_data = type(ban_data.reason_data) == "table" and ban_data.reason_data or {},
						})
					end
				elseif err ~= "not found" then
					return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "can't access " .. key .. " : " .. err)
				end
			end
		end
		-- Optional ?start=&length= window, modelled on /metrics/requests/query. Without it the
		-- whole set is returned, which is the pre-1.7 contract (~16 MB of JSON at 100k bans).
		-- ponytail: this bounds the RESPONSE, not the work — datastore:keys() above still
		-- materializes every key in the dict and does a get+ttl per ban, blocking, on every call.
		-- Raising that ceiling means indexing bans outside the shared dict.
		local total = #data
		local args = ngx_req.get_uri_args and ngx_req.get_uri_args() or {}
		local length = tonumber(args.length)
		if length and length >= 0 then
			local start_idx = tonumber(args.start) or 0
			if start_idx < 0 then
				start_idx = 0
			end
			-- dict key order is not stable between calls, so page over a deterministic order or a
			-- client walking the pages would see the same ban twice and miss another.
			table.sort(data, function(a, b)
				if a.ip ~= b.ip then
					return a.ip < b.ip
				end
				if a.ban_scope ~= b.ban_scope then
					return a.ban_scope < b.ban_scope
				end
				return tostring(a.service) < tostring(b.service)
			end)
			local page = {}
			for index = start_idx + 1, math.min(start_idx + length, total) do
				table.insert(page, data[index])
			end
			data = page
		end

		local snapshot_status, snapshot_response = self:response(HTTP_OK, "success", data)
		snapshot_response.generation_epoch = generation_epoch
		snapshot_response.snapshot_time = snapshot_time
		snapshot_response.total = total
		return snapshot_status, snapshot_response
	end)
	if not status then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", response)
	end
	return status, response
end

api.global.GET["^/variables$"] = function(self)
	local variables, err = internalstore:get("variables", true)
	if not variables then
		return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "can't access variables from internalstore : " .. err)
	end
	return self:response(HTTP_OK, "success", variables)
end

-- Web cache (proxy_cache) management -----------------------------------------
-- Shared on-disk cache zone for the reverseproxy plugin (keys_zone=proxycache).
local PROXY_CACHE_DIR = "/var/tmp/bunkerweb/proxy_cache"
local MAX_PROXY_CACHE_PURGE_URLS = 100
local MAX_PROXY_CACHE_URL_LENGTH = 8192
local MAX_PROXY_CACHE_KEY_TEMPLATE_LENGTH = 4096
local MAX_PROXY_CACHE_KEY_LENGTH = 16384

-- Rebuild the nginx proxy_cache key string for a URL by expanding the
-- URL-derivable nginx variables of PROXY_CACHE_KEY (default $scheme$host$request_uri).
-- Non-URL-derivable variables ($cookie_*, $http_*, ...) cannot be reproduced
-- from a URL alone, so we error out rather than purge the wrong entry.
local function reconstruct_cache_key(url, key_template)
	key_template = key_template or "$scheme$host$request_uri"
	if type(key_template) ~= "string" or #key_template == 0 then
		return nil, "invalid PROXY_CACHE_KEY template"
	end
	if #key_template > MAX_PROXY_CACHE_KEY_TEMPLATE_LENGTH then
		return nil, "PROXY_CACHE_KEY template is too long"
	end

	local scheme, authority, uri = url:match("^([Hh][Tt][Tt][Pp][Ss]?)://([^/?#]+)(.*)$")
	if not scheme then
		return nil, "invalid url: " .. tostring(url)
	end
	scheme = scheme:lower()
	authority = authority:lower()
	if authority:find("@", 1, true) or uri:find("#", 1, true) then
		return nil, "invalid url: credentials and fragments are not supported"
	end
	if uri == "" then
		uri = "/"
	elseif uri:sub(1, 1) == "?" then
		uri = "/" .. uri
	elseif uri:sub(1, 1) ~= "/" then
		return nil, "invalid url: " .. tostring(url)
	end

	local host, port = authority, nil
	if authority:sub(1, 1) == "[" then
		local bracket = authority:find("]", 2, true)
		if not bracket then
			return nil, "invalid url authority: " .. authority
		end
		host = authority:sub(1, bracket)
		local suffix = authority:sub(bracket + 1)
		if suffix ~= "" then
			port = suffix:match("^:(%d+)$")
			if not port then
				return nil, "invalid url port"
			end
		end
	else
		local name, parsed_port = authority:match("^(.-):(%d+)$")
		if name then
			host, port = name, parsed_port
		elseif authority:find(":", 1, true) then
			return nil, "invalid url authority: " .. authority
		end
	end
	if host == "" or (port and (tonumber(port) < 1 or tonumber(port) > 65535)) then
		return nil, "invalid url authority: " .. authority
	end

	local path = uri:match("^([^?]*)") or uri
	local args = uri:match("%?(.*)$") or ""
	local subst = {
		["$scheme"] = scheme,
		["$host"] = host,
		["$http_host"] = authority,
		["$request_uri"] = uri,
		["$uri"] = path,
		["$args"] = args,
		["$query_string"] = args,
	}
	local unknown
	local function substitute(open_brace, name, close_brace)
		local var = "$" .. open_brace .. name .. close_brace
		if (open_brace == "{") ~= (close_brace == "}") then
			unknown = var
			return var
		end
		local value = subst["$" .. name]
		if value == nil then
			unknown = var
			return var
		end
		return value
	end
	local key = key_template:gsub("%$({?)([%w_]+)(}?)", substitute)
	if unknown then
		return nil, "PROXY_CACHE_KEY uses non-URL-derivable variable " .. unknown
	end
	if #key > MAX_PROXY_CACHE_KEY_LENGTH then
		return nil, "reconstructed cache key is too long"
	end
	return key
end

api.global.POST["^/proxy%-cache/purge$"] = function(self)
	read_body()
	local data = get_body_data()
	if not data then
		local data_file = get_body_file()
		if data_file then
			local file, err = open(data_file)
			if not file then
				return self:response(HTTP_INTERNAL_SERVER_ERROR, "error", err)
			end
			data = file:read("*a")
			file:close()
		end
	end
	local ok, body = pcall(decode, data)
	if not ok or type(body) ~= "table" then
		return self:response(HTTP_BAD_REQUEST, "error", "can't decode JSON body")
	end

	local scope = body.scope or "url"

	-- Purge everything through ngx_cache_purge. This keeps the on-disk cache and
	-- the shared keys_zone index in sync and avoids shell-based file deletion.
	if scope == "all" then
		local res = ngx.location.capture("/_proxy-cache/purge-all", { method = ngx.HTTP_POST })
		if not res or res.status ~= HTTP_OK then
			return self:response(
				HTTP_INTERNAL_SERVER_ERROR,
				"error",
				"native cache purge failed (status " .. tostring(res and res.status or "nil") .. ")"
			)
		end
		return self:response(HTTP_OK, "success", { scope = "all", purged = true })
	end

	if scope ~= "url" then
		return self:response(HTTP_BAD_REQUEST, "error", "invalid scope (use 'all' or 'url')")
	end

	if type(body.urls) ~= "table" or #body.urls == 0 then
		return self:response(HTTP_BAD_REQUEST, "error", "scope 'url' requires a non-empty 'urls' array")
	end
	if #body.urls > MAX_PROXY_CACHE_PURGE_URLS then
		return self:response(HTTP_BAD_REQUEST, "error", "too many URLs (maximum 100)")
	end

	-- Purge each URL by its exact cache key via the native proxy_cache_purge
	-- directive in the internal /_proxy-cache/purge location (index-aware).
	local purged, not_found, errors = 0, 0, {}
	for _, item in ipairs(body.urls) do
		local url = type(item) == "table" and item.url or item
		local key_template = type(item) == "table" and item.key or nil
		if type(url) ~= "string" then
			errors[#errors + 1] = "invalid url entry"
		elseif #url > MAX_PROXY_CACHE_URL_LENGTH then
			errors[#errors + 1] = "url is too long"
		else
			local key, kerr = reconstruct_cache_key(url, key_template)
			if not key then
				errors[#errors + 1] = kerr
			else
				ngx_req.set_header("X-BW-Purge-Key", key)
				local res = ngx.location.capture("/_proxy-cache/purge")
				if res and res.status == HTTP_OK then
					purged = purged + 1
				elseif res and (res.status == HTTP_NOT_FOUND or res.status == HTTP_PRECONDITION_FAILED) then
					-- 412 is how ngx_cache_purge says "key not in cache" by default
					-- (`cache_purge_legacy_status` is on unless turned off); 404 is the same answer
					-- with it off. Accept both: purging an entry that is not cached -- which is every
					-- purge issued right after a purge-all -- is a no-op, not a failure. Counting it
					-- as an error failed the whole call with 500, which the API turned into 503 and
					-- the UI into "Error purging web cache".
					not_found = not_found + 1
				else
					errors[#errors + 1] = "purge failed for "
						.. url
						.. " (status "
						.. tostring(res and res.status or "nil")
						.. ")"
				end
			end
		end
	end

	if #errors > 0 then
		-- Also to the instance log: the caller (API -> UI) only surfaces "error", so a purge that
		-- fails on this side left nothing to debug with anywhere.
		logger:log(ERR, "proxy cache purge failed : " .. table.concat(errors, ", "))
		return self:response(
			HTTP_INTERNAL_SERVER_ERROR,
			"error",
			{ purged = purged, not_found = not_found, errors = errors }
		)
	end
	return self:response(HTTP_OK, "success", { purged = purged, not_found = not_found })
end

api.global.GET["^/proxy%-cache/status$"] = function(self)
	-- Per-instance view of the shared proxy_cache zone: is it present on disk,
	-- how many entries and how many bytes. USE_PROXY_CACHE is multisite, so
	-- "enabled" here means the zone directory exists (nginx creates it when any
	-- service enables the cache).
	local enabled, file_count, size_bytes = false, 0, 0
	local handle = io.popen(
		"if [ -d '"
			.. PROXY_CACHE_DIR
			.. "' ]; then printf 'yes %s %s' "
			.. "\"$(find '"
			.. PROXY_CACHE_DIR
			.. "' -type f 2>/dev/null | wc -l | tr -d ' ')\" "
			.. "\"$(du -sb '"
			.. PROXY_CACHE_DIR
			.. "' 2>/dev/null | cut -f1)\"; else printf 'no 0 0'; fi"
	)
	if handle then
		local out = handle:read("*a") or ""
		handle:close()
		local present, count, size = out:match("^(%S+)%s+(%S+)%s+(%S+)")
		enabled = present == "yes"
		file_count = tonumber(count) or 0
		size_bytes = tonumber(size) or 0
	end
	return self:response(HTTP_OK, "success", {
		enabled = enabled,
		path = PROXY_CACHE_DIR,
		file_count = file_count,
		size_bytes = size_bytes,
	})
end

function api:is_allowed_ip()
	-- The internal API socket is already confined to /var/run/bunkerweb and
	-- still passes the server-level Host and bearer-token checks.
	if self.ctx.bw.remote_addr == "unix:" then
		return true, "ok"
	end
	if is_ip_in_networks(self.ctx.bw.remote_addr, self.ips) then
		return true, "ok"
	end
	return false, "IP is not in API_WHITELIST_IP"
end

function api:do_api_call()
	if self.global[self.ctx.bw.request_method] ~= nil then
		for uri, api_fun in pairs(self.global[self.ctx.bw.request_method]) do
			if match(self.ctx.bw.uri, uri) then
				local status, resp = api_fun(self)
				local ret = true
				if status ~= HTTP_OK then
					ret = false
				end
				if type(resp["msg"]) == "table" then
					resp["data"] = resp["msg"]
					resp["msg"] = resp["status"]
				elseif #resp["msg"] == 0 then
					resp["msg"] = ""
				end
				return ret, resp["msg"], status, encode(resp)
			end
		end
	end
	local list, err = internalstore:get("plugins", true)
	if not list then
		local _, resp = self:response(HTTP_INTERNAL_SERVER_ERROR, "error", "can't list loaded plugins : " .. err)
		return false, resp["msg"], HTTP_INTERNAL_SERVER_ERROR, encode(resp)
	end
	for _, plugin in ipairs(list) do
		local plugin_lua, _ = require_plugin(plugin.id)
		if plugin_lua and plugin_lua.api ~= nil then
			local ok, plugin_obj = new_plugin(plugin_lua, self.ctx)
			if not ok then
				logger:log(ERR, "can't instantiate " .. plugin.id .. " : " .. plugin_obj)
			else
				local ret
				ok, ret = call_plugin(plugin_obj, "api")
				if not ok then
					logger:log(ERR, "error while executing " .. plugin.id .. ":api() : " .. ret)
				else
					if ret.ret then
						local resp = {}
						if ret.status == HTTP_OK then
							resp["status"] = "success"
						else
							resp["status"] = "error"
						end
						resp["msg"] = ret.msg
						resp["data"] = ret.data
						return ret.status == HTTP_OK, resp["status"], ret.status, encode(resp)
					end
				end
			end
		end
	end
	local resp = {}
	resp["status"] = "error"
	resp["msg"] = "not found"
	return false, "error", HTTP_NOT_FOUND, encode(resp)
end

return api
