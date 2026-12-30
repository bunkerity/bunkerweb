-- Jobs replace a certificate and its key one file after the other, and init() can read them in between. A key that
-- is not the certificate's own fails every handshake, so the certificate plugins refuse such a pair.
local pkey = require "resty.openssl.pkey"
local x509 = require "resty.openssl.x509"

-- False only when OpenSSL reads both and says they differ. ngx.ssl has already accepted each file on its own.
return function(cert_pem, key_pem)
	local cert = x509.new(cert_pem)
	local key = cert and pkey.new(key_pem)
	return not key or cert:check_private_key(key) == true
end
