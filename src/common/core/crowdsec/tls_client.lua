-- HTTPS connections to the CrowdSec Local API that present a TLS client certificate.
--
-- lua-resty-http can do this itself (connect options ssl_client_cert and ssl_client_priv_key), but it counts the
-- certificate chain with `#chain`, which needs a LuaJIT built with Lua 5.2 compatibility to honour the chain's
-- __len. BunkerWeb's LuaJIT is not, `#chain` is always 0 and every such connection fails with "no cert in
-- ssl_client_cert". So the TCP connection and the handshake are done here, with the cosocket API resty.http wraps.

local tls_client = {}

-- Connect `httpc` (a resty.http object) to options.host:options.port and complete a TLS handshake that presents
-- `cert` and `key`, the cdata ngx.ssl.parse_pem_cert and parse_pem_priv_key return.
-- options: host, port, ssl_verify (checks the server certificate and name), ssl_server_name (defaults to host).
-- Returns true, or nil and an error.
function tls_client.connect(httpc, options, cert, key)
	local ok, err = httpc:connect({ scheme = "http", host = options.host, port = options.port })
	if not ok then
		return nil, err
	end
	local sock = httpc.sock
	if type(sock.setclientcert) ~= "function" then
		httpc:close()
		return nil, "cannot use an SSL client certificate without mTLS support"
	end
	ok, err = sock:setclientcert(cert, key)
	if not ok then
		httpc:close()
		return nil, "could not set the client certificate: " .. tostring(err)
	end
	local session
	session, err = sock:sslhandshake(nil, options.ssl_server_name or options.host, options.ssl_verify ~= false)
	if not session then
		httpc:close()
		return nil, err
	end
	-- what resty.http itself records after its own handshake
	httpc.ssl = true
	return true
end

-- Send a request to `link` over a client-certificate connection, like resty.http's request_uri.
-- `opts` is the request table of httpc:request without path and query: method, headers and body.
-- Returns the response with its body read, or nil and an error.
function tls_client.request(httpc, link, opts, ssl_verify, cert, key)
	local parsed = httpc:parse_uri(link, false)
	if not parsed then
		return nil, "invalid URL"
	end
	local scheme, host, port, path, query = parsed[1], parsed[2], parsed[3], parsed[4], parsed[5]
	if scheme ~= "https" then
		return nil, "TLS client authentication needs an https URL"
	end
	local ok, err = tls_client.connect(httpc, { host = host, port = port, ssl_verify = ssl_verify }, cert, key)
	if not ok then
		return nil, err
	end
	local res
	res, err = httpc:request({
		method = opts.method or "GET",
		path = path,
		query = query,
		headers = opts.headers,
		body = opts.body,
	})
	if not res then
		httpc:close()
		return nil, err
	end
	local body
	body, err = res:read_body()
	if not body then
		httpc:close()
		return nil, err
	end
	res.body = body
	return res
end

-- GET `link` over a client-certificate connection.
function tls_client.get(httpc, link, headers, ssl_verify, cert, key)
	return tls_client.request(httpc, link, { method = "GET", headers = headers }, ssl_verify, cert, key)
end

return tls_client
