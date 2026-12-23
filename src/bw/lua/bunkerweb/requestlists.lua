local ipmatcher_new = require("resty.ipmatcher").new
local deduplicate_list = require("bunkerweb.utils").deduplicate_list

-- init publishes a fresh table per service. A replaced or evicted feed must not pin its matcher.
local matchers = setmetatable({}, { __mode = "k" })

return function(stored, variables, prefix, ip_kind, share_stored)
	stored = stored or {}
	-- Only blacklist treats the original, deduplicated arrays as read-only.
	local function merge(lists, kind)
		local setting = variables[prefix .. kind] or ""
		if share_stored and not setting:find("%S") then
			lists[kind] = stored[kind] or {}
			return lists[kind]
		end
		-- Never append inline rules to a shared array (#3012).
		local values = {}
		for i, value in ipairs(stored[kind] or {}) do
			values[i] = value
		end
		for value in setting:gmatch("%S+") do
			values[#values + 1] = value
		end
		lists[kind] = deduplicate_list(values)
		return lists[kind]
	end
	local lists = setmetatable({}, { __index = merge })

	local function get_ip_matcher(kind)
		kind = kind or ip_kind
		-- An array already exposed to this request may have been modified.
		if rawget(lists, kind) then
			return ipmatcher_new(lists[kind])
		end
		local inline = variables[prefix .. kind] or ""
		local by_kind = matchers[stored]
		local cached = by_kind and by_kind[kind]
		if cached and cached.inline == inline then
			return cached.matcher
		end
		local matcher, err = ipmatcher_new(lists[kind])
		if matcher then
			by_kind = by_kind or {}
			by_kind[kind] = { inline = inline, matcher = matcher }
			matchers[stored] = by_kind
		end
		return matcher, err
	end
	return lists, get_ip_matcher
end
