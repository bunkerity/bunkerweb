---
-- File storage backend worker thread module.
--
-- @module resty.session.file.thread


local file_utils = require "resty.session.file.utils"
local utils = require "resty.session.utils"


local get_modification = file_utils.get_modification
local meta_get_key = file_utils.meta_get_key
local file_create = file_utils.file_create
local file_add = file_utils.file_add
local file_append = file_utils.file_append
local file_delete = file_utils.file_delete
local file_touch = file_utils.file_touch
local file_read = file_utils.file_read
local get_path = file_utils.get_path
local cleanup = file_utils.cleanup


local meta_get_latest = utils.meta_get_latest
local meta_get_value = utils.meta_get_value


local max = math.max


local function update_meta(path, prefix, suffix, name, meta_key, key, exp)
  local meta_value = meta_get_value(key, exp)
  if not meta_value then
    return
  end

  local file_path = get_path(path, prefix, suffix, name, meta_key)
  file_append(file_path, meta_value)
  local current_expiry = get_modification(file_path) or 0

  local new_expiry = max(current_expiry, exp)
  file_touch(file_path, new_expiry)
end


---
-- Store session data.
--
-- @function module.set
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name the cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @tparam[opt] string old_key storage key of the old session
-- @tparam number stale_ttl stale ttl
-- @tparam[opt] table metadata table of metadata
-- @treturn true|nil ok
-- @treturn string error message
local function set(path, prefix, suffix, name, key, value, ttl,
                   current_time, old_key, stale_ttl, metadata)
  local file_path = get_path(path, prefix, suffix, name, key)
  if not metadata and not old_key then
    local ok, err = file_create(file_path, value)

    if ok and current_time and ttl then
      file_touch(file_path, current_time + ttl)
    end

    cleanup(path, prefix, suffix, name, current_time)

    return ok, err
  end

  local old_ttl, old_file_path
  if old_key then
    old_file_path = get_path(path, prefix, suffix, name, old_key)
    local exp = get_modification(old_file_path)
    if exp then
      old_ttl = exp - current_time
    end
  end

  local ok, err = file_create(file_path, value)
  if ok and current_time and ttl then
    file_touch(file_path, current_time + ttl)
  end

  if old_file_path and (not old_ttl or old_ttl > stale_ttl) then
    file_touch(old_file_path, current_time + stale_ttl)
  end

  if metadata then
    local audiences = metadata.audiences
    local subjects = metadata.subjects
    local count = #audiences
    for i = 1, count do
      local meta_key = meta_get_key(audiences[i], subjects[i])
      update_meta(path, prefix, suffix, name, meta_key, key, current_time + ttl)

      if old_key then
        update_meta(path, prefix, suffix, name, meta_key, old_key, 0)
      end
    end
  end

  cleanup(path, prefix, suffix, name, current_time)

  return ok, err
end


---
-- Store session data only if the key does not exist.
--
-- @function module.add
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name the cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @treturn true|false|nil `true` when added, `false` when the key already exists
-- @treturn string error message
local function add(path, prefix, suffix, name, key, value, ttl, current_time)
  local file_path = get_path(path, prefix, suffix, name, key)
  local exp = current_time + ttl

  local ok, err = file_add(path, file_path, value, exp)
  if ok == false then
    local current_exp = get_modification(file_path)
    if current_exp and current_exp < current_time then
      -- the file has expired, but it is not cleaned up yet (two callers
      -- that replace the same expired file at the same time can both add)
      file_delete(file_path)
      ok, err = file_add(path, file_path, value, exp)
    end
  end

  cleanup(path, prefix, suffix, name, current_time)

  return ok, err
end


---
-- Store session data only if the key exists.
--
-- This is not atomic: a file deleted while it is replaced is written again.
--
-- @function module.replace
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name the cookie name
-- @tparam string key session key
-- @tparam string value session value
-- @tparam number ttl session ttl
-- @tparam number current_time current time
-- @treturn true|false|nil `true` when replaced, `false` when the key does not exist
-- @treturn string error message
local function replace(path, prefix, suffix, name, key, value, ttl, current_time)
  local file_path = get_path(path, prefix, suffix, name, key)
  local exp = get_modification(file_path)
  if not exp or exp < current_time then
    return false
  end

  local ok, err = file_create(file_path, value)
  if not ok then
    return nil, err
  end

  file_touch(file_path, current_time + ttl)

  return true
end


---
-- Retrieve session data.
--
-- @function module.get
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name cookie name
-- @tparam string key session key
-- @tparam number current_time current time
-- @treturn string|nil session data
-- @treturn string error message
local function get(path, prefix, suffix, name, key, current_time)
  local file_path = get_path(path, prefix, suffix, name, key)

  -- TODO: do we want to check expiry here?
  -- The cookie header already has the info and has a MAC too.
  local exp = get_modification(file_path)
  if not exp or exp < current_time then
    return nil
  end

  return file_read(file_path)
end


---
-- Delete session data.
--
-- @function module.delete
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name the cookie name
-- @tparam string key session key
-- @tparam number current_time current time
-- @tparam[opt] table metadata session metadata
-- @treturn true ok
local function delete(path, prefix, suffix, name, key, current_time, metadata)
  local file_path = get_path(path, prefix, suffix, name, key)
  file_delete(file_path)

  if metadata then
    local audiences = metadata.audiences
    local subjects = metadata.subjects
    local count = #audiences
    for i = 1, count do
      local meta_key = meta_get_key(audiences[i], subjects[i])
      update_meta(path, prefix, suffix, name, meta_key, key, 0)
    end
  end

  cleanup(path, prefix, suffix, name, current_time)

  return true
end


---
-- Read session metadata.
--
-- @function module.read_metadata
-- @tparam string path the path where sessions are stored
-- @tparam string prefix the prefix for session files
-- @tparam string suffix the suffix for session files
-- @tparam string name the cookie name
-- @tparam string audience session audience
-- @tparam string subject session subject
-- @tparam number current_time current time
-- @treturn table|nil session storage keys mapped to their expiry times
-- @treturn string error message
local function read_metadata(path, prefix, suffix, name, audience, subject, current_time)
  local meta_key = meta_get_key(audience, subject)
  local file_path = get_path(path, prefix, suffix, name, meta_key)
  local metadata, err = file_read(file_path)
  if not metadata then
    return nil, err
  end

  return meta_get_latest(metadata, current_time)
end


return {
  set = set,
  add = add,
  replace = replace,
  get = get,
  delete = delete,
  read_metadata = read_metadata,
}
