---
-- The storages that the specs run against.
--
-- Start them with dev/services.sh. The sql storages are tagged `noci`, and run
-- with `make unit-sql` (`busted --tags=mysql,postgres`), the other ones with
-- `make unit`.


local names = { "file", "shm", "redis", "memcached", "mysql", "postgres" }


-- the configuration of the storage, with a prefix for the keys (or files)
local function config(name, prefix)
  if name == "file" then
    return { suffix = prefix }

  elseif name == "redis" then
    return { prefix = prefix, password = "password" }

  elseif name == "mysql" then
    return { username = "root", password = "password", database = "test" }

  elseif name == "postgres" then
    return { username = "postgres", password = "password", database = "test" }
  end

  return { prefix = prefix }
end


-- the tags of a describe for the storage
local function tags(name)
  if name == "mysql" or name == "postgres" then
    return " #noci [#" .. name .. "]"
  end

  return " [#" .. name .. "]"
end


return {
  names = names,
  config = config,
  tags = tags,
}
