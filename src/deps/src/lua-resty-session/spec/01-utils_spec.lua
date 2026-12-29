local utils = require "resty.session.utils"


local describe = describe
local tostring = tostring
local random = math.random
local assert = assert
local ipairs = ipairs
local match = string.match
local it = it


describe("Testing utils", function()
  describe("pack/unpack data", function()
    local function range_max(bytes)
      if bytes == 8 then
        bytes = bytes - 1
      end
      return 2 ^ (8 * bytes) - 1
    end

    it("bpack and bunpack produce consistent output", function()
      for _, i in ipairs{ 1, 2, 4, 8 } do
        local input    = random(1, range_max(i))
        local packed   = utils.bpack(i, input)
        local unpacked = utils.bunpack(i, packed)

        assert.equals(i, #packed)
        assert.equals(unpacked, input)
      end
    end)
  end)

  describe("trim", function()
    it("characters are trimmed as expected", function()
      local input = "   \t\t\r\n\n\v\f\f\fyay\ntrim!\f\f\v\n\r\t   "
      local expected_output = "yay\ntrim!"
      local output = utils.trim(input)

      assert.equals(output, expected_output)
    end)
  end)

  describe("encode/decode json", function()
    it("produce consistent output", function()
      local input = {
        foo = "bar",
        test = 123
      }
      local encoded = utils.encode_json(input)
      local decoded = utils.decode_json(encoded)

      assert.same(decoded, input)
    end)
  end)

  describe("encode/decode base64url", function()
    it("produce consistent output", function()
      local input   = "<<<!?>>>?!"
      local encoded = utils.encode_base64url(input)

      assert.is_nil(match(encoded, "[/=+]"))
      local decoded = utils.decode_base64url(encoded)
      assert.equals(input, decoded)
    end)
  end)

  describe("deflate/inflate", function()
    it("produce consistent output", function()
      local input    = utils.rand_bytes(1024)
      local deflated = utils.deflate(input)
      local inflated = utils.inflate(deflated)

      assert.equals(input, inflated)
    end)
  end)

  describe("Derive keys, encrypt and decrypt", function()
    local ikm   = "some key material"
    local nonce = "0000000000000000"
    local usage = "encryption"
    local size  = 44

    it("derives key of expected size with derive_hkdf_sha256", function()
      local k_bytes, err = utils.derive_hkdf_sha256(ikm, nonce, usage, size)
      assert.is_not_nil(k_bytes)
      assert.is_nil(err)
      assert.equals(size, #tostring(k_bytes))
    end)

    it("derives key of expected size with derive_pbkdf2_hmac_sha256", function()
      local k_bytes, err = utils.derive_pbkdf2_hmac_sha256(ikm, nonce, usage, size)
      assert.is_not_nil(k_bytes)
      assert.is_nil(err)
      assert.equals(size, #tostring(k_bytes))
    end)

    it("derives a valid key and calculates mac with it", function()
      local key, err, mac
      key, err = utils.derive_hmac_sha256_key(ikm, nonce)
      assert.is_not_nil(key)
      assert.is_nil(err)
      assert.equals(32, #key)

      mac, err = utils.hmac_sha256(key, "some message")
      assert.is_not_nil(mac)
      assert.is_nil(err)
    end)

    it("successfully derives key and iv; encryption and decryption succeeds", function()
      local data = {
        foo = "bar",
        tab = { "val" },
        num = 123,
      }
      local aad = "some_aad"
      local input_data = utils.encode_json(data)

      local key, err, iv, ciphertext, tag, plaintext
      for _, slow in ipairs({ true, false }) do
        key, err, iv = utils.derive_aes_gcm_256_key_and_iv(ikm, nonce, slow)
        assert.is_not_nil(key)
        assert.is_not_nil(iv)
        assert.is_nil(err)

        ciphertext, err, tag = utils.encrypt_aes_256_gcm(key, iv, input_data, aad)
        assert.is_not_nil(ciphertext)
        assert.is_not_nil(tag)
        assert.is_nil(err)

        plaintext, err = utils.decrypt_aes_256_gcm(key, iv, ciphertext, aad, tag)
        assert.is_not_nil(plaintext)
        assert.is_nil(err)

        assert.equals(plaintext, input_data)
      end
    end)
  end)
  describe("HKDF and HMAC with SHA-256", function()
    local function hex(value)
      return (value:gsub(".", function(c)
        return string.format("%02x", c:byte())
      end))
    end

    local ikm = string.rep("\11", 32)
    local nonce = ""
    for i = 0, 31 do
      nonce = nonce .. string.char(i)
    end

    -- derived with the HKDF of resty.openssl, so that the keys stay the same
    it("derive the same keys as before", function()
      assert.equals("20797e97ab7d85a54eb9c7d05055d2b05ddb92456b9fb9794c72c3c16e15d2dd",
                    hex(utils.derive_hkdf_sha256(ikm, nonce, "authentication", 32)))
      assert.equals("0f654d0fbc7f097cf48bdea14bdf2350c257ae4ade2650e2b0f3e1cc46904bde4fa809524f9c3bbb1ee90e9f",
                    hex(utils.derive_hkdf_sha256(ikm, nonce, "encryption", 44)))
      assert.equals("0f654d0fbc7f097cf48bdea14bdf2350c257ae4ade2650e2b0f3e1cc46904bde4fa809524f9c3bbb1ee90e9f" ..
                    "b9ee33475d3dce2360a7fab558da35f176deb8024bcd24408e6e2fd89e1feaf8aac09c6701ec6161a7f2975489" ..
                    "97270dd9030ee2fbe8b074",
                    hex(utils.derive_hkdf_sha256(ikm, nonce, "encryption", 100)))
    end)

    it("calculate HMAC as in RFC 4231", function()
      assert.equals("b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7",
                    hex(utils.hmac_sha256(string.rep("\11", 20), "Hi There")))
    end)

    it("derive the same keys after their cache entries are evicted", function()
      local secrets = {}
      local keys = {}
      for i = 1, 1100 do
        secrets[i] = utils.rand_bytes(32)
        keys[i] = utils.derive_hkdf_sha256(secrets[i], nonce, "encryption", 44)
      end

      for i = 1, 1100 do
        assert.equals(hex(keys[i]), hex(utils.derive_hkdf_sha256(secrets[i], nonce, "encryption", 44)))
      end
    end)

    it("derive the same keys and HMACs as resty.openssl", function()
      local kdf = require "resty.openssl.kdf"
      local hmac = require "resty.openssl.hmac"

      for _ = 1, 200 do
        local key = utils.rand_bytes(32)
        local salt = utils.rand_bytes(random(1, 64))
        local size = random(1, 128)

        local prk = assert(kdf.new("HKDF")):derive(32, {
          digest = "sha256", mode = kdf.HKDEF_MODE_EXTRACT_ONLY, key = key, salt = "", info = "",
        })
        local expected = assert(kdf.new("HKDF")):derive(size, {
          digest = "sha256", mode = kdf.HKDEF_MODE_EXPAND_ONLY, key = prk, salt = "", info = "encryption:" .. salt,
        })
        assert.equals(hex(expected), hex(utils.derive_hkdf_sha256(key, salt, "encryption", size)))

        local value = utils.rand_bytes(random(0, 256))
        assert.equals(hex(assert(hmac.new(key, "sha256")):final(value)), hex(utils.hmac_sha256(key, value)))
      end
    end)
  end)

  describe("load_storage", function()
    -- "dshm" is disabled as it currently cannot be checked by CI
    for _, strategy in ipairs({ "memcached", "mysql", "postgres", "redis" }) do
      it("respects pool parameters #" .. strategy, function()
        local storage = assert(utils.load_storage(strategy, {
          [strategy] = {
            pool = "doge",
            pool_size = 10,
            backlog = 20,
          },
        }))

        assert.equal("doge", storage.options.pool)
        assert.equal(10, storage.options.pool_size)
        assert.equal(20, storage.options.backlog)
      end)
    end
    it("respects pool parameters #redis-sentinel", function()
      local storage = assert(utils.load_storage("redis", {
        redis = {
          pool = "doge",
          pool_size = 10,
          backlog = 20,
          sentinels = {},
        },
      }))

      assert.equal("doge", storage.connector.config.connection_options.pool)
      assert.equal(10, storage.connector.config.connection_options.pool_size)
      assert.equal(20, storage.connector.config.connection_options.backlog)
    end)
    it("respects pool parameters #redis-cluster", function()
      local storage = assert(utils.load_storage("redis", {
        redis = {
          pool = "doge",
          pool_size = 10,
          backlog = 20,
          nodes = {},
        },
      }))

      assert.equal("doge", storage.options.connect_opts.pool)
      assert.equal(10, storage.options.connect_opts.pool_size)
      assert.equal(20, storage.options.connect_opts.backlog)
    end)
    for _, strategy in ipairs({ "memcached", "memcache", "mysql", "mariadb", "postgres", "postgresql" }) do
      it("works without a configuration #" .. strategy, function()
        assert(utils.load_storage(strategy))
      end)
    end
    it("returns nil for the cookie storage", function()
      assert.is_nil(utils.load_storage("cookie"))
    end)
  end)

  describe("table_is_empty", function()
    it("tells whether a table is empty", function()
      assert.is_true(utils.table_is_empty({}))
      assert.is_false(utils.table_is_empty({ 1 }))
      assert.is_false(utils.table_is_empty({ a = 1 }))
    end)

    it("tells whether a table is empty without table.isempty", function()
      local loaded = package.loaded["table.isempty"]
      local preload = package.preload["table.isempty"]
      local loaded_utils = package.loaded["resty.session.utils"]
      package.loaded["table.isempty"] = nil
      package.preload["table.isempty"] = function()
        error("table.isempty is not available")
      end
      package.loaded["resty.session.utils"] = nil
      local ok, fallback = pcall(require, "resty.session.utils")
      package.loaded["table.isempty"] = loaded
      package.preload["table.isempty"] = preload
      package.loaded["resty.session.utils"] = loaded_utils
      assert.is_true(ok, fallback)
      assert.is_true(fallback.table_is_empty({}))
      assert.is_false(fallback.table_is_empty({ 1 }))
      assert.is_false(fallback.table_is_empty({ a = 1 }))
    end)
  end)
end)
