"""The Lua a server block runs is one shared file per phase, loaded once by `init_by_lua`.

An inline copy per service costs memory in every worker. A `*_by_lua_file` is read when a worker
first runs the phase, so a push that replaces /etc/nginx changes (or removes) the code of a running
configuration. So the master loads every file and a server block holds only the call. The files are
templates of the `bw-lua` context, so they are rendered into the tree and reach an instance with the
configuration that loads them: the list in `init_by_lua` must name every file a block calls.
"""

import re
from pathlib import Path

import pytest

from phase_lua import LOAD

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
CORE = ROOT / "src" / "common" / "core"
LUA_BLOCK = re.compile(r"^[ \t]*(\w+_by_lua)_block", re.M)

SERVICES = {
    "MULTISITE": "yes",
    "SERVER_NAME": "a.example.com s.example.com",
    "a.example.com_USE_ANTIBOT": "javascript",
    "a.example.com_USE_MTLS": "yes",
    "a.example.com_USE_SECURITYTXT": "yes",
    "a.example.com_SECURITYTXT_CONTACT": "mailto:security@example.com",
    "a.example.com_ERRORS": "404=/404.html",
    "s.example.com_SERVER_TYPE": "stream",
}


def test_a_service_block_holds_no_lua_of_its_own(render_tree):
    tree = render_tree(**SERVICES)
    inline = sorted(
        (path, directive)
        for path, text in tree.items()
        if path.startswith(("a.example.com/", "s.example.com/"))
        for directive in LUA_BLOCK.findall(LOAD.sub("", text))
    )
    # the ClientHello hook stays inline: its arguments exist only at render time
    # every server directory gets the HTTP files, a stream service included
    assert inline == [(f"{name}/ssl-certificate-lua.conf", "ssl_client_hello_by_lua") for name in ("a.example.com", "s.example.com")]


def test_no_server_block_reads_lua_from_disk_at_request_time(render_tree):
    tree = render_tree(**SERVICES)
    assert sorted(path for path, text in tree.items() if re.search(r"_by_lua_file\s", text)) == []


def test_every_loaded_file_is_in_the_tree_it_is_loaded_from(render_tree):
    tree = render_tree(**SERVICES)
    loaded = {match[3] for text in tree.values() for match in LOAD.findall(text)}
    assert len(loaded) >= 13, sorted(loaded)
    for name in loaded:
        path = f"bw-lua/{name}.lua"
        source = [*CONFS.glob(path), *CORE.glob(f"*/confs/{path}")]
        assert len(source) == 1, (path, source)
        # copied as written: a Jinja marker in Lua (`{#t}`, `{{`) would eat code
        assert tree[path] == source[0].read_text(encoding="utf-8"), path


@pytest.mark.parametrize("subsystem, init", [("http", "init-lua.conf"), ("stream", "init-stream-lua.conf")])
def test_init_loads_every_file_its_server_blocks_call(subsystem, init):
    templates = [*CONFS.glob(f"server-{subsystem}/*.conf"), *CORE.glob(f"*/confs/server-{subsystem}/*.conf")]
    called = {match[3] for template in templates for match in LOAD.findall(template.read_text(encoding="utf-8"))}
    loaded = re.search(r"for _, name in ipairs\(\{(.*?)\}\) do\s+phases\[name\] = assert\(loadfile\(", (CONFS / init).read_text(encoding="utf-8"), re.S)
    assert called and loaded, f"{init}: no start-time load"
    assert set(re.findall(r'"([\w-]+)"', loaded[1])) == called
