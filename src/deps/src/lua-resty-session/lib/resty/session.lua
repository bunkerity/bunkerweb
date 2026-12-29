---
-- Session library.
--
-- The session library provides HTTP session management capabilities for OpenResty based
-- applications, libraries and proxies.
--
-- @module resty.session


local require = require


local clear_request_header = ngx.req.clear_header
local set_request_header = ngx.req.set_header
local setmetatable = setmetatable
local http_time = ngx.http_time
local tostring = tostring
local tonumber = tonumber
local select = select
local assert = assert
local remove = table.remove
local insert = table.insert
local header = ngx.header
local error = error
local time = ngx.time
local byte = string.byte
local find = string.find
local type = type
local sub = string.sub
local fmt = string.format
local var = ngx.var
local log = ngx.log
local max = math.max
local min = math.min


local utils = require("resty.session.utils")
local derive_aes_gcm_256_key_and_iv = utils.derive_aes_gcm_256_key_and_iv
local derive_hmac_sha256_key = utils.derive_hmac_sha256_key
local encrypt_aes_256_gcm = utils.encrypt_aes_256_gcm
local decrypt_aes_256_gcm = utils.decrypt_aes_256_gcm
local encode_base64url = utils.encode_base64url
local decode_base64url = utils.decode_base64url
local table_is_empty = utils.is_empty_table
local load_storage = utils.load_storage
local encode_json = utils.encode_json
local decode_json = utils.decode_json
local base64_size = utils.base64_size
local hmac_sha256 = utils.hmac_sha256
local rand_bytes = utils.rand_bytes
local unset_flag = utils.unset_flag
local table_new = utils.table_new
local set_flag = utils.set_flag
local has_flag = utils.has_flag
local inflate = utils.inflate
local deflate = utils.deflate
local bunpack = utils.bunpack
local errmsg = utils.errmsg
local sha256 = utils.sha256
local bpack = utils.bpack
local trim = utils.trim


local NOTICE = ngx.NOTICE
local WARN   = ngx.WARN


local KEY_SIZE = 32


--[ HEADER ----------------------------------------------------------------------------------------------------] || [ PAYLOAD --]
--[ Type || Flags || Session ID || Creation Time || Rolling Offset || Data Size || Tag || Idling Offset || Mac ] || [ Data      ]
--[ 1B   || 2B    || 32B        || 5B            || 4B             || 3B        || 16B || 3B            || 16B ] || [ *B        ]


local COOKIE_TYPE_SIZE    = 1  --  1
local FLAGS_SIZE          = 2  --  3
local SID_SIZE            = 32 -- 35
local CREATION_TIME_SIZE  = 5  -- 40
local ROLLING_OFFSET_SIZE = 4  -- 44
local DATA_SIZE           = 3  -- 47
local TAG_SIZE            = 16 -- 63
local IDLING_OFFSET_SIZE  = 3  -- 66
local MAC_SIZE            = 16 -- 82


local HEADER_TAG_SIZE = COOKIE_TYPE_SIZE + FLAGS_SIZE + SID_SIZE + CREATION_TIME_SIZE + ROLLING_OFFSET_SIZE + DATA_SIZE
local HEADER_TOUCH_SIZE = HEADER_TAG_SIZE + TAG_SIZE
local HEADER_MAC_SIZE = HEADER_TOUCH_SIZE + IDLING_OFFSET_SIZE
local HEADER_SIZE = HEADER_MAC_SIZE + MAC_SIZE
local HEADER_ENCODED_SIZE = base64_size(HEADER_SIZE)
local STORAGE_KEY_SIZE = base64_size(SID_SIZE) -- hashed or not


local COOKIE_TYPE = bpack(COOKIE_TYPE_SIZE, 1)


local MAX_COOKIE_SIZE    = 4096
local MAX_COOKIES        = 9
local MAX_COOKIES_SIZE   = MAX_COOKIES * MAX_COOKIE_SIZE     --    36864 bytes
local MAX_CREATION_TIME  = 2 ^ (CREATION_TIME_SIZE  * 8) - 1 --   ~34842 years
local MAX_ROLLING_OFFSET = 2 ^ (ROLLING_OFFSET_SIZE * 8) - 1 --     ~136 years
local MAX_IDLING_OFFSET  = 2 ^ (IDLING_OFFSET_SIZE  * 8) - 1 --     ~194 days
local MAX_SAFE_INTEGER   = 2 ^ 53                            -- the integers of a double
local MAX_DATA_SIZE      = 2 ^ (DATA_SIZE           * 8) - 1 -- 16777215 bytes
local MAX_TTL            = 34560000                          --      400 days
-- see: https://datatracker.ietf.org/doc/html/draft-ietf-httpbis-rfc6265bis-20#section-5.5


local FLAGS_NONE           = 0x0000 -- 0000 0000 0000 0000
local FLAG_STORAGE         = 0x0001 -- 0000 0000 0000 0001
local FLAG_FORGET          = 0x0002 -- 0000 0000 0000 0010
local FLAG_DEFLATE         = 0x0010 -- 0000 0000 0001 0000
local FLAG_BIND_IP         = 0x0100 -- 0000 0001 0000 0000
local FLAG_BIND_SCHEME     = 0x0200 -- 0000 0010 0000 0000
local FLAG_BIND_USER_AGENT = 0x0400 -- 0000 0100 0000 0000


-- the defaults set with session.init
local DEFAULTS = {}


local DUMMY_META = {}
local DUMMY_REMEMBER_META = false


local STATE_NEW    = "new"
local STATE_OPEN   = "open"
local STATE_CLOSED = "closed"
local STATE_STALE  = "stale" -- exchanged by another request, can only be read
-- the states of a session in the revocation storage, see is_session_revoked
local REUSED  = "reused" -- exchanged by another request more than stale_ttl ago, and used again
local REVOKED = "revoked"


local function is_open(self)
  local state = self.state
  return state == STATE_OPEN or state == STATE_STALE
end


local AT_BYTE        = byte("@")
local EQUALS_BYTE    = byte("=")
local SEMICOLON_BYTE = byte(";")


local COOKIE_EXPIRE_FLAGS = "; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0"


local buffer_new    = require("string.buffer").new
local HEADER_BUFFER = buffer_new(HEADER_SIZE)
local FLAGS_BUFFER  = buffer_new(128)
local DATA_BUFFER   = buffer_new(MAX_COOKIES_SIZE)
local HIDE_BUFFER   = buffer_new(256)
local BIND_BUFFER   = buffer_new(HEADER_SIZE + 256)


local DATA = table_new(2, 0)


local BINDS = {
  ip                 = FLAG_BIND_IP,
  scheme             = FLAG_BIND_SCHEME,
  user_agent         = FLAG_BIND_USER_AGENT,
  ["user-agent"]     = FLAG_BIND_USER_AGENT,
}


local HEADERS = {
  id                   = "Session-Id",
  audience             = "Session-Audience",
  subject              = "Session-Subject",
  timeout              = "Session-Timeout",
  idling_timeout       = "Session-Idling-Timeout",
  ["idling-timeout"]   = "Session-Idling-Timeout",
  rolling_timeout      = "Session-Rolling-Timeout",
  ["rolling-timeout"]  = "Session-Rolling-Timeout",
  absolute_timeout     = "Session-Absolute-Timeout",
  ["absolute-timeout"] = "Session-Absolute-Timeout",
}


local function set_response_header(name, value)
  header[name] = value
end


local function sha256_storage_key(sid)
  local key, err = sha256(sid)
  if not key then
    return nil, errmsg(err, "unable to sha256 hash session id")
  end

  if SID_SIZE ~= 32 then
    key = sub(key, 1, SID_SIZE)
  end

  key, err = encode_base64url(key)
  if not key then
    return nil, errmsg(err, "unable to base64url encode session id")
  end

  return key
end


local function sha256_subject(subject)
  local hashed_subject, err = sha256(subject)
  if not hashed_subject then
    return nil, errmsg(err, "unable to sha256 hash subject")
  end

  hashed_subject, err = encode_base64url(sub(hashed_subject, 1, 16))
  if not hashed_subject then
    return nil, errmsg(err, "unable to base64url encode subject")
  end

  return hashed_subject
end


local function bind_append(value, bound)
  if value and value ~= "" then
    if not bound then
      BIND_BUFFER:set(value)
    else
      BIND_BUFFER:put("|", value)
    end
    return true
  end
  return bound
end


local function bind(msg, flags)
  if not flags then
    return msg
  end

  local bind_ip = has_flag(flags, FLAG_BIND_IP)
  local bind_scheme = has_flag(flags, FLAG_BIND_SCHEME)
  local bind_user_agent = has_flag(flags, FLAG_BIND_USER_AGENT)
  if bind_ip or bind_scheme or bind_user_agent then
    local bound = false
    if bind_ip         then bound = bind_append(var.remote_addr,     bound) end
    if bind_scheme     then bound = bind_append(var.scheme,          bound) end
    if bind_user_agent then bound = bind_append(var.http_user_agent, bound) end
    if bound then
      return msg .. "#" .. sha256(BIND_BUFFER:get())
    end
  end

  return msg
end


local function calculate_mac(ikm, nonce, msg)
  local mac_key, err = derive_hmac_sha256_key(ikm, nonce)
  if not mac_key then
    return nil, errmsg(err, "unable to derive session message authentication key")
  end

  local mac, err = hmac_sha256(mac_key, msg)
  if not mac then
    return nil, errmsg(err, "unable to calculate session message authentication code")
  end

  if MAC_SIZE ~= 32 then
    return sub(mac, 1, MAC_SIZE)
  end

  return mac
end


local function calculate_cookie_chunks(cookie_name_size, data_size)
  local space_needed = cookie_name_size + 1 + HEADER_ENCODED_SIZE + data_size
  if space_needed > MAX_COOKIES_SIZE then
    return nil, "cookie size limit exceeded"
  end

  if space_needed <= MAX_COOKIE_SIZE then
    return 1
  end

  for i = 2, MAX_COOKIES do
    space_needed = space_needed + cookie_name_size + 2
    if space_needed > MAX_COOKIES_SIZE then
      return nil, "cookie size limit exceeded"
    elseif space_needed <= (MAX_COOKIE_SIZE * i) then
      return i
    end
  end

  return nil, "cookie size limit exceeded"
end


local function merge_cookies(cookies, cookie_name_size, cookie_name, cookie_data)
  if not cookies then
    return cookie_data
  end

  if type(cookies) == "string" then
    if byte(cookies, cookie_name_size + 1) == EQUALS_BYTE and
       sub(cookies, 1, cookie_name_size) == cookie_name
    then
      return cookie_data
    end

    return { cookies, cookie_data }
  end

  if type(cookies) ~= "table" then
    return nil, "unable to merge session cookies with response cookies"
  end

  local count = #cookies
  for i = 1, count do
    if byte(cookies[i], cookie_name_size + 1) == EQUALS_BYTE and
       sub(cookies[i], 1, cookie_name_size) == cookie_name
    then
      cookies[i] = cookie_data
      return cookies
    end

    if i == count then
      cookies[i+1] = cookie_data
      return cookies
    end
  end
end


local function get_store_ttl(self, remember, current_time, creation_time, rolling_offset)
  local ttl = MAX_TTL

  local rolling_timeout = remember and self.remember_rolling_timeout or self.rolling_timeout
  if rolling_timeout > 0 and rolling_timeout < MAX_TTL then
    ttl = rolling_timeout
  end

  if rolling_offset then
    ttl = ttl - (current_time - creation_time - rolling_offset)
  end

  local absolute_timeout = remember and self.remember_absolute_timeout or self.absolute_timeout
  if absolute_timeout > 0 and absolute_timeout < MAX_TTL then
    ttl = min(absolute_timeout - (current_time - creation_time), ttl)
  end

  return max(ttl, 1)
end


-- Revocation records store the time from which a session is revoked, optionally
-- followed by ":" and the key of the session it was exchanged for. A session is
-- revoked now with "1" (revoked since the start of time), which is also the mark
-- that earlier versions write and read.
local REVOCATION_MARK = "1"

-- Worker-local caches of the revocation lookups, and of the revocation storage
-- errors apart, so that the errors of an outage do not evict the lookups
local REVOCATION_CACHE
local REVOCATION_ERROR_CACHE


-- Worker-local cache of the session data read from (or written to) the storage
local STORAGE_CACHE


local function get_storage_cache_key(cookie_name, key)
  return cookie_name .. ":" .. key
end


local function storage_cache_get(self, cookie_name, key)
  if STORAGE_CACHE and self.storage_cache_ttl > 0 then
    return STORAGE_CACHE:get(get_storage_cache_key(cookie_name, key))
  end
end


local function storage_cache_set(self, cookie_name, key, data)
  if STORAGE_CACHE and self.storage_cache_ttl > 0 then
    STORAGE_CACHE:set(get_storage_cache_key(cookie_name, key), data, self.storage_cache_ttl)
  end
end


-- deleted also when the cache is not enabled for this session, as it may be for
-- another configuration
local function storage_cache_delete(cookie_name, key)
  if STORAGE_CACHE then
    STORAGE_CACHE:delete(get_storage_cache_key(cookie_name, key))
  end
end


-- a session opened from the cache may have been destroyed (or may have expired)
-- elsewhere, so before it is written, check that it still exists in the storage,
-- otherwise the write would bring it back (or exchange it for a new session)
local function check_cached_session(storage, cookie_name, key, meta, current_time)
  if not meta.cached then
    return true
  end

  local data, err = storage:get(cookie_name, key, current_time)
  if not data then
    storage_cache_delete(cookie_name, key)
    return nil, errmsg(err, "unable to load session")
  end

  return true
end


local function get_revocation_cache_key(cookie_name, key)
  return cookie_name .. ":" .. key
end


-- revocation storage errors are cached apart for each fail mode, so that an error
-- cached as not revoked in open fail mode is not used in closed fail mode
local function get_revocation_error_cache_key(self, cookie_name, key)
  return cookie_name .. ":" .. key .. ":" .. self.revocation_fail_mode
end


local function revocation_cache_get(self, cookie_name, key)
  if REVOCATION_CACHE then
    local value = REVOCATION_CACHE:get(get_revocation_cache_key(cookie_name, key))
    if value ~= nil then
      return value
    end
  end

  if REVOCATION_ERROR_CACHE then
    local value = REVOCATION_ERROR_CACHE:get(get_revocation_error_cache_key(self, cookie_name, key))
    if value == false then
      return false
    end

    if value then
      return nil, value
    end
  end
end


local function revocation_cache_set(cookie_name, key, value, ttl)
  if REVOCATION_CACHE then
    REVOCATION_CACHE:set(get_revocation_cache_key(cookie_name, key), value, ttl)
  end
end


local function revocation_error_cache_set(self, cookie_name, key, value, ttl)
  if REVOCATION_CACHE then
    -- the state in the revocation storage is not known after an error
    REVOCATION_CACHE:delete(get_revocation_cache_key(cookie_name, key))
  end

  if REVOCATION_ERROR_CACHE then
    REVOCATION_ERROR_CACHE:set(get_revocation_error_cache_key(self, cookie_name, key), value, ttl)
  end
end


local function handle_revocation_error(self, err, msg)
  if self.revocation_fail_mode == "open" then
    log(WARN, "[session] ", msg, ": ", err)
    return true
  end

  return nil, errmsg(err, msg)
end


-- Returns the string form of a subject or a sid for the revocation marks and the
-- session metadata, or `nil` when there is none: `session:set_subject` also takes
-- e.g. a numeric user id, and a logout token has it as a string. An empty string
-- is no value.
local function get_identity_value(value)
  local value_type = type(value)
  if value_type == "string" then
    if value ~= "" then
      return value
    end

  elseif value_type == "number" then
    if value % 1 == 0 and value >= -MAX_SAFE_INTEGER and value <= MAX_SAFE_INTEGER then
      return fmt("%d", value)
    end

    return tostring(value)
  end
end


--
-- Revocation marks.
--
-- A mark revokes the sessions of a sid or of a subject (of an issuer) that were
-- authenticated at or before the time of the mark, in every audience. Only the
-- audiences that have the sid or the subject are revoked, the other audiences of
-- a session stay. Marks are kept in the session storage, or for cookie sessions
-- in the revocation storage, under a hash of the kind, the issuer, and the value,
-- so that they have the size of a session key and do not reveal the subjects.
local is_entry_revoked, write_revocation_mark do
  local REVOKE_KINDS = { "sid", "subject" }
  local REVOKE_ENTRY_INDEXES = { sid = 4, subject = 3 }

  local function get_mark_key(kind, issuer, value)
    issuer = issuer or ""
    return sha256_storage_key(fmt("r:%s:%d:%s:%d:%s", kind, #issuer, issuer, #value, value))
  end

  -- returns the time of the mark, `false` when there is none
  local function read_mark(self, key)
    local cookie_name = self.cookie_name
    local storage = self.storage
    if storage then
      local cached = storage_cache_get(self, cookie_name, key)
      if cached ~= nil then
        return cached
      end

      local value, err = storage:get(cookie_name, key, time())
      if err then
        return nil, errmsg(err, "unable to check session revocation")
      end

      local revoked_at = false
      if value then
        revoked_at = tonumber(value)
        if not revoked_at then
          return nil, "invalid session revocation mark"
        end
      end

      storage_cache_set(self, cookie_name, key, revoked_at)

      return revoked_at
    end

    local cache_ttl = self.revocation_cache_ttl
    local error_cache_ttl = self.revocation_error_cache_ttl
    if cache_ttl > 0 or error_cache_ttl > 0 then
      local cached, err = revocation_cache_get(self, cookie_name, key)
      if err then
        return nil, err
      end

      if cached ~= nil then
        return cached
      end
    end

    local value, err = self.revocation:get(cookie_name, key, time())
    local revoked_at = false
    if value and not err then
      revoked_at = tonumber(value)
      if not revoked_at then
        err = "invalid session revocation mark"
      end
    end

    if err then
      local ok, revocation_err = handle_revocation_error(self, err, "unable to check session revocation")
      if not ok then
        if error_cache_ttl > 0 then
          revocation_error_cache_set(self, cookie_name, key, revocation_err, error_cache_ttl)
        end

        return nil, revocation_err
      end

      if error_cache_ttl > 0 then
        revocation_error_cache_set(self, cookie_name, key, false, error_cache_ttl)
      end

      return false
    end

    if cache_ttl > 0 then
      revocation_cache_set(cookie_name, key, revoked_at, cache_ttl)
    end

    return revoked_at
  end

  is_entry_revoked = function(self, entry)
    local auth_time = entry[6]
    if not auth_time then
      return false
    end

    local revoke = self.revoke_kinds
    for i = 1, #REVOKE_KINDS do
      local kind = REVOKE_KINDS[i]
      local value = revoke[kind] and get_identity_value(entry[REVOKE_ENTRY_INDEXES[kind]])
      if value then
        local key, err = get_mark_key(kind, entry[5], value)
        if not key then
          return nil, err
        end

        local revoked_at
        revoked_at, err = read_mark(self, key)
        if err then
          return nil, err
        end

        if revoked_at and auth_time <= revoked_at then
          return true
        end
      end
    end

    return false
  end

  write_revocation_mark = function(self, kind, issuer, value, ttl)
    local revoke = self.revoke_kinds
    if not revoke or not revoke[kind] then
      return nil, "revoking sessions by " .. kind .. " is not enabled"
    end

    if not ttl then
      local absolute_timeout = self.absolute_timeout
      local remember_absolute_timeout = self.remember_absolute_timeout
      if absolute_timeout == 0 or remember_absolute_timeout == 0 then
        return nil, "revocation ttl is required when sessions have no absolute timeout"
      end

      ttl = max(absolute_timeout, remember_absolute_timeout) + self.stale_ttl
    end

    local key, err = get_mark_key(kind, issuer, value)
    if not key then
      return nil, err
    end

    local revoked_at = time()
    local cookie_name = self.cookie_name
    local store = self.storage or self.revocation
    local ok
    ok, err = store:set(cookie_name, key, tostring(revoked_at), ttl, revoked_at)
    if not ok then
      return nil, errmsg(err, "unable to revoke sessions")
    end

    if self.storage then
      storage_cache_set(self, cookie_name, key, revoked_at)

    else
      local cache_ttl = self.revocation_cache_ttl
      if cache_ttl > 0 then
        revocation_cache_set(cookie_name, key, revoked_at, cache_ttl)
      end
    end

    return true
  end
end


local EXCHANGE_KEY_PREFIX = "x:"
-- Exchange records of storage sessions live stale_ttl plus this margin, so that a record
-- outlives the data of the session it was exchanged from (which is expired to stale_ttl
-- a moment after the record is added), and so that a revoked record still blocks a save
-- of a request that opened the session before it was destroyed.
local EXCHANGE_TTL_MARGIN = 10
-- A safety stop for following a chain of exchanges on destroy (the chain always ends,
-- as every exchange creates a new session and the records expire), set well above the
-- chains that sessions saved on every request produce.
local EXCHANGE_MAX_HOPS = 100
local STALE_ERROR = "session is stale"


-- the store of the exchange records: the session storage, or for cookie
-- sessions the revocation storage
local function get_exchange_storage(self)
  if self.exchange_once then
    return self.storage or self.revocation
  end
end


-- the key of the exchange record: storage sessions keep the records apart from
-- the session data, cookie sessions use the key of the revocation record
local function get_exchange_record_key(self, key)
  if self.storage then
    return sha256_storage_key(EXCHANGE_KEY_PREFIX .. key)
  end

  return key
end


local function get_storage_exchange_ttl(self)
  return self.stale_ttl + EXCHANGE_TTL_MARGIN
end


-- the exchange record of a cookie session lives as long as the cookie it was
-- exchanged from could still be used, as a missing record means a valid cookie
local function get_cookie_exchange_ttl(self, remember, meta, current_time)
  local ttl = get_store_ttl(self, remember, current_time, meta.creation_time, meta.rolling_offset)
  if not remember then
    -- a stale session is not touched anymore, so it cannot be idle longer than this
    local idling_timeout = self.idling_timeout
    if idling_timeout > 0 and idling_timeout < ttl then
      ttl = idling_timeout
    end
  end

  return ttl + self.stale_ttl
end


---
-- Parses a revocation record.
--
-- @treturn number|nil the time from which the session is revoked
-- @treturn string|nil the key of the session that the session was exchanged for
local function parse_revocation(value)
  local pos = find(value, ":", 1, true)
  if not pos then
    return tonumber(value)
  end

  -- the successor is used as a storage key (in sql queries, file paths, etc.),
  -- so a record whose successor is not a storage key is invalid (the length
  -- is checked too, as the decoding also accepts padding)
  local successor = sub(value, pos + 1)
  if #successor ~= STORAGE_KEY_SIZE then
    return nil
  end

  local decoded = decode_base64url(successor)
  if not decoded or #decoded ~= SID_SIZE then
    return nil
  end

  return tonumber(sub(value, 1, pos - 1)), successor
end


---
-- Claims the exchange of the old session for the new one.
--
-- Only the first caller claims it, which makes the old session read-only.
--
-- @treturn true|false|nil `true` when claimed, `false` when already exchanged or revoked
-- @treturn string error message
local function claim_exchange(self, store, cookie_name, record_key, new_key, current_time, ttl)
  local value = fmt("%d:%s", current_time + self.stale_ttl, new_key)
  return store:add(cookie_name, record_key, value, ttl, current_time)
end


local function cache_revoked(self, cookie_name, key)
  local cache_ttl = self.revocation_cache_ttl
  if cache_ttl > 0 then
    revocation_cache_set(cookie_name, key, true, cache_ttl)
  end
end


---
-- Tells why a claim of an exchange failed.
--
-- The claim only tells that the record exists, so it is read: another request
-- has exchanged the session (it is stale), or the session was revoked (destroyed
-- or logged out) after it was opened. When the record cannot be read, the session
-- is taken as stale. With cookie sessions, the record is also cached, so that the
-- next requests with the same cookie see it when they open the session.
--
-- @treturn nil
-- @treturn string error message
-- @treturn true|nil `true` when the session is stale
local function claim_failed(self, store, cookie_name, record_key)
  local value = store:get(cookie_name, record_key, time())
  local revoked_at = value and parse_revocation(value)
  if revoked_at == tonumber(REVOCATION_MARK) then
    if not self.storage then
      cache_revoked(self, cookie_name, record_key)
    end

    return nil, "session revoked"
  end

  if revoked_at and not self.storage then
    local cache_ttl = self.revocation_cache_ttl
    if cache_ttl > 0 then
      revocation_cache_set(cookie_name, record_key, revoked_at, cache_ttl)
    end
  end

  return nil, STALE_ERROR, true
end


---
-- Revokes the exchanges of the session.
--
-- Marks the session as revoked so that it cannot be exchanged anymore,
-- and revokes (cookie sessions) or destroys (storage sessions) the sessions
-- that it was exchanged for.
--
-- The sessions after the session are revoked first, and their records keep the
-- key of the session that they were exchanged for (`1:<key>`), and the record
-- of the session is replaced last. When a write (or a read) fails, the records
-- still lead to the rest of the chain, so that a retry with the same session
-- revokes it.
--
-- @treturn true|nil ok
-- @treturn string error message
local function revoke_exchanges(self, store, cookie_name, key, current_time, ttl, metadata)
  local storage = self.storage
  local first_key = key
  local first_record_key
  for i = 1, EXCHANGE_MAX_HOPS do
    local record_key, err = get_exchange_record_key(self, key)
    if not record_key then
      return nil, err
    end

    -- claim the record first, as the session is usually the end of the chain
    -- (one write instead of a read and a write)
    local added, err = store:add(cookie_name, record_key, REVOCATION_MARK, ttl, current_time)
    if added == nil then
      return nil, err
    end

    if added then
      -- the end of the chain, now revoked
      if not storage then
        cache_revoked(self, cookie_name, key)
      end

      break
    end

    local value, err = store:get(cookie_name, record_key, current_time)
    if err then
      return nil, errmsg(err, "unable to read session exchange")
    end

    if not value then
      -- expired in the meantime
      break
    end

    local revoked_at, successor = parse_revocation(value)
    if not successor then
      if revoked_at then
        -- already revoked
        if not storage then
          cache_revoked(self, cookie_name, key)
        end

      elseif i > 1 then
        -- an invalid record
        local ok, err = store:set(cookie_name, record_key, REVOCATION_MARK, ttl, current_time)
        if not ok then
          return nil, err
        end

        if not storage then
          cache_revoked(self, cookie_name, key)
        end

      else
        first_record_key = record_key
      end

      break
    end

    if storage then
      local ok, err = store:delete(cookie_name, successor, current_time, metadata)
      if not ok then
        return nil, errmsg(err, "unable to destroy exchanged session")
      end

      storage_cache_delete(cookie_name, successor)
    end

    if i == 1 then
      -- the record of the session is replaced last
      first_record_key = record_key

    elseif revoked_at ~= 1 then
      -- revoked (since time 1, like the revocation mark), and still leads to
      -- the rest of the chain
      local ok, err = store:set(cookie_name, record_key, REVOCATION_MARK .. ":" .. successor, ttl, current_time)
      if not ok then
        return nil, err
      end

      if not storage then
        cache_revoked(self, cookie_name, key)
      end
    end

    key = successor

    if i == EXCHANGE_MAX_HOPS then
      log(WARN, "[session] session exchange chain exceeded ", EXCHANGE_MAX_HOPS, " hops")
    end
  end

  if first_record_key then
    local ok, err = store:set(cookie_name, first_record_key, REVOCATION_MARK, ttl, current_time)
    if not ok then
      return nil, err
    end

    if not storage then
      cache_revoked(self, cookie_name, first_key)
    end
  end

  return true
end


---
-- Checks from the storage (and not from the cache) whether the session was exchanged
-- (or revoked), before a touch sends the session cookie again.
--
-- @treturn true|false|string|nil `true` when the session was exchanged, `REVOKED`
-- when it was revoked (destroyed or logged out), otherwise `false`
-- @treturn string error message
local function is_session_exchanged(self)
  local store = get_exchange_storage(self)
  local sid = self.meta.sid
  if not store or not sid then
    return false
  end

  local key, err = self.hash_storage_key(sid)
  if not key then
    return nil, err
  end

  local record_key
  record_key, err = get_exchange_record_key(self, key)
  if not record_key then
    return nil, err
  end

  local value
  value, err = store:get(self.cookie_name, record_key, time())
  if not value then
    if err then
      return nil, err
    end

    return false
  end

  local revoked_at = parse_revocation(value)
  if revoked_at == tonumber(REVOCATION_MARK) then
    -- revoked since time 1 (also the sessions after it in a revoked chain)
    return REVOKED
  end

  return revoked_at ~= nil
end


-- Returns the state of the session in the revocation storage: `nil` when it is
-- not revoked, `STATE_STALE` when it was exchanged and can still be read,
-- `REUSED` when it was exchanged more than stale ttl ago, or `REVOKED`.
-- Returns `true` as the third value when the state is from the cache, and reads
-- the revocation storage when called with `skip_cache`.
local function is_session_revoked(self, sid, cookie_name, skip_cache)
  if self.storage or not sid then
    return nil
  end

  local revocation = self.revocation
  if not revocation then
    return nil
  end

  local key, herr = self.hash_storage_key(sid)
  if not key then
    return nil, herr
  end

  local cache_ttl = self.revocation_cache_ttl
  local error_cache_ttl = self.revocation_error_cache_ttl
  if not skip_cache and (cache_ttl > 0 or error_cache_ttl > 0) then
    local value, err = revocation_cache_get(self, cookie_name, key)
    if err then
      return nil, err
    end

    if value == true then
      return REVOKED, nil, true
    end

    if value == false then
      return nil, nil, true
    end

    -- the time from which an exchanged session is revoked
    if value then
      if time() < value then
        return STATE_STALE, nil, true
      end

      return REUSED, nil, true
    end
  end

  local current_time = time()
  local data, err = revocation:get(cookie_name, key, current_time)
  local revoked_at, successor
  if data and not err then
    revoked_at, successor = parse_revocation(data)
    if not revoked_at then
      err = "invalid revocation record"
    end
  end

  if err then
    local ok, revocation_err = handle_revocation_error(self, err, "unable to check session revocation")
    if not ok then
      if error_cache_ttl > 0 then
        revocation_error_cache_set(self, cookie_name, key, revocation_err, error_cache_ttl)
      end

      return nil, revocation_err
    end

    if error_cache_ttl > 0 then
      revocation_error_cache_set(self, cookie_name, key, false, error_cache_ttl)
    end

    return nil
  end

  if not revoked_at then
    if cache_ttl > 0 then
      revocation_cache_set(cookie_name, key, false, cache_ttl)
    end

    return nil
  end

  if current_time < revoked_at then
    -- an exchanged session that can still be read
    if cache_ttl > 0 then
      revocation_cache_set(cookie_name, key, revoked_at, cache_ttl)
    end

    return STATE_STALE
  end

  if successor and revoked_at ~= tonumber(REVOCATION_MARK) then
    -- an exchanged session that is used again after stale ttl (the sessions that
    -- are revoked on logout are revoked since time 1)
    if cache_ttl > 0 then
      revocation_cache_set(cookie_name, key, revoked_at, cache_ttl)
    end

    return REUSED
  end

  if cache_ttl > 0 then
    revocation_cache_set(cookie_name, key, true, cache_ttl)
  end

  return REVOKED
end


-- checks from the revocation storage (and not from the cache) that the session
-- is not revoked (or reused) before it is saved
local function check_revocation(self, sid, cookie_name)
  local state, err = is_session_revoked(self, sid, cookie_name, true)
  if err then
    return nil, err
  end

  if state == REVOKED or state == REUSED then
    return nil, "session revoked"
  end

  return true
end


local function mark_session_revoked(self, remember, meta)
  if self.storage then
    return true
  end

  local revocation = self.revocation
  if not revocation then
    return true
  end

  local sid = meta and meta.sid
  if not sid then
    return true
  end

  local cookie_name = remember and self.remember_cookie_name or self.cookie_name
  local key, herr = self.hash_storage_key(sid)
  if not key then
    return nil, herr
  end

  if self.exchange_once then
    -- the record covers the whole rolling window of the login, so that it also
    -- covers the sessions that this session was exchanged for
    local current_time = time()
    local ttl = get_store_ttl(self, remember, current_time, meta.creation_time) + self.stale_ttl
    local ok, err = revoke_exchanges(self, revocation, cookie_name, key, current_time, ttl)
    if not ok then
      return nil, errmsg(err, "unable to mark session revoked")
    end

    return true
  end

  -- the write is skipped when the revocation cache knows that the session is
  -- revoked, but the revocation storage is not read: writing the mark again
  -- does no harm, and a destroy does not need to read the storage
  local current_time = time()
  local cached = revocation_cache_get(self, cookie_name, key)
  if cached == true or (type(cached) == "number" and current_time >= cached) then
    return true
  end

  local ttl = get_store_ttl(self, remember, current_time, meta.creation_time, meta.rolling_offset)
  local ok, err = revocation:set(cookie_name, key, REVOCATION_MARK, ttl, current_time)
  if not ok then
    local error_cache_ttl = self.revocation_error_cache_ttl
    if error_cache_ttl > 0 then
      local value
      if self.revocation_fail_mode == "open" then
        value = false
      else
        value = errmsg(err, "unable to check session revocation")
      end

      revocation_error_cache_set(self, cookie_name, key, value, error_cache_ttl)
    end

    return nil, errmsg(err, "unable to mark session revoked")
  end

  local cache_ttl = self.revocation_cache_ttl
  if cache_ttl > 0 then
    revocation_cache_set(cookie_name, key, true, cache_ttl)
  end

  return true
end


local function get_store_metadata(self)
  if not self.store_metadata then
    return
  end

  local data = self.data
  local count = #data
  if count == 1 then
    local audience = data[1][2]
    local subject = get_identity_value(data[1][3])
    if audience and subject then
      audience = encode_base64url(audience)
      subject = self.hash_subject(subject)
      return {
        audiences = { audience },
        subjects = { subject },
      }
    end

    return
  end

  local audiences
  local subjects
  local index = 0
  for i = 1, count do
    local audience = data[i][2]
    local subject = get_identity_value(data[i][3])
    if audience and subject then
      audience = encode_base64url(audience)
      subject = self.hash_subject(subject)
      if not audiences then
        audiences = table_new(count, 0)
        subjects = table_new(count, 0)
      end

      index = index + 1
      audiences[index] = audience
      subjects[index] = subject
    end
  end

  if not audiences then
    return
  end

  return {
    audiences = audiences,
    subjects = subjects,
  }
end


--
-- Encodes and decodes the session data.
--
-- The entries of the session data are
-- `{ data, audience, subject, sid, issuer, auth_time }`.
-- A missing value before a later one is stored as `false` (instead of a JSON
-- null), so that older versions, that do not know the later values, read it as
-- a missing value.
--
-- With `revoke`, the entries that have a subject or a sid also have the time
-- (in seconds) when they were authenticated. It is stored relative to the
-- creation time of the session, and only when it differs from it, so a login
-- that creates the session stores nothing.
local encode_data, decode_data do
  local ENTRY_FIRST     = 3 -- subject
  local ENTRY_AUTH_TIME = 6
  local ENTRY_LAST      = ENTRY_AUTH_TIME

  local function restore_entries(data)
    for i = 1, #data do
      local entry = data[i]
      for j = ENTRY_FIRST, ENTRY_LAST do
        local value = entry[j]
        -- `false`, or a JSON null (userdata)
        if value == false or type(value) == "userdata" then
          entry[j] = nil
        end
      end
    end
  end

  encode_data = function(data, revoke, creation_time, current_time)
    local count = #data
    for i = 1, count do
      local entry = data[i]
      local auth_time = entry[ENTRY_AUTH_TIME]
      if auth_time == nil and revoke and (entry[3] ~= nil or entry[4] ~= nil) then
        -- a new login
        auth_time = current_time
        entry[ENTRY_AUTH_TIME] = auth_time
      end

      -- relative to the creation time, and nothing when it is the creation time
      if auth_time ~= nil then
        local offset = auth_time - creation_time
        entry[ENTRY_AUTH_TIME] = offset ~= 0 and offset or nil
      end

      local last
      for j = ENTRY_LAST, ENTRY_FIRST + 1, -1 do
        if entry[j] ~= nil then
          last = j
          break
        end
      end

      if last then
        for j = ENTRY_FIRST, last - 1 do
          if entry[j] == nil then
            entry[j] = false
          end
        end
      end
    end

    local json, err = encode_json(data)
    restore_entries(data)

    for i = 1, count do
      local entry = data[i]
      local offset = entry[ENTRY_AUTH_TIME]
      if offset ~= nil then
        entry[ENTRY_AUTH_TIME] = creation_time + offset
      elseif revoke and (entry[3] ~= nil or entry[4] ~= nil) then
        entry[ENTRY_AUTH_TIME] = creation_time
      end
    end

    return json, err
  end

  decode_data = function(json, revoke, creation_time)
    local data, err = decode_json(json)
    if not data then
      return nil, err
    end

    restore_entries(data)

    for i = 1, #data do
      local entry = data[i]
      local offset = entry[ENTRY_AUTH_TIME]
      if offset ~= nil then
        entry[ENTRY_AUTH_TIME] = creation_time + offset
      elseif revoke and (entry[3] ~= nil or entry[4] ~= nil) then
        entry[ENTRY_AUTH_TIME] = creation_time
      end
    end

    return data
  end
end


local function get_property(self, name)
  if name == "id" then
    local sid = self.meta.sid
    if not sid then
      return
    end

    return encode_base64url(sid)

  elseif name == "nonce" then
    return self.meta.sid

  elseif name == "audience" then
    return self.data[self.data_index][2]

  elseif name == "subject" then
    return self.data[self.data_index][3]

  elseif name == "timeout" then
    local timeout
    local meta = self.meta

    if self.idling_timeout > 0 then
      timeout = self.idling_timeout - (meta.timestamp - meta.creation_time - meta.rolling_offset - meta.idling_offset)
    end

    if self.rolling_timeout > 0 then
      local t = self.rolling_timeout - (meta.timestamp - meta.creation_time - meta.rolling_offset)
      timeout = timeout and min(t, timeout) or t
    end

    if self.absolute_timeout > 0 then
      local t = self.absolute_timeout - (meta.timestamp - meta.creation_time)
      timeout = timeout and min(t, timeout) or t
    end

    return timeout

  elseif name == "idling-timeout" or name == "idling_timeout" then
    local idling_timeout = self.idling_timeout
    if idling_timeout == 0 then
      return
    end

    local meta = self.meta
    return idling_timeout - (meta.timestamp - meta.creation_time - meta.rolling_offset - meta.idling_offset)

  elseif name == "rolling-timeout" or name == "rolling_timeout" then
    local rolling_timeout = self.rolling_timeout
    if rolling_timeout == 0 then
      return
    end

    local meta = self.meta
    return rolling_timeout - (meta.timestamp - meta.creation_time - meta.rolling_offset)

  elseif name == "absolute-timeout" or name == "absolute_timeout" then
    local absolute_timeout = self.absolute_timeout
    if absolute_timeout == 0 then
      return
    end

    local meta = self.meta
    return absolute_timeout - (meta.timestamp - meta.creation_time)

  else
    return self.meta[name]
  end
end


-- a session that does not open is a new session, also when it fails after its
-- metadata was read
local function open_failed(self, remember, err)
  if remember then
    self.remember_meta = DUMMY_REMEMBER_META
  else
    self.meta = DUMMY_META
  end

  return nil, err
end


-- With `revoke_reuse`, revokes the sessions exchanged from a reused session,
-- and the sids of its audiences (with `revoke` of `sid`). The errors are only
-- logged, as the reused session is rejected anyway.
local function revoke_reused(self, remember, sid, cookie_name, current_time, creation_time, data)
  local key, err = self.hash_storage_key(sid)
  if key then
    local ttl = get_store_ttl(self, remember, current_time, creation_time) + self.stale_ttl
    local _
    _, err = revoke_exchanges(self, self.revocation, cookie_name, key, current_time, ttl)
  end

  if err then
    log(WARN, "[session] ", errmsg(err, "unable to revoke the sessions exchanged from a reused session"))
  end

  local revoke = self.revoke_kinds
  if revoke and revoke.sid then
    for i = 1, #data do
      local entry = data[i]
      if entry[4] then
        local ok, err = write_revocation_mark(self, "sid", entry[5], entry[4])
        if not ok then
          log(WARN, "[session] ", errmsg(err, "unable to revoke the sid of a reused session"))
        end
      end
    end
  end
end


local function derive_aes_key(ikm, sid, remember_safety)
  if remember_safety then
    return derive_aes_gcm_256_key_and_iv(ikm, sid, remember_safety)
  else
    return derive_aes_gcm_256_key_and_iv(ikm, sid)
  end
end


-- The characters that can end the base64url encoding of a value, by the length of
-- the encoding modulo 4: the unused bits of the last character are zero in the
-- encoding that the library writes, so the other characters are rejected (they
-- decode to the same value, so the cookie would open although it was changed).
local CANONICAL_LAST_BYTES = {
  -- 4 unused bits
  [2] = { [byte("A")] = true, [byte("Q")] = true, [byte("g")] = true, [byte("w")] = true },
  -- 2 unused bits
  [3] = {
    [byte("A")] = true, [byte("E")] = true, [byte("I")] = true, [byte("M")] = true,
    [byte("Q")] = true, [byte("U")] = true, [byte("Y")] = true, [byte("c")] = true,
    [byte("g")] = true, [byte("k")] = true, [byte("o")] = true, [byte("s")] = true,
    [byte("w")] = true, [byte("0")] = true, [byte("4")] = true, [byte("8")] = true,
  },
}


local function is_canonical_base64url(value)
  local bytes = CANONICAL_LAST_BYTES[#value % 4]
  return not bytes or bytes[byte(value, -1)] == true
end


-- How far the session is opened:
--
-- * `nil`: the whole session, with its data decrypted
-- * `"meta"`: the metadata, after the session is checked against the revocation
--   storage (or loaded from the session storage), without decrypting the data
-- * `"header"`: only the authenticated header, without any reads
local function open(self, remember, meta_only)
  local storage = self.storage
  local current_time = time()
  local cookie_name
  if remember then
    cookie_name = self.remember_cookie_name
  else
    cookie_name = self.cookie_name
  end

  local cookie = var["cookie_" .. cookie_name]
  if not cookie then
    return nil, "missing session cookie"
  end

  -- the cookie of a storage session has only the header
  if storage and #cookie ~= HEADER_ENCODED_SIZE then
    return nil, "invalid session cookie"
  end

  local header_decoded do
    header_decoded = sub(cookie, 1, HEADER_ENCODED_SIZE)
    if #header_decoded ~= HEADER_ENCODED_SIZE or not is_canonical_base64url(header_decoded) then
      return nil, "invalid session header"
    end
    local err
    header_decoded, err = decode_base64url(header_decoded)
    if not header_decoded then
      return nil, errmsg(err, "unable to base64url decode session header")
    end
  end

  HEADER_BUFFER:set(header_decoded)

  local cookie_type do
    cookie_type = HEADER_BUFFER:get(COOKIE_TYPE_SIZE)
    if #cookie_type ~= COOKIE_TYPE_SIZE then
      return nil, "invalid session cookie type"
    end
    if cookie_type ~= COOKIE_TYPE then
      return nil, "invalid session cookie type"
    end
  end

  local flags do
    flags = HEADER_BUFFER:get(FLAGS_SIZE)
    if #flags ~= FLAGS_SIZE then
      return nil, "invalid session flags"
    end

    flags = bunpack(FLAGS_SIZE, flags)

    if storage then
      if not has_flag(flags, FLAG_STORAGE) then
        return nil, "invalid session flags"
      end
    elseif has_flag(flags, FLAG_STORAGE) then
      return nil, "invalid session flags"
    end
  end

  local sid do
    sid = HEADER_BUFFER:get(SID_SIZE)
    if #sid ~= SID_SIZE then
      return nil, "invalid session id"
    end
  end

  local creation_time do
    creation_time = HEADER_BUFFER:get(CREATION_TIME_SIZE)
    if #creation_time ~= CREATION_TIME_SIZE then
      return nil, "invalid session creation time"
    end

    creation_time = bunpack(CREATION_TIME_SIZE, creation_time)
    if not creation_time or creation_time < 0 or creation_time > MAX_CREATION_TIME then
      return nil, "invalid session creation time"
    end

    local absolute_elapsed = current_time - creation_time
    if absolute_elapsed > MAX_ROLLING_OFFSET then
      return nil, "session lifetime exceeded"
    end

    if remember then
      local remember_absolute_timeout = self.remember_absolute_timeout
      if remember_absolute_timeout ~= 0 then
        if absolute_elapsed > remember_absolute_timeout then
          return nil, "session remember absolute timeout exceeded"
        end
      end

    else
      local absolute_timeout = self.absolute_timeout
      if absolute_timeout ~= 0 then
        if absolute_elapsed > absolute_timeout then
          return nil, "session absolute timeout exceeded"
        end
      end
    end
  end

  local rolling_offset do
    rolling_offset = HEADER_BUFFER:get(ROLLING_OFFSET_SIZE)
    if #rolling_offset ~= ROLLING_OFFSET_SIZE then
      return nil, "invalid session rolling offset"
    end

    rolling_offset = bunpack(ROLLING_OFFSET_SIZE, rolling_offset)
    if not rolling_offset or rolling_offset < 0 or rolling_offset > MAX_ROLLING_OFFSET then
      return nil, "invalid session rolling offset"
    end

    local rolling_elapsed = current_time - creation_time - rolling_offset

    if remember then
      local remember_rolling_timeout = self.remember_rolling_timeout
      if remember_rolling_timeout ~= 0 then
        if rolling_elapsed > remember_rolling_timeout then
          return nil, "session remember rolling timeout exceeded"
        end
      end

    else
      local rolling_timeout = self.rolling_timeout
      if rolling_timeout ~= 0 then
        if rolling_elapsed > rolling_timeout then
          return nil, "session rolling timeout exceeded"
        end
      end
    end
  end

  local data_size do
    data_size = HEADER_BUFFER:get(DATA_SIZE)
    if #data_size ~= DATA_SIZE then
      return nil, "invalid session data size"
    end

    data_size = bunpack(DATA_SIZE, data_size)
    if not data_size or data_size < 0 or data_size > MAX_DATA_SIZE then
      return nil, "invalid session data size"
    end
  end

  local tag do
    tag = HEADER_BUFFER:get(TAG_SIZE)
    if #tag ~= TAG_SIZE then
      return nil, "invalid session tag"
    end
  end

  local idling_offset do
    idling_offset = HEADER_BUFFER:get(IDLING_OFFSET_SIZE)
    if #idling_offset ~= IDLING_OFFSET_SIZE then
      return nil, "invalid session idling offset"
    end

    idling_offset = bunpack(IDLING_OFFSET_SIZE, idling_offset)
    if not idling_offset or idling_offset < 0 or idling_offset > MAX_IDLING_OFFSET then
      return nil, "invalid session idling offset"
    end

    if remember then
      if idling_offset ~= 0 then
        return nil, "invalid session idling offset"
      end

    else
      local idling_timeout = self.idling_timeout
      if idling_timeout ~= 0 then
        local idling_elapsed = current_time - creation_time - rolling_offset - idling_offset
        if idling_elapsed > idling_timeout then
          return nil, "session idling timeout exceeded"
        end
      end
    end
  end

  local ikm do
    ikm = self.ikm
    local mac = HEADER_BUFFER:get(MAC_SIZE)
    if #mac ~= MAC_SIZE then
      return nil, "invalid session message authentication code"
    end

    local msg = bind(sub(header_decoded, 1, HEADER_MAC_SIZE), flags)
    local expected_mac, err = calculate_mac(ikm, sid, msg)
    if mac ~= expected_mac then
      local fallback_keys = self.ikm_fallbacks
      if fallback_keys then
        local count = #fallback_keys
        if count > 0 then
          for i = 1, count do
            ikm = fallback_keys[i]
            expected_mac, err = calculate_mac(ikm, sid, msg)
            if mac == expected_mac then
              break
            end

            if i == count then
              return nil, errmsg(err, "invalid session message authentication code")
            end
          end

        else
          return nil, errmsg(err, "invalid session message authentication code")
        end

      else
        return nil, errmsg(err, "invalid session message authentication code")
      end
    end
  end

  -- the authenticated header is enough to revoke (or delete) the session, so
  -- a destroy does not read the revocation storage or the session storage
  if meta_only == "header" then
    local meta = {
      timestamp      = current_time,
      flags          = flags,
      sid            = sid,
      creation_time  = creation_time,
      rolling_offset = rolling_offset,
      data_size      = data_size,
      idling_offset  = idling_offset,
      ikm            = ikm,
      header         = header_decoded,
    }

    if remember then
      self.remember_meta = meta
    else
      self.meta = meta
    end

    return true
  end

  local state, err, cached = is_session_revoked(self, sid, cookie_name)
  if err then
    return nil, err
  end
  if state == REVOKED then
    return nil, "session revoked"
  end

  local data_index = self.data_index
  local audience = self.data[data_index][2]
  local initial_chunk, ciphertext, ciphertext_encoded, info_data do
    if storage then
      local key, err = self.hash_storage_key(sid)
      if not key then
        return nil, err
      end

      local data = storage_cache_get(self, cookie_name, key)
      cached = data ~= nil
      if not data then
        data, err = storage:get(cookie_name, key, current_time)
        if not data then
          return nil, errmsg(err, "unable to load session")
        end

        storage_cache_set(self, cookie_name, key, data)
      end

      data, err = decode_json(data)
      if not data then
        return nil, errmsg(err, "unable to json decode session")
      end

      ciphertext = data[1]
      ciphertext_encoded = ciphertext
      info_data = data[2]
      if info_data then
        info_data, err = decode_base64url(info_data)
        if not info_data then
          return nil, errmsg(err, "unable to base64url decode session info")
        end

        info_data, err = decode_json(info_data)
        if not info_data then
          return nil, errmsg(err, "unable to json decode session info")
        end

        if not info_data[audience] then
          info_data[audience] = self.info.data and self.info.data[audience] or nil
        end
      end

    else
      local cookie_chunks, err = calculate_cookie_chunks(#cookie_name, data_size)
      if not cookie_chunks then
        return nil, err
      end

      if cookie_chunks == 1 then
        -- the payload follows the header (its size is checked below)
        initial_chunk = sub(cookie, HEADER_ENCODED_SIZE + 1)
        ciphertext = initial_chunk

      else
        initial_chunk = sub(cookie, HEADER_ENCODED_SIZE + 1)
        DATA_BUFFER:reset():put(initial_chunk)
        for i = 2, cookie_chunks do
          local chunk = var["cookie_" .. cookie_name .. i]
          if not chunk then
            return nil, "missing session cookie chunk"
          end

          DATA_BUFFER:put(chunk)
        end

        ciphertext = DATA_BUFFER:get()
      end
    end

    if #ciphertext ~= data_size or not is_canonical_base64url(ciphertext) then
      return nil, "invalid session payload"
    end

    local err
    ciphertext, err = decode_base64url(ciphertext)
    if not ciphertext then
      return nil, errmsg(err, "unable to base64url decode session data")
    end
  end

  if remember then
    self.remember_meta = {
      timestamp      = current_time,
      flags          = flags,
      sid            = sid,
      creation_time  = creation_time,
      rolling_offset = rolling_offset,
      data_size      = data_size,
      idling_offset  = idling_offset,
      ikm            = ikm,
      header         = header_decoded,
      initial_chunk  = initial_chunk,
      ciphertext     = ciphertext_encoded,
      cached         = cached,
    }

  else
    self.meta = {
      timestamp      = current_time,
      flags          = flags,
      sid            = sid,
      creation_time  = creation_time,
      rolling_offset = rolling_offset,
      data_size      = data_size,
      idling_offset  = idling_offset,
      ikm            = ikm,
      header         = header_decoded,
      initial_chunk  = initial_chunk,
      ciphertext     = ciphertext_encoded,
      cached         = cached,
    }
  end

  if meta_only == "meta" then
    return true
  end

  local aes_key, err, iv = derive_aes_key(ikm, sid, remember and self.remember_safety)
  if not aes_key then
    return open_failed(self, remember, errmsg(err, "unable to derive session decryption key"))
  end

  local aad = sub(header_decoded, 1, HEADER_TAG_SIZE)
  local plaintext, err = decrypt_aes_256_gcm(aes_key, iv, ciphertext, aad, tag)
  if not plaintext then
    return open_failed(self, remember, errmsg(err, "unable to decrypt session data"))
  end

  local data do
    if has_flag(flags, FLAG_DEFLATE) then
      plaintext, err = inflate(plaintext)
      if not plaintext then
        return open_failed(self, remember, errmsg(err, "unable to inflate session data"))
      end
    end

    data, err = decode_data(plaintext, self.revoke_kinds, creation_time)
    if not data then
      return open_failed(self, remember, errmsg(err, "unable to json decode session data"))
    end
  end

  if state == REUSED then
    -- an exchanged session that is used again after stale ttl: the browser did
    -- not get the new cookie, or someone else has a copy of it. It is rejected,
    -- and this stays a new session, but the identity of the session is kept,
    -- so that the application can react to it (see session:get_reused).
    -- The fields have the names of the claims, so that it can be passed to session.revoke.
    local reused = { aud = audience }
    for i = 1, #data do
      local entry = data[i]
      if entry[2] == audience then
        reused.sub = entry[3]
        reused.sid = entry[4]
        reused.iss = entry[5]
        break
      end
    end

    if self.revoke_reuse then
      revoke_reused(self, remember, sid, cookie_name, current_time, creation_time, data)
    end

    if remember then
      self.remember_meta = DUMMY_REMEMBER_META
    else
      self.meta = DUMMY_META
    end

    self.reused = reused

    return nil, "session reused", true
  end

  -- drops the revoked audiences: the requested one, or when restoring from the
  -- remember cookie, all of them (the other ones are checked when they are opened)
  local audience_revoked
  if self.revoke_kinds then
    for i = #data, 1, -1 do
      local entry = data[i]
      if remember or entry[2] == audience then
        local entry_revoked, err = is_entry_revoked(self, entry)
        if err then
          return open_failed(self, remember, err)
        end

        if entry_revoked then
          remove(data, i)
          if info_data then
            info_data[entry[2]] = nil
          end

          audience_revoked = true
        end
      end
    end

    if audience_revoked and #data == 0 then
      return open_failed(self, remember, "session revoked")
    end
  end

  if storage then
    self.info.data = info_data
  end

  local audience_index
  local count = #data
  for i = 1, count do
    if data[i][2] == audience then
      audience_index = i
      break
    end
  end

  if not audience_index then
    data[count + 1] = self.data[data_index]
    self.state = STATE_NEW
    self.data = data
    self.data_index = count + 1
    return nil, audience_revoked and "session revoked" or "missing session audience", true
  end

  self.state = state == STATE_STALE and STATE_STALE or STATE_OPEN
  self.data = data
  self.data_index = audience_index

  return true
end


local function save(self, state, remember)
  local cookie_name
  local meta
  if remember then
    cookie_name = self.remember_cookie_name
    meta = self.remember_meta or {}
  else
    cookie_name = self.cookie_name
    meta = self.meta
  end

  local cookie_name_size = #cookie_name
  local storage = self.storage
  local flags = self.flags

  if storage then
    flags = set_flag(flags, FLAG_STORAGE)
  else
    flags = unset_flag(flags, FLAG_STORAGE)
  end

  local sid, err = rand_bytes(SID_SIZE)
  if not sid then
    return nil, errmsg(err, "unable to generate session id")
  end

  local current_time = time()
  local rolling_offset

  local creation_time = meta.creation_time
  if creation_time then
    rolling_offset = current_time - creation_time
    if rolling_offset > MAX_ROLLING_OFFSET then
      return nil, "session maximum rolling offset exceeded"
    end

  else
    creation_time = current_time
    rolling_offset = 0
  end

  if creation_time > MAX_CREATION_TIME then
    -- this should only happen at around the year 36812 (most likely a clock problem)
    return nil, "session maximum creation time exceeded"
  end

  do
    local meta_flags = meta.flags
    if meta_flags and has_flag(meta_flags, FLAG_FORGET) then
      flags = set_flag(flags, FLAG_FORGET)
    end
  end

  local data, data_size, cookie_chunks do
    data = self.data
    if self.enforce_same_subject then
      local count = #data
      if count > 1 then
        local subject = data[self.data_index][3]
        for i = count, 1, -1 do
          if data[i][3] ~= subject then
            remove(data, i)
          end
        end
      end
    end

    data, err = encode_data(data, self.revoke_kinds, creation_time, current_time)
    if not data then
      return nil, errmsg(err, "unable to json encode session data")
    end

    data_size = #data

    local compression_threshold = self.compression_threshold
    if compression_threshold ~= 0 and data_size > compression_threshold then
      local deflated_data, err = deflate(data)
      if not deflated_data then
        log(NOTICE, "[session] unable to deflate session data (", err , ")")

      else
        if deflated_data then
          local deflated_size = #deflated_data
          if deflated_size < data_size then
            flags = set_flag(flags, FLAG_DEFLATE)
            data = deflated_data
            data_size = deflated_size
          end
        end
      end
    end

    data_size = base64_size(data_size)

    if storage then
      if data_size > MAX_DATA_SIZE then
        return nil, "session maximum data size exceeded"
      end

      cookie_chunks = 1
    else
      cookie_chunks, err = calculate_cookie_chunks(cookie_name_size, data_size)
      if not cookie_chunks then
        return nil, err
      end
    end
  end

  local idling_offset = 0

  local packed_flags          = bpack(FLAGS_SIZE, flags)
  local packed_data_size      = bpack(DATA_SIZE, data_size)
  local packed_creation_time  = bpack(CREATION_TIME_SIZE, creation_time)
  local packed_rolling_offset = bpack(ROLLING_OFFSET_SIZE, rolling_offset)
  local packed_idling_offset  = bpack(IDLING_OFFSET_SIZE, idling_offset)

  HEADER_BUFFER:reset()
  HEADER_BUFFER:put(COOKIE_TYPE, packed_flags, sid, packed_creation_time, packed_rolling_offset, packed_data_size)

  local ikm = self.ikm

  local aes_key, err, iv = derive_aes_key(ikm, sid, remember and self.remember_safety)
  if not aes_key then
    return nil, errmsg(err, "unable to derive session encryption key")
  end

  local ciphertext, err, tag = encrypt_aes_256_gcm(aes_key, iv, data, HEADER_BUFFER:tostring())
  if not ciphertext then
    return nil, errmsg(err, "unable to encrypt session data")
  end

  HEADER_BUFFER:put(tag, packed_idling_offset)

  local msg = bind(HEADER_BUFFER:tostring(), flags)
  local mac, err = calculate_mac(ikm, sid, msg)
  if not mac then
    return nil, err
  end

  local header_decoded = HEADER_BUFFER:put(mac):get()
  local header_encoded, err = encode_base64url(header_decoded)
  if not header_encoded then
    return nil, errmsg(err, "unable to base64url encode session header")
  end

  local payload, err = encode_base64url(ciphertext)
  if not payload then
    return nil, errmsg(err, "unable to base64url encode session data")
  end

  local cookies = header["Set-Cookie"]
  local cookie_flags = self.cookie_flags

  local initial_chunk
  local ciphertext_encoded

  local remember_flags
  if remember then
    local max_age = self.remember_rolling_timeout
    if max_age == 0 or max_age > MAX_TTL then
      max_age = MAX_TTL
    end

    local expires = http_time(creation_time + max_age)
    remember_flags = fmt("; Expires=%s; Max-Age=%d", expires, max_age)
  end

  if cookie_chunks == 1 then
    local cookie_data
    if storage then
      ciphertext_encoded = payload
      if remember then
        cookie_data = fmt("%s=%s%s%s", cookie_name, header_encoded, cookie_flags, remember_flags)
      else
        cookie_data = fmt("%s=%s%s", cookie_name, header_encoded, cookie_flags)
      end

    else
      initial_chunk = payload
      if remember then
        cookie_data = fmt("%s=%s%s%s%s", cookie_name, header_encoded, payload, cookie_flags, remember_flags)
      else
        cookie_data = fmt("%s=%s%s%s", cookie_name, header_encoded, payload, cookie_flags)
      end
    end

    cookies, err = merge_cookies(cookies, cookie_name_size, cookie_name, cookie_data)
    if not cookies then
      return nil, err
    end

  else
    DATA_BUFFER:set(payload)

    initial_chunk = DATA_BUFFER:get(MAX_COOKIE_SIZE - HEADER_ENCODED_SIZE - cookie_name_size - 1)

    local cookie_data
    if remember then
      cookie_data = fmt("%s=%s%s%s%s", cookie_name, header_encoded, initial_chunk, cookie_flags, remember_flags)
    else
      cookie_data = fmt("%s=%s%s%s", cookie_name, header_encoded, initial_chunk, cookie_flags)
    end

    cookies, err = merge_cookies(cookies, cookie_name_size, cookie_name, cookie_data)
    if not cookies then
      return nil, err
    end

    for i = 2, cookie_chunks do
      local name = fmt("%s%d", cookie_name, i)
      cookie_data = DATA_BUFFER:get(MAX_COOKIE_SIZE - cookie_name_size - 2)
      if remember then
        cookie_data = fmt("%s=%s%s%s", name, cookie_data, cookie_flags, remember_flags)
      else
        cookie_data = fmt("%s=%s%s", name, cookie_data, cookie_flags)
      end
      cookies, err = merge_cookies(cookies, cookie_name_size + 1, name, cookie_data)
      if not cookies then
        return nil, err
      end
    end
  end

  if storage then
    local key, err = self.hash_storage_key(sid)
    if not key then
      return nil, err
    end

    DATA[1] = payload

    local info_data = self.info.data
    if info_data then
      info_data, err = encode_json(info_data)
      if not info_data then
        return nil, errmsg(err, "unable to json encode session info")
      end

      info_data, err = encode_base64url(info_data)
      if not info_data then
        return nil, errmsg(err, "unable to base64url encode session info")
      end

      DATA[2] = info_data

    else
      DATA[2] = nil
    end

    data, err = encode_json(DATA)
    if not data then
      return nil, errmsg(err, "unable to json encode session data")
    end

    local old_sid = meta.sid
    local old_key
    if old_sid then
      old_key, err = self.hash_storage_key(old_sid)
      if not old_key then
        log(WARN, "[session] ", err)
      end
    end

    if old_key then
      local ok, err = check_cached_session(storage, cookie_name, old_key, meta, current_time)
      if not ok then
        return nil, err
      end
    end

    local exchange_key
    if old_key and get_exchange_storage(self) then
      exchange_key, err = get_exchange_record_key(self, old_key)
      if not exchange_key then
        return nil, err
      end

      local claimed, err = claim_exchange(self, storage, cookie_name, exchange_key, key, current_time,
                                          get_storage_exchange_ttl(self))
      if claimed == nil then
        return nil, errmsg(err, "unable to claim session exchange")
      end

      if not claimed then
        return claim_failed(self, storage, cookie_name, exchange_key)
      end
    end

    local store_ttl = get_store_ttl(self, remember, current_time, creation_time)
    local store_metadata = get_store_metadata(self)

    local ok, err = storage:set(cookie_name, key, data, store_ttl, current_time, old_key, self.stale_ttl, store_metadata)
    if not ok then
      if exchange_key then
        storage:delete(cookie_name, exchange_key, current_time)
      end

      return nil, errmsg(err, "unable to store session data")
    end

    storage_cache_set(self, cookie_name, key, data)
    if old_key then
      storage_cache_delete(cookie_name, old_key)
    end

  else
    -- the cookies are built before the exchange is claimed, so that nothing
    -- fails after the claim
    local old_data_size = meta.data_size
    if old_data_size then
      local old_cookie_chunks = calculate_cookie_chunks(cookie_name_size, old_data_size)
      if old_cookie_chunks and old_cookie_chunks > cookie_chunks then
        for i = cookie_chunks + 1, old_cookie_chunks do
          local name = fmt("%s%d", cookie_name, i)
          local cookie_data = fmt("%s=%s%s", name, cookie_flags, COOKIE_EXPIRE_FLAGS)
          cookies, err = merge_cookies(cookies, cookie_name_size + 1, name, cookie_data)
          if not cookies then
            return nil, err
          end
        end
      end
    end

    local old_sid = meta.sid
    if meta.cached and old_sid and not get_exchange_storage(self) then
      -- the session was opened with a cached revocation lookup, and it may have
      -- been revoked elsewhere, so check that it is not before it is exchanged
      -- (with exchange once, claiming the exchange checks it)
      local ok, err = check_revocation(self, old_sid, cookie_name)
      if not ok then
        return nil, err
      end
    end

    local revocation = get_exchange_storage(self)
    if revocation and old_sid then
      local old_key, err = self.hash_storage_key(old_sid)
      if not old_key then
        return nil, err
      end

      local new_key
      new_key, err = self.hash_storage_key(sid)
      if not new_key then
        return nil, err
      end

      local claimed
      claimed, err = claim_exchange(self, revocation, cookie_name, old_key, new_key, current_time,
                                    get_cookie_exchange_ttl(self, remember, meta, current_time))
      if claimed == nil then
        -- without the exchange record, the session could be exchanged again
        return nil, errmsg(err, "unable to claim session exchange")

      elseif not claimed then
        return claim_failed(self, revocation, cookie_name, old_key)

      elseif self.revocation_cache_ttl > 0 then
        revocation_cache_set(cookie_name, old_key, current_time + self.stale_ttl, self.revocation_cache_ttl)
      end
    end
  end

  header["Set-Cookie"] = cookies

  if remember then
    self.remember_meta = {
      timestamp      = current_time,
      flags          = flags,
      sid            = sid,
      creation_time  = creation_time,
      rolling_offset = rolling_offset,
      data_size      = data_size,
      idling_offset  = idling_offset,
      ikm            = ikm,
      header         = header_decoded,
      initial_chunk  = initial_chunk,
      ciphertext     = ciphertext_encoded,
    }

  else
    self.state = state or STATE_OPEN
    self.meta = {
      timestamp      = current_time,
      flags          = flags,
      sid            = sid,
      creation_time  = creation_time,
      rolling_offset = rolling_offset,
      data_size      = data_size,
      idling_offset  = idling_offset,
      ikm            = ikm,
      header         = header_decoded,
      initial_chunk  = initial_chunk,
      ciphertext     = ciphertext_encoded,
    }
  end

  return true
end


local function save_info(self, data, remember)
  local cookie_name
  local meta
  if remember then
    cookie_name = self.remember_cookie_name
    meta = self.remember_meta or {}
  else
    cookie_name = self.cookie_name
    meta = self.meta
  end

  local key, err = self.hash_storage_key(meta.sid)
  if not key then
    return nil, err
  end

  DATA[1] = meta.ciphertext
  DATA[2] = data

  data, err = encode_json(DATA)
  if not data then
    return nil, errmsg(err, "unable to json encode session data")
  end

  local current_time = time()
  local storage = self.storage
  local store_ttl = get_store_ttl(self, remember, current_time, meta.creation_time, meta.rolling_offset)
  local ok
  if storage.replace then
    -- only replaced when the session exists, so that a session destroyed (or
    -- expired) elsewhere is not brought back
    ok, err = storage:replace(cookie_name, key, data, store_ttl, current_time)
    if ok == false then
      storage_cache_delete(cookie_name, key)
      return nil, "unable to load session"
    end

  else
    ok, err = check_cached_session(storage, cookie_name, key, meta, current_time)
    if not ok then
      return nil, err
    end

    ok, err = storage:set(cookie_name, key, data, store_ttl, current_time)
  end

  if not ok then
    return nil, errmsg(err, "unable to store session info")
  end

  storage_cache_set(self, cookie_name, key, data)

  return true
end


-- Clears the cookie of the session and closes it, and revokes (cookie sessions)
-- or deletes (storage sessions) the session. The cookie is cleared and the
-- session closed also when the session cannot be revoked or deleted, and then
-- that error is returned.
local function destroy(self, remember)
  local cookie_name
  local meta
  if remember then
    cookie_name = self.remember_cookie_name
    meta = self.remember_meta or {}
  else
    cookie_name = self.cookie_name
    meta = self.meta
  end

  local cookie_name_size = #cookie_name
  local storage = self.storage

  local cookie_chunks = 1
  local data_size = meta.data_size
  if not storage and data_size then
    local err
    cookie_chunks, err = calculate_cookie_chunks(cookie_name_size, data_size)
    if not cookie_chunks then
      return nil, err
    end
  end

  local cookie_flags = self.cookie_flags
  local cookie_data = fmt("%s=%s%s", cookie_name, cookie_flags, COOKIE_EXPIRE_FLAGS)
  local cookies, err = merge_cookies(header["Set-Cookie"], cookie_name_size, cookie_name, cookie_data)
  if not cookies then
    return nil, err
  end

  if cookie_chunks > 1 then
    for i = 2, cookie_chunks do
      local name = fmt("%s%d", cookie_name, i)
      cookie_data = fmt("%s=%s%s", name, cookie_flags, COOKIE_EXPIRE_FLAGS)
      cookies, err = merge_cookies(cookies, cookie_name_size + 1, name, cookie_data)
      if not cookies then
        return nil, err
      end
    end
  end

  local ok, revoke_err = mark_session_revoked(self, remember, meta)
  if ok then
    revoke_err = nil
  end

  if storage then
    local sid = meta.sid
    if sid then
      local key, err = self.hash_storage_key(sid)
      if not key then
        revoke_err = revoke_err or err

      else
        local store_metadata = get_store_metadata(self)
        if get_exchange_storage(self) then
          ok, err = revoke_exchanges(self, storage, cookie_name, key, time(),
                                     get_storage_exchange_ttl(self), store_metadata)
          if not ok then
            revoke_err = errmsg(err, "unable to revoke session exchange")
          end
        end

        -- when the sessions that it was exchanged for could not be revoked, the
        -- session is kept, so that a retry with the same cookie revokes them
        if not revoke_err then
          ok, err = storage:delete(cookie_name, key, meta.timestamp, store_metadata)
          if not ok then
            revoke_err = errmsg(err, "unable to destroy session")
          end
        end

        storage_cache_delete(cookie_name, key)
      end
    end
  end

  header["Set-Cookie"] = cookies

  self.state = STATE_CLOSED

  if revoke_err then
    return nil, revoke_err
  end

  return true
end


local function clear_request_cookie(self, remember)
  local cookies = var.http_cookie
  if not cookies or cookies == "" then
    return
  end

  local cookie_name
  if remember then
    cookie_name = self.remember_cookie_name
  else
    cookie_name = self.cookie_name
  end

  local cookie_name_size = #cookie_name

  local cookie_chunks
  if self.storage then
    cookie_chunks = 1
  else
    local data_size = remember                     and
                      self.remember_meta           and
                      self.remember_meta.data_size or
                      self.meta.data_size
    cookie_chunks = calculate_cookie_chunks(cookie_name_size, data_size) or 1
  end

  HIDE_BUFFER:reset()

  local size = #cookies
  local name
  local skip = false
  local start = 1
  for i = 1, size do
    local b = byte(cookies, i)
    if name then
      if b == SEMICOLON_BYTE or i == size then
        if not skip then
          local value
          if b == SEMICOLON_BYTE then
            value = trim(sub(cookies, start, i - 1))
          else
            value = trim(sub(cookies, start))
          end

          if value ~= "" then
            HIDE_BUFFER:put(value)
          end

          if i ~= size then
            HIDE_BUFFER:put("; ")
          end
        end

        if i == size then
          break
        end

        name = nil
        start = i + 1
        skip = false
      end

    else
      if b == EQUALS_BYTE or b == SEMICOLON_BYTE then
        name = sub(cookies, start, i - 1)
      elseif i == size then
        name = sub(cookies, start, i)
      end

      if name then
        name = trim(name)
        if b == SEMICOLON_BYTE or i == size then
          if name ~= "" then
            HIDE_BUFFER:put(name)
            if i ~= size then
              HIDE_BUFFER:put(";")
            end

          elseif i == size then
            break
          end

          name = nil

        else
          if name == cookie_name then
            skip = true

          elseif cookie_chunks > 1 then
            local chunk_number = tonumber(sub(name, -1), 10)
            if chunk_number and chunk_number > 1 and chunk_number <= cookie_chunks
                            and sub(name, 1, -2) == cookie_name
            then
              skip = true
            end
          end

          if not skip then
            if name ~= "" then
              HIDE_BUFFER:put(name)
            end

            if b == EQUALS_BYTE then
              HIDE_BUFFER:put("=")
            end
          end
        end

        start = i + 1
      end
    end
  end

  if #HIDE_BUFFER == 0 then
    clear_request_header("Cookie")
  else
    set_request_header("Cookie", HIDE_BUFFER:get())
  end

  return true
end



local function get_remember(self)
  local flags = self.meta.flags
  if flags and has_flag(flags, FLAG_FORGET) then
    return false
  end

  if has_flag(self.flags, FLAG_FORGET) then
    return false
  end

  return self.remember
end


-- With `revoke`, the other audiences of a session are checked before they are
-- copied to a new remember cookie: a request checks only its own audience, and
-- a remember cookie created after a revocation would otherwise carry a revoked
-- audience for longer than the revocation is kept. The current audience was
-- checked when the session was opened (or is a new login).
local function drop_revoked_audiences(self)
  if not self.revoke_kinds or not get_remember(self) then
    return true
  end

  if not self.remember_meta then
    open(self, true, "meta")
  end

  local remember_meta = self.remember_meta
  if remember_meta and remember_meta.creation_time then
    -- the remember cookie exists, and was checked when it was created
    return true
  end

  local data = self.data
  local data_index = self.data_index
  local info_data = self.info and self.info.data
  for i = #data, 1, -1 do
    if i ~= data_index then
      local entry = data[i]
      local revoked, err = is_entry_revoked(self, entry)
      if err then
        return nil, err
      end

      if revoked then
        remove(data, i)
        if info_data then
          info_data[entry[2]] = nil
        end

        if i < data_index then
          data_index = data_index - 1
        end
      end
    end
  end

  self.data_index = data_index

  return true
end


local function set_property_header(self, property_header, set_header)
  local name = HEADERS[property_header]
  if not name then
    return
  end

  local value = get_property(self, property_header)
  if not value then
    return
  end

  set_header(name, value)
end


local function set_property_headers(self, headers, set_header)
  if not headers then
    return
  end

  local count = #headers
  if count == 0 then
    return
  end

  for i = 1, count do
    set_property_header(self, headers[i], set_header)
  end
end


local function set_property_headers_vararg(self, set_header, count, ...)
  if count == 1 then
    local header_or_headers = select(1, ...)
    if type(header_or_headers) == "table" then
      return set_property_headers(self, header_or_headers, set_header)
    end

    return set_property_header(self, header_or_headers, set_header)
  end

  for i = 1, count do
    local property_header = select(i, ...)
    set_property_header(self, property_header, set_header)
  end
end


---
-- Session
-- @section instance


local fake_info_mt = {}


function fake_info_mt:set(key, value)
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to set session info on closed session")
  session.data[session.data_index][1]["@" .. key] = value
end


function fake_info_mt:get(key)
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to get session info on closed session")
  return session.data[session.data_index][1]["@" .. key]
end


function fake_info_mt:save()
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to save session info on closed session")
  if not is_open(session) then
    return nil, "unable to save session info on nonexistent session"
  end
  return session:save()
end


fake_info_mt.__index = fake_info_mt


local fake_info = {}


function fake_info.new(session)
  return setmetatable({
    session = session,
    data = false,
  }, fake_info_mt)
end


local info_mt = {}


info_mt.__index = info_mt


---
-- Set a value in the session information store.
--
-- @function instance.info:set
-- @tparam string key key
-- @param value value
function info_mt:set(key, value)
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to set session info on closed session")
  local audience = session.data[session.data_index][2]
  local data = self.data
  if data then
    if data[audience] then
      data[audience][key] = value

    else
      data[audience] = {
        [key] = value,
      }
    end

  else
    self.data = {
      [audience] = {
        [key] = value,
      },
    }
  end
end


---
-- Get a value from the session information store.
--
-- @function instance.info:get
-- @tparam string key key
-- @return value
function info_mt:get(key)
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to get session info on closed session")
  local data = self.data
  if not data then
    return
  end

  local audience = session.data[session.data_index][2]
  data = self.data[audience]
  if not data then
    return
  end

  return data[key]
end


---
-- Save information.
--
-- With server-side storage, it updates only the backend storage and does not
-- send a new session cookie, but when `remember` is enabled and the request
-- has no valid remember cookie, it issues a new remember cookie. With cookie
-- sessions, the information is a part of the session data, and it calls
-- @{instance:save|session:save}, which sends a new session cookie.
--
-- It fails on a session that was not opened (e.g. one created with
-- @{module.new|session.new}): it returns
-- `nil, "unable to save session info on nonexistent session"`.
--
-- @function instance.info:save
-- @treturn true|nil ok
-- @treturn string error message
function info_mt:save()
  local session = self.session
  assert(session.state ~= STATE_CLOSED, "unable to save session info on closed session")
  if not is_open(session) then
    return nil, "unable to save session info on nonexistent session"
  end

  if session.state == STATE_STALE then
    return nil, STALE_ERROR
  end

  local data = self.data
  if not data then
    return true
  end

  if session.exchange_once then
    -- another request may have exchanged the session after it was opened, and
    -- the old session is then kept only for stale ttl, but saving its info
    -- would keep it for its whole lifetime
    local exchanged, err = is_session_exchanged(session)
    if err then
      return nil, errmsg(err, "unable to check session exchange")
    end

    if exchanged == REVOKED then
      return nil, "session revoked"
    end

    if exchanged then
      session.state = STATE_STALE
      return nil, STALE_ERROR
    end
  end

  local err
  data, err = encode_json(data)
  if not data then
    return nil, errmsg(err, "unable to json encode session info")
  end

  data, err = encode_base64url(data)
  if not data then
    return nil, errmsg(err, "unable to base64url encode session info")
  end

  local ok, err = save_info(session, data)
  if not ok then
    return nil, err
  end

  if get_remember(session) then
    if not session.remember_meta then
      local remembered = open(session, true, true)
      if not remembered then
        return save(session, nil, true)
      end
    end

    return save_info(session, data, true)
  end

  return true
end


local info = {}


function info.new(session)
  return setmetatable({
    session = session,
    data = false,
  }, info_mt)
end


local metatable = {}


metatable.__index = metatable


function metatable.__newindex()
  error("attempt to update a read-only table", 2)
end


---
-- Set the session data.
--
-- @function instance:set_data
-- @tparam table data data
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if not exists then
--   session:set_data({
--     cart = {},
--   })
--   session:save()
-- end
function metatable:set_data(data)
  assert(self.state ~= STATE_CLOSED, "unable to set session data on closed session")
  assert(type(data) == "table", "invalid session data")
  self.data[self.data_index][1] = data
end


---
-- Get the session data.
--
-- @function instance:get_data
-- @treturn table value
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local data = session:get_data()
--   ngx.req.set_header("Authorization", "Bearer " .. data.access_token)
-- end
function metatable:get_data()
  assert(self.state ~= STATE_CLOSED, "unable to set session data on closed session")
  return self.data[self.data_index][1]
end


---
-- Set a value in the session.
--
-- @function instance:set
-- @tparam string key key
-- @param value value
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if not exists then
--   session:set("access-token", "eyJ...")
--   session:save()
-- end
function metatable:set(key, value)
  assert(self.state ~= STATE_CLOSED, "unable to set session data value on closed session")
  if self.storage or byte(key, 1) ~= AT_BYTE then
    self.data[self.data_index][1][key] = value
  else
    self.data[self.data_index][1]["$" .. key] = value
  end
end


---
-- Get a value from the session.
--
-- @function instance:get
-- @tparam string key key
-- @return value
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local access_token = session:get("access-token")
--   ngx.req.set_header("Authorization", "Bearer " .. access_token)
-- end
function metatable:get(key)
  assert(self.state ~= STATE_CLOSED, "unable to get session data value on closed session")
  if self.storage or byte(key, 1) ~= AT_BYTE then
    return self.data[self.data_index][1][key]
  else
    return self.data[self.data_index][1]["$" .. key]
  end
end


---
-- Set the session audience.
--
-- The audience namespaces the sessions of a cookie: a single cookie can hold
-- several sessions, one for each audience, each with its own data, subject,
-- sid, and issuer, and each logged out on its own. It is a name that the
-- application chooses, e.g. one for each application or service that shares
-- the cookie. It is not the `aud` claim of a token (e.g. of OpenID Connect),
-- and the library does not compare it to one.
--
-- It renames the audience of the current session, and does not switch to
-- another audience of the cookie. When the cookie already has an audience with
-- that name, that audience is removed and replaced by the current one. To work
-- with another audience, open the session with that `audience` in the
-- @{configuration}.
--
-- @function instance:set_audience
-- @tparam string audience audience
--
-- @usage
-- local session = require("resty.session").new()
-- session:set_audience("my-service")
function metatable:set_audience(audience)
  assert(self.state ~= STATE_CLOSED, "unable to set audience on closed session")

  local data = self.data
  local data_index = self.data_index
  local current_audience = data[data_index][2]
  if audience == current_audience then
    return
  end

  local info_data = self.info.data
  if info_data then
    info_data[audience] = info_data[current_audience]
    info_data[current_audience] = nil
  end

  local count = #data
  if count == 1 then
    data[1][2] = audience
    return
  end

  local previous_index
  for i = 1, count do
    if data[i][2] == audience then
      previous_index = i
      break
    end
  end

  data[data_index][2] = audience

  if not previous_index or previous_index == data_index then
    return
  end

  remove(data, previous_index)

  if previous_index < data_index then
    self.data_index = data_index - 1
  end
end


---
-- Get the session audience.
--
-- See @{instance:set_audience|session:set_audience}.
--
-- @function instance:get_audience
-- @treturn string audience
function metatable:get_audience()
  assert(self.state ~= STATE_CLOSED, "unable to get audience on closed session")
  return self.data[self.data_index][2]
end


---
-- Set the session subject.
--
-- @function instance:set_subject
-- @tparam string|number subject subject
--
-- @usage
-- local session = require("resty.session").new()
-- session:set_subject("john@doe.com")
function metatable:set_subject(subject)
  assert(self.state ~= STATE_CLOSED, "unable to set subject on closed session")
  local entry = self.data[self.data_index]
  if entry[3] ~= subject then
    entry[3] = subject
    entry[6] = nil -- a new login
  end
end


---
-- Get the session subject.
--
-- @function instance:get_subject
-- @treturn string subject
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local subject = session:get_subject()
-- end
function metatable:get_subject()
  assert(self.state ~= STATE_CLOSED, "unable to get subject on closed session")
  return self.data[self.data_index][3]
end


---
-- Set the session sid.
--
-- The session id given by an identity provider for the current audience, such
-- as the `sid` claim of OpenID Connect or the `SessionIndex` of SAML. It is not
-- the id of this session, which is the `id` property of
-- @{instance:get_property|session:get_property}.
--
-- @function instance:set_sid
-- @tparam string|nil sid identity provider session id (`nil` removes it)
--
-- @usage
-- local session = require("resty.session").new()
-- session:set_sid(id_token.sid)
function metatable:set_sid(sid)
  assert(self.state ~= STATE_CLOSED, "unable to set sid on closed session")
  assert(sid == nil or type(sid) == "string", "invalid sid")
  local entry = self.data[self.data_index]
  if entry[4] ~= sid then
    entry[4] = sid
    entry[6] = nil -- a new login
  end
end


---
-- Get the session sid.
--
-- @function instance:get_sid
-- @treturn string|nil identity provider session id
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local sid = session:get_sid()
-- end
function metatable:get_sid()
  assert(self.state ~= STATE_CLOSED, "unable to get sid on closed session")
  return self.data[self.data_index][4]
end


---
-- Set the session issuer.
--
-- The issuer that authenticated the subject of the current audience, such as
-- the `iss` claim of OpenID Connect. Subjects and sids are unique only within
-- their issuer. A revocation with an `iss` (e.g. a logout token passed to
-- @{module.revoke|session.revoke}) only matches the sessions that have the same
-- issuer, and a revocation without one only the sessions that have none, so set
-- it when the sessions are revoked with an `iss`, or when they can be
-- authenticated by more than one issuer.
--
-- @function instance:set_issuer
-- @tparam string|nil issuer issuer (`nil` removes it)
--
-- @usage
-- local session = require("resty.session").new()
-- session:set_issuer(id_token.iss)
function metatable:set_issuer(issuer)
  assert(self.state ~= STATE_CLOSED, "unable to set issuer on closed session")
  assert(issuer == nil or type(issuer) == "string", "invalid issuer")
  local entry = self.data[self.data_index]
  if entry[5] ~= issuer then
    entry[5] = issuer
    entry[6] = nil -- a new login
  end
end


---
-- Get the session issuer.
--
-- @function instance:get_issuer
-- @treturn string|nil issuer
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local issuer = session:get_issuer()
-- end
function metatable:get_issuer()
  assert(self.state ~= STATE_CLOSED, "unable to get issuer on closed session")
  return self.data[self.data_index][5]
end


---
-- Get a session property.
--
-- Possible property names:
-- * `"id"`: The 43-byte session id (the same as the nonce, but base64 url-encoded)
-- * `"nonce"`: The 32-byte nonce (the same as the session id, but in raw bytes)
-- * `"audience"`: The current session audience
-- * `"subject"`: The current session subject
-- * `"timeout"`: The closest timeout (in seconds) (what's left of it)
-- * `"idling-timeout"`: The session idling timeout (in seconds) (what's left of it)
-- * `"rolling-timeout"`: The session rolling timeout (in seconds) (what's left of it)
-- * `"absolute-timeout"`: The session absolute timeout (in seconds) (what's left of it)
--
-- The timeouts can also be given with underscores (`"idling_timeout"`,
-- `"rolling_timeout"`, and `"absolute_timeout"`). A timeout that is disabled
-- (`0`) returns `nil`. Other names fall back to the raw metadata of the
-- session, e.g. `"sid"` returns the raw session id (the nonce), not the identity
-- provider sid of @{instance:set_sid|session:set_sid}.
--
-- @function instance:get_property
-- @tparam string name property name
-- @treturn string|number|nil metadata
--
-- @usage
-- local session, err, exists = require("resty.session").open()
-- if exists then
--   local timeout = session:get_property("timeout")
-- end
function metatable:get_property(name)
  assert(self.state ~= STATE_CLOSED, "unable to get session property on closed session")
  return get_property(self, name)
end


---
-- Set persistent sessions on/off.
--
-- In many login forms, the user is given an option for "remember me".
-- You can call this function based on what the user selected.
--
-- A session that was saved with persistent sessions disabled carries that
-- choice in its metadata, so `set_remember(true)` cannot turn them back on for
-- it: @{instance:get_remember|session:get_remember} keeps returning `false`
-- until the session is destroyed and a new one is created.
--
-- @function instance:set_remember
-- @tparam boolean value `true` to enable persistent sessions, `false` to disable them
function metatable:set_remember(value)
  assert(self.state ~= STATE_CLOSED, "unable to set remember on closed session")
  assert(type(value) == "boolean", "invalid remember value")
  if value == false then
    self.flags = set_flag(self.flags, FLAG_FORGET)
  else
    self.flags = unset_flag(self.flags, FLAG_FORGET)
  end

  self.remember = value
end


---
-- Get the state of persistent sessions.
--
-- @function instance:get_remember
-- @treturn boolean `true` when persistent sessions are enabled, otherwise `false`
function metatable:get_remember()
  assert(self.state ~= STATE_CLOSED, "unable to get remember on closed session")
  return get_remember(self)
end


---
-- Check whether the request carried an existing session.
--
-- Returns `true` when @{instance:open|session:open} succeeded (the same as the `exists`
-- value of @{module.open|session.open} and @{module.start|session.start}), and keeps returning it after
-- the session is saved, logged out, or destroyed.
--
-- @function instance:is_existing
-- @treturn boolean `true` when the session existed before the request, otherwise `false`
function metatable:is_existing()
  return self.existing
end


---
-- Check whether the session is stale.
--
-- A stale session was exchanged by another request (with `exchange_once`).
-- It can still be read, touched, refreshed, and destroyed, but not saved:
-- @{instance:save|session:save} returns `nil, "session is stale"`, and
-- `session:touch` and `session:refresh` do nothing. It can be logged out only
-- when it has a single audience (the logout then destroys it): logging out one
-- of several audiences saves the session, and fails with `"session is stale"`.
--
-- With server-side storage, a session is only known to be stale after it is
-- saved, touched, or refreshed, so `false` does not mean that no other
-- request has exchanged it.
--
-- @function instance:is_stale
-- @treturn boolean `true` when the session is known to be stale, otherwise `false`
function metatable:is_stale()
  return self.state == STATE_STALE
end


---
-- Check whether the session was reused.
--
-- A cookie session (with `exchange_once`) that another request exchanged for a
-- new one, and that is used again after `stale_ttl`, is rejected:
-- @{instance:open|session:open} returns `nil, "session reused"`. Either the
-- browser did not get the new cookie (e.g. a lost response, or a client that
-- was offline), or someone else has a copy of the cookie. The session is then
-- a new session, as after any session that does not open, and the identity of
-- the reused session is given by @{instance:get_reused|session:get_reused}.
--
-- @function instance:is_reused
-- @treturn boolean `true` when the session was reused, otherwise `false`
--
-- @usage
-- local session = require("resty.session").open()
-- if session:is_reused() then
--   ngx.log(ngx.WARN, "reused session of ", session:get_reused().sub)
-- end
function metatable:is_reused()
  return self.reused ~= false
end


---
-- Get the identity of a reused session.
--
-- When @{instance:is_reused|session:is_reused} returns `true`, returns the
-- identity of the reused session for the audience of this session, so that the
-- application can react to the reuse, e.g. revoke the login of the identity
-- provider with @{module.revoke|session.revoke} (see also the `revoke_reuse`
-- @{configuration}). The fields have the names of the claims, so the identity
-- can be passed to @{module.revoke|session.revoke} as it is. The `aud` field is
-- the audience of the session (its namespace within the cookie, see
-- @{instance:set_audience|session:set_audience}), not an `aud` claim of a token.
--
-- @function instance:get_reused
-- @treturn table|nil `{ aud, sub, sid, iss }` of the reused session, or `nil`
--
-- @usage
-- local session = require("resty.session").open()
-- local reused = session:get_reused()
-- if reused then
--   require("resty.session").revoke(reused)
-- end
function metatable:get_reused()
  return self.reused or nil
end


---
-- Check whether the session is closed.
--
-- A session is closed after it is destroyed, logged out, or closed, and can
-- no longer be used. Every successful @{instance:logout|session:logout} closes
-- the instance, also when the other audiences of the cookie stay logged in.
--
-- @function instance:is_closed
-- @treturn boolean `true` when the session is closed, otherwise `false`
function metatable:is_closed()
  return self.state == STATE_CLOSED
end


local function open_session(self)
  local exists, err, audience_error = open(self)
  if exists then
    return true
  end

  if audience_error then
    return nil, err
  end

  if not self.remember then
    return nil, err
  end

  local remembered, remember_err = open(self, true)
  if not remembered then
    if self.reused then
      return nil, remember_err
    end

    return nil, err
  end

  local ok, err, stale = save(self, nil, true)
  if not ok then
    if not stale then
      return nil, err
    end

    -- another request already restored the session from the remember cookie,
    -- so this one can only read it
    self.state = STATE_STALE
    self.meta = DUMMY_META
    return true
  end

  self.state = STATE_NEW
  self.meta = DUMMY_META

  ok, err = save(self, STATE_OPEN)
  if not ok then
    return nil, err
  end

  return true
end


---
-- Open a session.
--
-- This can be used to open a session.
--
-- Some of the error messages: `"missing session cookie"`, `"session revoked"`
-- (destroyed, logged out, or revoked with @{module.revoke|session.revoke}),
-- `"session reused"` (see @{instance:is_reused|session:is_reused} and
-- @{instance:get_reused|session:get_reused}), and with `revocation_fail_mode`
-- `"closed"`, `"unable to check session revocation"` followed by the error.
--
-- @function instance:open
-- @treturn true|nil ok
-- @treturn string error message
function metatable:open()
  local ok, err = open_session(self)
  self.existing = ok == true
  return ok, err
end


---
-- Save the session.
--
-- Saves the session data and issues a new session cookie with a new session id.
-- When `remember` is enabled, it will also issue a new persistent cookie and
-- possibly save the data in the backend store.
--
-- @function instance:save
-- @treturn true|nil ok
-- @treturn string error message
function metatable:save()
  assert(self.state ~= STATE_CLOSED, "unable to save closed session")
  if self.state == STATE_STALE then
    return nil, STALE_ERROR
  end

  local ok, err = drop_revoked_audiences(self)
  if not ok then
    return nil, err
  end

  local stale
  ok, err, stale = save(self)
  if not ok then
    if stale then
      self.state = STATE_STALE
    end

    return nil, err
  end

  if get_remember(self) then
    if not self.remember_meta then
      open(self, true, "meta")
    end

    local ok, err, stale = save(self, nil, true)
    if not ok and not stale then
      log(WARN, "[session] ", err)
    end
  end

  return true
end


---
-- Touch the session.
--
-- Updates the idling offset of the session by sending an updated session cookie.
-- It only sends the client cookie and does not write to the storage (with
-- `exchange_once`, it reads the exchange record of the session from the storage
-- first). Normally, the `session:refresh` is used to call this indirectly.
--
-- With `exchange_once`, a session that another request has exchanged is not
-- touched, and `true` is returned, and a session that was revoked after it was
-- opened returns `nil, "session revoked"`.
--
-- @function instance:touch
-- @treturn true|nil ok
-- @treturn string error message
function metatable:touch()
  assert(self.state ~= STATE_CLOSED, "unable to touch closed session")
  if not is_open(self) then
    return nil, "unable to touch nonexistent session"
  end

  -- the session was exchanged by another request, and that response carries the new cookie
  if self.state == STATE_STALE then
    return true
  end

  if self.exchange_once then
    -- another request may have exchanged the session after it was opened, and
    -- touching it would send the old cookie again
    local exchanged, err = is_session_exchanged(self)
    if err then
      if self.storage then
        -- the errors of the session storage are errors, as on save
        return nil, errmsg(err, "unable to check session exchange")
      end

      -- a read from the revocation storage follows the revocation fail mode
      local ok
      ok, err = handle_revocation_error(self, err, "unable to check session exchange")
      if not ok then
        return nil, err
      end

    elseif exchanged == REVOKED then
      -- revoked after it was opened (e.g. with a cached revocation lookup)
      return nil, "session revoked"

    elseif exchanged then
      self.state = STATE_STALE
      return true
    end
  end

  local meta = self.meta
  local idling_offset = min(time() - meta.creation_time - meta.rolling_offset, MAX_IDLING_OFFSET)

  HEADER_BUFFER:reset():put(sub(meta.header, 1, HEADER_TOUCH_SIZE),
                            bpack(IDLING_OFFSET_SIZE, idling_offset))

  local msg = bind(HEADER_BUFFER:tostring(), meta.flags)
  local mac, err = calculate_mac(meta.ikm, meta.sid, msg)
  if not mac then
    return nil, err
  end

  local payload_header = HEADER_BUFFER:put(mac):get()

  meta.idling_offset = idling_offset
  meta.header        = payload_header

  payload_header, err = encode_base64url(payload_header)
  if not payload_header then
    return nil, errmsg(err, "unable to base64url encode session header")
  end

  local cookie_flags = self.cookie_flags
  local cookie_name = self.cookie_name
  local cookie_data
  if self.storage then
    cookie_data = fmt("%s=%s%s", cookie_name, payload_header, cookie_flags)
  else
    cookie_data = fmt("%s=%s%s%s", cookie_name, payload_header, meta.initial_chunk, cookie_flags)
  end

  header["Set-Cookie"] = merge_cookies(header["Set-Cookie"], #cookie_name, cookie_name, cookie_data)

  return true
end


---
-- Refresh the session.
--
-- Either saves the session (creating a new session id) or touches the session,
-- depending on whether the rolling timeout is getting closer, which means
-- by default when 3/4 of the rolling timeout is spent - 45 minutes with the
-- default rolling timeout of an hour. The touch has a threshold, by default one minute,
-- so it may be skipped in some cases (you can call `session:touch()` to force it).
--
-- Unlike @{instance:save|session:save}, its save does not check the other
-- audiences of the session for revocations, and does not issue or refresh the
-- remember cookie.
--
-- @function instance:refresh
-- @treturn true|nil ok
-- @treturn string error message
function metatable:refresh()
  assert(self.state ~= STATE_CLOSED, "unable to refresh closed session")
  if not is_open(self) then
    return nil, "unable to refresh nonexistent session"
  end

  -- the session was exchanged by another request, and that response carries the new cookie
  if self.state == STATE_STALE then
    return true
  end

  local rolling_timeout = self.rolling_timeout
  local idling_timeout = self.idling_timeout
  if rolling_timeout == 0 and idling_timeout == 0 then
    return true
  end

  local meta = self.meta
  local rolling_elapsed = meta.timestamp - meta.creation_time - meta.rolling_offset

  if rolling_timeout > 0 then
    if rolling_elapsed >= rolling_timeout * 0.75 then
      -- TODO: in case the session was modified before calling this function, the possible remember me cookie needs to be saved too?
      local ok, err, stale = save(self)
      if not ok and stale then
        self.state = STATE_STALE
        return true
      end

      return ok, err
    end
  end

  if idling_timeout > 0 then
    local idling_elapsed = rolling_elapsed - meta.idling_offset
    if idling_elapsed > self.touch_threshold then
      return self:touch()
    end
  end

  return true
end


---
-- Log out the session.
--
-- Logout either destroys the session or just clears the data for the current audience,
-- and saves it (logging out from the current audience).
--
-- @function instance:logout
-- @treturn true|nil ok
-- @treturn string error message
function metatable:logout()
  assert(self.state ~= STATE_CLOSED, "unable to logout closed session")
  if not is_open(self) then
    return nil, "unable to logout nonexistent session"
  end

  local data = self.data
  if #data == 1 then
    return self:destroy()
  end

  local data_index = self.data_index
  local entry = data[data_index]
  local audience = entry[2]
  local info_store = self.info
  local info_data = info_store and info_store.data
  local audience_info
  if info_data then
    audience_info = info_data[audience]
    info_data[audience] = nil
    if table_is_empty(info_data) then
      info_store.data = false
    end
  end

  remove(data, data_index)

  -- the logged out audience was removed, so point to an audience that remains
  if data_index > #data then
    self.data_index = #data
  end

  local ok, err, stale = save(self, STATE_CLOSED)
  if not ok then
    -- the audience is not logged out, so put it back
    insert(data, data_index, entry)
    self.data_index = data_index
    if info_data then
      info_data[audience] = audience_info
      info_store.data = info_data
    end

    if stale then
      self.state = STATE_STALE
    end

    return nil, err
  end

  if get_remember(self) then
    if not self.remember_meta then
      open(self, true, "meta")
    end

    -- the remember cookie is written without the audience, but a logout does
    -- not create a remember cookie
    local remember_meta = self.remember_meta
    if remember_meta and remember_meta.creation_time then
      local ok, err = save(self, nil, true)
      if not ok then
        -- otherwise a restore from the remember cookie would bring back the
        -- audience, so the session is not remembered anymore
        log(WARN, "[session] ", err, ", clearing the remember cookie")
        ok, err = destroy(self, true)
        if not ok then
          log(WARN, "[session] ", err)
        end
      end
    end
  end

  return true
end


---
-- Destroy the session.
--
-- Destroy the session and clear the cookies.
--
-- @function instance:destroy
-- @treturn true|nil ok
-- @treturn string error message
function metatable:destroy()
  assert(self.state ~= STATE_CLOSED, "unable to destroy closed session")
  if not is_open(self) then
    return nil, "unable to destroy nonexistent session"
  end

  -- the cookies are cleared also when the sessions cannot be revoked (or
  -- deleted), and then the first error is returned
  local ok, err = destroy(self)
  if not ok and self.state ~= STATE_CLOSED then
    return nil, err
  end

  if get_remember(self) then
    if not self.remember_meta then
      local remembered, remember_err = open(self, true, "header")
      if not remembered then
        if not var["cookie_" .. self.remember_cookie_name] then
          if err then
            return nil, err
          end

          return true
        end

        -- the remember cookie could not be read, but it is cleared
        err = err or remember_err
      end
    end

    local remember_ok, remember_err = destroy(self, true)
    if not remember_ok then
      err = err or remember_err
    end
  end

  if err then
    return nil, err
  end

  return true
end


---
-- Close the session.
--
-- Just closes the session instance so that it cannot be used anymore.
--
-- @function instance:close
function metatable:close()
  self.state = STATE_CLOSED
end


---
-- Clear the request session cookie.
--
-- Modifies the request headers by removing the session related
-- cookies. This is useful when you use the session library on
-- a proxy server and don't want the session cookies to be forwarded
-- to the upstream service.
--
-- @function instance:clear_request_cookie
-- @treturn true|nil ok
-- @treturn string error message
function metatable:clear_request_cookie()
  assert(self.state ~= STATE_CLOSED, "unable to clear session request cookie on closed session")
  if not is_open(self) then
    return nil, "unable to clear session request cookie on nonexistent session"
  end

  local ok = clear_request_cookie(self)
  if not ok then
    return nil, "unable to clear session request cookie"
  end

  if get_remember(self) then
    ok = clear_request_cookie(self, true)
    if not ok then
      return nil, "unable to clear persistent session request cookie"
    end
  end

  return true
end


---
-- Sets the request and response headers.
--
-- @function instance:set_headers
-- @tparam[opt] string ...
-- @treturn true|nil ok
-- @treturn string error message
function metatable:set_headers(...)
  assert(self.state ~= STATE_CLOSED, "unable to set request/response headers on closed session")
  if not is_open(self) then
    return nil, "unable to set request/response headers on nonexistent session"
  end

  local count = select("#", ...)
  if count == 0 then
    set_property_headers(self, self.request_headers, set_request_header)
    set_property_headers(self, self.response_headers, set_response_header)
    return true
  end

  set_property_headers_vararg(self, set_request_header, count, ...)
  set_property_headers_vararg(self, set_response_header, count, ...)

  return true
end


---
-- Set the request headers.
--
-- @function instance:set_request_headers
-- @tparam[opt] string ...
-- @treturn true|nil ok
-- @treturn string error message
function metatable:set_request_headers(...)
  assert(self.state ~= STATE_CLOSED, "unable to set request headers on closed session")
  if not is_open(self) then
    return nil, "unable to set request headers on nonexistent session"
  end

  local count = select("#", ...)
  if count == 0 then
    set_property_headers(self, self.request_headers, set_request_header)
    return true
  end

  set_property_headers_vararg(self, set_request_header, count, ...)
  return true
end


---
-- Set the response headers.
--
-- @function instance:set_response_headers
-- @tparam[opt] string ...
-- @treturn true|nil ok
-- @treturn string error message
function metatable:set_response_headers(...)
  assert(self.state ~= STATE_CLOSED, "unable to set response headers on closed session")
  if not is_open(self) then
    return nil, "unable to set response headers on nonexistent session"
  end

  local count = select("#", ...)
  if count == 0 then
    set_property_headers(self, self.response_headers, set_response_header)
    return true
  end

  set_property_headers_vararg(self, set_response_header, count, ...)
  return true
end



local session = {
  _VERSION = "4.5.1",
  metatable = metatable,
}


---
-- Configuration
-- @section configuration


---
-- Session configuration.
-- @field secret The secret used for the key derivation. The secret is hashed with SHA-256 before using it. E.g. `"RaJKp8UQW1"`.
-- @field secret_fallbacks An array of secrets that can be used as alternative secrets (when doing key rotation). E.g. `{ "6RfrAYYzYq", "MkbTkkyF9C" }`.
-- @field ikm The initial key material (or ikm) can be specified directly (without using a secret) with exactly 32 bytes of data. E.g. `"5ixIW4QVMk0dPtoIhn41Eh1I9enP2060"`.
-- @field ikm_fallbacks An array of initial key materials that can be used as alternative keys (when doing key rotation). E.g. `{ "QvPtlPKxOKdP5MCu1oI3lOEXIVuDckp7" }`.
-- @field cookie_prefix The cookie prefix, use `nil`, `"__Host-"` or `"__Secure-"` (defaults to `nil`). Both prefixes force `cookie_secure` to `true`, and `"__Host-"` also forces the cookie path to `"/"` and removes the cookie domain.
-- @field cookie_name The session cookie name, e.g. `"session"` (defaults to `"session"`).
-- @field cookie_path The cookie path, e.g. `"/"` (defaults to `"/"`).
-- @field cookie_domain The cookie domain, e.g. `"example.com"` (defaults to `nil`).
-- @field cookie_http_only Mark the cookie as HTTP only, use `true` or `false` (defaults to `true`).
-- @field cookie_secure Mark the cookie as secure, use `nil`, `true` or `false` (defaults to `nil`). It is forced to `true` when `cookie_prefix` is `"__Host-"` or `"__Secure-"`, when `cookie_same_site` is `"None"`, or when `cookie_same_party` is `true`.
-- @field cookie_priority The cookie priority, use `nil`, `"Low"`, `"Medium"`, or `"High"` (defaults to `nil`).
-- @field cookie_same_site The cookie same-site policy, use `nil`, `"Lax"`, `"Strict"`, `"None"`, or `"Default"` (defaults to `"Lax"`). The `"None"` policy forces `cookie_secure` to `true`.
-- @field cookie_same_party Mark the cookie with the same party flag, use `nil`, `true`, or `false` (default: `nil`). It forces `cookie_secure` to `true`, and an error is raised when it is used with the `"Strict"` same-site policy.
-- @field cookie_partitioned Mark the cookie with the partitioned flag, use `nil`, `true`, or `false` (default: `nil`).
-- @field remember Enable or disable persistent sessions, use `nil`, `true`, or `false` (defaults to `false`).
-- @field remember_safety The remember cookie key derivation complexity, use `nil`, `"None"` (fast), `"Low"`, `"Medium"`, `"High"` or `"Very High"` (slow) (defaults to `"Medium"`).
-- @field remember_cookie_name The persistent session cookie name, e.g. `"remember"` (defaults to `"remember"`).
-- @field audience The session audience, e.g. `"my-application"`: the namespace of the session within the cookie, not the `aud` claim of a token (see @{instance:set_audience|session:set_audience}) (defaults to `"default"`).
-- @field subject The session subject, e.g. `"john.doe@example.com"` (defaults to `nil`).
-- @field enforce_same_subject When set to `true`, audiences need to share the same subject. The library removes non-subject matching audience data on save.
-- @field stale_ttl When a server-side storage session is saved, a new session is created, and the stale ttl specifies how long the old storage record is kept. With `exchange_once`, it is how long the exchanged session can still be read, and it is also added to the lifetime of the exchange records and the revocation marks. Without `exchange_once`, an old cookie session stays valid until its own timeouts. E.g. `10` (defaults to `10`) (in seconds).
-- @field storage_cache_ttl The worker-local cache TTL for the session data of server-side storage sessions, `0` disables it. Other workers and servers may serve a destroyed session, or old session info, until it passes (defaults to `0`) (in seconds).
-- @field storage_cache_size The size of the worker-local cache for the session data of server-side storage sessions. The cache is shared by all the configurations of the worker, and it is created by the first configuration that enables it, so that configuration fixes its size (defaults to `1024`).
-- @field exchange_once When set to `true`, a session can be exchanged for a new one (saved) only once: the first save wins, and the old session can only be read until `stale_ttl` passes. Cookie sessions need `revocation`, and custom storages need to implement `add`, otherwise an error is raised (defaults to `false`).
-- @field revoke The kinds of revocations that the sessions are checked against when they are opened, use `sid` and `subject` (see @{module.revoke|session.revoke}). Each kind costs one storage lookup when a session that has that value is opened (cached like the session data, or for cookie sessions like the revocation records). Cookie sessions need `revocation` (defaults to `nil`).
-- @field revoke_reuse When set to `true`, a reused cookie session (see @{instance:is_reused|session:is_reused}) revokes the sessions that it was exchanged for, and the sids of its audiences (with `revoke` of `sid`). Anyone that has an old copy of the cookie can then log the user out. It also turns on `exchange_once`, and needs cookie sessions: an error is raised when `storage` is set (defaults to `false`).
-- @field idling_timeout The idling timeout specifies how long the session can be inactive until it is considered invalid, e.g. `900` (defaults to `900`, or 15 minutes) (in seconds).
-- @field rolling_timeout The rolling timeout specifies how long the session can be used until it needs to be renewed, e.g. `3600` (defaults to `3600`, or an hour) (in seconds).
-- @field absolute_timeout The absolute timeout limits how long the session can be renewed, until re-authentication is required, e.g. `86400` (defaults to `86400`, or a day) (in seconds).
-- @field remember_rolling_timeout The remember rolling timeout specifies how long the persistent session can be used until it needs to be renewed, e.g. `604800` (defaults to `604800`, or a week) (in seconds).
-- @field remember_absolute_timeout The remember absolute timeout limits how long the persistent session can be renewed, until re-authentication is required, e.g. `2592000` (defaults to `2592000`, or 30 days) (in seconds).
-- @field hash_storage_key Whether to hash or not the storage key. With the storage key hashed, it is impossible to decrypt data on the server side without having a cookie too (defaults to `false`).
-- @field hash_subject Whether to hash or not the subject when `store_metadata` is enabled, e.g. for PII reasons (defaults to `false`).
-- @field store_metadata Whether to also store the metadata of sessions, such as collecting the data of sessions for a specific audience belonging to a specific subject (defaults to `false`).
-- @field touch_threshold The touch threshold controls how frequently or infrequently the `session:refresh` touches the cookie, e.g. `60` (defaults to `60`, or a minute) (in seconds).
-- @field compression_threshold The compression threshold controls when the data is deflated, e.g. `1024` (defaults to `1024`, or a kilobyte) (in bytes).
-- @field bind Bind the session to the data acquired from the HTTP request or the connection, use `ip`, `scheme`, `user-agent`. E.g. `{ "scheme", "user-agent" }` will calculate the MAC utilizing also the HTTP request `Scheme` and the `User-Agent` header. An empty table means no binding (the default).
-- @field request_headers A set of headers to send to the upstream, use `id`, `audience`, `subject`, `timeout`, `idling-timeout`, `rolling-timeout`, `absolute-timeout`. E.g. `{ "id", "timeout" }` will set the `Session-Id` and `Session-Timeout` request headers when `set_headers` is called.
-- @field response_headers A set of headers to send to the downstream, use `id`, `audience`, `subject`, `timeout`, `idling-timeout`, `rolling-timeout`, `absolute-timeout`. E.g. `{ "id", "timeout" }` will set the `Session-Id` and `Session-Timeout` response headers when `set_headers` is called.
-- @field storage The storage is responsible for storing the session data, use `nil`, `"cookie"`, or `false` (the data is stored in the cookie), `"dshm"`, `"file"`, `"memcached"`, `"mysql"`, `"postgres"`, `"redis"`, or `"shm"`, or give the name of a custom module (`"custom-storage"`), or a `table` that implements the session storage interface (defaults to `nil`). A `"cookie"` or `false` given to @{module.new|session.new} (or `open`, `start`, etc.) overrides the storage configured with @{module.init|session.init}.
-- @field revocation The storage used for the cookie session revocation records, use `"dshm"`, `"file"`, `"memcached"`, `"mysql"`, `"postgres"`, `"redis"`, or `"shm"`, a custom storage module name, or a storage `table` with set and get methods, or use `nil` or `false` to disable it (defaults to `nil`). A `false` given to @{module.new|session.new} (or `open`, `start`, etc.) overrides the revocation configured with @{module.init|session.init}. It is ignored when `storage` is set.
-- @field revocation_fail_mode Whether a session is trusted when the revocation store cannot be read, use `"open"` (treat it as not revoked) or `"closed"` (reject the session). The writes return their errors in both modes (defaults to `"open"`).
-- @field revocation_cache_ttl The worker-local TTL for successful revocation lookups (`true`/`false`); `0` disables it (defaults to `5`) (in seconds).
-- @field revocation_error_cache_ttl The worker-local TTL for the revocation store errors; `0` disables it (defaults to `5`) (in seconds).
-- @field revocation_cache_size The size of the worker-local caches for the revocation lookups, and for the revocation store errors (a cache of its own). The caches are shared by all the configurations of the worker, and each is created by the first configuration that enables it, so that configuration fixes its size (defaults to `1024`).
-- @field dshm The configuration for the dshm storage, e.g. `{ prefix = "sessions" }`.
-- @field file The configuration for the file storage, e.g. `{ path = "/tmp", suffix = "session" }`.
-- @field memcached The configuration for the memcached storage, e.g. `{ prefix = "sessions" }`.
-- @field mysql The configuration for the MySQL / MariaDB storage, e.g. `{ database = "sessions" }`.
-- @field postgres The configuration for the Postgres storage, e.g. `{ database = "sessions" }`.
-- @field redis The configuration for the Redis / Redis Sentinel / Redis Cluster storages, e.g. `{ prefix = "sessions" }`.
-- @field shm The configuration for the shared memory storage, e.g. `{ zone = "sessions" }`.
-- @field ["custom-storage"] The custom storage (loaded with `require "custom-storage"`) configuration.
-- @table configuration


---
-- Initialization
-- @section initialization


---
-- Initialize the session library.
--
-- This function can be called on the `init` or `init_worker` phases on OpenResty
-- to set the global default configuration to all session instances created by this
-- library.
--
-- @function module.init
-- @tparam[opt] table configuration session @{configuration} overrides
--
-- @usage
-- require("resty.session").init({
--   audience = "my-application",
--   storage = "redis",
--   redis = {
--     username = "session",
--     password = "storage",
--   },
-- })


local function opt(configuration, name, default)
  if not configuration then
    return default
  end

  local value = configuration[name]
  if value == nil then
    if name == "ikm" then
      if configuration.secret then
        value = assert(sha256(configuration.secret))
      end

    elseif name == "ikm_fallbacks" then
      local secret_fallbacks = configuration.secret_fallbacks
      if secret_fallbacks then
        local count = #secret_fallbacks
        if count > 0 then
          value = table_new(count, 0)
          for i = 1, count do
            value[i] = assert(sha256(secret_fallbacks[i]))
          end
        end
      end

    end

  else
    if name == "ikm" then
      assert(#value == KEY_SIZE, "invalid ikm size")

    elseif name == "ikm_fallbacks" then
      local count = #value
      if count > 0 then
        for i = 1, count do
          assert(#value[i] == KEY_SIZE, "invalid ikm size in ikm_fallbacks")
        end
      end

    elseif name == "hash_storage_key" then
      value = value and sha256_storage_key or encode_base64url

    elseif name == "hash_subject" then
      value = value and sha256_subject or encode_base64url

    elseif name == "bind" then
      local flags = FLAGS_NONE
      for i = 1, #value do
        flags = set_flag(flags, assert(BINDS[value[i]], "invalid bind"))
      end
      value = flags

    elseif name == "request_headers" or name == "response_headers" then
      local count = #value
      if count > 0 then
        for i = 1, count do
          assert(HEADERS[value[i]], "invalid header name")
        end
      end

    elseif name == "storage" then
      -- `false` (not `nil`), so that a cookie storage overrides the default
      if value == false or value == "cookie" then
        return false
      end

      local t = type(value)
      if t == "string" then
        value = load_storage(value, configuration)
      else
        assert(t == "table", "invalid session storage")
      end

    elseif name == "revocation" then
      -- `false` (not `nil`), so that a disabled revocation overrides the default
      if value == false then
        return false

      else
        local t = type(value)
        if t == "string" then
          value = assert(load_storage(value, configuration), "unable to load session revocation storage")

        elseif t == "table" then
          if type(value.set) ~= "function" or type(value.get) ~= "function" then
            error("invalid session revocation")
          end

        else
          error("invalid session revocation")
        end
      end

    elseif name == "revocation_fail_mode" then
      assert(value == "open" or value == "closed", "invalid revocation fail mode")

    elseif name == "revocation_cache_ttl" then
      assert(type(value) == "number" and value >= 0, "invalid revocation cache ttl")

    elseif name == "revocation_error_cache_ttl" then
      assert(type(value) == "number" and value >= 0, "invalid revocation error cache ttl")

    elseif name == "revocation_cache_size" then
      assert(type(value) == "number" and value >= 1 and value % 1 == 0, "invalid revocation cache size")

    elseif name == "exchange_once" then
      assert(type(value) == "boolean", "invalid exchange once")

    elseif name == "revoke_reuse" then
      assert(type(value) == "boolean", "invalid revoke reuse")

    elseif name == "revoke" then
      if value ~= false then
        assert(type(value) == "table", "invalid revoke")
        local kinds
        for i = 1, #value do
          local kind = value[i]
          assert(kind == "sid" or kind == "subject", "invalid revoke")
          kinds = kinds or {}
          kinds[kind] = true
        end

        value = kinds or false
      end

    elseif name == "storage_cache_ttl" then
      assert(type(value) == "number" and value >= 0, "invalid storage cache ttl")

    elseif name == "storage_cache_size" then
      assert(type(value) == "number" and value >= 1 and value % 1 == 0, "invalid storage cache size")
    end
  end

  if value == nil then
    return default
  end

  return value
end


function session.init(configuration)
  DEFAULTS.ikm                        = opt(configuration, "ikm", DEFAULTS.ikm)
                                      or assert(sha256(assert(rand_bytes(KEY_SIZE))))
  DEFAULTS.ikm_fallbacks              = opt(configuration, "ikm_fallbacks")
  DEFAULTS.cookie_prefix              = opt(configuration, "cookie_prefix")
  DEFAULTS.cookie_name                = opt(configuration, "cookie_name", "session")
  DEFAULTS.cookie_path                = opt(configuration, "cookie_path", "/")
  DEFAULTS.cookie_domain              = opt(configuration, "cookie_domain")
  DEFAULTS.cookie_http_only           = opt(configuration, "cookie_http_only", true)
  DEFAULTS.cookie_secure              = opt(configuration, "cookie_secure")
  DEFAULTS.cookie_priority            = opt(configuration, "cookie_priority")
  DEFAULTS.cookie_same_site           = opt(configuration, "cookie_same_site", "Lax")
  DEFAULTS.cookie_same_party          = opt(configuration, "cookie_same_party")
  DEFAULTS.cookie_partitioned         = opt(configuration, "cookie_partitioned")
  DEFAULTS.remember                   = opt(configuration, "remember", false)
  DEFAULTS.remember_safety            = opt(configuration, "remember_safety", "Medium")
  DEFAULTS.remember_cookie_name       = opt(configuration, "remember_cookie_name", "remember")
  DEFAULTS.audience                   = opt(configuration, "audience", "default")
  DEFAULTS.subject                    = opt(configuration, "subject")
  DEFAULTS.enforce_same_subject       = opt(configuration, "enforce_same_subject", false)
  DEFAULTS.stale_ttl                  = opt(configuration, "stale_ttl", 10)                      -- 10 seconds
  DEFAULTS.idling_timeout             = opt(configuration, "idling_timeout", 900)                -- 15 minutes
  DEFAULTS.rolling_timeout            = opt(configuration, "rolling_timeout", 3600)              --  1 hour
  DEFAULTS.absolute_timeout           = opt(configuration, "absolute_timeout", 86400)            --  1 day
  DEFAULTS.remember_rolling_timeout   = opt(configuration, "remember_rolling_timeout", 604800)   --  1 week
  DEFAULTS.remember_absolute_timeout  = opt(configuration, "remember_absolute_timeout", 2592000) -- 30 days
  DEFAULTS.hash_storage_key           = opt(configuration, "hash_storage_key", encode_base64url)
  DEFAULTS.hash_subject               = opt(configuration, "hash_subject", encode_base64url)
  DEFAULTS.store_metadata             = opt(configuration, "store_metadata", false)
  DEFAULTS.touch_threshold            = opt(configuration, "touch_threshold", 60)                --  1 minute
  DEFAULTS.compression_threshold      = opt(configuration, "compression_threshold", 1024)        --  1 kB
  DEFAULTS.flags                      = opt(configuration, "bind", FLAGS_NONE)
  DEFAULTS.request_headers            = opt(configuration, "request_headers")
  DEFAULTS.response_headers           = opt(configuration, "response_headers")
  DEFAULTS.storage                    = opt(configuration, "storage") or nil
  DEFAULTS.revocation                 = opt(configuration, "revocation") or nil
  DEFAULTS.revocation_fail_mode       = opt(configuration, "revocation_fail_mode", "open")
  DEFAULTS.revocation_cache_ttl       = opt(configuration, "revocation_cache_ttl", 5)
  DEFAULTS.revocation_error_cache_ttl = opt(configuration, "revocation_error_cache_ttl", 5)
  DEFAULTS.revocation_cache_size      = opt(configuration, "revocation_cache_size", 1024)
  DEFAULTS.exchange_once              = opt(configuration, "exchange_once", false)
  DEFAULTS.revoke                     = opt(configuration, "revoke", false)
  DEFAULTS.revoke_reuse               = opt(configuration, "revoke_reuse", false)
  DEFAULTS.storage_cache_ttl          = opt(configuration, "storage_cache_ttl", 0)
  DEFAULTS.storage_cache_size         = opt(configuration, "storage_cache_size", 1024)
end


---
-- Constructors
-- @section constructors


---
-- Create a new session.
--
-- This creates a new session instance.
--
-- @function module.new
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn table session instance
--
-- @usage
-- local session = require("resty.session").new()
-- -- OR
-- local session = require("resty.session").new({
--   audience = "my-application",
-- })
function session.new(configuration)
  local ikm                        = opt(configuration, "ikm",                        DEFAULTS.ikm)
  local ikm_fallbacks              = opt(configuration, "ikm_fallbacks",              DEFAULTS.ikm_fallbacks)
  local cookie_prefix              = opt(configuration, "cookie_prefix",              DEFAULTS.cookie_prefix)
  local cookie_name                = opt(configuration, "cookie_name",                DEFAULTS.cookie_name)
  local cookie_path                = opt(configuration, "cookie_path",                DEFAULTS.cookie_path)
  local cookie_domain              = opt(configuration, "cookie_domain",              DEFAULTS.cookie_domain)
  local cookie_http_only           = opt(configuration, "cookie_http_only",           DEFAULTS.cookie_http_only)
  local cookie_secure              = opt(configuration, "cookie_secure",              DEFAULTS.cookie_secure)
  local cookie_priority            = opt(configuration, "cookie_priority",            DEFAULTS.cookie_priority)
  local cookie_same_site           = opt(configuration, "cookie_same_site",           DEFAULTS.cookie_same_site)
  local cookie_same_party          = opt(configuration, "cookie_same_party",          DEFAULTS.cookie_same_party)
  local cookie_partitioned         = opt(configuration, "cookie_partitioned",         DEFAULTS.cookie_partitioned)
  local remember                   = opt(configuration, "remember",                   DEFAULTS.remember)
  local remember_safety            = opt(configuration, "remember_safety",            DEFAULTS.remember_safety)
  local remember_cookie_name       = opt(configuration, "remember_cookie_name",       DEFAULTS.remember_cookie_name)
  local audience                   = opt(configuration, "audience",                   DEFAULTS.audience)
  local subject                    = opt(configuration, "subject",                    DEFAULTS.subject)
  local enforce_same_subject       = opt(configuration, "enforce_same_subject",       DEFAULTS.enforce_same_subject)
  local stale_ttl                  = opt(configuration, "stale_ttl",                  DEFAULTS.stale_ttl)
  local idling_timeout             = opt(configuration, "idling_timeout",             DEFAULTS.idling_timeout)
  local rolling_timeout            = opt(configuration, "rolling_timeout",            DEFAULTS.rolling_timeout)
  local absolute_timeout           = opt(configuration, "absolute_timeout",           DEFAULTS.absolute_timeout)
  local remember_rolling_timeout   = opt(configuration, "remember_rolling_timeout",   DEFAULTS.remember_rolling_timeout)
  local remember_absolute_timeout  = opt(configuration, "remember_absolute_timeout",  DEFAULTS.remember_absolute_timeout)
  local hash_storage_key           = opt(configuration, "hash_storage_key",           DEFAULTS.hash_storage_key)
  local hash_subject               = opt(configuration, "hash_subject",               DEFAULTS.hash_subject)
  local store_metadata             = opt(configuration, "store_metadata",             DEFAULTS.store_metadata)
  local touch_threshold            = opt(configuration, "touch_threshold",            DEFAULTS.touch_threshold)
  local compression_threshold      = opt(configuration, "compression_threshold",      DEFAULTS.compression_threshold)
  local flags                      = opt(configuration, "bind",                       DEFAULTS.flags)
  local request_headers            = opt(configuration, "request_headers",            DEFAULTS.request_headers)
  local response_headers           = opt(configuration, "response_headers",           DEFAULTS.response_headers)
  local storage                    = opt(configuration, "storage",                    DEFAULTS.storage) or nil
  local revocation                 = opt(configuration, "revocation",                 DEFAULTS.revocation) or nil
  local revocation_fail_mode       = opt(configuration, "revocation_fail_mode",       DEFAULTS.revocation_fail_mode)
  local revocation_cache_ttl       = opt(configuration, "revocation_cache_ttl",       DEFAULTS.revocation_cache_ttl)
  local revocation_error_cache_ttl = opt(configuration, "revocation_error_cache_ttl", DEFAULTS.revocation_error_cache_ttl)
  local revocation_cache_size      = opt(configuration, "revocation_cache_size",      DEFAULTS.revocation_cache_size)
  local exchange_once              = opt(configuration, "exchange_once",              DEFAULTS.exchange_once)
  local revoke_kinds               = opt(configuration, "revoke",                     DEFAULTS.revoke)
  local revoke_reuse               = opt(configuration, "revoke_reuse",               DEFAULTS.revoke_reuse)
  local storage_cache_ttl          = opt(configuration, "storage_cache_ttl",          DEFAULTS.storage_cache_ttl)
  local storage_cache_size         = opt(configuration, "storage_cache_size",         DEFAULTS.storage_cache_size)

  if storage then
    revocation = nil

    if storage_cache_ttl > 0 and STORAGE_CACHE == nil then
      STORAGE_CACHE = assert(require("resty.lrucache").new(storage_cache_size))
    end

  else
    -- cookie sessions have no session data in a storage
    storage_cache_ttl = 0
  end

  if revoke_reuse then
    -- a reuse is detected with the exchange records of cookie sessions
    assert(not storage, "revoke_reuse requires cookie sessions")
    exchange_once = true
  end

  if exchange_once then
    if storage then
      assert(type(storage.add) == "function", "session storage does not implement add")
    else
      assert(revocation, "exchange_once requires a session storage or a session revocation storage")
      assert(type(revocation.add) == "function", "session revocation storage does not implement add")
    end
  end

  if revoke_kinds and not storage then
    assert(revocation, "revoke requires a session storage or a session revocation storage")
  end


  if cookie_prefix == "__Host-" then
    cookie_name          = cookie_prefix .. cookie_name
    remember_cookie_name = cookie_prefix .. remember_cookie_name
    cookie_path          = "/"
    cookie_domain        = nil
    cookie_secure        = true

  elseif cookie_prefix == "__Secure-" then
    cookie_name          = cookie_prefix .. cookie_name
    remember_cookie_name = cookie_prefix .. remember_cookie_name
    cookie_secure        = true

  elseif cookie_same_site == "None" then
    cookie_secure = true
  end

  if cookie_same_party then
    assert(cookie_same_site ~= "Strict", "SameParty session cookies cannot use SameSite=Strict")
    cookie_secure = true
  end

  FLAGS_BUFFER:reset()

  if cookie_domain and cookie_domain ~= "localhost" and cookie_domain ~= "" then
    FLAGS_BUFFER:put("; Domain=", cookie_domain)
  end

  FLAGS_BUFFER:put("; Path=", cookie_path, "; SameSite=", cookie_same_site)

  if cookie_priority then
    FLAGS_BUFFER:put("; Priority=", cookie_priority)
  end

  if cookie_same_party then
    FLAGS_BUFFER:put("; SameParty")
  end

  if cookie_partitioned then
    FLAGS_BUFFER:put("; Partitioned")
  end

  if cookie_secure then
    FLAGS_BUFFER:put("; Secure")
  end

  if cookie_http_only then
    FLAGS_BUFFER:put("; HttpOnly")
  end

  local cookie_flags = FLAGS_BUFFER:get()

  if revocation then
    if revocation_cache_ttl > 0 and REVOCATION_CACHE == nil then
      REVOCATION_CACHE = assert(require("resty.lrucache").new(revocation_cache_size))
    end

    if revocation_error_cache_ttl > 0 and REVOCATION_ERROR_CACHE == nil then
      REVOCATION_ERROR_CACHE = assert(require("resty.lrucache").new(revocation_cache_size))
    end
  end

  local self = setmetatable({
    stale_ttl                  = stale_ttl,
    idling_timeout             = idling_timeout,
    rolling_timeout            = rolling_timeout,
    absolute_timeout           = absolute_timeout,
    remember_rolling_timeout   = remember_rolling_timeout,
    remember_absolute_timeout  = remember_absolute_timeout,
    touch_threshold            = touch_threshold,
    compression_threshold      = compression_threshold,
    hash_storage_key           = hash_storage_key,
    hash_subject               = hash_subject,
    store_metadata             = store_metadata,
    enforce_same_subject       = enforce_same_subject,
    cookie_name                = cookie_name,
    cookie_flags               = cookie_flags,
    remember_cookie_name       = remember_cookie_name,
    remember_safety            = remember_safety,
    remember                   = remember,
    flags                      = flags,
    storage                    = storage,
    revocation                 = revocation,
    revocation_fail_mode       = revocation_fail_mode,
    revocation_cache_ttl       = revocation_cache_ttl,
    revocation_error_cache_ttl = revocation_error_cache_ttl,
    exchange_once              = exchange_once,
    revoke_kinds               = revoke_kinds,
    revoke_reuse               = revoke_reuse,
    storage_cache_ttl          = storage_cache_ttl,
    ikm                        = ikm,
    ikm_fallbacks              = ikm_fallbacks,
    request_headers            = request_headers,
    response_headers           = response_headers,
    state                      = STATE_NEW,
    existing                   = false,
    reused                     = false,
    meta                       = DUMMY_META,
    remember_meta              = DUMMY_REMEMBER_META,
    info                       = info,
    data_index                 = 1,
    data                       = {
      {
        {},
        audience,
        subject,
      },
    },
  }, metatable)

  if storage then
    self.info = info.new(self)
  else
    self.info = fake_info.new(self)
  end

  return self
end


---
-- Helpers
-- @section helpers


---
-- Open a session.
--
-- This can be used to open a session, and it will either return an existing
-- session or a new session.
--
-- @function module.open
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn table session instance
-- @treturn string error message
-- @treturn boolean `true` if the session existed, otherwise `false`
--
-- @usage
-- local session = require("resty.session").open()
-- -- OR
-- local session, err, exists = require("resty.session").open({
--   audience = "my-application",
-- })
function session.open(configuration)
  local self = session.new(configuration)
  local exists, err = self:open()
  if not exists then
    return self, err, false
  end

  return self, err, true
end


---
-- Start a session and refresh it as needed.
--
-- This can be used to start a session, and it will either return an existing
-- session or a new session. In case there is an existing session, the
-- session will be refreshed as well (as needed).
--
-- @function module.start
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn table session instance
-- @treturn string error message
-- @treturn boolean `true` if the session existed, otherwise `false`
-- @treturn boolean `true` if the session was refreshed, otherwise `false`
--
-- @usage
-- local session = require("resty.session").start()
-- -- OR
-- local session, err, exists, refreshed = require("resty.session").start({
--   audience = "my-application",
-- })
function session.start(configuration)
  local self, err, exists = session.open(configuration)
  if not exists then
    return self, err, false, false
  end

  local refreshed, err = self:refresh()
  if not refreshed then
    return self, err, true, false
  end

  return self, nil, true, true
end


---
-- Log out a session.
--
-- It logs out from a specific audience.
--
-- A single session cookie may be shared between multiple audiences
-- (or applications), thus there is a need to be able to log out from
-- just a single audience while keeping the session for the other
-- audiences.
--
-- When there is only a single audience, then this can be considered
-- equal to @{module.destroy|session.destroy}.
--
-- When the last audience is logged out, the cookie will be destroyed
-- as well and invalidated on the client.
--
-- @function module.logout
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn true|nil `true` if the session exists for an audience and was logged out successfully, otherwise `nil`
-- @treturn string error message
-- @treturn boolean `true` if the session existed, otherwise `false`
-- @treturn boolean `true` if the session was logged out, otherwise `false`
--
-- @usage
-- require("resty.session").logout()
-- -- OR
-- local ok, err, exists, logged_out = require("resty.session").logout({
--   audience = "my-application",
-- })
function session.logout(configuration)
  local self, err, exists = session.open(configuration)
  if not exists then
    return nil, err, false, false
  end

  local ok, err = self:logout()
  if not ok then
    return nil, err, true, false
  end

  return true, nil, true, true
end

---
-- Destroy a session.
--
-- It destroys the whole session and clears the cookies.
--
-- @function module.destroy
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn true|nil `true` if the session exists and was destroyed successfully, otherwise `nil`
-- @treturn string error message
-- @treturn boolean `true` if the session existed, otherwise `false`
-- @treturn boolean `true` if the session was destroyed, otherwise `false`
--
-- @usage
-- require("resty.session").destroy()
-- -- OR
-- local ok, err, exists, destroyed = require("resty.session").destroy({
--   cookie_name = "auth",
-- })
function session.destroy(configuration)
  local self, err, exists = session.open(configuration)
  if not exists then
    return nil, err, false, false
  end

  local ok, err = self:destroy()
  if not ok then
    return nil, err, true, false
  end

  return true, nil, true, true
end


---
-- Revoke sessions.
--
-- Revokes the sessions of a sid (see @{instance:set_sid|session:set_sid}) or of
-- a subject (see @{instance:set_subject|session:set_subject}) that were
-- authenticated at or before now, without a session cookie, e.g. on an OpenID
-- Connect back-channel logout. A revoked session is not opened anymore, and the
-- audiences of a session that are not revoked stay logged in. The kind must be
-- enabled with the `revoke` @{configuration}, and the issuer must be the one that
-- the sessions have (see @{instance:set_issuer|session:set_issuer}).
--
-- The options use the names of the claims of a logout token (`iss`, `sub`, and
-- `sid`), so that a validated logout token (or the identity of a reused
-- session, see @{instance:get_reused|session:get_reused}) can be passed as it
-- is. The other claims, e.g. `aud`, are ignored: the revocation applies to
-- every audience that has the sid or the subject (the audience of a session
-- namespaces the sessions of a cookie, and is not compared to the `aud` claim).
-- The library does not validate the token, so validate it first, including that
-- its `aud` is the client id of the application. When both `sid` and `sub` are
-- given, the sessions of the sid are revoked, or with only `"subject"`
-- revocations enabled, the sessions of the subject. When neither is given, it
-- returns an error. A numeric `sub` is the same as its string form, as
-- @{instance:set_subject|session:set_subject} also takes numbers.
--
-- The revocation is kept for `ttl` seconds, which defaults to the longer of
-- `absolute_timeout` and `remember_absolute_timeout`, plus `stale_ttl`. It must
-- be given when either of the absolute timeouts is `0`.
--
-- An invalid `sid` or `sub` (not a non-empty string, or for `sub` a number),
-- `iss` (not a string), or `ttl` (not a positive number) raises an error.
--
-- @function module.revoke
-- @tparam table options `sid` and/or `sub`, and optionally `iss` and `ttl`
-- @tparam[opt] table configuration session @{configuration} overrides
-- @treturn true|nil ok
-- @treturn string error message
--
-- @usage
-- -- after validating the logout token
-- local ok, err = require("resty.session").revoke(logout_token)
function session.revoke(options, configuration)
  assert(type(options) == "table", "invalid revoke options")
  local sid = options.sid
  local sub = options.sub
  local iss = options.iss
  local ttl = options.ttl
  assert(sid == nil or (type(sid) == "string" and sid ~= ""), "invalid sid")
  assert(sub == nil or (type(sub) == "string" and sub ~= "") or type(sub) == "number", "invalid sub")
  assert(iss == nil or type(iss) == "string", "invalid iss")
  assert(ttl == nil or (type(ttl) == "number" and ttl > 0), "invalid revoke ttl")

  -- e.g. the identity of a reused session that has neither
  if not sid and not sub then
    return nil, "revoke requires a sid or a sub"
  end

  local self = session.new(configuration)
  if sid then
    local revoke_kinds = self.revoke_kinds
    if not sub or (revoke_kinds and revoke_kinds.sid) then
      return write_revocation_mark(self, "sid", iss, sid, ttl)
    end
  end

  return write_revocation_mark(self, "subject", iss, get_identity_value(sub), ttl)
end


function session.__set_ngx_log(ngx_log)
  log = ngx_log
end


function session.__set_ngx_var(ngx_var)
  var = ngx_var
end


function session.__set_ngx_header(ngx_header)
  header = ngx_header
end


function session.__set_ngx_req_clear_header(clear_header)
  clear_request_header = clear_header
end


function session.__set_ngx_req_set_header(set_header)
  set_request_header = set_header
end


session.init() -- initialize the default values


return session
