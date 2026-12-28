-- How the shared CrowdSec decision cache is partitioned between the per-service
-- bouncer instances.
--
-- All instances share the single crowdsec_cache dict, so services pointing at
-- different Local APIs need disjoint key spaces or they read each other's decisions.
-- The prefix for a given Local API is derived from a hash of that API alone, never
-- from the position of that API among the others configured. Positional prefixes
-- (index 1, 2, ... in sorted order) shift for every service the moment any other
-- service's Local API is added, removed or replaced, so a reload can silently point
-- an untouched service at another service's cached decisions. A hash-derived prefix
-- for one Local API never changes because a sibling configuration changed, so no
-- flush of the shared dict is ever required on a mapping change either.

local cache_partition = {}

local sha256 = require "resty.sha256"
local to_hex = require("resty.string").to_hex
local encode = require("cjson").encode

-- The decisions source a rendered configuration reads: its Local API, narrowed by the scenario filters when
-- there are any. Services share a cache namespace only when they pull the very same decisions, so two services on
-- one Local API with different filters must not see each other's decisions. Without filters this is the bare
-- Local API URL, and so is the namespace every unfiltered deployment already has.
-- The filters end the string with a line break, which normalize leaves alone.
function cache_partition.endpoint(api_url, containing, not_containing)
	containing, not_containing = containing or "", not_containing or ""
	if api_url == "" or (containing == "" and not_containing == "") then
		return api_url
	end
	return cache_partition.normalize(api_url) .. "\n" .. containing .. "\n" .. not_containing .. "\n"
end

-- The decisions source a rendered configuration targets. Matched line by line, anchored, so
-- APPSEC_URL is never mistaken for it. Returns "" when the configuration has no Local API.
function cache_partition.api_url(content)
	local values = {}
	for line in content:gmatch("[^\n]+") do
		local key, value = line:match("^%s*([A-Z_]+)%s*=%s*(.-)%s*$")
		if key == "API_URL" or key == "SCENARIOS_CONTAINING" or key == "SCENARIOS_NOT_CONTAINING" then
			values[key] = values[key] or value
		end
	end
	return cache_partition.endpoint(values.API_URL or "", values.SCENARIOS_CONTAINING, values.SCENARIOS_NOT_CONTAINING)
end

-- Trailing slashes are the only variance seen in practice between equivalent
-- Local API URLs (env value vs. rendered default), so they are the only thing
-- normalized before hashing.
function cache_partition.normalize(api_url)
	return (api_url:gsub("/+$", ""))
end

function cache_partition.hash(str)
	local hash = assert(sha256:new())
	assert(hash:update(str))
	return to_hex(assert(hash:final()))
end

function cache_partition.fingerprint(conf)
	local policy = {
		cache_partition.normalize(conf.API_URL or ""),
		cache_partition.hash(conf.API_KEY or ""),
		conf.BOUNCING_ON_TYPE or "",
		conf.FALLBACK_REMEDIATION or "",
		conf.MODE or "",
		conf.CACHE_EXPIRATION or "",
	}
	-- The scenario filters decide which decisions are stored, so a change must not reuse a snapshot
	-- built under the old ones. Left out while empty, so the fingerprint of an unfiltered configuration
	-- is the one it had before the filters existed and an upgrade does not resync every snapshot.
	local containing, not_containing = conf.SCENARIOS_CONTAINING or "", conf.SCENARIOS_NOT_CONTAINING or ""
	if containing ~= "" or not_containing ~= "" then
		table.insert(policy, containing)
		table.insert(policy, not_containing)
	end
	return cache_partition.hash(encode(policy))
end

-- Who the Local API takes a pull for: it keeps one stream position per bouncer, which is one credential seen from one
-- address. Every client certificate counts as the same credential here, at the price of full pulls that may not be
-- needed.
function cache_partition.pull_identity(conf)
	local credential = conf.USE_TLS_AUTH == "true" and "tls" or "key:" .. (conf.API_KEY or "")
	return cache_partition.normalize(conf.API_URL or "") .. "\n" .. credential
end

-- One prefix can serve several private bouncers; their shared policy must not alternate on each pull.
-- Also returns the identities that pull for more than one cache (different scenario filters): each such pull moves
-- the single stream position on, so the other cache would never be told what that pull carried.
function cache_partition.fingerprints(configs)
	local policies, fingerprints = {}, {}
	local pulled, shared = {}, {}
	for _, conf in ipairs(configs) do
		local api = cache_partition.normalize(
			cache_partition.endpoint(conf.API_URL or "", conf.SCENARIOS_CONTAINING, conf.SCENARIOS_NOT_CONTAINING)
		)
		policies[api] = policies[api] or {}
		policies[api][cache_partition.fingerprint(conf)] = true
		if conf.MODE == "stream" and (conf.API_URL or "") ~= "" then
			local identity = cache_partition.pull_identity(conf)
			if pulled[identity] and pulled[identity] ~= api then
				shared[identity] = true
			end
			pulled[identity] = api
		end
	end
	for api, policies_for_api in pairs(policies) do
		local hashes = {}
		for hash in pairs(policies_for_api) do
			table.insert(hashes, hash)
		end
		table.sort(hashes)
		fingerprints[api] = cache_partition.hash(table.concat(hashes))
	end
	return fingerprints, shared
end

-- The cache key prefix for one Local API URL, independent of every other API
-- configured elsewhere in the fleet.
function cache_partition.prefix_for(api_url)
	-- Never trust legacy 32-bit namespaces after a reload. Old decisions expire
	-- naturally; a dict-wide flush would disrupt other workers and endpoints.
	return "v2|" .. cache_partition.hash(cache_partition.normalize(api_url)) .. "|"
end

function cache_partition.challenge_prefix(scope, content, captcha_template)
	-- Length framing prevents ambiguous concatenation; configuration changes
	-- invalidate challenges when a provider, key or policy changes.
	return "captcha-v2|"
		.. cache_partition.hash(#scope .. ":" .. scope .. #content .. ":" .. content .. (captcha_template or ""))
		.. "|"
end

-- Map of Local API -> cache key prefix, plus how many distinct Local APIs were seen.
--
-- Configurations without a Local API are never counted and never get a prefix: they
-- do no decision lookup at all, so they cannot bleed into anything, and counting them
-- would penalise the common "AppSec everywhere, Local API on a subset" fleet with a
-- partition it does not need. Every configuration that does have a Local API gets a
-- prefix, even when it is the only one configured, so adding a second Local API later
-- never changes the key space of the first.
function cache_partition.prefixes(api_urls)
	local prefixes = {}
	local distinct = {}
	local owners = {}
	local count = 0
	for _, api_url in ipairs(api_urls) do
		if api_url ~= "" and not prefixes[api_url] then
			local normalized = cache_partition.normalize(api_url)
			local prefix = cache_partition.prefix_for(normalized)
			if owners[prefix] and owners[prefix] ~= normalized then
				return nil, "CrowdSec cache namespace collision"
			end
			owners[prefix] = normalized
			if not distinct[normalized] then
				distinct[normalized] = true
				count = count + 1
			end
			prefixes[api_url] = prefix
		end
	end
	return prefixes, count
end

return cache_partition
