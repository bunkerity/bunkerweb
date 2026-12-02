"""A custom config given through the environment for a service named by a bare IPv6 address is read (dev 07904aeb7, second half).

`save_config.CUSTOM_CONF_RX` is `build_env_style_key_rx(with_service_prefix=True)`. The service group takes a colon only inside a bare lowercase IPv6
prefix, as `env_file.KEY_RX` does for the same key, so the env-file reader and the saver agree on which keys exist.
"""

from time import perf_counter

import pytest

from custom_configs_validation import build_docker_label_key_rx, build_env_style_key_rx

RX = build_env_style_key_rx(with_service_prefix=True)


@pytest.mark.parametrize(
    "key, service, kind, name",
    [
        ("2001:db8::1_CUSTOM_CONF_SERVER_HTTP_x", "2001:db8::1", "SERVER_HTTP", "x"),
        ("::1_CUSTOM_CONF_HTTP_x", "::1", "HTTP", "x"),
        ("fe80::_CUSTOM_CONF_MODSEC_rule", "fe80::", "MODSEC", "rule"),
        ("1:2:3:4:5:6:7:8_CUSTOM_CONF_STREAM_s", "1:2:3:4:5:6:7:8", "STREAM", "s"),
        ("www.example.com_CUSTOM_CONF_SERVER_HTTP_x", "www.example.com", "SERVER_HTTP", "x"),
        ("CUSTOM_CONF_HTTP_x", "", "HTTP", "x"),
        ("_CUSTOM_CONF_HTTP_x", "", "HTTP", "x"),
    ],
)
def test_accepted_names_keep_their_service(key, service, kind, name):
    match = RX.match(key)
    assert match is not None
    assert (match.group("service"), match.group("type"), match.group("name")) == (service, kind, name)


@pytest.mark.parametrize(
    "key",
    [
        "example.com:80_CUSTOM_CONF_HTTP_x",
        "[::1]_CUSTOM_CONF_HTTP_x",
        "2001:DB8::1_CUSTOM_CONF_HTTP_x",
        "1:2_CUSTOM_CONF_HTTP_x",
        "1:2:3:4:5:6:7:8:9_CUSTOM_CONF_HTTP_x",
        "2001:db8::g_CUSTOM_CONF_HTTP_x",
        "2001:db8::1_CUSTOM_CONF_HTTP_x\n",
        "a b_CUSTOM_CONF_HTTP_x",
    ],
)
def test_refused_names_stay_refused(key):
    assert RX.match(key) is None


def test_the_ui_builder_and_the_docker_label_parser_are_not_widened():
    ui = build_env_style_key_rx(with_service_prefix=False)
    assert ui.match("CUSTOM_CONF_HTTP_x") is not None
    assert ui.match("2001:db8::1_CUSTOM_CONF_HTTP_x") is None
    assert ui.match("www.example.com_CUSTOM_CONF_HTTP_x") is None
    label = build_docker_label_key_rx()
    assert label.match("bunkerweb.CUSTOM_CONF_SERVER_HTTP_x") is not None
    assert label.match("bunkerweb.2001:db8::1_CUSTOM_CONF_SERVER_HTTP_x") is None


def _best(rx, key):
    best = float("inf")
    for _ in range(3):
        start = perf_counter()
        assert rx.match(key) is None
        best = min(best, perf_counter() - start)
    return best


@pytest.mark.parametrize(
    "build",
    [lambda n: "a" * n, lambda n: "1:" * n, lambda n: "2001:db8::" + "1:" * n, lambda n: "a-" * n + "_CUSTOM_CONF_", lambda n: "0:" * 7 + "a" * n + "_" * n],
    ids=["letters", "colons", "ipv6_then_colons", "dashes_then_prefix", "ipv6_then_noise"],
)
def test_a_hostile_name_is_matched_in_linear_time(build):
    """Doubling the length must not square the time: a nested quantifier would show a ratio near 4 or worse."""
    small, large = _best(RX, build(100_000)), _best(RX, build(200_000))
    assert large / max(small, 1e-6) < 3.2, f"{small:.5f}s -> {large:.5f}s"
