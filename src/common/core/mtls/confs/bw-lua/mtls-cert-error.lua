-- Client certificate error page of every mTLS service (server-http/mtls.conf).
ngx.status = ngx.HTTP_BAD_REQUEST
require("errors.errors"):new():render_template("400")
