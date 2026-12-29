"""The real ``bunkerweb/segment_path.lua``: the request path as an application that keeps ``%2F`` sees it."""

import pytest
from _lua_state_helpers import LUA, ROOT, run_plugin, to_lua  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

MODULE = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "segment_path.lua"


def segment(request_uri, uri):
    """``request_uri`` as sent, ``uri`` as NGINX normalises it; ``None`` when the two readings agree."""
    body = f"emit({{ path = PLUGIN({{ request_uri = {to_lua(request_uri)}, uri = {to_lua(uri)} }}) }})"
    return run_plugin(MODULE, body).get("path")


@pytest.mark.parametrize(
    ("request_uri", "uri", "expected"),
    [
        pytest.param("/users/sign_in", "/users/sign_in", None, id="no-escape"),
        pytest.param("/users/sign_in.x%2Fy", "/users/sign_in.x/y", "/users/sign_in.x%2Fy", id="upper-case"),
        pytest.param("/users/sign_in.x%2fy", "/users/sign_in.x/y", "/users/sign_in.x%2Fy", id="lower-case"),
        pytest.param("/a%252Fb", "/a%2Fb", None, id="double-encoded"),
        pytest.param("/a%252Fb%2Fc", "/a%2Fb/c", "/a%2Fb%2Fc", id="double-and-single"),
        pytest.param("/users/%73ign_in.x%2Fy", "/users/sign_in.x/y", "/users/sign_in.x%2Fy", id="other-escapes-decoded"),
        pytest.param("/a%3F%23%20%2Fb", "/a?# /b", "/a?# %2Fb", id="decoded-delimiters-stay-in-path"),
        pytest.param("/x/../users/sign_in.x%2Fy", "/users/sign_in.x/y", "/users/sign_in.x%2Fy", id="dot-segment-before"),
        pytest.param("/users/sign_in.x%2Fy/../z", "/users/sign_in.x/z", "/users/z", id="dot-segment-after"),
        pytest.param("/users/sign_in.x%2Fy/%2E%2E", "/users/sign_in.x/", "/users/", id="encoded-dot-segment-last"),
        pytest.param("/a%2Fb/./c", "/a/b/c", "/a%2Fb/c", id="single-dot"),
        pytest.param("/a%2Fb/.", "/a/b/", "/a%2Fb/", id="single-dot-last"),
        pytest.param("//users///sign_in.x%2Fy//", "/users/sign_in.x/y/", "/users/sign_in.x%2Fy/", id="double-slashes"),
        pytest.param("/a%2Fb/...", "/a/b/...", "/a%2Fb/...", id="three-dots-is-a-name"),
        # NGINX sees four segments, the application two: it clamps at the root where NGINX still has a parent
        pytest.param("/a%2Fb/c%2Fd/../../../users/sign_in", "/a/users/sign_in", "/users/sign_in", id="climbs-above-root"),
        pytest.param("/%2F", "/", "/%2F", id="only-an-encoded-slash"),
        pytest.param("/a%2F/../b", "/b", None, id="encoded-slash-resolved-away"),
        pytest.param("/a%2Fb/../users", "/a/users", "/users", id="differs-without-any-encoded-slash-left"),
        pytest.param("/search?next=%2Fhome", "/search", None, id="query-only"),
        pytest.param("/a%2Fb?x=/../%2F", "/a/b", "/a%2Fb", id="query-dropped"),
        pytest.param("/a%2Fb#/../c", "/a/b", "/a%2Fb", id="fragment-dropped"),
        pytest.param("/a#%2F", "/a", None, id="fragment-only"),
        pytest.param("/a%2F%", "/a/", "/a%2F%", id="truncated-escape"),
        pytest.param("/a%2F%4", "/a/", "/a%2F%4", id="half-escape"),
        pytest.param("/a%2", "/a", None, id="truncated-slash"),
        pytest.param("http://example.com/a%2Fb?q=1", "/a/b", "/a%2Fb", id="absolute-target"),
        pytest.param("https://u@example.com:8443/a%2Fb", "/a/b", "/a%2Fb", id="absolute-target-authority"),
        pytest.param("http://example.com?x=%2F", "/", None, id="absolute-target-without-path"),
        pytest.param("example.com%2F:443", "", None, id="not-a-path"),
        pytest.param("", "/", None, id="empty"),
        pytest.param(None, None, None, id="missing"),
    ],
)
def test_segment_path(request_uri, uri, expected):
    assert segment(request_uri, uri) == expected


@pytest.mark.parametrize(("request_uri", "expected"), [("/a%2Fb", "/a%2Fb"), ("/a", None)])
def test_computed_once_per_request(request_uri, expected):
    out = run_plugin(
        MODULE,
        f"""
local bw = {{ request_uri = "{request_uri}", uri = "/a/b" }}
local first = PLUGIN(bw)
bw.request_uri = "/other%2Fpath"
emit({{ first = first, second = PLUGIN(bw) }})
""",
    )
    assert (out.get("first"), out.get("second")) == (expected, expected)
