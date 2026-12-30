local class = require "middleclass"
local plugin = require "bunkerweb.plugin"

local reverseproxy = class("reverseproxy", plugin)

-- trusted-cert materializes these inputs as files loaded by NGINX.
reverseproxy.hot_apply = {
	reload = {
		REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_PRIORITY = true,
		REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE = true,
		REVERSE_PROXY_SSL_TRUSTED_CERTIFICATE_DATA = true,
		REVERSE_PROXY_SSL_CLIENT_CERT_PRIORITY = true,
		REVERSE_PROXY_SSL_CLIENT_CERT = true,
		REVERSE_PROXY_SSL_CLIENT_CERT_DATA = true,
		REVERSE_PROXY_SSL_CLIENT_KEY = true,
		REVERSE_PROXY_SSL_CLIENT_KEY_DATA = true,
		REVERSE_PROXY_SSL_CRL = true,
		REVERSE_PROXY_SSL_CRL_DATA = true,
	},
}

return reverseproxy
