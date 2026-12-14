"""The API rate limiter honours `REDIS_SSL_VERIFY` on every Redis backend, Sentinel's own connections included.

1.7 turns verification off with `ssl_cert_reqs=None` (redis-py maps it to CERT_NONE). The standalone and
cluster branches already did; the Sentinel client opens its connections to the sentinels from
`sentinel_kwargs`, which never carried it, so those kept verifying and failed against a sentinel
serving its own certificate.
"""

from os import environ

import pytest

pytest.importorskip("slowapi")
pytest.importorskip("httpx")

from limits.storage import storage_from_string  # noqa: E402

from test_rate_limit_once import _load_rate_limit  # noqa: E402

BACKENDS = {
    "standalone": {"REDIS_HOST": "redis.example.com"},
    "sentinel": {"REDIS_SENTINEL_HOSTS": "sentinel.example.com", "REDIS_SENTINEL_MASTER": "master"},
    "cluster": {"REDIS_CLUSTER_NODES": "redis.example.com redis2.example.com"},
}


@pytest.fixture
def rate_limit(monkeypatch):
    for name in list(environ):
        if name == "USE_REDIS" or name.startswith("REDIS_"):
            monkeypatch.delenv(name)
    return _load_rate_limit(monkeypatch)


def _verifies(kwargs):
    """redis-py verifies unless `ssl_cert_reqs` is explicitly None (or the string 'none')."""
    return "ssl_cert_reqs" not in kwargs or kwargs["ssl_cert_reqs"] not in (None, "none")


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("verify", ["no", "NO"])
def test_verify_no_reaches_every_connection(rate_limit, backend, verify):
    uri, options = rate_limit._build_storage({"USE_REDIS": "yes", "REDIS_SSL": "yes", "REDIS_SSL_VERIFY": verify, **BACKENDS[backend]})
    assert not _verifies(options)
    if backend == "cluster":
        return  # RedisCluster connects eagerly; the other two construct lazily.

    storage = storage_from_string(uri, **options)
    pools = [storage.storage.connection_pool]
    if backend == "sentinel":
        assert not _verifies(options["sentinel_kwargs"])
        pools.extend(client.connection_pool for client in storage.sentinel.sentinels)
    try:
        for pool in pools:
            assert not _verifies(pool.connection_kwargs)
    finally:
        for pool in pools:
            pool.disconnect()


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("verify", ["yes", None, ""])
def test_verification_stays_on_by_default(rate_limit, backend, verify):
    cfg = {"USE_REDIS": "yes", "REDIS_SSL": "yes", **BACKENDS[backend]}
    if verify is not None:
        cfg["REDIS_SSL_VERIFY"] = verify
    _, options = rate_limit._build_storage(cfg)
    assert _verifies(options)
    assert _verifies(options.get("sentinel_kwargs", {}))


@pytest.mark.parametrize("backend", BACKENDS)
def test_plain_redis_carries_no_tls_option(rate_limit, backend):
    _, options = rate_limit._build_storage({"USE_REDIS": "yes", "REDIS_SSL": "no", "REDIS_SSL_VERIFY": "no", **BACKENDS[backend]})
    assert "ssl_cert_reqs" not in options
    assert "ssl_cert_reqs" not in options.get("sentinel_kwargs", {})
