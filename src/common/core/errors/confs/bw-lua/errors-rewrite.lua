-- Custom error page locations of every service (server-http/errors.conf).
if ngx.req.get_method() ~= "HEAD" then
	ngx.req.set_method(ngx.HTTP_GET)
end
