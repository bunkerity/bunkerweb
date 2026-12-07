local utils = require "resty.session.utils"
local storages = require "spec.storages"


local after_each = after_each
local describe = describe
local ipairs = ipairs
local assert = assert
local sleep = ngx.sleep
local type = type
local it = it


local cookie_name = "cache_cookie"


local function extract_cookie(cookies)
  if type(cookies) ~= "table" then
    cookies = { cookies }
  end

  for _, v in ipairs(cookies) do
    local m = ngx.re.match(v, cookie_name .. "=([\\w-]+);")
    if m then
      return m[1]
    end
  end
end


-- a storage that counts the reads that reach it, optionally with replace
local function counting_storage(st, with_replace)
  local wrapped = utils.load_storage(st, { [st] = storages.config(st, "storage-cache") })
  local storage = { gets = 0 }

  if with_replace then
    function storage.replace(_, ...)
      return wrapped:replace(...)
    end
  end

  function storage.get(_, ...)
    storage.gets = storage.gets + 1
    return wrapped:get(...)
  end

  function storage.set(_, ...)
    return wrapped:set(...)
  end

  function storage.add(_, ...)
    return wrapped:add(...)
  end

  function storage.delete(_, ...)
    return wrapped:delete(...)
  end

  return storage
end


for _, st in ipairs(storages.names) do
  describe("Storage cache" .. storages.tags(st), function()
    local session
    local storage

    -- a fresh module, so that the worker-local cache starts empty
    local function load_session(overrides, with_replace)
      package.loaded["resty.session"] = nil
      session = require "resty.session"
      storage = counting_storage(st, with_replace)
      local configuration = {
        cookie_name = cookie_name,
        secret = "storage-cache", -- the same keys after the module is loaded again
        storage = storage,
        storage_cache_ttl = 10,
      }
      for k, v in pairs(overrides or {}) do
        configuration[k] = v
      end
      session.init(configuration)
    end

    after_each(function()
      package.loaded["resty.session"] = nil
    end)

    local function save(s)
      local headers = {}
      session.__set_ngx_header(headers)
      local ok, err = s:save()
      return ok and extract_cookie(headers["Set-Cookie"]), err
    end

    local function open(cookie)
      session.__set_ngx_var({ ["cookie_" .. cookie_name] = cookie })
      session.__set_ngx_header({})
      local s = session.new()
      local ok, err = s:open()
      if not ok then
        return nil, err
      end
      return s
    end

    local function create()
      local s = session.new()
      s:set("key", "value")
      return assert(save(s))
    end

    it("is disabled by default", function()
      load_session({ storage_cache_ttl = 0 })
      local cookie = create()

      assert(open(cookie))
      assert(open(cookie))
      assert.equals(2, storage.gets)
    end)

    it("reads a session from the storage only once", function()
      -- created without the cache, so that the save does not cache the session
      load_session({ storage_cache_ttl = 0 })
      local cookie = create()
      load_session()

      assert.equals("value", assert(open(cookie)):get("key"))
      assert.equals("value", assert(open(cookie)):get("key"))
      assert.equals(1, storage.gets)
    end)

    it("caches a saved session", function()
      load_session()
      local cookie = create()

      assert.equals("value", assert(open(cookie)):get("key"))
      assert.equals(0, storage.gets)
    end)

    it("removes the old session of a save from the cache", function()
      load_session()
      local cookie = create()

      local s = assert(open(cookie))
      local cookie2 = assert(save(s))
      assert.is_not_equal(cookie, cookie2)
      assert.equals(1, storage.gets) -- the save checks that the session still exists

      assert(open(cookie2))
      assert.equals(1, storage.gets)

      assert(open(cookie)) -- still in the storage until stale ttl passes
      assert.equals(2, storage.gets)
    end)

    it("removes a destroyed session from the cache", function()
      load_session()
      local cookie = create()

      local s = assert(open(cookie))
      assert.is_true(s:destroy())

      local s2, err = open(cookie)
      assert.is_nil(s2)
      assert.is_string(err)
    end)

    it("updates the cache when the session info is saved", function()
      load_session()
      local cookie = create()

      local s = assert(open(cookie))
      s.info:set("info_key", "info_value")
      assert.is_true(s.info:save())

      assert.equals("info_value", assert(open(cookie)).info:get("info_key"))
      assert.equals(1, storage.gets) -- the info save checks that the session still exists
    end)

    it("updates the cache when the session info is saved with a storage that implements replace", function()
      load_session(nil, true)
      local cookie = create()

      local s = assert(open(cookie))
      s.info:set("info_key", "info_value")
      assert.is_true(s.info:save())

      assert.equals("info_value", assert(open(cookie)).info:get("info_key"))
      assert.equals(0, storage.gets) -- replace checks that the session still exists
    end)

    -- another worker destroys the session: only the storage changes
    local function destroy_elsewhere(cookie)
      local header = utils.decode_base64url(cookie:sub(1, 110))
      local key = utils.encode_base64url(header:sub(4, 35))
      assert(storage:delete(cookie_name, key))
    end

    it("serves a session that another worker destroyed until the cache ttl passes", function()
      load_session({ storage_cache_ttl = 1 })
      local cookie = create()
      assert(open(cookie))

      destroy_elsewhere(cookie)

      assert(open(cookie))

      sleep(2)

      assert.is_nil(open(cookie))
    end)

    for _, exchange_once in ipairs({ false, true }) do
      it("does not save a session that another worker destroyed, exchange_once=" .. tostring(exchange_once), function()
        load_session({ exchange_once = exchange_once })
        local cookie = create()
        destroy_elsewhere(cookie)

        local s = assert(open(cookie)) -- from the cache
        local cookie2, err = save(s)
        assert.is_falsy(cookie2)
        assert.equals("unable to load session", err)

        -- and the session is removed from the cache
        assert.is_nil(open(cookie))
      end)

      it("does not save the info of a session that another worker destroyed, with replace, exchange_once=" .. tostring(exchange_once), function()
        load_session({ exchange_once = exchange_once }, true)
        local cookie = create()
        destroy_elsewhere(cookie)

        local s = assert(open(cookie)) -- from the cache
        s.info:set("info_key", "info_value")
        local ok, err = s.info:save()
        assert.is_nil(ok)
        assert.equals("unable to load session", err)
        -- with exchange once, the info save reads the exchange record
        assert.equals(exchange_once and 1 or 0, storage.gets)

        load_session({ storage_cache_ttl = 0 }) -- another worker without the cache
        assert.is_nil(open(cookie))
      end)

      it("does not save the info of a session that another worker destroyed, exchange_once=" .. tostring(exchange_once), function()
        load_session({ exchange_once = exchange_once })
        local cookie = create()
        destroy_elsewhere(cookie)

        local s = assert(open(cookie)) -- from the cache
        s.info:set("info_key", "info_value")
        local ok, err = s.info:save()
        assert.is_nil(ok)
        assert.equals("unable to load session", err)

        load_session({ storage_cache_ttl = 0 }) -- another worker without the cache
        assert.is_nil(open(cookie))
      end)
    end

    it("does not save the info of a session destroyed after it was opened, with replace", function()
      load_session({ storage_cache_ttl = 0 }, true)
      local cookie = create()

      local s = assert(open(cookie)) -- from the storage
      destroy_elsewhere(cookie)

      s.info:set("info_key", "info_value")
      local ok, err = s.info:save()
      assert.is_nil(ok)
      assert.equals("unable to load session", err)
      assert.is_nil(open(cookie))
    end)

    it("does not change exchange once", function()
      load_session({ exchange_once = true })
      local cookie = create()

      local s1 = assert(open(cookie))
      local s2 = assert(open(cookie))
      assert(save(s1))

      local cookie2, err = save(s2)
      assert.is_falsy(cookie2)
      assert.equals("session is stale", err)
    end)
  end)
end
