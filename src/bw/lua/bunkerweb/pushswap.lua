-- Filesystem helpers for the instance-side push endpoints.
-- Free of any ngx dependency on purpose, so it can be unit tested outside OpenResty.

local open = io.open
local popen = io.popen
local rename = os.rename
local execute = os.execute

local pushswap = {}

local CHUNK = 64 * 1024

-- Bookkeeping entries live inside the destination so every rename stays on one
-- filesystem: a sibling directory can be on another mount, and rename(2) across
-- filesystems fails with EXDEV. They are dot-prefixed so no wildcard include or
-- glob picks them up, and the stale-entry sweep skips anything with this prefix.
pushswap.RESERVED_PREFIX = ".bw-"
-- Same name as gen/sync_tree.py and the startup scripts; never archive or sweep it.
pushswap.INSTALL_SENTINEL = pushswap.RESERVED_PREFIX .. "install-incomplete"
pushswap.SENTINEL_DESTINATION = "/etc/nginx"

local function quote(path)
	return "'" .. path:gsub("'", "'\\''") .. "'"
end

-- Names inside a directory, NUL-terminated by the shell: a file name can hold anything but NUL, so splitting
-- ls output on newlines would let {a, b, "a\nb"} and {a, b, "b\na"} list the same lines. The glob covers
-- every name but . and .. . The directory must be readable and searchable, or the loop would see nothing and
-- an unreadable directory would pass for an empty one. The trailing "ok" follows the last NUL, so output cut
-- short is told apart from a finished listing. Only sh builtins are used, dash and busybox ash alike.
local LIST_SCRIPT = [[[ -d "$1" ] && [ -r "$1" ] && [ -x "$1" ] || exit 0
for f in "$1"/* "$1"/.[!.]* "$1"/..?*; do
if [ -e "$f" ] || [ -L "$f" ]; then printf '%s\000' "${f##*/}"; fi
done
printf ok]]

-- Names inside a directory, or nil when it could not be listed in full.
local function list_checked(path)
	local pipe = popen("sh -c " .. quote(LIST_SCRIPT) .. " sh " .. quote(path) .. " 2>/dev/null")
	if not pipe then
		return nil
	end
	local out = pipe:read("*a")
	pipe:close()
	if not out then
		return nil
	end
	local names, start = {}, 1
	while true do
		local nul = out:find("\0", start, true)
		if not nul then
			break
		end
		names[#names + 1] = out:sub(start, nul - 1)
		start = nul + 1
	end
	if out:sub(start) ~= "ok" then
		return nil
	end
	return names
end

local function is_reserved(name)
	return name:sub(1, #pushswap.RESERVED_PREFIX) == pushswap.RESERVED_PREFIX
end

-- os.execute returns a status number on LuaJIT and a boolean on Lua 5.2+.
local function run(cmd)
	local ok = execute(cmd)
	if type(ok) == "number" then
		return ok == 0
	end
	return ok == true
end

-- api.lua free_dead_swap_lock sees the commands of a dead worker by the push trees they name, and the shell replaces
-- itself with `rm`. An entry of the destination names none: `rm -f` gets this second operand, which never exists.
local SEEN_BY_LOCK = " /var/tmp/bunkerweb/backup_.removal"

-- Remove a tree that may hold a directory without write permission: a push keeps the modes of the archive (a
-- skipped entry stays in staging with them, a failed push leaves all of it there, a copy or a parked original
-- carries them), and rm cannot empty such a directory, so the owner gets write permission back first.
-- Directories only: removing a file needs write and search on its parent, never on the file, and a staged file
-- can share its inode with a published one (hard link), so chmod -R would change the published file's mode.
-- find does not follow symlinks, and chmod never sees a file or a link here.
local function remove_tree(path)
	local chmod = "find " .. quote(path) .. " -type d -exec chmod u+rwx {} \\; 2>/dev/null; "
	return run(chmod .. "rm -rf " .. quote(path) .. SEEN_BY_LOCK)
end
pushswap.remove_tree = remove_tree

-- Fails on the first directory that is both unwritable and not empty: removing an entry needs write permission on the
-- directory that holds it. An empty one goes, its parent is ours.
local REMOVABLE_SCRIPT = [[for d; do [ -w "$d" ] && continue
for f in "$d"/* "$d"/.[!.]* "$d"/..?*; do if [ -e "$f" ] || [ -L "$f" ]; then exit 1; fi; done
done]]

-- Whether `rm -rf` can take all of this tree away. A directory find cannot read fails it too.
local function removable(path)
	return run("find " .. quote(path) .. " -type d -exec sh -c " .. quote(REMOVABLE_SCRIPT) .. " sh {} + 2>/dev/null")
end

-- Move one directory entry, preferring rename(2) so the replacement is atomic.
--
-- overlayfs, which every container integration runs on, cannot rename a directory
-- that still lives in the image's lower layer and reports EXDEV. Anything shipped
-- in the image hits this on the first push after a container starts. Falling back
-- to a copy keeps that case working; the original is only dropped once the copy
-- succeeded, so the entry is still recoverable if a later one fails.
local function move_entry(from, to)
	local ok, err = rename(from, to)
	if ok then
		return true
	end
	-- cp would descend into an existing directory instead of replacing it, so a
	-- destination that is somehow still occupied is a hard failure, not a merge.
	if run("test -e " .. quote(to) .. " || test -L " .. quote(to)) then
		return false, err
	end
	-- Asked before anything is copied: `rm -rf` on a read-only tree fails half-way, after it emptied what it could, and
	-- the copy left at `to` then blocks every later push.
	if not removable(from) then
		return false, err
	end
	if not run("cp -a " .. quote(from) .. " " .. quote(to)) then
		remove_tree(to)
		return false, err
	end
	if not run("rm -rf " .. quote(from) .. SEEN_BY_LOCK) then
		return false, err
	end
	return true
end

-- Remove every NON-reserved top-level entry of destination.
--
-- Exists so the caller's last-resort restore never has to write `rm -rf <destination>/*`. That
-- glob happens to skip dotfiles, which is what kept the parked originals in .bw-trash alive
-- across the restore -- but a recovery path must not rest on an unstated property of shell
-- globbing. One `shopt -s dotglob`, one rewrite to `find -delete`, and the wipe would silently
-- destroy the very thing it exists to preserve, with nothing failing at the time.
-- This names what it deletes and reuses the same reserved-prefix predicate as the stale-entry
-- sweep, so there is one definition of "ours" rather than two that can drift apart.
-- A directory that cannot be listed is not an empty one: nothing is removed and the answer is false.
function pushswap.clear(destination)
	local names = list_checked(destination)
	if not names then
		return false, "cannot list " .. destination
	end
	for _, name in ipairs(names) do
		if not is_reserved(name) then
			local entry = destination .. "/" .. name
			if not run("rm -rf " .. quote(entry) .. SEEN_BY_LOCK) then
				return false, "cannot remove " .. name
			end
		end
	end
	return true
end

-- Entry type of one path, read with the shell builtin tests, readlink and stat, never by following a link:
-- "d" or "f" plus a newline and the permission bits in octal (`stat -c %a`, special bits included) for a
-- directory or a regular file, "o" for anything else, and "l:<target>" plus a newline for a symlink, so two
-- links compare equal only when their target text is and a symlink's own mode is never read. nil when the
-- path is missing or the answer is not complete, a stat that is absent or fails included. Only the tools this
-- module already needs are used: sh, plus readlink and stat from the same coreutils (busybox on Alpine) as
-- ls, cp, rm and test.
local KIND_SCRIPT = [[if [ -L "$1" ]; then printf l:; readlink -- "$1"; ]]
	.. [[elif [ -d "$1" ]; then echo d; stat -c %a "$1"; ]]
	.. [[elif [ -f "$1" ]; then echo f; stat -c %a "$1"; elif [ -e "$1" ]; then echo o; else echo m; fi]]

local function entry_kind(path)
	local pipe = popen("sh -c '" .. KIND_SCRIPT .. "' sh " .. quote(path) .. " 2>/dev/null")
	if not pipe then
		return nil
	end
	local out = pipe:read("*a")
	pipe:close()
	if out and (out == "o\n" or out:find("^[df]\n[0-7]+\n$") or out:find("^l:.*\n$")) then
		return out
	end
	return nil
end

-- A read that fails answers nil plus a message, like the end of the file answers nil alone: an error is never
-- taken for the end, or two files that cannot be read would compare equal.
local function same_bytes(first, second)
	local one = open(first, "rb")
	if not one then
		return false
	end
	local two = open(second, "rb")
	if not two then
		one:close()
		return false
	end
	local same = true
	while true do
		local left, left_err = one:read(CHUNK)
		local right, right_err = two:read(CHUNK)
		if left_err or right_err or left ~= right then
			same = false
			break
		end
		if not left then
			break
		end
	end
	one:close()
	two:close()
	return same
end

local MAX_COMPARE_DEPTH = 32

-- True only when both trees are proven identical: the same relative paths, the same entry type at each, the
-- same permission bits for every directory and regular file, the same target text for every symlink, the
-- same bytes for every regular file. Anything else, an error, an unreadable path or a type it cannot compare
-- (device, socket, fifo) answers false, and the entry is then swapped as it always was.
--
-- The modes are compared as they are on disk: the staged copy was extracted under the umask of the worker
-- (`tar xzf`), so a mode the umask would have changed shows up as a difference and the entry is swapped, never
-- skipped. That keeps a push that only changes a mode, such as the scheduler restoring its failover copy of
-- the same files over the same loopback connection, from being recorded as applied without having been.
-- Owners are not compared: the extracting user owns every staged entry, so they could never match a
-- directory owned by root, and an owner cannot be carried by the archive anyway (the scheduler sets uid and
-- gid to 0). Symlinks have no mode of their own that matters, only their target.
local function same_tree(first, second, depth)
	if depth > MAX_COMPARE_DEPTH then
		return false
	end
	local kind = entry_kind(first)
	if not kind or kind ~= entry_kind(second) then
		return false
	end
	local type = kind:sub(1, 1)
	if type == "f" then
		return same_bytes(first, second)
	elseif type ~= "d" then
		return kind:sub(1, 2) == "l:"
	end
	local names, others = list_checked(first), list_checked(second)
	if not names or not others or #names ~= #others then
		return false
	end
	local known = {}
	for _, name in ipairs(names) do
		known[name] = true
	end
	for _, name in ipairs(others) do
		if not known[name] then
			return false
		end
	end
	for _, name in ipairs(names) do
		if not same_tree(first .. "/" .. name, second .. "/" .. name, depth + 1) then
			return false
		end
	end
	return true
end

-- Where the shortcut is allowed: the scheduler and the instance share /etc/bunkerweb/configs, so the archive the
-- scheduler pushes is a copy of the destination itself. All of these must hold:
--   * the push is POST /custom_configs,
--   * the integration is Linux, or Docker (the all-in-one image and the bunkerweb image both carry "Docker"),
--   * the scheduler is installed on this very filesystem, which the bunkerweb image never has,
--   * the TCP peer is loopback. `peer` is the raw peer address ($realip_remote_addr), never $remote_addr: the
--     realip module can rewrite the latter from a header the sender controls.
-- Anything else, and any doubt, answers false and the push is swapped entry by entry as it always was.
pushswap.SCHEDULER_MARKER = "/usr/share/bunkerweb/scheduler/main.py"

local SHARED_CONFIGS_INTEGRATIONS = { Linux = true, Docker = true }

local function is_loopback(peer)
	if type(peer) ~= "string" then
		return false
	end
	peer = peer:lower():gsub("^::ffff:", "")
	if peer == "::1" then
		return true
	end
	local first, second, third, fourth = peer:match("^(%d%d?%d?)%.(%d%d?%d?)%.(%d%d?%d?)%.(%d%d?%d?)$")
	return first == "127" and tonumber(second) <= 255 and tonumber(third) <= 255 and tonumber(fourth) <= 255
end

function pushswap.is_local_self_push(uri, integration, scheduler_present, peer)
	return uri == "/custom_configs"
		and SHARED_CONFIGS_INTEGRATIONS[integration] == true
		and scheduler_present == true
		and is_loopback(peer)
end

-- DEV-2b5 residual 2. Reap the rescue directories a stuck rollback left behind.
--
-- A rescue is the LAST copy of an entry the ordered undo could not put back, so nothing may drop
-- one while an operator might still want it -- but until now nothing dropped one at all, and
-- `api.lua` opens every push with `cp -R <destination>/. <backup>/`, so each accumulated rescue is
-- copied into every later backup, growing what every push has to copy before it may start.
--
-- Scope, so the placement is not read as more than it is: `api.lua` calls this after a SUCCESSFUL
-- push only, which bounds accumulation on a healthy instance. It does NOT rescue an instance that
-- is already failing its pushes -- there the sweep never runs, and the rescue-to-backup
-- amplification keeps compounding. Breaking that spiral means sweeping before the backup copy
-- instead, which is a recovery-path decision (it would delete the last copy of an entry on an
-- instance nobody has finished repairing) and is carried as an open question, not decided here.
--
-- The age comes from the NAME, not from stat(2): `swap()` stamps the name at the moment the rescue
-- is created, while an mtime is whatever last touched the tree -- an operator copying a file out of
-- a rescue would push their own rescue back out of reach for another full window. A name whose
-- stamp does not parse is never reaped: an unreadable age is not evidence of an old directory.
pushswap.RESCUE_MAX_AGE = 7 * 24 * 3600

-- Returns the number of rescues removed. `now` is injectable so a test does not have to wait a week
-- or fake the clock the module captured at load time.
function pushswap.reap_rescues(destination, now)
	now = now or os.time()
	local prefix = pushswap.RESERVED_PREFIX .. "rescue."
	local removed = 0
	-- Unlistable: nothing is reaped, and the next call tries again.
	for _, name in ipairs(list_checked(destination) or {}) do
		if name:sub(1, #prefix) == prefix then
			-- `.bw-rescue.<epoch>` and the `.bw-rescue.<epoch>.<n>` collision form both start with
			-- the stamp, so one anchored match reads either.
			local stamp = tonumber(name:sub(#prefix + 1):match("^%d+") or "")
			if stamp and now - stamp > pushswap.RESCUE_MAX_AGE then
				if run("rm -rf " .. quote(destination .. "/" .. name)) then
					removed = removed + 1
				end
			end
		end
	end
	return removed
end

-- Replace the top-level entries of destination with those of staging.
--
-- Returns: true                       on success
--          false, message, incomplete on failure, where `incomplete` is true when the ordered
--                                     undo could NOT put the destination back to its pre-swap
--                                     state. Only that case needs the caller's backup.
-- The destination directory itself is never renamed: it may be a mount point,
-- and renaming a mount point fails with EBUSY. Each entry is swapped with a
-- rename, so a consumer resolving a path either sees the old entry or the new
-- one, never a partially copied tree.
--
-- options.skip_unchanged leaves an existing top-level entry alone when its staged copy is proven identical
-- (same_tree). Only a verified local self-push asks for it (is_local_self_push). Where the archived source
-- is the destination (Linux package, all-in-one) that push sends back what is already there, and parking such
-- an entry needs write permission on it for a change that does not exist. Every other push, and a custom
-- configs push without the option, swaps each entry exactly as before.
--
-- Both roots are listed, through the checked listing, before anything is created, moved or removed. A root that
-- cannot be listed is a refusal (false, message, false), never an empty directory: with an unlistable staging
-- root no entry would be incoming and the sweep would park the whole live destination.
function pushswap.swap(destination, staging, options)
	local existing_names = list_checked(destination)
	if not existing_names then
		return false, "cannot list destination " .. destination, false
	end
	local incoming_names = list_checked(staging)
	if not incoming_names then
		return false, "cannot list staging " .. staging, false
	end

	local sentinel, sentinel_is_ours
	if destination == pushswap.SENTINEL_DESTINATION then
		sentinel = destination .. "/" .. pushswap.INSTALL_SENTINEL
		if not run("test -e " .. quote(sentinel)) then
			local file, err = io.open(sentinel, "w")
			if not file then
				return false, "cannot create " .. sentinel .. ": " .. tostring(err), false
			end
			local closed, close_err = file:close()
			if not closed then
				return false, "cannot close " .. sentinel .. ": " .. tostring(close_err), false
			end
			sentinel_is_ours = true
		end
	end

	local existing = {}
	for _, name in ipairs(existing_names) do
		existing[name] = true
	end

	local trash = destination .. "/" .. pushswap.RESERVED_PREFIX .. "trash"
	remove_tree(trash)
	execute("mkdir -p " .. quote(trash))

	-- Every rename is recorded so a failure part-way through can be undone in
	-- reverse. A placement must be undone before the park it sits on top of:
	-- restoring the old entry while the new one still occupies the name fails
	-- with ENOTEMPTY, which would leave the destination half applied.
	local undo = {}
	local function rollback()
		local stuck = {}
		for i = #undo, 1, -1 do
			local ok = move_entry(undo[i].from, undo[i].to)
			if not ok then
				stuck[#stuck + 1] = undo[i]
			end
		end
		-- DELIBERATE DIVERGENCE FROM origin/dev -- do not "reconcile" this back.
		-- dev removed the trash unconditionally here. A stuck entry is one whose OLD copy is
		-- still parked in the trash, so that unconditional `rm -rf` destroys the last remaining
		-- copy of it : that mechanism had no recovery from its own partial failure. Keep the
		-- trash whenever anything is stuck, so the parked originals survive for the caller's
		-- last-resort restore and for manual recovery after it.
		if #stuck == 0 then
			remove_tree(trash)
			return nil
		end
		-- Port of dev a0a2bb427 on top of that divergence: keeping the trash is not enough on its
		-- own. Trash is a FIXED name, and the next swap opens by removing it -- so the copy this
		-- branch just preserved is destroyed by the very next push, and the message meanwhile
		-- names the destination path, which is exactly where the entry is NOT. Move the whole
		-- trash aside under a name no later swap touches, and say where it went.
		--
		-- A bare rename, not move_entry: both names are children of the destination, so rename(2)
		-- cannot report EXDEV here, and move_entry's copy fallback would only ever fire on the
		-- disk-full case this rescue exists for, where it leaves half a copy and reports it as the
		-- whole one. os.time has second resolution, so the name takes a counter until one is free
		-- and two failures inside the same second cannot land on each other. The reserved prefix
		-- keeps the rescue out of the stale-entry sweep and out of every include glob.
		local kept = trash
		local base = destination .. "/" .. pushswap.RESERVED_PREFIX .. "rescue." .. tostring(os.time())
		for i = 0, 9 do
			local candidate = i == 0 and base or (base .. "." .. i)
			if not run("test -e " .. quote(candidate)) then
				if rename(trash, candidate) then
					kept = candidate
				end
				break
			end
		end
		local left = {}
		for _, item in ipairs(stuck) do
			-- The entry an operator has to repair is the destination one either way: a park that
			-- could not be restored left the old copy in the parked tree, a placement that could
			-- not be undone left the new entry live in the destination.
			local source = item.from
			if kept ~= trash and source:sub(1, #trash + 1) == trash .. "/" then
				source = kept .. source:sub(#trash + 1)
			end
			-- Say which it is. When the rename failed, or ten candidates were already taken
			-- inside one second, `kept` is still the trash -- a path the NEXT push removes.
			-- Reporting that as "kept" is the pre-fix message with a new wording.
			if kept == trash then
				left[#left + 1] = item.target .. " (copy still in " .. source .. ", WILL BE REMOVED by the next push)"
			else
				left[#left + 1] = item.target .. " (copy kept at " .. source .. ")"
			end
		end
		return "rollback incomplete, left in place: " .. table.concat(left, ", ")
	end

	-- DELIBERATE DIVERGENCE FROM origin/dev -- do not "reconcile" this back.
	-- Third return value: whether the rollback left the destination half applied. The caller
	-- decides between "already back to the pre-swap tree, do nothing" and "last resort, restore
	-- from the backup" on this boolean and never on the message -- the message's tail carries
	-- entry names, so substring-matching it would misclassify on a filename.
	local function abort(message)
		local incomplete = rollback()
		if incomplete then
			return false, message .. " (" .. incomplete .. ")", true
		end
		if sentinel_is_ours then
			local removed, err = os.remove(sentinel)
			if not removed then
				return false, message .. " (cannot clear install sentinel: " .. tostring(err) .. ")", false
			end
		end
		return false, message, false
	end

	local incoming = {}
	for _, name in ipairs(incoming_names) do
		-- DEV-2b5. Port of dev 32a2985ab: the reserved prefix is this module's own bookkeeping and never
		-- travels. Where the archived source and the destination are the same path -- Linux and
		-- all-in-one -- a kept rescue copy, or a staging directory left by a worker killed
		-- mid-push, comes back inside the next archive. Placing it would re-create an entry the
		-- stale-entry sweep below is REQUIRED to skip, so it would accumulate one copy of the
		-- tree per incident and never be cleared.
		if not is_reserved(name) then
			incoming[name] = true
			local target = destination .. "/" .. name
			local unchanged = options and options.skip_unchanged and existing[name]
			-- The unchanged entry stays as it is and its staged copy goes with staging.
			if not (unchanged and same_tree(target, staging .. "/" .. name, 0)) then
				if existing[name] then
					local parked = trash .. "/" .. name
					local ok, err = move_entry(target, parked)
					if not ok then
						return abort("cannot park " .. name .. ": " .. tostring(err))
					end
					undo[#undo + 1] = { from = parked, to = target, target = target }
				end
				local ok, err = move_entry(staging .. "/" .. name, target)
				if not ok then
					return abort("cannot place " .. name .. ": " .. tostring(err))
				end
				undo[#undo + 1] = { from = target, to = staging .. "/" .. name, target = target }
			end
		end
	end

	for name in pairs(existing) do
		if not incoming[name] and not is_reserved(name) then
			local parked = trash .. "/" .. name
			local ok, err = move_entry(destination .. "/" .. name, parked)
			if not ok then
				return abort("cannot sweep " .. name .. ": " .. tostring(err))
			end
			undo[#undo + 1] = { from = parked, to = destination .. "/" .. name, target = destination .. "/" .. name }
		end
	end

	if sentinel then
		local removed, err = os.remove(sentinel)
		if not removed then
			return abort("cannot clear install sentinel: " .. tostring(err))
		end
	end
	remove_tree(trash)
	remove_tree(staging)
	return true
end

return pushswap
