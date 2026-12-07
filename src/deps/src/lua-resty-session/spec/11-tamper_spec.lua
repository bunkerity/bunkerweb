local session = require "resty.session"
local storages = require "spec.storages"


local describe = describe
local ipairs = ipairs
local assert = assert
local type = type
local concat = table.concat
local byte = string.byte
local char = string.char
local sub = string.sub
local it = it


local cookie_name = "tamper_cookie"
local remember_cookie_name = "tamper_remember"


-- the characters that a position is changed to: the other characters of the
-- base64url alphabet, and some that are not in it
local ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
local OTHERS = "=+/. "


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


local function configure(storage)
  local configuration = {
    cookie_name = cookie_name,
    remember_cookie_name = remember_cookie_name,
    remember = true,
  }

  if storage ~= "cookie" then
    configuration.storage = storage
    configuration[storage] = storages.config(storage, "tamper")
  end

  session.init(configuration)
end


-- returns `true` when the session opens with the cookies, also from the remember cookie
local function opens(cookie, remember_cookie)
  session.__set_ngx_var({
    ["cookie_" .. cookie_name] = cookie,
    ["cookie_" .. remember_cookie_name] = remember_cookie,
  })
  session.__set_ngx_header({})
  local s = session.new()
  local ok = s:open()
  return ok == true and s:get("key") ~= nil
end


-- calls the callback with every cookie that differs from the cookie in one character:
-- a character replaced with every other character, a character removed, and a
-- character added (at every position, and at the end)
local function each_tampered(cookie, callback)
  local others = ALPHABET .. OTHERS
  for i = 1, #cookie + 1 do
    local original = sub(cookie, i, i)
    local prefix = sub(cookie, 1, i - 1)
    local suffix = sub(cookie, i + 1)
    for j = 1, #others do
      local replacement = char(byte(others, j))
      if i <= #cookie and replacement ~= original then
        callback(prefix .. replacement .. suffix, i .. ": " .. original .. " -> " .. replacement)
      end
    end

    if i <= #cookie then
      callback(prefix .. suffix, i .. ": " .. original .. " removed")
    end

    callback(prefix .. "A" .. original .. suffix, i .. ": A added")
  end
end


for _, st in ipairs({ "cookie", unpack(storages.names) }) do
  describe("a cookie changed in one character (" .. st .. " sessions)" .. storages.tags(st), function()
    local cookie, remember_cookie

    local function login()
      configure(st)
      session.__set_ngx_var({})
      local headers = {}
      session.__set_ngx_header(headers)
      local s = session.new()
      s:set_subject("john")
      s:set("key", "value")
      s:set_remember(true)
      assert(s:save())
      local cookies = headers["Set-Cookie"]
      cookie = assert(extract_cookie(cookie_name, cookies))
      remember_cookie = assert(extract_cookie(remember_cookie_name, cookies))
    end

    it("is rejected (session cookie)", function()
      login()
      assert.is_true(opens(cookie))

      local accepted = {}
      each_tampered(cookie, function(tampered, change)
        if opens(tampered) then
          accepted[#accepted + 1] = change
        end
      end)

      assert(#accepted == 0, "accepted: " .. concat(accepted, ", "))

      -- the original cookie still opens
      assert.is_true(opens(cookie))
    end)

    it("is rejected (remember cookie)", function()
      login()
      assert.is_true(opens(nil, remember_cookie))

      local accepted = {}
      each_tampered(remember_cookie, function(tampered, change)
        if opens(nil, tampered) then
          accepted[#accepted + 1] = change
        end
      end)

      assert(#accepted == 0, "accepted: " .. concat(accepted, ", "))

      -- the original cookie still opens
      assert.is_true(opens(nil, remember_cookie))
    end)
  end)
end
