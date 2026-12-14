local storages = require "spec.storages"
local utils = require "resty.session.utils"


local after_each = after_each
local describe = describe
local ipairs = ipairs
local assert = assert
local sleep = ngx.sleep
local type = type
local it = it


local cookie_name = "revoke_cookie"
local remember_cookie_name = "revoke_remember"


local function extract_cookie(name, cookies)
  if type(cookies) ~= "table" then
    cookies = { cookies }
  end

  for _, v in ipairs(cookies) do
    local m = ngx.re.match(v, name .. "=([\\w-]+);")
    if m then
      return m[1]
    end
  end
end


for _, st in ipairs(storages.names) do
  for _, mode in ipairs({ "cookie", "storage" }) do
    describe("Revoke (" .. mode .. " sessions, " .. st .. ")" .. storages.tags(st), function()
      local session

      -- a fresh module, so that the worker-local caches start empty
      local function load_session(overrides)
        package.loaded["resty.session"] = nil
        session = require "resty.session"
        local configuration = {
          cookie_name = cookie_name,
          remember_cookie_name = remember_cookie_name,
          secret = "revoke",
          revoke = { "sid", "subject" },
          revocation_cache_ttl = 0,
          revocation_error_cache_ttl = 0,
        }
        configuration[st] = storages.config(st, "revoke")
        if mode == "cookie" then
          configuration.revocation = st
        else
          configuration.storage = st
        end
        for k, v in pairs(overrides or {}) do
          configuration[k] = v
        end
        session.init(configuration)
        session.__set_ngx_var({})
      end

      after_each(function()
        package.loaded["resty.session"] = nil
      end)

      -- the marks outlive the tests (and the test runs), so each test uses its own
      -- subjects and sids
      local john, jane, sid1, sid2
      before_each(function()
        local id = utils.encode_base64url(utils.rand_bytes(12))
        john = "john-" .. id
        jane = "jane-" .. id
        sid1 = "op-1-" .. id
        sid2 = "op-2-" .. id
      end)

      -- the cookies of a response
      local function save(s)
        local headers = {}
        session.__set_ngx_header(headers)
        local ok, err = s:save()
        if not ok then
          return nil, err
        end
        return {
          session = extract_cookie(cookie_name, headers["Set-Cookie"]),
          remember = extract_cookie(remember_cookie_name, headers["Set-Cookie"]),
        }
      end

      local function open(cookies, configuration)
        session.__set_ngx_var({
          ["cookie_" .. cookie_name] = cookies.session,
          ["cookie_" .. remember_cookie_name] = cookies.remember,
        })
        session.__set_ngx_header({})
        local s = session.new(configuration)
        local ok, err = s:open()
        return s, ok, err
      end

      local function login(values, configuration)
        local s = session.new(configuration)
        if values.subject then s:set_subject(values.subject) end
        if values.sid then s:set_sid(values.sid) end
        if values.issuer then s:set_issuer(values.issuer) end
        return assert(save(s))
      end

      local function revoke(options)
        return session.revoke(options)
      end

      it("revokes the sessions of a sid", function()
        load_session()
        local cookies = login({ subject = john, sid = sid1 })
        local other = login({ subject = john, sid = sid2 })

        assert.is_true(revoke({ sid = sid1 }))

        local _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        _, ok = open(other)
        assert.is_true(ok)
      end)

      it("revokes the sessions of a subject", function()
        load_session()
        local cookies = login({ subject = john, sid = sid1 })
        local cookies2 = login({ subject = john, sid = sid2 })
        local other = login({ subject = jane })

        assert.is_true(revoke({ sub = john }))

        local _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        _, ok, err = open(cookies2)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        _, ok = open(other)
        assert.is_true(ok)
      end)

      it("revokes the sessions of a numeric subject by its string form", function()
        load_session()
        local numeric = math.random(1, 2 ^ 31)
        local cookies = login({ subject = numeric })
        local other = login({ subject = numeric + 1 })

        local _, ok = open(cookies)
        assert.is_true(ok)

        -- e.g. the sub of a logout token
        assert.is_true(revoke({ sub = tostring(numeric) }))

        local err
        _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        _, ok = open(other)
        assert.is_true(ok)

        -- also by the number (e.g. the sub of a reused session)
        assert.is_true(revoke({ sub = numeric + 1 }))
        _, ok, err = open(other)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("opens a session with an empty subject", function()
        load_session()
        local cookies = login({ subject = "" })
        local _, ok = open(cookies)
        assert.is_true(ok)
      end)

      it("does not revoke the sessions authenticated after the revocation", function()
        load_session()
        assert.is_true(revoke({ sub = john }))
        sleep(1) -- the times are in seconds
        local cookies = login({ subject = john })

        local _, ok = open(cookies)
        assert.is_true(ok)
      end)

      it("does not revoke the sessions of another issuer", function()
        load_session()
        local a = login({ subject = john, sid = sid1, issuer = "https://a.example" })
        local b = login({ subject = john, sid = sid1, issuer = "https://b.example" })
        local none = login({ subject = john, sid = sid1 })

        assert.is_true(revoke({ iss = "https://a.example", sid = sid1 }))

        local _, ok = open(a)
        assert.is_nil(ok)
        _, ok = open(b)
        assert.is_true(ok)
        _, ok = open(none)
        assert.is_true(ok)

        assert.is_true(revoke({ sub = john }))

        _, ok = open(b)
        assert.is_true(ok)
        _, ok = open(none)
        assert.is_nil(ok)
      end)

      it("drops only the revoked audience", function()
        load_session()
        local cookies = login({ subject = john }, { audience = "a1" })

        local s = open(cookies, { audience = "a2" })
        s:set_subject(jane)
        cookies = assert(save(s))

        assert.is_true(revoke({ sub = john }))

        local ok, err
        s, ok, err = open(cookies, { audience = "a1" })
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        assert.is_false(s:is_existing())

        -- a new login to the revoked audience keeps the other audience
        sleep(1) -- the times are in seconds
        s:set_subject(john)
        cookies = assert(save(s))

        s, ok = open(cookies, { audience = "a1" })
        assert.is_true(ok)
        assert.equals(john, s:get_subject())
        s, ok = open(cookies, { audience = "a2" })
        assert.is_true(ok)
        assert.equals(jane, s:get_subject())
      end)

      it("does not restore a revoked session from the remember cookie", function()
        load_session()
        local cookies = login({ subject = john }, { remember = true })
        assert.is_true(revoke({ sub = john }))

        local _, ok = open({ remember = cookies.remember }, { remember = true })
        assert.is_nil(ok)
      end)

      it("does not copy a revoked audience to a new remember cookie", function()
        load_session()
        local cookies = login({ subject = john }, { audience = "a1" })
        local s = open(cookies, { audience = "a2" })
        s:set_subject(jane)
        cookies = assert(save(s))

        assert.is_true(revoke({ sub = john }))

        -- remember is turned on through the other audience
        local ok
        s, ok = open(cookies, { audience = "a2" })
        assert.is_true(ok)
        s:set_remember(true)
        cookies = assert(save(s))
        assert.is_string(cookies.remember)

        -- without the revocation (e.g. when it has expired), neither cookie has
        -- the revoked audience
        load_session({ revoke = false })
        local _, err
        _, ok, err = open({ session = cookies.session }, { audience = "a1" })
        assert.is_nil(ok)
        assert.equals("missing session audience", err)
        _, ok = open({ remember = cookies.remember }, { audience = "a1", remember = true })
        assert.is_nil(ok)
        s, ok = open({ remember = cookies.remember }, { audience = "a2", remember = true })
        assert.is_true(ok)
        assert.equals(jane, s:get_subject())
      end)

      it("keeps the authentication time through a remember restore", function()
        load_session()
        local cookies = login({ subject = john }, { remember = true })

        sleep(1) -- the restored session has a later creation time (in seconds)
        local s, ok = open({ remember = cookies.remember }, { remember = true })
        assert.is_true(ok)
        local headers = {}
        session.__set_ngx_header(headers)
        assert(s:save())
        local restored = { session = extract_cookie(cookie_name, headers["Set-Cookie"]) }

        assert.is_true(revoke({ sub = john }))

        local err
        _, ok, err = open(restored)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      if st == "shm" and mode == "cookie" then
        it("adds only a few bytes to the cookie", function()
          load_session({ revoke = false })
          local without = login({ subject = john })
          load_session()
          local with = login({ subject = john })
          -- the login is authenticated when the session was created
          assert.equals(#without.session, #with.session)
        end)
      end

      it("keeps the time of a login added to a session with other audiences", function()
        load_session()
        local cookies = login({ subject = john }, { audience = "a1" })
        assert.is_true(revoke({ sub = john }))
        sleep(1) -- the times are in seconds

        local s, ok = open(cookies, { audience = "a2" })
        assert.is_nil(ok)
        s:set_subject(john)
        cookies = assert(save(s))

        local _, err
        _, ok = open(cookies, { audience = "a2" })
        assert.is_true(ok)
        _, ok, err = open(cookies, { audience = "a1" })
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("keeps the time of a new login without changing the absolute timeout", function()
        load_session({ absolute_timeout = 60 })
        local cookies = login({ subject = john })
        sleep(1)

        local s = open(cookies)
        local before = s:get_property("absolute-timeout")
        assert.is_true(before < 60)
        assert.is_true(revoke({ sub = jane }))
        sleep(1) -- the times are in seconds
        s:set_subject(jane)
        cookies = assert(save(s))

        local ok
        s, ok = open(cookies)
        assert.is_true(ok)
        assert.equals(jane, s:get_subject())
        -- the absolute timeout is not restarted (the seconds may tick between)
        assert.is_true(s:get_property("absolute-timeout") <= before - 1)

        assert.is_true(revoke({ sub = jane }))
        local _, err
        _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("keeps the authentication time when the subject does not change", function()
        load_session()
        local cookies = login({ subject = john })

        local s = open(cookies)
        assert.is_true(revoke({ sub = john }))
        s:set_subject(john)
        cookies = assert(save(s))

        local _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("starts a new authentication when the subject changes", function()
        load_session()
        local cookies = login({ subject = john })

        local s = open(cookies)
        assert.is_true(revoke({ sub = john }))
        sleep(1) -- the times are in seconds
        s:set_subject(jane)
        s:set_subject(john)
        cookies = assert(save(s))

        local _, ok = open(cookies)
        assert.is_true(ok)
      end)

      it("revokes the sessions saved without revoke enabled", function()
        load_session({ revoke = false })
        local cookies = login({ subject = john })

        load_session()
        assert.is_true(revoke({ sub = john }))

        local _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("sees its own revocation despite the cache", function()
        load_session({ revocation_cache_ttl = 10, storage_cache_ttl = 10 })
        local cookies = login({ subject = john })
        local _, ok = open(cookies) -- caches that there is no revocation
        assert.is_true(ok)

        assert.is_true(revoke({ sub = john }))

        local err
        _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
      end)

      it("checks only the enabled kinds", function()
        load_session({ revoke = { "sid" } })
        local cookies = login({ subject = john, sid = sid1 })

        local ok, err = session.revoke({ sub = john })
        assert.is_nil(ok)
        assert.equals("revoking sessions by subject is not enabled", err)

        local _
        _, ok = open(cookies)
        assert.is_true(ok)
      end)

      it("fails when not enabled", function()
        load_session({ revoke = false })
        local ok, err = session.revoke({ sid = sid1 })
        assert.is_nil(ok)
        assert.equals("revoking sessions by sid is not enabled", err)
      end)

      it("requires a ttl without an absolute timeout", function()
        load_session({ absolute_timeout = 0 })
        local ok, err = session.revoke({ sid = sid1 })
        assert.is_nil(ok)
        assert.equals("revocation ttl is required when sessions have no absolute timeout", err)
        assert.is_true(session.revoke({ sid = sid1, ttl = 60 }))
      end)

      it("revokes with a logout token that has both a sid and a sub by the sid", function()
        load_session()
        local cookies = login({ subject = john, sid = sid1, issuer = "https://a.example" })
        local other = login({ subject = john, sid = sid2, issuer = "https://a.example" })

        -- the other claims of the token are ignored
        assert.is_true(revoke({
          iss = "https://a.example",
          sub = john,
          sid = sid1,
          aud = "client",
          iat = ngx.time(),
          jti = "id",
          events = { ["http://schemas.openid.net/event/backchannel-logout"] = {} },
        }))

        local _, ok, err = open(cookies)
        assert.is_nil(ok)
        assert.equals("session revoked", err)
        _, ok = open(other)
        assert.is_true(ok)
      end)

      it("revokes with a logout token that has both a sid and a sub by the sub without sid revocations", function()
        load_session({ revoke = { "subject" } })
        local cookies = login({ subject = john, sid = sid1 })
        local other = login({ subject = john, sid = sid2 })
        local jane_cookies = login({ subject = jane, sid = sid1 })

        assert.is_true(revoke({ sub = john, sid = sid1 }))

        local _, ok = open(cookies)
        assert.is_nil(ok)
        _, ok = open(other)
        assert.is_nil(ok)
        _, ok = open(jane_cookies)
        assert.is_true(ok)
      end)

      it("returns an error without a sid and a sub", function()
        load_session()
        local ok, err = session.revoke({ iss = "https://a.example", aud = "client" })
        assert.is_nil(ok)
        assert.equals("revoke requires a sid or a sub", err)
      end)

      it("does not revoke with a logout token that has both a sid and a sub without revocations", function()
        load_session({ revoke = false })
        local ok, err = session.revoke({ sub = john, sid = sid1 })
        assert.is_nil(ok)
        assert.equals("revoking sessions by subject is not enabled", err)
      end)

      it("validates the options", function()
        load_session()
        assert.has_error(function() session.revoke() end, "invalid revoke options")
        assert.has_error(function() session.revoke({ sub = "" }) end, "invalid sub")
        assert.has_error(function() session.revoke({ sub = {} }) end, "invalid sub")
        assert.has_error(function() session.revoke({ sub = "a", iss = 1 }) end, "invalid iss")
        assert.has_error(function() session.revoke({ sid = "" }) end, "invalid sid")
        assert.has_error(function() session.revoke({ sid = "a", ttl = 0 }) end, "invalid revoke ttl")
      end)
    end)
  end
end


describe("Revoke configuration", function()
  local session = require "resty.session"

  it("accepts only sid and subject", function()
    assert.has_error(function()
      session.new({ revoke = { "audience" }, revocation = "shm" })
    end, "invalid revoke")
  end)

  it("requires a revocation storage with cookie sessions", function()
    assert.has_error(function()
      session.new({ revoke = { "sid" } })
    end, "revoke requires a session storage or a session revocation storage")
  end)
end)
