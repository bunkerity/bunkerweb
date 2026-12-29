-- SPDX-License-Identifier: MIT
-- Copyright (c) 2020-2021 Crowdsec
-- From https://github.com/crowdsecurity/lua-cs-bouncer (lib/plugins/crowdsec/utils.lua) at 26314ef0
-- Modified by Bunkerity for BunkerWeb, see UPSTREAM.md
local iputils = require "crowdsec.lib.plugins.crowdsec.iputils"
local http = require "resty.http"

local M = {}


M.HTTP_CODE = {}
M.HTTP_CODE["200"] = ngx.HTTP_OK
M.HTTP_CODE["202"] = ngx.HTTP_ACCEPTED
M.HTTP_CODE["204"] = ngx.HTTP_NO_CONTENT
M.HTTP_CODE["301"] = ngx.HTTP_MOVED_PERMANENTLY
M.HTTP_CODE["302"] = ngx.HTTP_MOVED_TEMPORARILY
M.HTTP_CODE["400"] = ngx.HTTP_BAD_REQUEST
M.HTTP_CODE["401"] = ngx.HTTP_UNAUTHORIZED
M.HTTP_CODE["401"] = ngx.HTTP_UNAUTHORIZED
M.HTTP_CODE["403"] = ngx.HTTP_FORBIDDEN
M.HTTP_CODE["404"] = ngx.HTTP_NOT_FOUND
M.HTTP_CODE["405"] = ngx.HTTP_NOT_ALLOWED
M.HTTP_CODE["406"] = ngx.HTTP_NOT_ACCEPTABLE
M.HTTP_CODE["444"] = ngx.HTTP_CLOSE
M.HTTP_CODE["500"] = ngx.HTTP_INTERNAL_SERVER_ERROR

function M.read_file(path)
   local file = io.open(path, "r") -- r read mode and b binary mode
   if not file then return nil end
   io.input(file)
   local content = io.read("*a")
   io.close(file)
   return content:sub(1,-2)
 end

function M.file_exist(path)
 if path == nil then
   return nil
 end
 local f = io.open(path, "r")
 if f ~= nil then
   io.close(f)
   return true
 else
   return false
 end
end

function M.starts_with(str, start)
    return str:sub(1, #start) == start
 end

 function M.ends_with(str, ending)
    return ending == "" or str:sub(-#ending) == ending
 end

function M.table_len(table)
   local count = 0
   for k, v in pairs(table) do
      count = count + 1
   end
   return count
end

-- BunkerWeb local modification: the key is only built for what the Local API really means: a malformed item or
-- range, a CIDR out of bounds or a non-address string gives nil, and ranges are masked to their network address.
function M.item_to_string(item, scope)
  if type(item) ~= "string" or type(scope) ~= "string" then return nil, nil end
  local ip, cidr, ip_version
  if scope:lower() == "ip" then
    ip = item
  end
  if scope:lower() == "range" then
    if not item:match("^[^/]+/%d+$") then return nil, nil end
    ip, cidr = iputils.splitRange(item, scope)
  end
  if not ip or not ip:match("^[%x:%.]+$") then return nil, nil end

  local ip_network_address, is_ipv4 = iputils.parseIPAddress(ip)
  if ip_network_address == nil then
    return nil, nil
  end
  if is_ipv4 then
    ip_version = "ipv4"
    if cidr == nil then
      cidr = 32
    end
  else
    ip_version = "ipv6"
    ip_network_address = ip_network_address.uint32[3]..":"..ip_network_address.uint32[2]..":"..ip_network_address.uint32[1]..":"..ip_network_address.uint32[0]
    if cidr == nil then
      cidr = 128
    end
  end

  if ip_version == nil then
    return "normal_"..item, ip_version
  end
  if not cidr or cidr < 0 or cidr > (is_ipv4 and 32 or 128) then return nil, nil end
  local ip_netmask = iputils.cidrToInt(cidr, ip_version)
  if is_ipv4 then
    ip_network_address = iputils.ipv4_band(ip_network_address, tonumber(ip_netmask))
  else
    ip_network_address = iputils.ipv6_band(ip_network_address, iputils.netmasks_by_key_type.ipv6[129 - cidr])
  end
  return ip_version.."_"..ip_netmask.."_"..ip_network_address, ip_version
end


-- BunkerWeb local modification: the optional `opts` table ({method, body, headers}) lets the usage metrics POST
-- through the same authentication path as the decision queries.
-- BunkerWeb local modification: lua-resty-http's ssl_client_cert option is dead in BunkerWeb's LuaJIT (it counts the
-- chain with `#`, and the build has no Lua 5.2 compatibility), so the client certificate goes through tls_client.
function M.get_remediation_http_request_tls(link,timeout, user_agent,ssl_verify, ssl_client_cert, ssl_client_priv_key, opts)
  opts = opts or {}
  local httpc = http.new()
  httpc:set_timeout(timeout)
  local headers = {
    ['Connection'] = 'close',
    ['User-Agent'] = user_agent
  }
  for name, value in pairs(opts.headers or {}) do headers[name] = value end
  local res, err = require("crowdsec.tls_client").request(httpc, link, {
    method = opts.method or "GET",
    body = opts.body,
    headers = headers,
  }, ssl_verify, ssl_client_cert, ssl_client_priv_key)
  httpc:close()
  return res, err
end

function M.get_remediation_http_request(link,timeout, api_key_header, api_key, user_agent,ssl_verify, opts)
  opts = opts or {}
  local httpc = http.new()
  httpc:set_timeout(timeout)
  local headers = {
    ['Connection'] = 'close',
    [api_key_header] = api_key,
    ['User-Agent'] = user_agent
  }
  for name, value in pairs(opts.headers or {}) do headers[name] = value end
  local res, err = httpc:request_uri(link, {
    method = opts.method or "GET",
    body = opts.body,
    headers = headers,
    ssl_verify = ssl_verify
  })
  httpc:close()
  return res, err
end

function M.split_on_delimiter(str, delimiter)
  if str == nil then
    return nil
  end

  ngx.log(ngx.DEBUG, "split_on_delimiter: " .. str .. " using delimiter: " .. delimiter)

  local result = {}
  local pattern = "([^" .. delimiter .. "]+)"  -- Create a pattern to match between delimiters

  for word in string.gmatch(str, pattern) do
    table.insert(result, word)  -- Insert the split parts into the result table
  end

  return result  -- Return the split parts as a table
end

--- Convert a labels key, value table to a string.
--- @param t table to convert.
--- @return table ordered table
function M.table_to_string(t)
    local sorted_keys = {}

    -- Collect all keys and sort them
    for key in pairs(t) do
      table.insert(sorted_keys, key)
    end
    table.sort(sorted_keys)

    -- Build an ordered version of the table
    local ret = ""
    for  _, key in pairs(sorted_keys) do
      ret = ret .. key .. "=" .. t[key] .. "&"
      ngx.log(ngx.DEBUG, "label key=value:" .. key .. "=" .. t[key])
    end

    -- Convert ordered table to JSON string
    return ret
end

--- Build the scenario filter query string fragment for the decisions endpoints.
--- Maps to the LAPI `scenarios_containing`/`scenarios_not_containing` filters,
--- which match decisions whose scenario contains (or does not contain) any of
--- the comma-separated values.
--- @param scenarios_containing string: comma-separated substrings ("" or nil to disable)
--- @param scenarios_not_containing string: comma-separated substrings ("" or nil to disable)
--- @return string: query string fragment to append to a decisions URL ("" when no filter is set)
function M.scenario_filters(scenarios_containing, scenarios_not_containing)
  local filters = ""
  if scenarios_containing ~= nil and scenarios_containing ~= "" then
    filters = filters .. "&scenarios_containing=" .. ngx.escape_uri(scenarios_containing)
  end
  if scenarios_not_containing ~= nil and scenarios_not_containing ~= "" then
    filters = filters .. "&scenarios_not_containing=" .. ngx.escape_uri(scenarios_not_containing)
  end
  return filters
end

--- Convert a string to a labels key, value table.
--- @param str string to convert.
--- @return table ordered table
function M.string_to_table(str)
  local t = {}
  if str == nil then
    return {}
  end
  local labels_string = M.split_on_delimiter(str, "&")
  if labels_string == nil then
    return {}
  end
  for _, v in pairs(labels_string) do
    ngx.log(ngx.DEBUG, "dealing with:" .. v)
    local label = M.split_on_delimiter(v, "=")
    if label ~= nil and  #label == 2 then
      t[label[1]] = label[2]
    end
  end
  return t
end

return M
