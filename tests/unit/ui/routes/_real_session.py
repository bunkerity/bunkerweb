"""The UI's real server-side session interfaces for route tests.

The routes harness runs on Flask's cookie session, which differs from flask-session where it matters here (no
store id, ``clear()`` drops ``_permanent``, no store to revoke from). These builders put the interface ``main.py``
builds in its place: the cachelib one, and the resilient Redis one both healthy and with Redis down (the local
fallback store), each with the per-request cookie mixin applied the way ``main.py`` does.
"""

from datetime import timedelta
from unittest.mock import MagicMock

from cachelib import SimpleCache
from flask_session.cachelib import CacheLibSessionInterface
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from app.models.resilient_session import ResilientRedisSessionInterface
from app.models.session_cookie import DIRECT_COOKIE_NAME, use_per_request_cookie

BACKENDS = ("cachelib", "redis", "redis-down")
LIFETIME = timedelta(hours=12)


class ScriptedRedis(Redis):
    """A dict-backed ``redis.Redis``; ``down`` makes every command raise a connection error."""

    def __init__(self):
        super().__init__()
        self.store = {}
        self.down = False

    def _gate(self):
        if self.down:
            raise RedisConnectionError("down")

    def get(self, name):
        self._gate()
        return self.store.get(name)

    def set(self, name, value, ex=None, **kwargs):
        self._gate()
        self.store[name] = value
        return True

    def delete(self, *names):
        self._gate()
        for name in names:
            self.store.pop(name, None)
        return len(names)


def install_real_session_interface(app, monkeypatch, backend):
    """Replace ``app``'s session interface with the real one for ``backend`` and return it."""
    monkeypatch.setitem(app.config, "PERMANENT_SESSION_LIFETIME", LIFETIME)
    monkeypatch.setitem(app.config, "SESSION_REFRESH_EACH_REQUEST", True)
    if backend == "cachelib":
        interface = CacheLibSessionInterface(app, client=SimpleCache(), key_prefix="t:", permanent=True, sid_length=64)
    else:
        redis = ScriptedRedis()
        redis.down = backend == "redis-down"
        interface = ResilientRedisSessionInterface(
            app, client=redis, fallback=SimpleCache(), logger=MagicMock(), key_prefix="t:", permanent=True, sid_length=64
        )
    use_per_request_cookie(interface)
    monkeypatch.setattr(app, "session_interface", interface)
    return interface


def stored_session(interface, sid):
    """What the store still holds for a session id (``None`` once it is gone), read the way ``open_session`` reads it."""
    return interface._retrieve_session_data(interface._get_store_id(sid))


def cookie_sid(client):
    """The session id the client's cookie jar currently sends."""
    cookie = client.get_cookie(DIRECT_COOKIE_NAME)
    return cookie.value if cookie else None
