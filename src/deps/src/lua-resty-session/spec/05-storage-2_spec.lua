---
-- For now these tests don't run on CI.
-- Ensure to keep the tests consistent with those in 04-storage-1_spec.lua


local utils = require "resty.session.utils"


local before_each = before_each
local after_each = after_each
local lazy_setup = lazy_setup
local describe = describe
local ipairs = ipairs
local assert = assert
local sleep = ngx.sleep
local time = ngx.time
local it = it


local storage_configs = {
  mysql = {
    username = "root",
    password = "password",
    database = "test",
  },
  postgres = {
    username = "postgres",
    password = "password",
    database = "test",
  },
  redis_sentinel = {
    prefix = "sessions",
    password = "password",
    sentinels = {
      { host = "127.0.0.1", port = "26379" }
    },
    connect_timeout = 10000,
    send_timeout    = 10000,
    read_timeout    = 10000,
  },
  redis_cluster = {
    password = "password",
    nodes = {
      { ip = "127.0.0.1", port = "6380" }
    },
    name = "somecluster",
    lock_zone = "sessions",
    connect_timeout = 10000,
    send_timeout    = 10000,
    read_timeout    = 10000,
  },
  dshm = {
    prefix = "sessions",
    connect_timeout = 10000,
    send_timeout    = 10000,
    read_timeout    = 10000,
  },
}


local function storage_type(ty)
  if ty == "redis_cluster" or ty == "redis_sentinel" then
    return "redis"
  end
  return ty
end


for _, st in ipairs({
  "mysql",
  "postgres",
  "redis_cluster",
  "redis_sentinel",
  "dshm"
}) do
  describe("Storage tests 2 #noci", function()
    local current_time
    local storage
    local long_ttl  = 60
    local short_ttl = 2
    local key       = "test_key_1iiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiii"
    local key1      = "test_key_2iiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiii"
    local key2      = "test_key_3iiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiii"
    local old_key   = "old_key_iiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiiii"
    local name      = "test_name"
    local value     = "test_value"

    lazy_setup(function()
      local conf = {
        remember = true,
        store_metadata = true,
      }
      conf[storage_type(st)] = storage_configs[st]
      storage = utils.load_storage(storage_type(st), conf)
      assert.is_not_nil(storage)
    end)

    before_each(function()
      current_time = time()
    end)

    describe("[#" .. st .. "] storage: SET + GET", function()
      local audiences = { "foo", "bar" }
      local subjects = { "john", "jane" }

      local metadata = {
        audiences = audiences,
        subjects = subjects,
      }

      after_each(function()
        current_time = time()
        storage:delete(name, key, current_time, metadata)
        storage:delete(name, key1, current_time, metadata)
        storage:delete(name, key2, current_time, metadata)
      end)

      if st == "mysql" or st == "postgres" then
        it("quotes the values, e.g. a name, a value, an audience, and a subject with quotes", function()
          local quoted = "o'brien\"; DELETE FROM sessions; -- \\"
          local quoted_metadata = { audiences = { quoted }, subjects = { quoted } }

          assert.is_not_nil(storage:set(quoted, key, quoted, long_ttl, current_time, nil, nil, quoted_metadata))
          assert.equals(quoted, storage:get(quoted, key, current_time))

          local meta_values = storage:read_metadata(quoted, quoted, quoted, time())
          assert.is_not_nil(meta_values)
          assert.truthy(meta_values[key])

          assert.is_not_nil(storage:delete(quoted, key, current_time, quoted_metadata))
          assert.is_nil(storage:get(quoted, key, current_time))
        end)
      end

      it("SET: simple set does not return errors, GET fetches value correctly", function()
        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        local v, err = storage:get(name, key, current_time)
        assert.is_not_nil(v)
        assert.is_nil(err)
        assert.equals(v, value)
      end)

      it("SET: with metadata and remember works correctly", function()
        local ok = storage:set(name, key, value, long_ttl, time(), nil, nil, metadata)
        assert.is_not_nil(ok)

        sleep(1)

        local v, err = storage:get(name, key, time())
        assert.is_not_nil(v)
        assert.is_nil(err)
        assert.equals(v, value)
      end)

      it("SET: with metadata (long ttl) correctly appends metadata to collection", function()
        local ok = storage:set(name, key, value, long_ttl, current_time, nil, nil, metadata)
        ok = ok and storage:set(name, key1, value, long_ttl, current_time, nil, nil, metadata)
        ok = ok and storage:set(name, key2, value, long_ttl, current_time, nil, nil, metadata)
        assert.is_not_nil(ok)

        sleep(1)

        for i = 1, #audiences do
          local meta_values = storage:read_metadata(name, audiences[i], subjects[i], time())
          assert.is_not_nil(meta_values)
          assert.truthy(meta_values[key ])
          assert.truthy(meta_values[key1])
          assert.truthy(meta_values[key2])
        end
      end)

      it("SET: with metadata (short ttl) correctly expires metadata", function()
        local ok = storage:set(name, key, value, short_ttl, current_time, nil, nil, metadata)

        sleep(short_ttl + 1)

        ok = ok and storage:set(name, key1, value, long_ttl, time(), nil, nil, metadata)
        assert.is_not_nil(ok)

        sleep(1)

        for i = 1, #audiences do
          local meta_values = storage:read_metadata(name, audiences[i], subjects[i], time())
          assert.falsy(meta_values[key])
          assert.truthy(meta_values[key1])
        end
      end)

      it("SET: with old_key correctly applies stale ttl on old key", function()
        local stale_ttl = 1

        local ok = storage:set(name, old_key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        ok = storage:set(name, key, value, long_ttl, current_time, old_key, stale_ttl, nil)
        assert.is_not_nil(ok)

        sleep(3)

        local v = storage:get(name, old_key, time())
        assert.is_nil(v)
      end)

      it("SET: with old_key does not extend the stale ttl of the old key", function()
        local stale_ttl = 3

        local ok = storage:set(name, old_key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        ok = storage:set(name, key, value, long_ttl, current_time, old_key, stale_ttl, nil)
        assert.is_not_nil(ok)

        sleep(2)

        -- saving the old session again (would extend it to 5 seconds)
        ok = storage:set(name, key1, value, long_ttl, time(), old_key, stale_ttl, nil)
        assert.is_not_nil(ok)

        sleep(2)

        local v = storage:get(name, old_key, time())
        assert.is_nil(v)
      end)


      it("SET and ADD: ttl over 30 days works", function()
        local ttl = 31 * 24 * 60 * 60

        local ok = storage:set(name, key, value, ttl, current_time)
        assert.is_not_nil(ok)
        assert.equals(value, storage:get(name, key, current_time))

        if storage.add then
          ok = storage:add(name, key1, value, ttl, current_time)
          assert.is_true(ok)
          assert.equals(value, storage:get(name, key1, current_time))
          storage:delete(name, key1, current_time)
        end
      end)

      it("SET: ttl works as expected", function()
        local ok = storage:set(name, key, value, short_ttl, current_time)
        assert.is_not_nil(ok)

        sleep(3)

        local v = storage:get(name, key, time())
        assert.is_nil(v)
      end)
    end)

    describe("[#" .. st .. "] storage: ADD", function()
      after_each(function()
        storage:delete(name, key, current_time)
      end)

      it("ADD: adds a missing key", function()
        if not storage.add then
          return
        end

        local ok, err = storage:add(name, key, value, long_ttl, current_time)
        assert.is_true(ok)
        assert.is_nil(err)

        local v = storage:get(name, key, current_time)
        assert.equals(value, v)
      end)

      it("ADD: does not overwrite an existing key", function()
        if not storage.add then
          return
        end

        local ok = storage:add(name, key, value, long_ttl, current_time)
        assert.is_true(ok)

        local err
        ok, err = storage:add(name, key, "other_value", long_ttl, current_time)
        assert.is_false(ok)
        assert.is_nil(err)

        local v = storage:get(name, key, current_time)
        assert.equals(value, v)
      end)

      it("ADD: does not overwrite a key written with SET", function()
        if not storage.add then
          return
        end

        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        ok = storage:add(name, key, "other_value", long_ttl, current_time)
        assert.is_false(ok)

        local v = storage:get(name, key, current_time)
        assert.equals(value, v)
      end)

      it("ADD: adds a key again after the previous one expired", function()
        if not storage.add then
          return
        end

        local ok = storage:add(name, key, value, short_ttl, current_time)
        assert.is_true(ok)

        sleep(short_ttl + 1)

        ok = storage:add(name, key, "other_value", long_ttl, time())
        assert.is_true(ok)

        local v = storage:get(name, key, time())
        assert.equals("other_value", v)
      end)

      it("ADD: adds a key again after it was deleted", function()
        if not storage.add then
          return
        end

        local ok = storage:add(name, key, value, long_ttl, current_time)
        assert.is_true(ok)

        storage:delete(name, key, current_time)

        ok = storage:add(name, key, "other_value", long_ttl, current_time)
        assert.is_true(ok)

        local v = storage:get(name, key, current_time)
        assert.equals("other_value", v)
      end)

      it("ADD: only one of concurrent adds of the same key succeeds", function()
        if not storage.add then
          return
        end

        local threads = {}
        for i = 1, 10 do
          threads[i] = ngx.thread.spawn(function()
            return storage:add(name, key, value .. i, long_ttl, current_time)
          end)
        end

        local added = 0
        for i = 1, 10 do
          local ok, res, err = ngx.thread.wait(threads[i])
          assert.is_true(ok)
          assert.is_nil(err)
          assert.is_boolean(res)
          if res then
            added = added + 1
          end
        end

        assert.equals(1, added)
      end)

      it("ADD: ttl works as expected", function()
        if not storage.add then
          return
        end

        local ok = storage:add(name, key, value, short_ttl, current_time)
        assert.is_true(ok)

        sleep(short_ttl + 1)

        local v = storage:get(name, key, time())
        assert.is_nil(v)
      end)
    end)

    if st == "postgres" then
      describe("[#postgres] storage: time zone", function()
        local pgmoon = require "pgmoon"
        local tz_storage

        local function exec(sql)
          local pg = pgmoon.new({
            user = storage_configs.postgres.username,
            password = storage_configs.postgres.password,
            database = storage_configs.postgres.database,
          })
          assert(pg:connect())
          assert(pg:query(sql))
          pg:disconnect()
        end

        lazy_setup(function()
          exec("ALTER DATABASE test SET timezone TO 'Asia/Tokyo'")
          -- a pool of its own, so that new connections use the time zone
          tz_storage = utils.load_storage("postgres", {
            postgres = {
              username = storage_configs.postgres.username,
              password = storage_configs.postgres.password,
              database = storage_configs.postgres.database,
              pool = "timezone",
            },
          })
        end)

        lazy_teardown(function()
          exec("ALTER DATABASE test RESET timezone")
        end)

        it("metadata is found when the database time zone is not UTC", function()
          local metadata = { audiences = { "foo" }, subjects = { "john" } }
          assert(tz_storage:set(name, key, value, long_ttl, current_time, nil, nil, metadata))

          local sessions = tz_storage:read_metadata(name, "foo", "john", time())
          assert.truthy(sessions and sessions[key])

          tz_storage:delete(name, key, current_time, metadata)
        end)
      end)
    end

    describe("[#" .. st .. "] storage: REPLACE", function()
      after_each(function()
        storage:delete(name, key, current_time)
      end)

      it("REPLACE: replaces an existing key", function()
        if not storage.replace then
          return
        end

        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        local err
        ok, err = storage:replace(name, key, "other_value", long_ttl, current_time)
        assert.is_true(ok)
        assert.is_nil(err)

        local v = storage:get(name, key, current_time)
        assert.equals("other_value", v)
      end)

      it("REPLACE: replaces an existing key with the same value", function()
        if not storage.replace then
          return
        end

        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        ok = storage:replace(name, key, value, long_ttl, current_time)
        assert.is_true(ok)
      end)

      it("REPLACE: does not add a missing key", function()
        if not storage.replace then
          return
        end

        local ok, err = storage:replace(name, key, value, long_ttl, current_time)
        assert.is_false(ok)
        assert.is_nil(err)

        local v = storage:get(name, key, current_time)
        assert.is_nil(v)
      end)

      it("REPLACE: does not add a key again after it was deleted", function()
        if not storage.replace then
          return
        end

        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        storage:delete(name, key, current_time)

        ok = storage:replace(name, key, "other_value", long_ttl, current_time)
        assert.is_false(ok)

        local v = storage:get(name, key, current_time)
        assert.is_nil(v)
      end)

      it("REPLACE: does not add a key again after it expired", function()
        if not storage.replace then
          return
        end

        local ok = storage:set(name, key, value, short_ttl, current_time)
        assert.is_not_nil(ok)

        sleep(short_ttl + 1)

        ok = storage:replace(name, key, "other_value", long_ttl, time())
        assert.is_false(ok)

        local v = storage:get(name, key, time())
        assert.is_nil(v)
      end)

      it("REPLACE: ttl works as expected", function()
        if not storage.replace then
          return
        end

        local ok = storage:set(name, key, value, long_ttl, current_time)
        assert.is_not_nil(ok)

        ok = storage:replace(name, key, "other_value", short_ttl, current_time)
        assert.is_true(ok)

        sleep(short_ttl + 1)

        local v = storage:get(name, key, time())
        assert.is_nil(v)
      end)
    end)

    describe("[#" .. st .. "] storage: DELETE", function()
      local audiences = { "foo" }
      local subjects = { "john" }

      local metadata = {
        audiences = audiences,
        subjects = subjects,
      }

      it("deleted file is really deleted", function()
        local ok = storage:set(name, key, value, short_ttl, current_time)
        assert.is_not_nil(ok)

        storage:delete(name, key, current_time)

        local v = storage:get(name, key, current_time)
        assert.is_nil(v)
      end)

      it("with metadata correctly deletes metadata collection", function()
        local ok = storage:set(name, key1, value, long_ttl, current_time, nil, nil, metadata)
        assert.is_not_nil(ok)

        sleep(1)

        for i = 1, #audiences do
          local meta_values = storage:read_metadata(name, audiences[i], subjects[i], time())
          assert.truthy(meta_values[key1])

          ok = storage:delete(name, key1, time(), metadata)
          assert.is_not_nil(ok)

          sleep(2)

          meta_values = storage:read_metadata(name, audiences[i], subjects[i], time()) or {}
          assert.falsy(meta_values[key1])
        end
      end)
    end)
  end)
end
