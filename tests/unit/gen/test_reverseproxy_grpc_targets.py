"""Only a change of literal backend address may leave the rendered route unchanged."""

import pytest

FAMILIES = [
    ("REVERSE_PROXY", "http", "reverse-proxy", "backend", "proxy"),
    ("GRPC", "grpc", "grpc", "grpc_backend", "grpc"),
]


@pytest.mark.parametrize("family,scheme,file,variable,module", FAMILIES)
def test_live_target_uses_fixed_service_and_setting(render_tree, family, scheme, file, variable, module):
    def render(target):
        return render_tree(
            MULTISITE="yes",
            SERVER_NAME="one.test two.test",
            **{
                f"one.test_USE_{family}": "yes",
                f"one.test_{family}_HOST_7": target,
                f"one.test_{family}_URL_7": "/api",
            },
        )

    initial = render(f"{scheme}://first:8000")
    text = initial[f"one.test/server-http/{file}.conf"]
    assert f'set_by_lua_block ${variable}7 {{ return require("reverseproxy/target")("one.test", "{family}_HOST_7") }}' in text
    assert f'if (${variable}7 = "") {{ return 502; }}' in text
    assert f"{module}_pass ${variable}7;" in text
    assert initial == render(f"{scheme}://second:8443")
    assert initial != render(f"{scheme}s://first:8000")
    assert initial != render(f"{scheme}://first:8000/path")
    assert 'location "/api"' not in render("")[f"one.test/server-http/{file}.conf"]


@pytest.mark.parametrize("family,scheme,file,variable,module", FAMILIES)
@pytest.mark.parametrize("expression", ["$1", r"one\two"])
def test_native_target_keeps_nginx_expansion_and_escapes(render_tree, family, scheme, file, variable, module, expression):
    host = f"{scheme}://backend:8080/{expression}"
    text = render_tree(SERVER_NAME="one.test", **{f"USE_{family}": "yes", f"{family}_HOST": host})[f"server-http/{file}.conf"]
    assert f'set ${variable}0 "{host}";' in text
    assert f"{module}_pass ${variable}0;" in text
    assert "set_by_lua_block" not in text


def test_inherited_numbered_target_is_distinct_from_a_missing_override(render_tree):
    tree = render_tree(
        MULTISITE="yes",
        SERVER_NAME="one.test two.test",
        USE_REVERSE_PROXY="yes",
        REVERSE_PROXY_HOST_7="http://global.test",
        REVERSE_PROXY_URL_7="/shared",
        **{"two.test_REVERSE_PROXY_HOST_7": "http://local.test"},
    )
    assert '("global", "REVERSE_PROXY_HOST_7")' in tree["one.test/server-http/reverse-proxy.conf"]
    assert '("two.test", "REVERSE_PROXY_HOST_7")' in tree["two.test/server-http/reverse-proxy.conf"]


def test_service_named_global_does_not_share_the_lua_global_scope(render_tree):
    tree = render_tree(
        MULTISITE="yes",
        SERVER_NAME="global other.test",
        USE_GRPC="yes",
        GRPC_HOST="grpc://shared",
        **{"global_GRPC_HOST": "grpc://local"},
    )
    assert 'set $grpc_backend0 "grpc://local";' in tree["global/server-http/grpc.conf"]
