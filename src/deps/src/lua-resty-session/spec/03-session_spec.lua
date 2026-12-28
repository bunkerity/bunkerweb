local session = require "resty.session"
local storages = require "spec.storages"


local before_each = before_each
local after_each = after_each
local describe = describe
local assert = assert
local pcall = pcall
local it = it


local function extract_cookie(cookie_name, cookies)
  local session_cookie
  if type(cookies) == "table" then
    for _, v in ipairs(cookies) do
      session_cookie = ngx.re.match(v, cookie_name .. "=([\\w-]+);")
      if session_cookie then
        return session_cookie[1]
      end
    end
    return ""
  end
  session_cookie = ngx.re.match(cookies, cookie_name .. "=([\\w-]+);")
  return session_cookie and session_cookie[1] or ""
end


describe("Session", function()
  local configuration = {}

  describe("instance methods behave as expected", function()
    local cookie_name          = "session_cookie"
    local remember_cookie_name = "remember_cookie"
    local test_key             = "test_key"
    local data                 = "test_data"
    local test_subject         = "test_subject"
    local test_audience        = "test_audience"
    local lout_subject         = "lout_subject"
    local lout_audience        = "lout_audience"

    local function test_session_set_get(s)
      assert.is_nil(
        s:get(test_key)      or
        s:get(test_subject)  or
        s:get(test_audience)
      )

      s:set(test_key, data)
      s:set_subject(test_subject)
      s:set_audience(test_audience)

      assert.equals(s:get(test_key), data)
      assert.equals(s:get_subject(), test_subject)
      assert.equals(s:get_audience(), test_audience)
    end

    local function test_session_save(s, cookies)
      session.__set_ngx_header(cookies)

      local ok, err = s:save()

      assert.equals(s.state, "open")
      assert.is_false(s:is_existing())
      assert.is_true(ok)
      assert.is_nil(err)
      assert.is_not_nil(s.meta)
      assert.is_not_nil(s.meta.data_size)
      assert(s.meta.data_size > 0)

      local session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      return session_cookie
    end

    local function test_session_close_open(s, session_cookie)
      s:close()

      assert.equals(s.state, "closed")
      assert.is_true(s:is_closed())

      local ok, err = pcall(s.get, s, "anything")
      assert.is_false(ok)
      assert.matches("unable to get session data", err)

      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie
      })

      ok, err = s:open()
      assert.is_true(ok)
      assert.is_nil(err)
      assert.equals(s.state, "open")
      assert.is_true(s:is_existing())
      assert.is_false(s:is_stale())
      assert.is_false(s:is_closed())
      assert.equals(data, s:get(test_key))
    end

    local function test_session_get_property(s)
      assert.equals(43, #s:get_property("id"))
      assert.equals(32, #s:get_property("nonce"))
      assert.equals(test_audience, s:get_property("audience"))
      assert.equals(test_subject, s:get_property("subject"))
      assert.match.is_number(s:get_property("timeout"))
      assert.match.is_number(s:get_property("idling-timeout"))
      assert.match.is_number(s:get_property("rolling-timeout"))
      assert.match.is_number(s:get_property("absolute-timeout"))
    end

    local function test_session_touch(s)
       local ok, err = s:touch()
       assert.is_true(ok)
       assert.is_nil(err)
       assert.equals(s.state, "open")
    end

    local function test_session_destroy_open(s)
      local cookies = {}

      session.__set_ngx_header(cookies)

      local ok, err = s:destroy()
      assert.is_true(ok)
      assert.is_nil(err)
      assert.equals(s.state, "closed")
      assert.is_true(s:is_closed())
      assert.is_true(s:is_existing())

      ok, err = pcall(s.get, s, "anything")
      assert.is_false(ok)
      assert.matches("unable to get session data", err)

      local session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"]) -- empty

      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie
      })

      ok, err = s:open()
      assert.is_nil(ok)
      assert.equals("invalid session header", err)
      assert.equals(s.state, "closed")
      assert.is_false(s:is_existing())

      ok, err = pcall(s.get, s, "anything")
      assert.is_false(ok)
      assert.matches("unable to get session data", err)
    end

    local function test_session(s)
      local session_cookie
      local cookies = {}

      test_session_set_get(s)
      session_cookie = test_session_save(s, cookies)
      test_session_close_open(s, session_cookie)
      test_session_get_property(s)
      test_session_touch(s)
      test_session_destroy_open(s)
    end

    before_each(function()
      configuration = {
        cookie_name = cookie_name,
        remember_cookie_name = remember_cookie_name
      }
    end)

    it("with default values", function()
      session.init(configuration)

      local s = session.new()
      assert.is_not_nil(s)
      test_session(s)
    end)

    it("with custom secret", function()
      configuration.secret = "t"
      session.init(configuration)

      local s = session.new()
      assert.is_not_nil(s)
      test_session(s)
    end)

    it("custom ikm takes precedence on secret", function()
      configuration.secret = "t"
      configuration.ikm = "00000000000000000000000000000000"
      session.init(configuration)

      local s = session.new()
      assert.is_not_nil(s)
      test_session(s)

      assert.equals(configuration.ikm, s.meta.ikm)
    end)

    it("logout individual audience and subject", function()
      local cookies = {}
      session.__set_ngx_header(cookies)
      session.init(configuration)

      configuration.audience = test_audience
      configuration.subject  = test_subject
      local s1 = session.new(configuration)
      assert.is_not_nil(s1)
      test_session_save(s1, cookies)
      local session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie
      })
      assert.is_not_nil(session_cookie)
      assert.is_not_equal("", session_cookie)
      assert.match(s1:get_audience(), configuration.audience)

      configuration.audience = lout_audience
      configuration.subject  = lout_subject
      local s2 = session.open(configuration)
      assert.is_not_nil(s2)
      test_session_save(s2, cookies)
      session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie
      })
      assert.is_not_nil(session_cookie)
      assert.is_not_equal("", session_cookie)
      assert.equals(configuration.audience, s2:get_audience())

      s2:logout()
      assert.equals(s1.state, "open")
      assert.equals(s2.state, "closed")
      session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie
      })
      assert.is_not_nil(session_cookie)
      assert.is_not_equal("", session_cookie)

      s1:logout()
      assert.equals(s1.state, "closed")
      session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      assert.is_not_nil(session_cookie)
      assert.equals("", session_cookie)
    end)

    it("set_remember=true produces remember cookie, get_remember returns expected values", function()
      local cookies = {}
      session.__set_ngx_header(cookies)
      session.init(configuration)

      local s = session.new()
      assert.is_not_nil(s)
      assert.is_false(s:get_remember())
      s:save()
      assert.equals(s.state, "open")
      local session_cookie = extract_cookie(cookie_name, cookies["Set-Cookie"])
      local remember_cookie = extract_cookie(remember_cookie_name, cookies["Set-Cookie"])
      assert.is_not_nil(remember_cookie)
      assert.equals("", remember_cookie)

      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = session_cookie,
        ["cookie_" .. remember_cookie_name] = remember_cookie,
      })
      s:set_remember(true)
      assert.is_true(s:get_remember())
      s:save()
      assert.equals(s.state, "open")
      remember_cookie = extract_cookie(remember_cookie_name, cookies["Set-Cookie"])
      assert.is_not_nil(remember_cookie)
      assert.is_not_equal(remember_cookie, "")
    end)

    describe("with custom cookie attribute", function()
      it("Domain", function()
        configuration.cookie_domain = "example.org"
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("Domain=example.org", s.cookie_flags)
      end)

      it("Path", function()
        configuration.cookie_path = "/test"
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("Path=/test", s.cookie_flags)
      end)

      it("SameSite", function()
        configuration.cookie_same_site = "Default"
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("SameSite=Default", s.cookie_flags)
      end)

      it("HttpOnly", function()
        configuration.cookie_http_only = false
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.does_not.match("HttpOnly", s.cookie_flags)
      end)

      it("Secure", function()
        configuration.cookie_secure = true
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("Secure", s.cookie_flags)
      end)

      it("Priority", function()
        configuration.cookie_priority = "High"
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("Priority=High", s.cookie_flags)
      end)

      it("Partitioned", function()
        configuration.cookie_partitioned = true
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("Partitioned", s.cookie_flags)
      end)

      it("SameParty", function()
        configuration.cookie_same_party = true
        session.init(configuration)

        local s = session.new()
        assert.is_not_nil(s)
        test_session(s)
        assert.matches("SameParty", s.cookie_flags)
      end)
    end)
  end)

  describe("session info", function()
    local cookie_name          = "info_cookie"
    local remember_cookie_name = "info_remember_cookie"

    local function create_session(remember)
      local headers = {}
      session.__set_ngx_header(headers)
      local s = session.new()
      s:set_remember(remember)
      s:set("key", "value")
      assert(s:save())
      s:close()
      return extract_cookie(cookie_name, headers["Set-Cookie"]),
             extract_cookie(remember_cookie_name, headers["Set-Cookie"])
    end

    local function open_session(cookie, remember_cookie)
      session.__set_ngx_var({
        ["cookie_" .. cookie_name] = cookie,
        ["cookie_" .. remember_cookie_name] = remember_cookie,
      })
      local s = session.new()
      assert(s:open())
      return s
    end

    before_each(function()
      local dict = ngx.shared.sessions
      for _, key in ipairs(dict:get_keys(0)) do
        if key:find("info:", 1, true) == 1 then
          dict:delete(key)
        end
      end

      session.init({
        cookie_name = cookie_name,
        remember_cookie_name = remember_cookie_name,
        storage = "shm",
        shm = { prefix = "info" },
        rolling_timeout = 60,
        remember_rolling_timeout = 600,
      })
    end)

    it("info:save stores the session info", function()
      local cookie = create_session(false)

      local s = open_session(cookie)
      s.info:set("info_key", "info_value")
      local ok, err = s.info:save()
      assert.is_true(ok)
      assert.is_nil(err)

      s = open_session(cookie)
      assert.equals("info_value", s.info:get("info_key"))
    end)

    it("save limits the stored session data to the absolute timeout", function()
      session.init({
        cookie_name = cookie_name,
        storage = "shm",
        shm = { prefix = "info" },
        rolling_timeout = 0,
        absolute_timeout = 60,
      })

      local cookie = create_session(false)

      ngx.sleep(2)

      session.__set_ngx_header({})
      local s = open_session(cookie)
      assert(s:save())

      local dict = ngx.shared.sessions
      local found
      for _, key in ipairs(dict:get_keys(0)) do
        if key:find("info:" .. cookie_name .. ":", 1, true) == 1 then
          found = true
          assert.is_true(dict:ttl(key) <= 58)
        end
      end
      assert.is_true(found)
    end)

    it("info:save keeps the remember session data for the remember timeout", function()
      local cookie, remember_cookie = create_session(true)
      assert.is_not_equal("", remember_cookie)

      local s = open_session(cookie, remember_cookie)
      s.info:set("info_key", "info_value")
      local ok, err = s.info:save()
      assert.is_true(ok)
      assert.is_nil(err)

      local dict = ngx.shared.sessions
      local found
      for _, key in ipairs(dict:get_keys(0)) do
        if key:find("info:" .. remember_cookie_name .. ":", 1, true) == 1 then
          found = true
          assert.is_true(dict:ttl(key) > 60)
        end
      end
      assert.is_true(found)
    end)
  end)

  for _, st in ipairs(storages.names) do
    describe("session info with storage" .. storages.tags(st), function()
      local cookie_name = "info_storage_cookie"

      local function open_session(cookie)
        session.__set_ngx_var({ ["cookie_" .. cookie_name] = cookie })
        session.__set_ngx_header({})
        local s = session.new()
        assert(s:open())
        return s
      end

      before_each(function()
        session.init({
          cookie_name = cookie_name,
          storage = st,
          [st] = storages.config(st, "info"),
        })
      end)

      it("info:save stores the session info", function()
        local headers = {}
        session.__set_ngx_header(headers)
        local s = session.new()
        s:set("key", "value")
        assert(s:save())
        local cookie = extract_cookie(cookie_name, headers["Set-Cookie"])

        s = open_session(cookie)
        s.info:set("info_key", "info_value")
        assert.is_true(s.info:save())

        s = open_session(cookie)
        assert.equals("value", s:get("key"))
        assert.equals("info_value", s.info:get("info_key"))
      end)

      it("info:save does not bring back a destroyed session", function()
        local headers = {}
        session.__set_ngx_header(headers)
        local s = session.new()
        assert(s:save())
        local cookie = extract_cookie(cookie_name, headers["Set-Cookie"])

        s = open_session(cookie)
        local s2 = open_session(cookie)
        assert.is_true(s2:destroy())

        s.info:set("info_key", "info_value")
        local ok, err = s.info:save()
        assert.is_nil(ok)
        assert.equals("unable to load session", err)

        session.__set_ngx_var({ ["cookie_" .. cookie_name] = cookie })
        ok = session.new():open()
        assert.is_nil(ok)
      end)
    end)
  end

  for _, st in ipairs(storages.names) do
    describe("session metadata" .. storages.tags(st), function()
      local cookie_name = "meta_cookie"
      local subject     = "o'brien@example.com"

      it("is stored with encoded subjects for every audience", function()
        session.init({
          cookie_name = cookie_name,
          storage = st,
          [st] = storages.config(st, "meta"),
          store_metadata = true,
        })

        local headers = {}
        session.__set_ngx_header(headers)
        local s = session.new({ audience = "a1", subject = subject })
        assert(s:save())
        s:close()

        session.__set_ngx_var({
          ["cookie_" .. cookie_name] = extract_cookie(cookie_name, headers["Set-Cookie"]),
        })
        session.__set_ngx_header({})
        s = session.new({ audience = "a2", subject = subject })
        local ok, err = s:open()
        assert.is_nil(ok)
        assert.equals("missing session audience", err)
        assert.is_false(s:is_existing())
        assert(s:save())

        local encode_base64url = require("resty.session.utils").encode_base64url
        for _, audience in ipairs({ "a1", "a2" }) do
          local sessions = s.storage:read_metadata(cookie_name, encode_base64url(audience),
                                                   encode_base64url(subject), ngx.time())
          assert.is_not_nil(next(sessions or {}))
        end
      end)

      it("is stored with a numeric subject as a string", function()
        session.init({
          cookie_name = cookie_name,
          storage = st,
          [st] = storages.config(st, "meta"),
          store_metadata = true,
        })

        session.__set_ngx_header({})
        local s = session.new({ audience = "a3" })
        s:set_subject(12345)
        assert(s:save())

        local encode_base64url = require("resty.session.utils").encode_base64url
        local sessions = s.storage:read_metadata(cookie_name, encode_base64url("a3"),
                                                 encode_base64url("12345"), ngx.time())
        assert.is_not_nil(next(sessions or {}))
      end)
    end)
  end

  for _, storage in ipairs({ "cookie", "shm" }) do
    describe("logout of one audience with remember (" .. storage .. " storage)", function()
      local cookie_name = "logout_cookie"
      local remember_cookie_name = "logout_remember"

      local function init(remember)
        session.init({
          cookie_name = cookie_name,
          remember_cookie_name = remember_cookie_name,
          storage = storage ~= "cookie" and storage or nil,
          shm = { prefix = "logout" },
          remember = remember,
        })
      end

      local function open(cookies, audience)
        session.__set_ngx_var({
          ["cookie_" .. cookie_name] = cookies.session,
          ["cookie_" .. remember_cookie_name] = cookies.remember,
        })
        local headers = {}
        session.__set_ngx_header(headers)
        local s = session.new({ audience = audience })
        local ok, err = s:open()
        return s, ok, err, headers
      end

      local function cookies_of(headers)
        local cookies = headers["Set-Cookie"]
        return {
          session = extract_cookie(cookie_name, cookies),
          remember = extract_cookie(remember_cookie_name, cookies),
        }
      end

      -- a session with audiences a1 and a2
      local function login()
        local headers = {}
        session.__set_ngx_header(headers)
        local s = session.new({ audience = "a1" })
        s:set_subject("john")
        assert(s:save())
        local cookies = cookies_of(headers)

        local ok, _
        s, ok, _, headers = open(cookies, "a2")
        assert.is_nil(ok)
        s:set_subject("john")
        assert(s:save())
        return cookies_of(headers)
      end

      it("does not create a remember cookie", function()
        init(false)
        local cookies = login()
        assert.equals("", cookies.remember)

        init(true)
        local s, ok, _, headers = open(cookies, "a2")
        assert.is_true(ok)
        assert.is_true(s:logout())
        assert.equals("", extract_cookie(remember_cookie_name, headers["Set-Cookie"] or {}))
        assert.is_not_equal("", extract_cookie(cookie_name, headers["Set-Cookie"]))
      end)

      if storage == "shm" then
        it("clears the remember cookie when it cannot be written", function()
          local utils = require "resty.session.utils"
          local shm = utils.load_storage("shm", { shm = { prefix = "logout" } })
          local failing = false
          local store = setmetatable({
            set = function(_, name, ...)
              if failing and name == remember_cookie_name then
                return nil, "set failed"
              end
              return shm:set(name, ...)
            end,
          }, { __index = function(_, method)
            return function(_, ...)
              return shm[method](shm, ...)
            end
          end })

          session.init({
            cookie_name = cookie_name,
            remember_cookie_name = remember_cookie_name,
            storage = store,
            remember = true,
          })
          local cookies = login()

          local s, ok, _, headers = open(cookies, "a2")
          assert.is_true(ok)
          failing = true
          assert.is_true(s:logout())
          failing = false
          local cleared
          for _, v in ipairs(headers["Set-Cookie"]) do
            if v:find(remember_cookie_name .. "=;", 1, true) == 1 then
              cleared = true
            end
          end
          assert.is_true(cleared)

          -- the old remember cookie does not restore the session anymore
          _, ok = open({ remember = cookies.remember }, "a1")
          assert.is_nil(ok)
        end)
      end

      it("removes the audience from the remember cookie", function()
        init(true)
        local cookies = login()
        assert.is_not_equal("", cookies.remember)

        local s, ok, _, headers = open(cookies, "a2")
        assert.is_true(ok)
        assert.is_true(s:logout())
        local remember = extract_cookie(remember_cookie_name, headers["Set-Cookie"])
        assert.is_not_equal("", remember)

        -- restoring from the remember cookie brings back only the other audience
        _, ok = open({ remember = remember }, "a2")
        assert.is_nil(ok)
        _, ok = open({ remember = remember }, "a1")
        assert.is_true(ok)
      end)
    end)
  end

  describe("session that does not open", function()
    local cookie_name = "broken_cookie"

    it("is a new session also when its data cannot be decrypted", function()
      session.init({ cookie_name = cookie_name, absolute_timeout = 60 })
      local headers = {}
      session.__set_ngx_header(headers)
      local s = session.new()
      s:set("key", "value")
      assert(s:save())
      local cookie = extract_cookie(cookie_name, headers["Set-Cookie"])

      -- the payload is not covered by the message authentication code of the
      -- header, so the session fails when it is decrypted (the last character
      -- may carry only padding bits, so the one before it is changed)
      local payload_char = cookie:sub(-2, -2)
      cookie = cookie:sub(1, -3) .. (payload_char == "A" and "B" or "A") .. cookie:sub(-1)

      ngx.sleep(1)
      session.__set_ngx_var({ ["cookie_" .. cookie_name] = cookie })
      s = session.new()
      local ok, err = s:open()
      assert.is_nil(ok)
      assert.matches("unable to decrypt session data", err)
      assert.is_nil(s:get_property("id"))

      -- and it is saved as a new session
      headers = {}
      session.__set_ngx_header(headers)
      assert(s:save())
      session.__set_ngx_var({ ["cookie_" .. cookie_name] = extract_cookie(cookie_name, headers["Set-Cookie"]) })
      s = session.new()
      assert(s:open())
      assert.equals(60, s:get_property("absolute-timeout"))
    end)
  end)

  describe("session sid and issuer", function()
    local cookie_name = "sid_cookie"
    local remember_cookie_name = "sid_remember_cookie"

    local function reopen(headers, audience, remember_only)
      local cookies = {}
      if not remember_only then
        cookies["cookie_" .. cookie_name] = extract_cookie(cookie_name, headers["Set-Cookie"])
      end
      cookies["cookie_" .. remember_cookie_name] = extract_cookie(remember_cookie_name, headers["Set-Cookie"])
      session.__set_ngx_var(cookies)
      local new_headers = {}
      session.__set_ngx_header(new_headers)
      local s = session.new({ audience = audience, remember = remember_only })
      return s, new_headers
    end

    for _, storage in ipairs({ "cookie", unpack(storages.names) }) do
      local tags = storage == "cookie" and "" or storages.tags(storage)
      describe("with " .. storage .. " storage" .. tags, function()
        before_each(function()
          session.init({
            cookie_name = cookie_name,
            remember_cookie_name = remember_cookie_name,
            storage = storage ~= "cookie" and storage or nil,
            [storage] = storages.config(storage, "sid"),
            store_metadata = storage ~= "cookie",
          })
        end)

        it("are kept for each audience", function()
          local headers = {}
          session.__set_ngx_header(headers)
          local s = session.new({ audience = "a1" })
          assert.is_nil(s:get_sid())
          assert.is_nil(s:get_issuer())
          s:set_subject("john")
          s:set_sid("op-sid")
          s:set_issuer("https://op.example")
          assert.equals("op-sid", s:get_sid())
          assert.equals("https://op.example", s:get_issuer())
          assert(s:save())

          local s2, headers2 = reopen(headers, "a2")
          local ok, err = s2:open()
          assert.is_nil(ok)
          assert.equals("missing session audience", err)
          assert.is_nil(s2:get_sid())
          assert.is_nil(s2:get_issuer())
          assert(s2:save())

          local s3 = reopen(headers2, "a1")
          assert(s3:open())
          assert.equals("john", s3:get_subject())
          assert.equals("op-sid", s3:get_sid())
          assert.equals("https://op.example", s3:get_issuer())
          s3:set_sid(nil)
          s3:set_issuer(nil)
          assert.is_nil(s3:get_sid())
          assert.is_nil(s3:get_issuer())

          local s4 = reopen(headers2, "a2")
          assert(s4:open())
          assert.is_nil(s4:get_subject())
          assert.is_nil(s4:get_sid())
          assert.is_nil(s4:get_issuer())
        end)

        it("keeps an issuer without a subject or a sid", function()
          local headers = {}
          session.__set_ngx_header(headers)
          local s = session.new()
          s:set_issuer("https://op.example")
          assert(s:save())

          s = reopen(headers)
          assert(s:open())
          -- not false, nor a JSON null
          assert.is_nil(s:get_subject())
          assert.is_nil(s:get_sid())
          assert.equals("https://op.example", s:get_issuer())
          assert(s:save())
        end)

        it("keeps a sid without a subject", function()
          local headers = {}
          session.__set_ngx_header(headers)
          local s = session.new()
          s:set_sid("op-sid")
          assert(s:save())

          s = reopen(headers)
          assert(s:open())
          -- not false, nor a JSON null
          assert.is_nil(s:get_subject())
          assert.equals("op-sid", s:get_sid())
          assert(s:save())
        end)

        it("are restored from the remember cookie", function()
          local headers = {}
          session.__set_ngx_header(headers)
          local s = session.new({ remember = true })
          s:set_subject("john")
          s:set_sid("op-sid")
          s:set_issuer("https://op.example")
          assert(s:save())

          s = reopen(headers, nil, true)
          assert(s:open())
          assert.is_true(s:is_existing())
          assert.equals("john", s:get_subject())
          assert.equals("op-sid", s:get_sid())
          assert.equals("https://op.example", s:get_issuer())
        end)
      end)
    end

    it("must be strings", function()
      local s = session.new()
      assert.has_error(function() s:set_sid(1) end, "invalid sid")
      assert.has_error(function() s:set_issuer(1) end, "invalid issuer")
    end)

    it("cannot be used on a closed session", function()
      local s = session.new()
      s:close()
      assert.has_error(function() s:set_sid("op-sid") end, "unable to set sid on closed session")
      assert.has_error(function() s:get_sid() end, "unable to get sid on closed session")
      assert.has_error(function() s:set_issuer("https://op.example") end, "unable to set issuer on closed session")
      assert.has_error(function() s:get_issuer() end, "unable to get issuer on closed session")
    end)
  end)

  describe("session refresh", function()
    local cookie_name = "refresh_cookie"
    local real_time = ngx.time
    local now

    -- a fresh module with a clock that the test controls
    local function load_session()
      now = real_time()
      ngx.time = function() return now end -- luacheck: ignore
      package.loaded["resty.session"] = nil
      local s = require "resty.session"
      s.init({
        cookie_name = cookie_name,
        rolling_timeout = 4,
        idling_timeout = 0,
      })
      return s
    end

    after_each(function()
      ngx.time = real_time -- luacheck: ignore
      package.loaded["resty.session"] = nil
    end)

    local function refresh(s, session_cookie)
      s.__set_ngx_var({ ["cookie_" .. cookie_name] = session_cookie })
      local headers = {}
      s.__set_ngx_header(headers)
      local instance = s.new()
      assert(instance:open())
      assert(instance:refresh())
      return extract_cookie(cookie_name, headers["Set-Cookie"] or {})
    end

    it("renews the session when 75% of the rolling timeout is spent", function()
      local s = load_session()

      local headers = {}
      s.__set_ngx_header(headers)
      local instance = s.new()
      instance:set("key", "value")
      assert(instance:save())
      local session_cookie = extract_cookie(cookie_name, headers["Set-Cookie"])

      now = now + 2
      assert.equals("", refresh(s, session_cookie))

      now = now + 1
      assert.is_not_equal("", refresh(s, session_cookie))
    end)
  end)

  describe("Fields validation", function()
    describe("init validates fields", function()
      before_each(function()
        configuration = {}
      end)

      it("custom ikm must be 32 bytes", function()
        configuration.ikm = "12345"

        local ok, err = pcall(session.init,configuration)
        assert.is_false(ok)
        assert.matches("invalid ikm size", err)
      end)

      it("custom ikm_fallbacks must be 32 bytes", function()
        configuration.ikm_fallbacks = {
          "00000000000000000000000000000000",
          "123456",
        }

        local ok, err = pcall(session.init,configuration)
        assert.is_false(ok)
        assert.matches("invalid ikm size in ikm_fallbacks", err)
      end)
    end)

    describe("new validates fields", function()
      before_each(function()
        configuration = {}
      end)

      it("custom ikm must be 32 bytes", function()
        configuration.ikm = "12345"
        local ok, err = pcall(session.new, configuration)
        assert.is_false(ok)
        assert.matches("invalid ikm size", err)
      end)

      it("custom ikm_fallbacks must be 32 bytes", function()
        configuration.ikm_fallbacks = {
          "00000000000000000000000000000000",
          "123456",
        }
        local ok, err = pcall(session.new, configuration)
        assert.is_false(ok)
        assert.matches("invalid ikm size", err)
      end)

      it("SameParty and SameSite=strict fails to instantiate session", function()
        configuration.cookie_same_party = true
        configuration.cookie_same_site = "Strict"

        local ok, err = pcall(session.new, configuration)
        assert.is_false(ok)
        assert.matches("SameParty session cookies cannot use SameSite=Strict", err)
      end)
    end)
  end)

  describe("configuration overrides the defaults of init", function()
    local store = {
      set = function() return true end,
      get = function() return nil end,
      add = function() return true end,
    }

    after_each(function()
      session.init({})
    end)

    it("storage \"cookie\" overrides the storage of init", function()
      session.init({ storage = store })
      assert.equal(store, session.new().storage)
      assert.is_nil(session.new({ storage = "cookie" }).storage)
    end)

    it("storage false overrides the storage of init", function()
      session.init({ storage = store })
      assert.is_nil(session.new({ storage = false }).storage)
    end)

    it("storage \"cookie\" and false in init use cookie sessions", function()
      session.init({ storage = "cookie" })
      assert.is_nil(session.new().storage)
      session.init({ storage = false })
      assert.is_nil(session.new().storage)
    end)

    it("revocation false overrides the revocation of init", function()
      session.init({ revocation = store })
      assert.equal(store, session.new().revocation)
      assert.is_nil(session.new({ revocation = false }).revocation)
    end)

    it("an empty bind does not bind the session", function()
      local s = session.new({ bind = {} })
      assert.equal(0, s.flags)
      s:set_subject("john")
      assert.is_true(s:save())
    end)
  end)
end)
