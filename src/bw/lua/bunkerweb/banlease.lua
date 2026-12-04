local cjson = require("cjson")
local ipaddr = require("bunkerweb.ipaddr")
local random = require("resty.random")
local rstring = require("resty.string")

local decode = cjson.decode
local encode = cjson.encode
local format = string.format
local byte = string.byte
local char = string.char
local floor = math.floor
local concat = table.concat
local ngx = ngx
local ip_key = ipaddr.key

-- Every function below that takes an ip names it by its canonical identity (RFC 5952 text, an IPv4-mapped IPv6
-- address is its IPv4 address), so that one address is one lease, epoch and marker whatever spelling reached it.
local banlease = {}

banlease.RANK = { explicit_service = 1, explicit_global = 2, lease_service = 3, lease_global = 4 }

local REASON_IDS = {
	["crowdsec"] = "crowdsec",
	["bad behavior"] = "bad_behavior",
	["manual"] = "manual",
	["ui"] = "ui",
	["api"] = "api",
}
local KNOWN_IDS = {}
for _, id in pairs(REASON_IDS) do
	KNOWN_IDS[id] = true
end

function banlease.reason_id(reason)
	return REASON_IDS[reason]
end

function banlease.is_known_id(id)
	return KNOWN_IDS[id] == true
end

function banlease.lease_key(ip, service)
	ip = ip_key(ip)
	if service then
		return "bans_cs_service_" .. service .. "_ip_" .. ip
	end
	return "bans_cs_ip_" .. ip
end

function banlease.is_lease_key(key)
	return key:sub(1, 8) == "bans_cs_"
end

function banlease.meta()
	return ngx.shared.bans_meta
end

local EPOCH_KEY_TTL = 86400

-- Every write to bans_meta uses safe_set/safe_add, so nothing in this dict is ever evicted to make room: when the
-- dict is full a write fails instead. epoch_seq therefore never disappears and never repeats a value.
-- A missing epoch_seq (first use) is created once with safe_add; a failed creation means "no epochs" (fail open).
local function next_seq(dict)
	local seq = dict:incr("epoch_seq", 1)
	if seq then
		return seq
	end
	dict:safe_add("epoch_seq", 0)
	return dict:incr("epoch_seq", 1)
end

local function get_epoch(prefix, ip, create)
	local dict = banlease.meta()
	if not dict then
		return nil
	end
	ip = ip_key(ip)
	local key = prefix .. ip
	local value = dict:get(key)
	if value ~= nil or not create then
		return value
	end
	local seq, err = next_seq(dict)
	if not seq then
		return nil, err
	end
	local ok = dict:safe_add(key, seq, EPOCH_KEY_TTL)
	if not ok then
		return dict:get(key)
	end
	return seq
end

-- Always creates the key. On any failure the key is deleted (delete never needs memory): a missing epoch never
-- equals a captured one, so every holder of the old value is fenced.
local function bump_epoch(prefix, ip)
	local dict = banlease.meta()
	if not dict then
		return nil, "no bans_meta dict"
	end
	ip = ip_key(ip)
	local key = prefix .. ip
	local seq, err = next_seq(dict)
	if seq then
		local ok, set_err = dict:safe_set(key, seq, EPOCH_KEY_TTL)
		if ok then
			return seq
		end
		err = set_err
	end
	dict:delete(key)
	return nil, err
end

-- Create-only: nil when the key already exists (another worker created it) or cannot be written
function banlease.create_lease_epoch(ip)
	local dict = banlease.meta()
	if not dict then
		return nil
	end
	local seq = next_seq(dict)
	if not seq or not dict:safe_add("le_" .. ip_key(ip), seq, EPOCH_KEY_TTL) then
		return nil
	end
	return seq
end

function banlease.lease_epoch(ip, create)
	return get_epoch("le_", ip, create)
end

function banlease.marker_epoch(ip, create)
	return get_epoch("me_", ip, create)
end

function banlease.bump_lease_epoch(ip)
	return bump_epoch("le_", ip)
end

function banlease.bump_marker_epoch(ip)
	return bump_epoch("me_", ip)
end

-- Explicit ban mutations: only fence markers that can exist, so nothing is allocated while TLS drop is off
function banlease.bump_marker_epoch_if_present(ip)
	local dict = banlease.meta()
	if not dict or dict:get("me_" .. ip_key(ip)) == nil then
		return nil
	end
	return bump_epoch("me_", ip)
end

function banlease.read_marker(service, ip)
	local dict = banlease.meta()
	if not dict then
		return nil
	end
	local raw = dict:get("rs_" .. (service or "") .. "_" .. ip_key(ip))
	if not raw then
		return nil
	end
	local ok, marker = pcall(decode, raw)
	if not ok or type(marker) ~= "table" then
		return nil
	end
	return marker
end

function banlease.write_marker(service, ip, id, rank, epoch, ttl)
	local dict = banlease.meta()
	if not dict then
		return false
	end
	return dict:safe_set(
		"rs_" .. (service or "") .. "_" .. ip_key(ip),
		encode({ id = id, rank = rank, epoch = epoch }),
		ttl
	) and true or false
end

-- Port of ngx_inet6_ntop: the text nginx prints for an IPv6 $remote_addr. It compresses the first longest run of
-- two or more zero words and writes the last 32 bits in dotted form for ::a.b.c.d and ::ffff:a.b.c.d.
local function inet6_ntop(packed)
	local p = { byte(packed, 1, 16) }
	local zero, last, max, n = -1, -1, 1, 0
	for i = 0, 14, 2 do
		if p[i + 1] ~= 0 or p[i + 2] ~= 0 then
			if max < n then
				zero, max = last, n
			end
			n = 0
		else
			if n == 0 then
				last = i
			end
			n = n + 1
		end
	end
	if max < n then
		zero, max = last, n
	end
	local parts, count = {}, 0
	n = 16
	if zero == 0 then
		if (max == 5 and p[11] == 0xff and p[12] == 0xff) or max == 6 or (max == 7 and p[15] ~= 0 and p[16] ~= 1) then
			n = 12
		end
		count = count + 1
		parts[count] = ":"
	end
	local i = 0
	while i < n do
		if i == zero then
			count = count + 1
			parts[count] = ":"
			i = i + max * 2
		else
			count = count + 1
			parts[count] = format("%x", p[i + 1] * 256 + p[i + 2])
			if i < 14 then
				count = count + 1
				parts[count] = ":"
			end
			i = i + 2
		end
	end
	if n == 12 then
		count = count + 1
		parts[count] = format("%d.%d.%d.%d", p[13], p[14], p[15], p[16])
	end
	return concat(parts)
end

function banlease.format_raw_addr(packed, family)
	if type(packed) ~= "string" then
		return nil, "no address"
	end
	if family == "inet" and #packed == 4 then
		return format("%d.%d.%d.%d", byte(packed, 1, 4))
	end
	if family ~= "inet6" or #packed ~= 16 then
		return nil, "unsupported address family"
	end
	-- an IPv4-mapped peer of a dual-stack listener stays IPv6 in $remote_addr (::ffff:a.b.c.d)
	return inet6_ntop(packed)
end

-- Port of ngx_inet_addr, which ngx_parse_addr tries before IPv6: unlike inet_pton it takes leading zeros and
-- empty octets, and it refuses 255.255.255.255 because that value is INADDR_NONE.
local function inet_addr(text)
	local addr, octet, dots = 0, 0, 0
	for i = 1, #text do
		local c = byte(text, i)
		if c >= 48 and c <= 57 then
			octet = octet * 10 + c - 48
			if octet > 255 then
				return nil
			end
		elseif c == 46 and dots < 3 then
			addr = addr * 256 + octet
			octet = 0
			dots = dots + 1
		else
			return nil
		end
	end
	if dots ~= 3 then
		return nil
	end
	addr = addr * 256 + octet
	if addr == 4294967295 then
		return nil
	end
	return format("%d.%d.%d.%d", floor(addr / 16777216), floor(addr / 65536) % 256, floor(addr / 256) % 256, addr % 256)
end

-- The PROXY source address spelled exactly as nginx's realip module leaves it in $remote_addr, which every ban and
-- whitelist key uses: ngx_parse_addr, then ngx_sock_ntop. An IPv4-mapped address stays IPv6 there.
local function canonical_addr(text)
	local v4 = inet_addr(text)
	if v4 then
		return v4
	end
	if text:find("[", 1, true) then
		return nil -- resty.ipmatcher strips brackets, nginx does not
	end
	-- ngx_inet6_addr reads an embedded IPv4 tail with ngx_inet_addr (leading zeros, empty octets), inet_pton does not
	local head, tail = text:match("^(.*:)(%d%d?%d?%d?%.[%d%.]*)$")
	if head then
		tail = inet_addr(tail)
		if not tail then
			return nil
		end
		text = head .. tail
	end
	local v6 = require("resty.ipmatcher").parse_ipv6(text)
	if not v6 then
		return nil
	end
	local bytes = {}
	for i = 1, 4 do
		local n = v6[i]
		bytes[#bytes + 1] = char(floor(n / 16777216) % 256, floor(n / 65536) % 256, floor(n / 256) % 256, n % 256)
	end
	return inet6_ntop(concat(bytes))
end

local trusted_matchers = {}

local function peer_in_trusted_networks(peer, trusted)
	local matcher = trusted_matchers[trusted]
	if not matcher then
		local networks = {}
		for network in trusted:gmatch("%S+") do
			networks[#networks + 1] = network
		end
		if #networks == 0 then
			return false
		end
		matcher = require("resty.ipmatcher").new(networks)
		if not matcher then
			return nil
		end
		trusted_matchers[trusted] = matcher
	end
	return matcher:match(peer)
end

-- Keep nginx's realip address selection and expose the socket peer's CIDR match separately.
local function resolve_proxy_peer(peer, trusted)
	if not peer then
		return nil, false
	end
	local text, err = require("ngx.ssl").proxy_protocol_addr()
	local is_trusted, match_err = peer_in_trusted_networks(peer, trusted)
	if err then
		return nil, is_trusted == true
	end
	if not text then
		return peer, is_trusted == true
	end
	if is_trusted == nil or match_err then
		return nil, false
	end
	if not is_trusted then
		return peer, false
	end
	return canonical_addr(text), true
end

function banlease.proxy_protocol_client_ip(peer, trusted)
	local ip = resolve_proxy_peer(peer, trusted)
	return ip
end

function banlease.new_incarnation()
	local bytes = random.bytes(16, true)
	if not bytes then
		return nil, "no random bytes"
	end
	return rstring.to_hex(bytes)
end

-- The Redis epoch lives 7 days (604800 s) and is renewed by every bump or promotion.
-- KEYS[1] epoch, KEYS[2] lease ; ARGV[1] captured epoch ("" = checked and absent), ARGV[2] new incarnation,
-- ARGV[3] lease value, ARGV[4] ttl
local PROMOTE_SCRIPT = [[
	local cur = redis.call("GET", KEYS[1])
	if not cur then
		if ARGV[1] ~= "" then return "stale" end -- the epoch existed at capture and vanished since: fence
		redis.call("SET", KEYS[1], ARGV[2] .. ":1", "EX", 604800)
		redis.call("SET", KEYS[2], ARGV[3], "EX", tonumber(ARGV[4]))
		return "ok"
	end
	if cur ~= ARGV[1] then return "stale" end
	redis.call("SET", KEYS[2], ARGV[3], "EX", tonumber(ARGV[4]))
	return "ok"
]]

-- KEYS[1] epoch, KEYS[2] optional lease ; ARGV[1] new incarnation
local BUMP_SCRIPT = [[
	local cur = redis.call("GET", KEYS[1])
	local inc, n = nil, nil
	if cur then inc, n = string.match(cur, "^(.+):(%d+)$") end
	if inc then
		redis.call("SET", KEYS[1], inc .. ":" .. (tonumber(n) + 1), "EX", 604800)
	else
		redis.call("SET", KEYS[1], ARGV[1] .. ":1", "EX", 604800)
	end
	if KEYS[2] then redis.call("DEL", KEYS[2]) end
	return 1
]]

local PROVENANCE_FIELDS = { "id", "origin", "scenario", "type", "scope", "value", "expires_at", "remediation" }
local MAX_DECISIONS = 10
local MAX_REASON_DATA = 4096

function banlease.build_lease(evidence, now, refresh)
	if type(evidence) ~= "table" or evidence.source ~= "lapi" or evidence.remediation ~= "ban" then
		return nil, "not a LAPI ban"
	end
	local decisions = type(evidence.decisions) == "table" and evidence.decisions or {}
	local ban_expires
	for _, decision in ipairs(decisions) do
		if
			decision.remediation == "ban"
			and decision.id ~= nil
			and type(decision.expires_at) == "number"
			and decision.expires_at > now
			and (not ban_expires or decision.expires_at > ban_expires)
		then
			ban_expires = decision.expires_at
		end
	end
	if not ban_expires then
		return nil, "no live ban decision"
	end
	-- Never 0: a zero TTL means permanent
	local ttl = math.max(1, math.floor(math.min(ban_expires - now, refresh)))
	local provenance = {}
	for i = 1, math.min(#decisions, MAX_DECISIONS) do
		local row = {}
		for _, field in ipairs(PROVENANCE_FIELDS) do
			row[field] = decisions[i][field]
		end
		provenance[i] = row
	end
	return ttl,
		{
			version = 1,
			source = "lapi",
			lease = true,
			instance = evidence.instance,
			connection = evidence.connection,
			service_scope = evidence.service_scope,
			remediation = "ban",
			captured_at = evidence.captured_at,
			decisions = provenance,
		}
end

-- reason_data of a listed row is at most MAX_REASON_DATA bytes once encoded: the last decisions go first, then
-- everything but the identifying fields.
function banlease.cap_reason_data(reason_data)
	if type(reason_data) ~= "table" then
		return {}
	end
	local ok, encoded = pcall(encode, reason_data)
	if ok and #encoded <= MAX_REASON_DATA then
		return reason_data
	end
	local decisions = reason_data.decisions
	if ok and type(decisions) == "table" then
		while #decisions > 0 and #encoded > MAX_REASON_DATA do
			decisions[#decisions] = nil
			ok, encoded = pcall(encode, reason_data)
			if not ok then
				break
			end
		end
		if ok and #encoded <= MAX_REASON_DATA then
			return reason_data
		end
	end
	return {
		version = reason_data.version,
		lease = reason_data.lease,
		instance = reason_data.instance,
		connection = reason_data.connection,
		service_scope = reason_data.service_scope,
		truncated = true,
	}
end

-- The GET /bans row of a decoded ban or lease. A permanent ban reports exp 0.
function banlease.ban_row(kind, ip, service, ban_scope, data, ttl)
	if data.permanent then
		ttl = 0
	end
	return {
		ip = ip,
		reason = data.reason,
		service = service or data.service,
		date = data.date,
		country = data.country,
		ban_scope = ban_scope,
		exp = math.floor(ttl),
		permanent = data.permanent or false,
		kind = kind,
		reason_data = banlease.cap_reason_data(data.reason_data),
	}
end

local function use_redis()
	local value, err = require("bunkerweb.utils").get_variable("USE_REDIS", false)
	if not value then
		return nil, "can't get USE_REDIS variable : " .. tostring(err)
	end
	return value == "yes"
end

-- One EVAL on a fresh connection. Returns the reply, or nil and the reason.
local function redis_eval(script, keys, argv)
	local store = require("bunkerweb.clusterstore"):new()
	local ok, err = store:connect()
	if not ok then
		return nil, err
	end
	local args = { script, #keys }
	for _, key in ipairs(keys) do
		args[#args + 1] = key
	end
	for _, arg in ipairs(argv) do
		args[#args + 1] = arg
	end
	local reply, call_err = store:call("eval", unpack(args))
	store:close()
	if type(reply) ~= "string" and type(reply) ~= "number" then
		return nil, call_err or "unexpected reply"
	end
	return reply
end

local function scoped_service(service, ban_scope)
	return ban_scope == "service" and service or nil
end

function banlease.promote_lease(ip, service, ban_scope, ttl, reason_data, country, captured)
	ip = ip_key(ip)
	-- A missing epoch never equals a captured one: no epoch means no lease
	local current = banlease.lease_epoch(ip, false)
	if type(captured) ~= "table" or current == nil or current ~= captured.lease_epoch then
		return false, "stale"
	end
	local key = banlease.lease_key(ip, scoped_service(service, ban_scope))
	local value = encode({
		reason = "crowdsec",
		service = service or "unknown",
		date = os.time(),
		country = country or "local",
		ban_scope = ban_scope,
		reason_data = reason_data,
		permanent = false,
		kind = "crowdsec_lease",
		lease_epoch = captured.lease_epoch,
	})
	local status = "written"
	local redis_on, err = use_redis()
	if redis_on == nil then
		return false, err
	end
	if redis_on then
		if captured.redis_epoch == nil then
			status = "local_only"
		else
			local incarnation, inc_err = banlease.new_incarnation()
			if not incarnation then
				return false, inc_err
			end
			local rediskeys = require("bunkerweb.rediskeys")
			local cluster = rediskeys.cluster_mode()
			local reply = redis_eval(PROMOTE_SCRIPT, { rediskeys.cs_epoch(ip, cluster), rediskeys.ban(key, cluster) }, {
				captured.redis_epoch or "",
				incarnation,
				value,
				ttl,
			})
			if reply == "stale" then
				return false, "stale"
			elseif reply ~= "ok" then
				status = "local_only"
			end
		end
	end
	-- The Redis call yielded: a removal that ran meanwhile wins
	if banlease.lease_epoch(ip, false) ~= captured.lease_epoch then
		return false, "stale"
	end
	local ok, set_err = require("bunkerweb.datastore"):new():set_with_retries(key, value, ttl)
	if not ok then
		return false, "datastore:set_with_retries() error : " .. tostring(set_err)
	end
	local meta = banlease.meta()
	if meta then
		if service then
			meta:delete("rs_" .. service .. "_" .. ip)
		end
		meta:delete("rs__" .. ip)
	end
	return true, status
end

function banlease.bump_redis_epoch(ip)
	ip = ip_key(ip)
	local redis_on, err = use_redis()
	if redis_on == nil then
		return false, err
	end
	if not redis_on then
		return true
	end
	local incarnation, inc_err = banlease.new_incarnation()
	if not incarnation then
		return false, inc_err
	end
	local rediskeys = require("bunkerweb.rediskeys")
	local reply, redis_err = redis_eval(
		BUMP_SCRIPT,
		{ rediskeys.cs_epoch(ip, rediskeys.cluster_mode()) },
		{ incarnation }
	)
	if not reply then
		return false, redis_err
	end
	return true
end

function banlease.remove_lease(ip, service, ban_scope)
	ip = ip_key(ip)
	local key = banlease.lease_key(ip, scoped_service(service, ban_scope))
	-- Before anything that can yield
	banlease.bump_lease_epoch(ip)
	banlease.bump_marker_epoch(ip)
	require("bunkerweb.datastore"):new():delete(key)
	local detail = { redis = "disabled" }
	local failure
	local redis_on, err = use_redis()
	if redis_on == nil then
		failure = err
	elseif redis_on then
		local incarnation, inc_err = banlease.new_incarnation()
		if incarnation then
			local rediskeys = require("bunkerweb.rediskeys")
			local cluster = rediskeys.cluster_mode()
			local reply, redis_err = redis_eval(
				BUMP_SCRIPT,
				{ rediskeys.cs_epoch(ip, cluster), rediskeys.ban(key, cluster) },
				{ incarnation }
			)
			if reply then
				detail.redis = "deleted"
			else
				failure = "redis: " .. tostring(redis_err)
			end
		else
			failure = "redis: " .. tostring(inc_err)
		end
	end
	-- A promotion or a lookup that yielded around the removal must find the epochs moved
	banlease.bump_lease_epoch(ip)
	banlease.bump_marker_epoch(ip)
	if failure then
		return false, failure
	end
	return true, detail
end

-- The local lease copy first (it only counts while its epoch is current), else with Redis on an exact read of that
-- one key. Returns the row, or nil and the error, plus whether Redis was read.
function banlease.lookup_lease(ip, service, ban_scope)
	ip = ip_key(ip)
	local scope_service = scoped_service(service, ban_scope)
	local key = banlease.lease_key(ip, scope_service)
	local datastore = require("bunkerweb.datastore"):new()
	local raw = datastore:get(key)
	if raw then
		local ok, data = pcall(decode, raw)
		if ok and type(data) == "table" then
			local epoch = banlease.lease_epoch(ip, false)
			local valid = not banlease.meta() or (epoch ~= nil and data.lease_epoch == epoch)
			local ttl_ok, ttl = datastore:ttl(key)
			if valid and ttl_ok then
				local row = banlease.ban_row("crowdsec_lease", ip, scope_service, ban_scope, data, ttl)
				row.source = "local"
				return row, nil, false
			end
		end
	end
	local redis_on, err = use_redis()
	if redis_on == nil then
		return nil, err, false
	end
	if not redis_on then
		return nil, nil, false
	end
	local rediskeys = require("bunkerweb.rediskeys")
	local store = require("bunkerweb.clusterstore"):new()
	local connected, connect_err = store:connect()
	if not connected then
		return nil, "can't connect to redis : " .. tostring(connect_err), true
	end
	local redis_key = rediskeys.ban(key, rediskeys.cluster_mode())
	local value, get_err = store:call("get", redis_key)
	if value == nil or value == false then
		store:close()
		return nil, "redis GET failed : " .. tostring(get_err), true
	end
	if value == ngx.null then
		store:close()
		return nil, nil, true
	end
	local ttl, ttl_err = store:call("ttl", redis_key)
	store:close()
	if type(ttl) ~= "number" then
		return nil, "redis TTL failed : " .. tostring(ttl_err), true
	end
	-- -2: the key expired between the two calls
	if ttl == -2 then
		return nil, nil, true
	end
	local ok, data = pcall(decode, value)
	if not ok or type(data) ~= "table" then
		return nil, "can't decode the lease from redis", true
	end
	local row = banlease.ban_row("crowdsec_lease", ip, scope_service, ban_scope, data, math.max(ttl, 0))
	row.source = "redis"
	return row, nil, true
end

-- ClientHello drop. Nothing below may yield: no Redis, no cosocket, no mlcache callback, no resty.lock, no sleep, no
-- ngx.var. Every unknown means "do not drop": the access phase stays authoritative.
-- Returns "drop" | "detect" | nil, the canonical reason id and the client IP.
-- "trusted" is only set when real IP is configured for the PROXY protocol: the networks allowed to send the header.
-- Otherwise a PROXY protocol or header based real IP means the client IP is unknown here: skip.
local function decide(service, proxy_protocol, real_ip, trusted)
	if not trusted and (proxy_protocol or real_ip) then
		return nil
	end
	local utils = require("bunkerweb.utils")
	local ctx = service and { bw = { server_name = service } } or nil
	local reasons = utils.get_variable("BANS_TLS_DROP_REASONS", service ~= nil, ctx)
	if reasons == nil or reasons == "" then
		return nil -- off, or unreadable: fail open
	end
	local redis_on = utils.get_variable("USE_REDIS", false)
	if redis_on == nil then
		return nil
	end
	local security_mode = utils.get_variable("SECURITY_MODE", service ~= nil, ctx)
	if security_mode == nil then
		return nil
	end
	-- QUIC transport parameters: never dropped here in this release, the access phase enforces the ban
	local quic, quic_err = require("ngx.ssl.clienthello").get_client_hello_ext(57)
	if quic or quic_err then
		return nil
	end
	local ip = banlease.format_raw_addr(require("ngx.ssl").raw_client_addr())
	if trusted then
		ip = banlease.proxy_protocol_client_ip(ip, trusted)
	end
	if not ip then
		return nil
	end
	ip = ip_key(ip)
	local banned, reason, rank = utils.is_banned_local(ip, service)
	if banned == nil then
		return nil
	end
	local id
	if redis_on == "yes" then
		-- A local hit cannot prove that no better ban lives only in Redis: only the resolved marker, written by the
		-- access phase after its full lookup, counts, and a missing epoch never matches.
		local marker = banlease.read_marker(service or "", ip)
		local current = marker and banlease.marker_epoch(ip, false)
		if not marker or current == nil or marker.epoch ~= current then
			return nil
		end
		id = marker.id
		if banned and rank < marker.rank then
			id = banlease.reason_id(reason)
		end
	elseif banned then
		id = banlease.reason_id(reason)
	end
	if not id or not (" " .. reasons .. " "):find(" " .. id .. " ", 1, true) then
		return nil
	end
	local dict = banlease.meta()
	local memo = "wl_" .. (service or "") .. "_" .. ip
	if dict and dict:get(memo) then
		return nil
	end
	local whitelisted = utils.is_ip_whitelisted(ip, service, { local_only = true })
	if whitelisted ~= false then
		-- Only a positive result is remembered: a stale one lets the handshake through, the access phase decides
		if whitelisted == true and dict then
			dict:safe_set(memo, true, 10)
		end
		return nil
	end
	if security_mode == "detect" then
		return "detect", id, ip
	end
	return "drop", id, ip
end

function banlease.tls_drop_decision(service, proxy_protocol, real_ip, trusted)
	local ok, verdict, id, ip = pcall(decide, service, proxy_protocol, real_ip, trusted)
	if not ok then
		return nil
	end
	return verdict, id, ip
end

-- Capability flag for plugins: the core calls a module-level client_hello(hello) of the plugins that export one
banlease.CLIENT_HELLO_PLUGIN_HOOK = 1

-- Per worker, built once by init_worker: the plugins that export client_hello, in PLUGINS_ORDER_SSL_CLIENT_HELLO order
local hello_plugins, hello_plugin_ids = {}, {}

-- Keeps the plugins of the ssl_client_hello order whose main module exports a client_hello function. The module
-- references are stored here: nothing is required, built or looked up per handshake. Returns the registered ids.
function banlease.register_client_hello_plugins(plugin_ids)
	local list, ids, registered = {}, {}, {}
	for _, id in ipairs(plugin_ids or {}) do
		if not ids[id] then
			local ok, module = pcall(require, id .. "/" .. id)
			if ok and type(module) == "table" and type(module.client_hello) == "function" then
				list[#list + 1] = { id = id, fn = module.client_hello }
				ids[id] = true
				registered[#registered + 1] = id
			elseif not ok and not tostring(module):find("not found", 1, true) then
				ngx.log(ngx.WARN, "[BANS] can't load plugin ", id, " for the ClientHello hook : ", tostring(module))
			end
		end
	end
	hello_plugins, hello_plugin_ids = list, ids
	return registered
end

-- True when the plugin is called through client_hello(): the default server's legacy loop skips it
function banlease.is_client_hello_plugin(id)
	return hello_plugin_ids[id] == true
end

local function plain_reason(reason)
	if type(reason) ~= "string" then
		return ""
	end
	return (reason:sub(1, 256):gsub("%c", " "))
end

-- Nothing below may yield either (same rule as decide): shared dict calls, ngx.ssl and the plugins' own functions.
-- Any error, or any verdict but "drop" and "detect", means "do not drop".
-- Returns true when a plugin dropped the handshake; the caller exits, outside the pcall.
local function run_client_hello_plugins(service, proxy_protocol, real_ip, trusted)
	local packed, family = require("ngx.ssl").raw_client_addr()
	if not packed then
		return false
	end
	local quic, quic_err = require("ngx.ssl.clienthello").get_client_hello_ext(57)
	if quic_err then
		return false
	end
	-- Behind a PROXY protocol header or a header based real IP the peer is not the client, unless its networks are
	-- trusted and nginx's own rule picks the PROXY address
	local ip
	local peer_trusted = false
	if trusted or not (proxy_protocol or real_ip) then
		ip = banlease.format_raw_addr(packed, family)
		if ip and trusted then
			ip, peer_trusted = resolve_proxy_peer(ip, trusted)
		end
		ip = ip and ip_key(ip) or nil
	end
	local hello = {
		service = service,
		ip = ip,
		raw = packed,
		family = family,
		quic = quic ~= nil,
		proxy_protocol = proxy_protocol and true or false,
		real_ip = real_ip and true or false,
		trusted = trusted,
		peer_trusted = peer_trusted,
	}
	local dict = banlease.meta()
	local who = ip or "an unknown address"
	for _, plugin in ipairs(hello_plugins) do
		local ok, verdict, reason = pcall(plugin.fn, hello)
		if not ok then
			if dict and dict:safe_add("te_" .. plugin.id, true, 60) then
				ngx.log(ngx.ERR, "[BANS] plugin ", plugin.id, " client_hello() failed : ", tostring(verdict))
			end
		elseif verdict == "detect" then
			if dict and dict:safe_add("tp_detect_" .. plugin.id .. "_" .. who, true, 60) then
				ngx.log(
					ngx.WARN,
					"[BANS] detect mode: plugin ",
					plugin.id,
					" would drop ",
					who,
					" at the TLS ClientHello : ",
					plain_reason(reason)
				)
			end
		elseif verdict == "drop" then
			local metrics = ngx.shared.metrics_datastore
			if metrics then
				-- No "_counter_" in the name: the metrics timer never restores or overwrites it
				metrics:incr("tls_drops_plugin_" .. plugin.id .. "_" .. ngx.worker.id(), 1, 0)
			end
			if dict and dict:safe_add("tp_" .. plugin.id .. "_" .. who, true, 60) then
				ngx.log(
					ngx.WARN,
					"[BANS] plugin ",
					plugin.id,
					" dropped ",
					who,
					" at the TLS ClientHello : ",
					plain_reason(reason)
				)
			end
			return true
		end
	end
	return false
end

function banlease.tls_drop_hook(service, proxy_protocol, real_ip, trusted)
	local verdict, id, ip = banlease.tls_drop_decision(service, proxy_protocol, real_ip, trusted)
	if verdict then
		local dict = banlease.meta()
		local warn = dict and dict:safe_add("tw_" .. ip, true, 60)
		if verdict == "detect" then
			if warn then
				ngx.log(ngx.WARN, "[BANS] detect mode: would drop banned IP ", ip, " (", id, ") at the TLS ClientHello")
			end
		else
			local metrics = ngx.shared.metrics_datastore
			if metrics then
				-- No "_counter_" in the name: the metrics timer never restores or overwrites it
				metrics:incr("tls_drops_" .. id .. "_" .. ngx.worker.id(), 1, 0)
			end
			if warn then
				ngx.log(ngx.WARN, "[BANS] dropped banned IP ", ip, " (", id, ") at the TLS ClientHello")
			end
			ngx.exit(ngx.ERROR)
			return true
		end
	end
	-- Not dropped by the core, in both modes and whatever BANS_TLS_DROP_REASONS says: the plugins get their turn
	if #hello_plugins == 0 then
		return
	end
	local ok, dropped = pcall(run_client_hello_plugins, service, proxy_protocol, real_ip, trusted)
	if ok and dropped then
		ngx.exit(ngx.ERROR)
		return true
	end
end

return banlease
