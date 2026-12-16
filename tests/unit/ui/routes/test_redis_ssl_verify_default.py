"""The Web UI verified the Redis TLS certificate when ``REDIS_SSL_VERIFY`` was left at its default (``no``).

The UI reads only the non-default settings, so a ``REDIS_SSL_VERIFY`` left at or set to ``no`` is absent from its config. The fallback
for the absent key has to equal the plugin default (``no``, like the WAF), or an operator cannot turn verification off and a Redis or
Sentinel signed by a private CA is unreachable, which drops the UI to file sessions.
"""

import pytest


@pytest.fixture
def redis_calls(h, monkeypatch):
    calls = []
    monkeypatch.setattr(h.utils, "get_common_redis_client", lambda **kwargs: calls.append(kwargs) or "client")
    return calls


def _use_config(h, **settings):
    h.config.get_config.side_effect = lambda **_: {"USE_REDIS": "yes", "REDIS_HOST": "redis", "REDIS_SSL": "yes", **settings}


def test_an_absent_redis_ssl_verify_does_not_verify(h, redis_calls):
    _use_config(h)

    h.utils.get_redis_client()

    assert redis_calls[0]["redis_ssl_verify"] is False


def test_an_explicit_yes_verifies(h, redis_calls):
    _use_config(h, REDIS_SSL_VERIFY="yes")

    h.utils.get_redis_client()

    assert redis_calls[0]["redis_ssl_verify"] is True


def test_an_explicit_no_does_not_verify(h, redis_calls):
    _use_config(h, REDIS_SSL_VERIFY="no")

    h.utils.get_redis_client()

    assert redis_calls[0]["redis_ssl_verify"] is False
