-- The request path as an application that splits on "/" before decoding sees it. NGINX decodes "%2F" to a
-- separator, so $uri and such an application can read two different paths from one request. A rule that
-- restricts a path applies to either reading, one that exempts a path needs both.

local char = string.char
local concat = table.concat
local find = string.find
local gmatch = string.gmatch
local gsub = string.gsub
local match = string.match
local sub = string.sub
local tonumber = tonumber
local upper = string.upper

local function has_encoded_slash(value)
	return find(value, "%2F", 1, true) ~= nil or find(value, "%2f", 1, true) ~= nil
end

local function unescape(hex)
	if upper(hex) == "2F" then
		return "%2F"
	end
	return char(tonumber(hex, 16))
end

-- Every escape decoded once except "%2F", slashes merged and dot segments resolved as NGINX does. Unlike
-- NGINX, which refuses such a request, ".." stops at the root (RFC 3986): an encoded slash leaves fewer
-- segments here than NGINX sees, so a request NGINX accepts can climb above it.
local function build(request_uri)
	local path = match(request_uri, "^[^?#]*")
	if not has_encoded_slash(path) then
		return nil
	end
	-- Absolute request target : keep what follows the authority
	if sub(path, 1, 1) ~= "/" then
		path = match(path, "^%a[%w+.-]*://[^/]*(/.*)$")
		if not path then
			return nil
		end
	end
	path = gsub(path, "%%(%x%x)", unescape)
	local segments, last = {}, ""
	for segment in gmatch(path, "/([^/]*)") do
		if segment == ".." then
			segments[#segments] = nil
		elseif segment ~= "" and segment ~= "." then
			segments[#segments + 1] = segment
		end
		last = segment
	end
	local result = "/" .. concat(segments, "/")
	if #segments > 0 and (last == "" or last == "." or last == "..") then
		result = result .. "/"
	end
	return result
end

-- bw is ctx.bw. Returns nil when there is no "%2F" in the path or both readings agree. Computed once per
-- request ; a request without "%2F" only pays the search.
return function(bw)
	local cached = bw.segment_path
	if cached == nil then
		local request_uri = bw.request_uri
		cached = false
		if request_uri and has_encoded_slash(request_uri) then
			local path = build(request_uri)
			if path and path ~= bw.uri then
				cached = path
			end
		end
		bw.segment_path = cached
	end
	return cached or nil
end
