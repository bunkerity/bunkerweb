local session = require "resty.session"
local storages = require "spec.storages"


local before_each = before_each
local describe = describe
local ipairs = ipairs
local assert = assert
local pairs = pairs
local sleep = ngx.sleep
local type = type
local it = it


local cookie_name = "session_cookie"


local function extract_cookie(cookies)
  if type(cookies) == "table" then
    for _, v in ipairs(cookies) do
      local m = ngx.re.match(v, cookie_name .. "=([\\w-]+);")
      if m then
        return m[1]
      end
    end
    return nil
  end

  local m = cookies and ngx.re.match(cookies, cookie_name .. "=([\\w-]+);")
  return m and m[1] or nil
end


local remember_cookie_name = "remember_cookie"


local function extract_remember_cookie(cookies)
  for _, v in ipairs(cookies) do
    local m = ngx.re.match(v, remember_cookie_name .. "=([\\w-]+);")
    if m then
      return m[1]
    end
  end
end


local function open_session(session_cookie, remember_cookie)
  session.__set_ngx_var({
    ["cookie_" .. cookie_name] = session_cookie,
    ["cookie_" .. remember_cookie_name] = remember_cookie,
  })

  local s = session.new()
  local ok, err = s:open()
  if not ok then
    return nil, err
  end

  return s
end


-- saves the session and returns the new session cookie
local function save_session(s)
  local headers = {}
  session.__set_ngx_header(headers)
  local ok, err = s:save()
  return ok and extract_cookie(headers["Set-Cookie"]), err, headers
end


local function open_audience(session_cookie, audience)
  session.__set_ngx_var({
    ["cookie_" .. cookie_name] = session_cookie,
  })

  local s = session.new({ audience = audience })
  local ok, err = s:open()
  if not ok then
    return nil, err
  end

  return s
end


-- creates a session with audiences a1 and a2
local function create_session_with_two_audiences()
  local s = session.new({ audience = "a1" })
  s:set("key", "value1")
  local cookie, err = save_session(s)
  assert.is_nil(err)
  s:close()

  session.__set_ngx_var({
    ["cookie_" .. cookie_name] = cookie,
  })

  s = session.new({ audience = "a2" })
  s:open() -- missing session audience
  s:set("key", "value2")
  cookie, err = save_session(s)
  assert.is_nil(err)
  assert.is_string(cookie)
  s:close()
  return cookie
end


local function create_session()
  local s = session.new()
  s:set("key", "value")
  local cookie, err = save_session(s)
  assert.is_nil(err)
  assert.is_string(cookie)
  s:close()
  return cookie
end


local function configure(st, mode, overrides)
  local conf = {
    cookie_name = cookie_name,
    exchange_once = true,
    -- at least a second to read an exchanged session (stale ttl is counted from the current second)
    stale_ttl = 2,
  }
  if mode == "storage" then
    conf.storage = st
  else
    conf.storage = "cookie"
    conf.revocation = st
  end
  conf[st] = storages.config(st, "sessions")
  for k, v in pairs(overrides or {}) do
    conf[k] = v
  end
  session.init(conf)
end


-- storage sessions keep the exchange records in the session storage,
-- and cookie sessions in the revocation storage
local cases = {}
for _, mode in ipairs({ "storage", "cookie" }) do
  for _, st in ipairs(storages.names) do
    cases[#cases + 1] = { mode = mode, storage = st }
  end
end


for _, case in ipairs(cases) do
  local mode = case.mode
  local st = case.storage

  describe("exchange once with " .. mode .. " sessions" .. storages.tags(st), function()
    before_each(function()
      configure(st, mode)
    end)

    if mode == "cookie" then
      it("an exchanged session opens stale until stale ttl passes", function()
        local cookie = create_session()

        local s1 = assert(open_session(cookie))
        assert(save_session(s1))

        local headers = {}
        session.__set_ngx_header(headers)
        local s2 = assert(open_session(cookie))
        assert.equals("value", s2:get("key"))
        assert.is_true(s2:refresh())
        assert.is_true(s2:touch())
        assert.is_nil(headers["Set-Cookie"])

        local cookie2, err = save_session(s2)
        assert.is_falsy(cookie2)
        assert.equals("session is stale", err)

        sleep(3)

        local s3
        s3, err = open_session(cookie)
        assert.is_nil(s3)
        assert.equals("session reused", err)
      end)
    end

    it("only the first save of a session exchanges it", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      local cookie1, err = save_session(s1)
      assert.is_nil(err)
      assert.is_string(cookie1)

      local cookie2, headers
      cookie2, err, headers = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)
      assert.is_nil(headers["Set-Cookie"])
      assert.is_false(s1:is_stale())
      assert.is_true(s2:is_stale())
      assert.is_true(s2:is_existing())

      -- the loser can still read the session
      assert.equals("value", s2:get("key"))

      -- and it does not try to save again
      cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)

      -- the winner can be exchanged again
      local s3 = assert(open_session(cookie1))
      local cookie3
      cookie3, err = save_session(s3)
      assert.is_nil(err)
      assert.is_string(cookie3)
    end)

    it("the exchanged session can be read until stale ttl passes", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      assert(save_session(s1))

      local s2 = assert(open_session(cookie))
      assert.equals("value", s2:get("key"))

      sleep(3)

      local s3, err = open_session(cookie)
      assert.is_nil(s3)
      assert.is_string(err)
    end)

    it("touch and refresh of a stale session send no cookie", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))
      assert(save_session(s1))

      local cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)

      local headers = {}
      session.__set_ngx_header(headers)
      assert.is_true(s2:touch())
      assert.is_true(s2:refresh())
      assert.is_nil(headers["Set-Cookie"])
    end)

    it("touch of a session that another request exchanged sends no cookie", function()
      local cookie = create_session()

      -- opened before the other request exchanges it
      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))
      assert(save_session(s1))

      local headers = {}
      session.__set_ngx_header(headers)
      assert.is_false(s2:is_stale())
      assert.is_true(s2:touch())
      assert.is_nil(headers["Set-Cookie"])
      assert.is_true(s2:is_stale())

      local cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)
    end)

    it("touch of a session that was not exchanged sends a cookie", function()
      local cookie = create_session()

      local s = assert(open_session(cookie))

      local headers = {}
      session.__set_ngx_header(headers)
      assert.is_true(s:touch())
      assert.is_string(extract_cookie(headers["Set-Cookie"]))
    end)

    it("touch of a session that another request revoked is an error", function()
      local cookie = create_session()

      -- opened before the other request destroys it
      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))
      session.__set_ngx_header({})
      assert.is_true(s1:destroy())

      local headers = {}
      session.__set_ngx_header(headers)
      local ok, err = s2:touch()
      assert.is_nil(ok)
      assert.equals("session revoked", err)
      assert.is_nil(headers["Set-Cookie"])
      assert.is_false(s2:is_stale())
    end)

    if mode == "storage" then
      it("info save of a session that another request revoked is an error", function()
        local cookie = create_session()

        local s1 = assert(open_session(cookie))
        local s2 = assert(open_session(cookie))
        session.__set_ngx_header({})
        assert.is_true(s1:destroy())

        s2.info:set("info_key", "info_value")
        local ok, err = s2.info:save()
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        assert.is_false(s2:is_stale())
      end)

      it("info save of a session that another request exchanged is stale", function()
        local cookie = create_session()

        local s1 = assert(open_session(cookie))
        local s2 = assert(open_session(cookie))
        assert(save_session(s1))

        s2.info:set("info_key", "info_value")
        local ok, err = s2.info:save()
        assert.is_nil(ok)
        assert.equals("session is stale", err)
        assert.is_true(s2:is_stale())

        -- the old session is not kept for longer than stale ttl
        sleep(3)

        local s3
        s3, err = open_session(cookie)
        assert.is_nil(s3)
        assert.is_string(err)
      end)
    end

    it("destroy before save prevents the exchange", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      session.__set_ngx_header({})
      assert.is_true(s1:destroy())

      -- revoked, not stale
      local cookie2, err, headers = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session revoked", err)
      assert.is_nil(headers["Set-Cookie"])
      assert.is_false(s2:is_stale())
    end)

    it("destroy after save destroys the session it was exchanged for", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      local cookie1 = assert(save_session(s1))
      assert(open_session(cookie1))

      session.__set_ngx_header({})
      assert.is_true(s2:destroy())

      local s3 = open_session(cookie1)
      assert.is_nil(s3)
    end)

    it("a stale session can be destroyed", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      local cookie1 = assert(save_session(s1))

      local cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)

      local headers = {}
      session.__set_ngx_header(headers)
      assert.is_true(s2:destroy())
      assert.is_not_nil(headers["Set-Cookie"])

      assert.is_nil(open_session(cookie1))
    end)

    it("destroy follows the chain of exchanges", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      local cookie1 = assert(save_session(s1))
      local cookie2 = assert(save_session(assert(open_session(cookie1))))

      session.__set_ngx_header({})
      assert.is_true(s2:destroy())

      assert.is_nil(open_session(cookie1))
      assert.is_nil(open_session(cookie2))
    end)

    it("only the first restore from a remember cookie exchanges it", function()
      configure(st, mode, { remember = true, remember_cookie_name = remember_cookie_name })

      local s = session.new()
      s:set("key", "value")
      local _, err, headers = save_session(s)
      assert.is_nil(err)
      local remember_cookie = extract_remember_cookie(headers["Set-Cookie"])
      assert.is_string(remember_cookie)

      local headers1 = {}
      session.__set_ngx_header(headers1)
      local s1 = assert(open_session(nil, remember_cookie))
      assert.is_string(extract_cookie(headers1["Set-Cookie"]))
      assert.is_string(extract_remember_cookie(headers1["Set-Cookie"]))

      -- the second restore opens the session, but only for reading
      local headers2 = {}
      session.__set_ngx_header(headers2)
      local s2 = assert(open_session(nil, remember_cookie))
      assert.equals("value", s2:get("key"))
      assert.is_nil(headers2["Set-Cookie"])
      assert.is_true(s1:is_existing())
      assert.is_false(s1:is_stale())
      assert.is_true(s2:is_existing())
      assert.is_true(s2:is_stale())

      local cookie2
      cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)

      s1:close()
    end)

    it("logout after another save destroys the session it was exchanged for", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))
      local cookie1 = assert(save_session(s1))

      session.__set_ngx_header({})
      local ok, err = s2:logout()
      assert.is_nil(err)
      assert.is_true(ok)

      assert.is_nil(open_session(cookie1))
    end)

    it("session.logout with the exchanged cookie destroys the session it was exchanged for", function()
      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local cookie1 = assert(save_session(s1))

      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = cookie,
      })
      session.__set_ngx_header({})
      local ok, err, exists, logged_out = session.logout()
      assert.is_nil(err)
      assert.is_true(ok)
      assert.is_true(exists)
      assert.is_true(logged_out)

      assert.is_nil(open_session(cookie1))
    end)

    it("logout of one audience after another save of the session is stale", function()
      local cookie = create_session_with_two_audiences()

      local s1 = assert(open_audience(cookie, "a1"))
      local s2 = assert(open_audience(cookie, "a1"))
      assert(save_session(s1))

      session.__set_ngx_header({})
      local ok, err = s2:logout()
      assert.is_nil(ok)
      assert.equals("session is stale", err)
    end)

    it("logout of one audience exchanges the session", function()
      local cookie = create_session_with_two_audiences()

      local s1 = assert(open_audience(cookie, "a1"))
      local s2 = assert(open_audience(cookie, "a2"))

      local headers = {}
      session.__set_ngx_header(headers)
      assert.is_true(s1:logout())
      local cookie1 = extract_cookie(headers["Set-Cookie"])
      assert.is_string(cookie1)

      local cookie2, err = save_session(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)

      -- the new session has only the other audience
      assert.is_nil(open_audience(cookie1, "a1"))
      assert.equals("value2", assert(open_audience(cookie1, "a2")):get("key"))
    end)

    it("both saves exchange the session when exchange once is disabled", function()
      configure(st, mode, { exchange_once = false })

      local cookie = create_session()

      local s1 = assert(open_session(cookie))
      local s2 = assert(open_session(cookie))

      local cookie1, err = save_session(s1)
      assert.is_nil(err)
      assert.is_string(cookie1)

      local cookie2
      cookie2, err = save_session(s2)
      assert.is_nil(err)
      assert.is_string(cookie2)
    end)
  end)
end


-- a shm storage whose set fails when armed
local function failing_storage()
  local utils = require "resty.session.utils"
  local shm = utils.load_storage("shm", { shm = storages.config("shm", "failing") })
  local storage = { fail_sets = {} }
  local sets = 0

  function storage.set(_, ...)
    sets = sets + 1
    if storage.fail_sets[sets] then
      return nil, "set failed"
    end
    return shm:set(...)
  end

  -- fail the nth set from now
  function storage.fail(n)
    storage.fail_sets = { [sets + n] = true }
  end

  for _, method in ipairs({ "get", "add", "replace", "delete" }) do
    storage[method] = function(_, ...)
      return shm[method](shm, ...)
    end
  end

  return storage
end


for _, mode in ipairs({ "storage", "cookie" }) do
  describe("destroy of a chain of exchanges with " .. mode .. " sessions", function()
    -- the first write revokes the session in the middle of the chain, and the
    -- second one the session that is logged out
    for _, failing in ipairs({ 1, 2 }) do
      it("can be retried after write " .. failing .. " fails", function()
        local store = failing_storage()
        local conf = {
          cookie_name = cookie_name,
          exchange_once = true,
          stale_ttl = 10,
          revocation_fail_mode = "closed",
          revocation_cache_ttl = 0,
          revocation_error_cache_ttl = 0,
        }
        if mode == "storage" then
          conf.storage = store
        else
          conf.storage = "cookie"
          conf.revocation = store
        end
        session.init(conf)

        -- cookie -> cookie1 -> cookie2
        local cookie = create_session()
        local cookie1 = assert(save_session(assert(open_session(cookie))))
        local cookie2 = assert(save_session(assert(open_session(cookie1))))

        store.fail(failing)
        session.__set_ngx_header({})
        local s = assert(open_session(cookie))
        local ok, err = s:destroy()
        assert.is_nil(ok)
        assert.is_string(err)

        -- a new request with the same cookie finishes it
        session.__set_ngx_header({})
        s = assert(open_session(cookie))
        assert.is_true(s:destroy())

        assert.is_nil(open_session(cookie))
        assert.is_nil(open_session(cookie1))
        assert.is_nil(open_session(cookie2))
      end)
    end
  end)
end


describe("storage errors", function()
  local utils = require "resty.session.utils"

  -- a shm storage whose methods fail when armed
  local function failing_store(prefix)
    local shm = utils.load_storage("shm", { shm = storages.config("shm", prefix) })
    local store = { failing = {} }
    for _, method in ipairs({ "get", "set", "add", "replace", "delete" }) do
      store[method] = function(_, name, ...)
        local fail = store.failing[method]
        if fail == true or fail == name then
          return nil, "connection refused"
        end
        return shm[method](shm, name, ...)
      end
    end
    return store
  end

  for _, fail_mode in ipairs({ "open", "closed" }) do
    it("fail a save of a cookie session with exchange once in " .. fail_mode .. " fail mode", function()
      local store = failing_store("claim")
      session.init({
        cookie_name = cookie_name,
        exchange_once = true,
        revocation = store,
        revocation_fail_mode = fail_mode,
      })
      session.__set_ngx_var({})
      local cookie = create_session()

      local s = assert(open_session(cookie))
      store.failing.add = true
      local cookie2, err = save_session(s)
      assert.is_falsy(cookie2)
      assert.equals("unable to claim session exchange (connection refused)", err)
    end)
  end

  it("fail a touch of a storage session with exchange once", function()
    local store = failing_store("touch")
    session.init({
      cookie_name = cookie_name,
      exchange_once = true,
      storage = store,
    })
    session.__set_ngx_var({})
    local cookie = create_session()

    local s = assert(open_session(cookie))
    store.failing.get = true
    session.__set_ngx_header({})
    local ok, err = s:touch()
    assert.is_nil(ok)
    assert.equals("unable to check session exchange (connection refused)", err)
  end)

  it("logout of one audience keeps the audience when the save fails", function()
    local store = failing_store("logout")
    session.init({
      cookie_name = cookie_name,
      storage = store,
    })
    session.__set_ngx_var({})
    local cookie = create_session_with_two_audiences()

    local s = assert(open_audience(cookie, "a2"))
    store.failing.set = true
    session.__set_ngx_header({})
    local ok, err = s:logout()
    assert.is_nil(ok)
    assert.equals("unable to store session data (connection refused)", err)
    assert.equals("a2", s:get_audience())
    assert.equals("value2", s:get("key"))

    -- a retry logs out the same audience
    store.failing.set = nil
    local headers = {}
    session.__set_ngx_header(headers)
    assert.is_true(s:logout())
    cookie = extract_cookie(headers["Set-Cookie"])
    assert(open_audience(cookie, "a1"))
    local s2
    s2, err = open_audience(cookie, "a2")
    assert.is_nil(s2)
    assert.equals("missing session audience", err)
  end)

  local function cleared_cookies(headers)
    local cleared = {}
    for _, v in ipairs(headers["Set-Cookie"]) do
      local name = v:match("^([^=]+)=;")
      if name then
        cleared[name] = true
      end
    end
    return cleared
  end

  for _, kind in ipairs({ "revocation", "storage" }) do
    it("destroy revokes a remember cookie without reading the " .. kind, function()
      local store = failing_store("remember-" .. kind)
      session.init({
        cookie_name = cookie_name,
        remember_cookie_name = remember_cookie_name,
        remember = true,
        [kind] = store,
        revocation_fail_mode = "closed",
      })
      session.__set_ngx_var({})
      local headers = {}
      session.__set_ngx_header(headers)
      local s = session.new()
      assert(s:save())
      local cookie = extract_cookie(headers["Set-Cookie"])
      local remember = extract_remember_cookie(headers["Set-Cookie"])

      s = assert(open_session(cookie, remember))
      store.failing.get = remember_cookie_name
      headers = {}
      session.__set_ngx_header(headers)
      assert.is_true(s:destroy())

      local cleared = cleared_cookies(headers)
      assert.is_true(cleared[cookie_name])
      assert.is_true(cleared[remember_cookie_name])

      -- the remember cookie was revoked (or deleted)
      store.failing.get = nil
      session.__set_ngx_header({})
      assert.is_nil(open_session(nil, remember))
    end)
  end

  it("destroy clears a remember cookie that cannot be authenticated", function()
    local store = failing_store("remember-tampered")
    session.init({
      cookie_name = cookie_name,
      remember_cookie_name = remember_cookie_name,
      remember = true,
      revocation = store,
    })
    session.__set_ngx_var({})
    local headers = {}
    session.__set_ngx_header(headers)
    local s = session.new()
    assert(s:save())
    local cookie = extract_cookie(headers["Set-Cookie"])
    local remember = extract_remember_cookie(headers["Set-Cookie"])

    -- flip a character of the session id in the header
    local i = 10
    local c = remember:sub(i, i) == "A" and "B" or "A"
    local tampered = remember:sub(1, i - 1) .. c .. remember:sub(i + 1)

    s = assert(open_session(cookie, tampered))
    headers = {}
    session.__set_ngx_header(headers)
    local ok, err = s:destroy()
    assert.is_nil(ok)
    assert.matches("invalid session message authentication code", err, 1, true)

    local cleared = cleared_cookies(headers)
    assert.is_true(cleared[cookie_name])
    assert.is_true(cleared[remember_cookie_name])

    -- the tampered cookie revoked nothing, so the original still opens
    assert(open_session(nil, remember))
  end)
end)


for _, st in ipairs(storages.names) do
  describe("reuse of an exchanged cookie session" .. storages.tags(st), function()
    local utils = require "resty.session.utils"
    local sid, other_sid

    local function init(overrides)
      configure(st, "cookie", overrides)
      session.__set_ngx_var({})
    end

    -- opens and returns the session also when it does not open
    local function open(cookie, remember_cookie)
      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = cookie,
        ["cookie_" .. remember_cookie_name] = remember_cookie,
      })
      session.__set_ngx_header({})
      local s = session.new()
      local ok, err = s:open()
      return s, ok, err
    end

    local function login(op_sid)
      local s = session.new()
      s:set("key", "value")
      s:set_subject("john")
      s:set_sid(op_sid)
      s:set_issuer("https://op.example")
      return assert(save_session(s))
    end

    -- returns the old cookie, and the cookie it was exchanged for
    local function exchange(cookie)
      local s = assert(open_session(cookie))
      return cookie, assert(save_session(s))
    end

    before_each(function()
      local id = utils.encode_base64url(utils.rand_bytes(12))
      sid = "op-" .. id
      other_sid = "op-other-" .. id
    end)

    it("is reported after stale ttl", function()
      init()
      local old = exchange(login(sid))

      -- within stale ttl the session is stale, not reused
      local s, ok = open(old)
      assert.is_true(ok)
      assert.equals("session is stale", select(2, save_session(s)))
      assert.is_false(s:is_reused())

      sleep(3)

      local err
      s, ok, err = open(old)
      assert.is_nil(ok)
      assert.equals("session reused", err)
      assert.is_true(s:is_reused())
      assert.is_false(s:is_existing())
      assert.is_false(s:is_stale())

      -- the identity of the reused session
      assert.same({
        aud = "default",
        sub = "john",
        sid = sid,
        iss = "https://op.example",
      }, s:get_reused())

      -- and this is a new session, with nothing from the reused one
      assert.is_nil(s:get("key"))
      assert.is_nil(s:get_subject())
      assert.is_nil(s:get_sid())
    end)

    it("is replaced by a new login", function()
      init()
      local old = exchange(login(sid))
      sleep(3)

      local s, ok = open(old)
      assert.is_nil(ok)
      assert.is_true(s:is_reused())
      s:set_subject("jane")
      local cookie = assert(save_session(s))

      s, ok = open(cookie)
      assert.is_true(ok)
      assert.is_false(s:is_reused())
      assert.is_nil(s:get_reused())
      assert.equals("jane", s:get_subject())
      assert.is_nil(s:get_sid())
    end)

    it("is not reported for a session that opens", function()
      init()
      local s, ok = open(login(sid))
      assert.is_true(ok)
      assert.is_false(s:is_reused())
      assert.is_nil(s:get_reused())
    end)

    it("is reported from the revocation cache", function()
      init({ revocation_cache_ttl = 10 })
      local old = exchange(login(sid))
      sleep(3)

      for _ = 1, 2 do
        local s, ok, err = open(old)
        assert.is_nil(ok)
        assert.equals("session reused", err)
        assert.is_true(s:is_reused())
      end
    end)

    it("is not reported for a destroyed session", function()
      init()
      local cookie = login(sid)
      local s = assert(open_session(cookie))
      session.__set_ngx_header({})
      assert.is_true(s:destroy())
      sleep(3)

      local ok, err
      s, ok, err = open(cookie)
      assert.is_nil(ok)
      assert.equals("session revoked", err)
      assert.is_false(s:is_reused())
    end)

    it("does not revoke anything without revoke_reuse", function()
      init()
      local old, new = exchange(login(sid))
      sleep(3)

      local _, ok = open(old)
      assert.is_nil(ok)
      _, ok = open(new)
      assert.is_true(ok)
    end)

    it("can be revoked by passing its identity to session.revoke", function()
      init({ revoke = { "sid" } })
      local old, new = exchange(login(sid))
      local other = login(other_sid)
      sleep(3)

      local s, ok = open(old)
      assert.is_nil(ok)
      assert.is_true(session.revoke(s:get_reused()))

      local _, err
      _, ok, err = open(new)
      assert.is_nil(ok)
      assert.equals("session revoked", err)
      _, ok = open(other)
      assert.is_true(ok)
    end)

    it("revoke_reuse revokes the sessions that it was exchanged for, and its sids", function()
      init({ revoke_reuse = true, revoke = { "sid" } })
      local old, new = exchange(login(sid))
      local same_sid = login(sid)
      local other = login(other_sid)
      sleep(3)

      local s, ok, err = open(old)
      assert.is_nil(ok)
      assert.equals("session reused", err)
      assert.is_true(s:is_reused())

      _, ok, err = open(new)
      assert.is_nil(ok)
      assert.equals("session revoked", err)
      _, ok, err = open(same_sid)
      assert.is_nil(ok)
      assert.equals("session revoked", err)
      _, ok = open(other)
      assert.is_true(ok)
    end)

    for _, cache_ttl in ipairs({ 0, 10 }) do
      it("is revoked, and not revoked again, after revoke_reuse (revocation cache ttl "
         .. cache_ttl .. ")", function()
        init({ revoke_reuse = true, revocation_cache_ttl = cache_ttl })
        local old, new = exchange(login(sid))
        sleep(3)

        local _, ok, err = open(old)
        assert.is_nil(ok)
        assert.equals("session reused", err)

        -- the storages are read-only, so the writes are counted with a proxy
        local reads, writes = 0, 0
        local revocation = session.new().revocation
        local proxy = setmetatable({}, {
          __index = function(_, name)
            local method = revocation[name]
            if type(method) ~= "function" then
              return method
            end
            return function(_, ...)
              if name == "get" then
                reads = reads + 1
              else
                writes = writes + 1
              end
              return method(revocation, ...)
            end
          end,
        })

        for _ = 1, 2 do
          for _, cookie in ipairs({ old, new }) do
            session.__set_ngx_var({ ["cookie_" .. cookie_name] = cookie })
            session.__set_ngx_header({})
            local s = session.new()
            s.revocation = proxy
            ok, err = s:open()
            assert.is_nil(ok)
            assert.equals("session revoked", err)
            assert.is_false(s:is_reused())
          end
        end

        assert.equals(0, writes)
        if cache_ttl == 0 then
          assert.equals(4, reads)
        end
      end)
    end

    it("revoke_reuse without revoke of sid revokes only the sessions that it was exchanged for", function()
      init({ revoke_reuse = true })
      local old, new = exchange(login(sid))
      local same_sid = login(sid)
      sleep(3)

      local _, ok = open(old)
      assert.is_nil(ok)
      _, ok = open(new)
      assert.is_nil(ok)
      _, ok = open(same_sid)
      assert.is_true(ok)
    end)

    it("is reported for a remember cookie", function()
      init({ remember = true, remember_cookie_name = remember_cookie_name })
      local headers = {}
      session.__set_ngx_header(headers)
      local s = session.new()
      s:set_subject("john")
      assert(s:save())
      local remember = extract_remember_cookie(headers["Set-Cookie"])

      -- restoring from the remember cookie exchanges it
      local _, ok = open(nil, remember)
      assert.is_true(ok)
      sleep(3)

      local err
      s, ok, err = open(nil, remember)
      assert.is_nil(ok)
      assert.equals("session reused", err)
      assert.is_true(s:is_reused())
      assert.equals("john", s:get_reused().sub)
    end)
  end)
end


describe("revoke_reuse", function()
  it("turns on exchange_once", function()
    session.init({ cookie_name = cookie_name, revocation = "shm", shm = storages.config("shm", "sessions") })
    local s = session.new({ revoke_reuse = true })
    assert.is_true(s.exchange_once)
  end)

  it("requires cookie sessions", function()
    assert.has_error(function()
      session.new({ storage = "shm", revoke_reuse = true })
    end, "revoke_reuse requires cookie sessions")
  end)
end)


describe("exchange once with a storage without add", function()
  it("raises an error", function()
    local storage = {
      set = function() return true end,
      get = function() end,
      delete = function() return true end,
    }

    session.init({
      cookie_name = cookie_name,
      storage = storage,
      exchange_once = true,
    })

    assert.has_error(function()
      session.new()
    end, "session storage does not implement add")
  end)
end)


describe("exchange once with cookie sessions", function()
  local utils = require "resty.session.utils"

  local function configure_cookie(fail_mode)
    session.init({
      cookie_name = cookie_name,
      storage = "cookie",
      revocation = "shm",
      revocation_fail_mode = fail_mode,
      revocation_cache_ttl = 0,
      revocation_error_cache_ttl = 0,
      shm = storages.config("shm", "sessions"),
      exchange_once = true,
    })
  end

  -- writes a value to the revocation record of the session cookie
  local function set_revocation_record(cookie, value)
    local header = utils.decode_base64url(cookie:sub(1, 110))
    local key = utils.encode_base64url(header:sub(4, 35)) -- the session id
    local store = utils.load_storage("shm", { shm = storages.config("shm", "sessions") })
    assert(store:set(cookie_name, key, value, 60, ngx.time()))
  end

  it("an invalid revocation record follows revocation fail mode", function()
    configure_cookie("open")
    local cookie = create_session()
    set_revocation_record(cookie, "invalid")

    local s = assert(open_session(cookie))
    assert.equals("value", s:get("key"))

    configure_cookie("closed")
    local s2, err = open_session(cookie)
    assert.is_nil(s2)
    assert.equals("unable to check session revocation (invalid revocation record)", err)
  end)

  it("destroy replaces an invalid revocation record", function()
    configure_cookie("open")
    local cookie = create_session()
    set_revocation_record(cookie, "invalid")

    local s = assert(open_session(cookie))
    session.__set_ngx_header({})
    assert.is_true(s:destroy())

    local s2, err = open_session(cookie)
    assert.is_nil(s2)
    assert.equals("session revoked", err)
  end)

  for _, successor in ipairs({
    "x'; DELETE FROM sessions; --",
    "../../../../../../../../../../../../../../tmp",
    string.rep("A", 42) .. "'",
    string.rep("A", 44),
    string.rep("A", 43) .. "=",
    string.rep("A", 41) .. "==",
  }) do
    it("a revocation record whose successor is not a storage key is invalid: " .. successor, function()
      configure_cookie("closed")
      local cookie = create_session()
      set_revocation_record(cookie, ngx.time() + 60 .. ":" .. successor)

      local s, err = open_session(cookie)
      assert.is_nil(s)
      assert.equals("unable to check session revocation (invalid revocation record)", err)

      configure_cookie("open")
      s = assert(open_session(cookie))
      session.__set_ngx_header({})
      assert.is_true(s:destroy())

      -- the successor is not used as a key, and the record is replaced
      local store = utils.load_storage("shm", { shm = storages.config("shm", "sessions") })
      assert.is_nil(store:get(cookie_name, successor, ngx.time()))

      local s2, err2 = open_session(cookie)
      assert.is_nil(s2)
      assert.equals("session revoked", err2)
    end)
  end

  it("requires a revocation storage", function()
    session.init({
      cookie_name = cookie_name,
      storage = "cookie",
      exchange_once = true,
    })

    assert.has_error(function()
      session.new()
    end, "exchange_once requires a session storage or a session revocation storage")
  end)

  it("requires a revocation storage that implements add", function()
    session.init({
      cookie_name = cookie_name,
      storage = "cookie",
      revocation = {
        set = function() return true end,
        get = function() end,
      },
      exchange_once = true,
    })

    assert.has_error(function()
      session.new()
    end, "session revocation storage does not implement add")
  end)
end)
