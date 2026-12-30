local class = require "middleclass"
local plugin = require "bunkerweb.plugin"

local grpc = class("grpc", plugin)

-- trusted-cert materializes these inputs as files loaded by NGINX.
grpc.hot_apply = {
	reload = {
		GRPC_SSL_TRUSTED_CERTIFICATE_PRIORITY = true,
		GRPC_SSL_TRUSTED_CERTIFICATE = true,
		GRPC_SSL_TRUSTED_CERTIFICATE_DATA = true,
		GRPC_SSL_CRL = true,
		GRPC_SSL_CRL_DATA = true,
		GRPC_SSL_CLIENT_CERT_PRIORITY = true,
		GRPC_SSL_CLIENT_CERT = true,
		GRPC_SSL_CLIENT_CERT_DATA = true,
		GRPC_SSL_CLIENT_KEY = true,
		GRPC_SSL_CLIENT_KEY_DATA = true,
	},
}

return grpc
