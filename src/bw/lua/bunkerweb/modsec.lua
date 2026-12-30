-- ModSecurity rules changed without a reload. The C module keeps every request hook and builds and swaps the rule
-- sets (bw_modsec_*); here are the wrapper of that interface and the map from a changed file to the rules files that
-- include it. Whatever the map cannot prove answers nil, and the caller reloads.
local modsec = {}

local datastore = require "bunkerweb.datastore"

local ipairs = ipairs
local pairs = pairs
local open = io.open

local NGINX = "/etc/nginx/"
local CONFIGS = "/etc/bunkerweb/configs/"
local CACHE = "/var/cache/bunkerweb/modsecurity/"
local IMAGE = "/usr/share/bunkerweb/"
local PLUGINS = CACHE .. "crs/plugins/"
-- The folders of custom and plugin configs that only rules files include.
local FOLDERS = { modsec = true, ["modsec-crs"] = true, ["crs-plugins-before"] = true, ["crs-plugins-after"] = true }
-- Directives that read the file they name, when the rules are parsed.
local LOADS = { secrulescript = true, secunicodemapfile = true, secgeolookupdb = true }
-- Operators that read the files they name, when the rules are parsed.
local READS = {
	fuzzyhash = true,
	pmfromfile = true,
	pmf = true,
	ipmatchfromfile = true,
	ipmatchf = true,
	inspectfile = true,
	validateschema = true,
	validatedtd = true,
}

-- A set a worker builds is private to it: about 30 MB with the CRS, measured (4 services, 4 workers: 136 MB with the
-- sets of the master, 634 MB with all of them rebuilt); SET_MB leaves room for more rules. A reload shares them again,
-- so a worker holds few: within BUDGET_MB for all workers together, never more than MOST (built in about a second, far
-- inside the wait of hotapply.lua), and one at least.
local SET_MB, BUDGET_MB, MOST = 40, 1024, 4

local ffi_loaded, ffi = pcall(require, "ffi")
if ffi_loaded then
	local declared = pcall(
		ffi.cdef,
		[[
		int bw_modsec_swap_version(void);
		int bw_modsec_stage_begin(const char **err);
		int bw_modsec_stage_file(const char *path);
		int bw_modsec_stage_pending(void);
		int bw_modsec_stage_step(const char **err);
		void bw_modsec_stage_commit(void);
		void bw_modsec_stage_abort(void);
		int bw_modsec_live_sets(void);
		int bw_modsec_retired_sets(void);
		void bw_modsec_refuse(int on);
	]]
	)
	modsec.C = declared and ffi.C or nil
end

local function new_error()
	return ffi_loaded and ffi.new("const char *[1]") or {}
end

local function reason_of(err)
	if err[0] == nil then
		return "no reason given"
	end
	return ffi_loaded and ffi.string(err[0]) or tostring(err[0])
end

-- False with a module that predates the interface: a symbol is missing. A module that could swap rules but not refuse
-- requests is of no use: a worker without the live rules could not fail closed.
function modsec.available()
	local ok, version = pcall(function()
		return modsec.C.bw_modsec_refuse and modsec.C.bw_modsec_swap_version()
	end)
	return ok and version == 1
end

function modsec.most(workers)
	return math.max(1, math.min(MOST, math.floor(BUDGET_MB / (SET_MB * workers))))
end

function modsec.abort()
	if modsec.available() then
		modsec.C.bw_modsec_stage_abort()
	end
end

function modsec.commit()
	modsec.C.bw_modsec_stage_commit()
end

-- While on, this worker answers 503 to every request that would start a ModSecurity transaction.
function modsec.refuse(on)
	modsec.C.bw_modsec_refuse(on and 1 or 0)
end

-- A stream service gets the HTTP templates rendered too, which NGINX never includes: no block to rebuild for its files.
local function of_stream_service(path)
	local name = path:sub(1, #NGINX) == NGINX and path:sub(#NGINX + 1):match("^([^/]+)/")
	if not name then
		return false
	end
	local variables = datastore:new(ngx.shared.internalstore):get("variables", true, { "SERVER_TYPE" })
	return variables ~= nil and variables[name] ~= nil and variables[name].SERVER_TYPE == "stream"
end

-- Starts a stage for `roots`. With `most`, refused when the worker would hold more sets than that.
local function mark(roots, most)
	local err = new_error()
	if modsec.C.bw_modsec_stage_begin(err) ~= 0 then
		return false, "can't start loading the rules : " .. reason_of(err)
	end
	for _, root in ipairs(roots) do
		-- 0: no directive names this very string, nothing would be rebuilt and the change would pass for applied.
		local blocks = modsec.C.bw_modsec_stage_file(root)
		if blocks < 0 or (blocks == 0 and not of_stream_service(root)) then
			modsec.C.bw_modsec_stage_abort()
			return false, "no loaded rules to replace for " .. root
		end
	end
	-- The sets to build: stage_file() counts the blocks, those that share the set of an enclosing one too.
	local sets = modsec.C.bw_modsec_stage_pending()
	local live = modsec.C.bw_modsec_live_sets()
	if most and live + sets > most then
		modsec.C.bw_modsec_stage_abort()
		return false,
			sets .. " rule sets to load on top of " .. live .. " would exceed the " .. most .. " a worker may hold"
	end
	return true
end

-- Whether a stage of `roots` would be accepted, nothing built.
function modsec.fits(roots, most)
	local ok, err = mark(roots, most)
	if ok then
		modsec.C.bw_modsec_stage_abort()
	end
	return ok, err
end

-- Builds the rule sets of `roots` beside the running ones, `yield` between two of them.
function modsec.stage(roots, most, yield)
	local ok, why = mark(roots, most)
	if not ok then
		return false, why
	end
	local err = new_error()
	while true do
		local more = modsec.C.bw_modsec_stage_step(err)
		if more == 0 then
			return true
		end
		if more < 0 then
			return false, "can't load the rules : " .. reason_of(err)
		end
		yield()
	end
end

local function under(path, folder)
	return path:sub(1, #folder) == folder
end

-- Whether only rules files can load `path`, by where it is. affected() still refuses one that NGINX includes.
function modsec.rules_only(path)
	if path == CACHE .. "crs-plugins.json" or under(path, PLUGINS) then
		return true
	end
	if under(path, CONFIGS) then
		return FOLDERS[path:sub(#CONFIGS + 1):match("^([^/]+)/")] or false
	end
	if not under(path, NGINX) then
		return false
	end
	if path:match("%.modsec$") or path:match("%.modsec%-crs$") then
		return true
	end
	local rest = path:sub(#NGINX + 1)
	return FOLDERS[rest:match("^([^/]+)/[^/]+%.conf$")] or FOLDERS[rest:match("^[^/]+/([^/]+)/[^/]+%.conf$")] or false
end

local function read(path)
	local file = open(path, "r")
	if not file then
		return nil
	end
	local content = file:read("*a")
	file:close()
	return content
end

local function unquote(value)
	return (value:match("^%s*(.-)%s*$"):gsub("^([\"'])(.*)%1$", "%2"))
end

-- A Lua pattern for a glob of the last path component, or nil for what is not told apart here.
local function pattern_of(glob)
	if glob:find("[%[{]") or glob:match("[*?].*/") then
		return nil
	end
	return "^" .. glob:gsub("[%^%$%(%)%%%.%]%+%-]", "%%%0"):gsub("%*", "[^/]*"):gsub("%?", "[^/]") .. "$"
end

-- What rules include and read: paths, relative ones against `folder`.
local function targets_of(content, folder)
	local targets = {}
	local function add(value, included)
		value = unquote(value)
		targets[#targets + 1] = { path = value:sub(1, 1) == "/" and value or folder .. value, included = included }
	end
	for line in content:gmatch("[^\n]+") do
		if not line:match("^%s*#") then
			local included = line:match("^%s*[Ii][Nn][Cc][Ll][Uu][Dd][Ee]%s+(.+)$")
			if included then
				add(included, true)
			end
			local directive, value = line:match("^%s*(%a+)%s+(%S+)")
			if directive and LOADS[directive:lower()] then
				add(value)
			end
			for operator, names in line:gmatch("@(%a+)%s+([^\"']+)") do
				if READS[operator:lower()] then
					for name in names:gmatch("[^%s\\]+") do
						add(name)
					end
				end
			end
		end
	end
	return targets
end

-- Whether `path` is in one of the fingerprinted trees: only there is a glob expanded from the files known.
local function in_trees(path, trees)
	for _, tree in ipairs(trees) do
		if under(path, tree .. "/") then
			return true
		end
	end
	return false
end

-- The files of each folder: a glob looks at one, and there is one or more per service.
local function by_folder(files)
	local folders = {}
	for path in pairs(files) do
		local folder = path:match("^(.*/)") or ""
		folders[folder] = folders[folder] or {}
		folders[folder][#folders[folder] + 1] = path
	end
	return folders
end

local function matching(folders, glob, pattern)
	local found = {}
	for _, path in ipairs(folders[glob:match("^(.*/)") or ""] or {}) do
		if path:match(pattern) then
			found[#found + 1] = path
		end
	end
	return found
end

-- The rules files NGINX loads and what NGINX includes itself: from its configuration files among `files`, and whatever
-- those include.
local function loaded_by_nginx(files, folders, trees, yield)
	local roots, included = {}, {}
	local queue, queued = {}, {}
	local function add(path)
		if not queued[path] then
			queued[path] = true
			queue[#queue + 1] = path
		end
	end
	for path in pairs(files) do
		local nginx = under(path, NGINX)
		if not nginx and under(path, CONFIGS) then
			local context = path:sub(#CONFIGS + 1):match("^([^/]+)/")
			nginx = context == "http" or context == "server-http" or context == "default-server-http"
		end
		if nginx and path:match("%.conf$") and not modsec.rules_only(path) then
			add(path)
		end
	end
	local index = 1
	while queue[index] do
		local path = queue[index]
		index = index + 1
		local content = ("\n" .. (read(path) or "")):gsub("\n%s*#[^\n]*", "")
		for _, rules in content:gmatch("modsecurity_rules%s+([\"'])(.-)%1") do
			if rules:lower():find("include", 1, true) or #targets_of(rules, NGINX) > 0 then
				return nil, "inline rules of " .. path .. " include or read files"
			end
		end
		for value in content:gmatch("modsecurity_rules_file%s+([^;]+);") do
			value = unquote(value)
			if value:sub(1, 1) ~= "/" then
				return nil, path .. " names a rules file by a relative path"
			end
			roots[value] = true
		end
		for value in content:gmatch("[%s{};]include%s+([^;\n]+);") do
			value = unquote(value)
			value = value:sub(1, 1) == "/" and value or NGINX .. value
			local pattern = pattern_of(value)
			if not pattern or (value:find("[*?]") and not in_trees(value, trees)) then
				return nil, "can't tell what NGINX includes with " .. value
			end
			included[#included + 1] = pattern
			if value:find("[*?]") then
				for _, candidate in ipairs(matching(folders, value, pattern)) do
					add(candidate)
				end
			else
				add(value)
			end
		end
		yield()
	end
	return roots, included
end

-- What the rules files read, the CRS of the image apart, or nil when one of those is not among `files`: nothing
-- could tell that it is the file that was applied.
local function read_by(closures, files)
	local record, seen = { paths = {}, globs = {} }, {}
	for _, closure in pairs(closures) do
		for path in pairs(closure.literal) do
			if not under(path, IMAGE) and not record.paths[path] then
				if not files[path] and read(path) then
					return nil, "the rules read " .. path .. ", which is not among the files a push is checked against"
				end
				record.paths[path] = true
			end
		end
		for _, entry in ipairs(closure.patterns) do
			if not seen[entry.glob] then
				seen[entry.glob] = true
				record.globs[#record.globs + 1] = entry.glob
			end
		end
	end
	return record
end

-- The lines of a state file that say what the rules read, and with which content ("-": no such file). `record`: what
-- affected() returned or recorded() read back.
function modsec.record(record, files)
	local paths, lines = {}, {}
	for path in pairs(record.paths) do
		paths[path] = true
	end
	local folders = by_folder(files)
	for _, glob in ipairs(record.globs) do
		lines[#lines + 1] = "\t*\t" .. glob .. "\n"
		for _, path in ipairs(matching(folders, glob, pattern_of(glob))) do
			paths[path] = true
		end
	end
	for path in pairs(paths) do
		lines[#lines + 1] = "\t=\t" .. (files[path] or "-") .. "\t" .. path .. "\n"
	end
	return table.concat(lines)
end

function modsec.recorded(content)
	local record = { paths = {}, globs = {} }
	for digest, path in content:gmatch("\n\t=\t([^\t\n]+)\t([^\n]+)") do
		record.paths[path] = digest
	end
	for glob in content:gmatch("\n\t%*\t([^\n]+)") do
		record.globs[#record.globs + 1] = glob
	end
	return record
end

-- The folders that hold what a record names.
function modsec.folders(record)
	local seen, folders = {}, {}
	local function add(path)
		local folder = path:match("^(.+)/[^/]*$") or "/"
		if not seen[folder] then
			seen[folder] = true
			folders[#folders + 1] = folder
		end
	end
	for path in pairs(record.paths) do
		add(path)
	end
	for _, glob in ipairs(record.globs) do
		add(glob)
	end
	return folders
end

-- The first file of `found` (what those folders hold now) that is not as recorded: changed, gone, or one more in an
-- included folder. nil when there is none.
function modsec.differs(record, found)
	for path, digest in pairs(record.paths) do
		if (found[path] or "-") ~= digest then
			return path
		end
	end
	local folders = by_folder(found)
	for _, glob in ipairs(record.globs) do
		for _, path in ipairs(matching(folders, glob, pattern_of(glob))) do
			if not record.paths[path] then
				return path
			end
		end
	end
	return nil
end

-- The rules files to load again for the `changed` paths plus what all of them read, or nil plus why only a reload will
-- do. `files`: what the fingerprinted `trees` hold now. `cached`: changed files that a plugin's init() takes by
-- itself; rules that read one are loaded again too, and one NGINX includes is left to the plugin's declaration.
function modsec.affected(changed, files, trees, yield, cached)
	local folders = by_folder(files)
	local roots, included = loaded_by_nginx(files, folders, trees, yield)
	if not roots then
		return nil, included
	end
	local parsed = {}
	local closures = {}
	for root in pairs(roots) do
		local literal, patterns, queue = { [root] = true }, {}, { root }
		local function visit(path)
			if not literal[path] then
				literal[path] = true
				queue[#queue + 1] = path
			end
		end
		local index = 1
		while queue[index] do
			local path = queue[index]
			index = index + 1
			-- The CRS and its setup files are part of the image: a push never changes them.
			if not under(path, IMAGE) then
				if not parsed[path] then
					parsed[path] = targets_of(read(path) or "", path:match("^(.*/)"))
					yield()
				end
				for _, target in ipairs(parsed[path]) do
					if not target.path:find("[*?%[{]") then
						if target.included then
							visit(target.path)
						else
							literal[target.path] = true
						end
					elseif not under(target.path, IMAGE) then
						local pattern = pattern_of(target.path)
						if not pattern or not in_trees(target.path, trees) then
							return nil, "can't tell what " .. path .. " includes with " .. target.path
						end
						patterns[#patterns + 1] = { pattern = pattern, glob = target.path }
						for _, candidate in ipairs(matching(folders, target.path, pattern)) do
							visit(candidate)
						end
					end
				end
			end
		end
		closures[root] = { literal = literal, patterns = patterns }
	end
	local marked = {}
	local function mark_readers(path)
		-- A downloaded CRS plugin is one thing: its scripts and data files are not all named by an include.
		local plugin = under(path, PLUGINS) and PLUGINS .. (path:sub(#PLUGINS + 1):match("^[^/]+/") or "")
		local hit_one = false
		for root, closure in pairs(closures) do
			local hit = closure.literal[path]
			for _, entry in ipairs(closure.patterns) do
				hit = hit or path:match(entry.pattern) ~= nil or (plugin and under(entry.glob, plugin))
			end
			if plugin and plugin ~= PLUGINS then
				for name in pairs(closure.literal) do
					hit = hit or under(name, plugin)
				end
			end
			if hit then
				marked[root] = true
				hit_one = true
			end
		end
		yield()
		return hit_one
	end
	for _, path in ipairs(changed) do
		for _, pattern in ipairs(included) do
			if path:match(pattern) then
				return nil, path .. " is included by NGINX itself"
			end
		end
		-- A script or data file of the rules folders can be read in a way targets_of() does not follow (exec:, a name on
		-- a continuation line): when nothing is known to read it, a rule set may still hold its old content.
		local folder_file = under(path, CONFIGS) or under(path, PLUGINS)
		if not mark_readers(path) and folder_file and not path:match("%.conf$") then
			return nil, path .. " is not known to be read by any loaded rules"
		end
	end
	for _, path in ipairs(cached or {}) do
		mark_readers(path)
	end
	local list = {}
	for root in pairs(marked) do
		list[#list + 1] = root
	end
	table.sort(list)
	local record, unchecked = read_by(closures, files)
	if not record then
		return nil, unchecked
	end
	return list, record
end

return modsec
