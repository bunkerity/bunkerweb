"""Dev 16cf0c4ea on 1.7: a request without a Host header no longer raises a KeyError in `ReverseProxied`.

An HTTP/1.0 request may carry no Host header, so the WSGI environ has no `HTTP_HOST` and the middleware's
`environ['HTTP_HOST']` was an internal server error. The server name stands in for it.
"""

from app.models.reverse_proxied import ReverseProxied

BASE = {
    "REMOTE_ADDR": "10.0.0.1",
    "wsgi.url_scheme": "http",
    "HTTP_HOST": "ui:7000",
    "SERVER_NAME": "ui",
    "SERVER_PORT": "7000",
    "SCRIPT_NAME": "",
    "PATH_INFO": "/",
}


def _run(environ, **kwargs):
    seen = {}

    def inner(env, start_response):
        seen.update(env)
        return [b""]

    ReverseProxied(inner, **kwargs)(environ, lambda *a: None)
    return seen


def test_a_request_without_a_host_header_falls_back_to_the_server_name():
    seen = _run({key: value for key, value in BASE.items() if key != "HTTP_HOST"}, x_for=1)

    assert seen["ABSOLUTE_URI"] == "http://ui/" and seen["SESSION_COOKIE_DOMAIN"] == "ui"


def test_a_request_with_a_host_header_still_uses_it():
    seen = _run(dict(BASE), x_for=1)

    assert seen["ABSOLUTE_URI"] == "http://ui:7000/" and seen["SESSION_COOKIE_DOMAIN"] == "ui:7000"
