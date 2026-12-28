"""F-LE-3 part B: the ssl_certificate phase runner reaches the default server too.

An SNI that matches no server block lands on the default server, which had only the internal
`/var/lib/bunkerweb/default-server-cert.pem` to show it. A wildcard certificate the operator
configured for `*.example.com` therefore never reached `sub.example.com` unless that exact name was
also a configured `SERVER_NAME` -- the smaller half of what the row exists to fix. The runner that
resolves it lived inline in `server-http/ssl-certificate-lua.conf`; it now lives in
`bw-lua/ssl-certificate.lua`: every service block calls it from `ssl_certificate_by_lua_block` and the
default server includes it in its own block.

What is asserted is the intent, not the current text:

  * both server blocks and the default server run the phase, so the two cannot drift apart again;
  * the static `ssl_certificate` stays on the default server -- when no plugin resolves anything
    the runner returns without calling `set_cert` and NGINX falls back to it. Removing it as
    "superseded" would leave the default server with no certificate at all;
  * the body carries no Jinja and exactly one flag, its chunk argument, which only the default
    server passes. The default server later gained its own `ssl_certificate_default` phase, and
    NGINX accepts a single `ssl_certificate_by_lua` per server, so the extra phase had to live in
    this shared body. That is the drift risk this file exists to prevent.

The byte-identity of the extraction itself was proven separately, by rendering both templates
across 13824 variable combinations before and after and diffing: 0 differences on
`server-http/ssl-certificate-lua.conf`. See `.cache/results-2026-08-20/lane-b-certificates.md`.
"""

import re
import subprocess
from pathlib import Path
from shutil import which

import pytest
from importlib import import_module
from phase_lua import inline_lua  # type: ignore  (tests/unit is on the path)

from Templator import Templator  # type: ignore  (src/common/gen is on the path, see conftest.py)
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
RUNNER = CONFS / "bw-lua" / "ssl-certificate.lua"

DEFAULTS = {
    "SSL_PROTOCOLS": "TLSv1.2 TLSv1.3",
    "SSL_SESSION_CACHE_SIZE": "10m",
    "SSL_CIPHERS_CUSTOM": "",
    "SSL_CIPHERS_LEVEL": "modern",
    "SSL_ECDH_CURVE": "X25519",
    "HTTP2": "yes",
    "HTTP3": "no",
    "HTTP3_ALT_SVC_PORT": "443",
    "USE_PROXY_PROTOCOL": "no",
    # The TLS drop hook of the client hello block (lane X1C) reads these.
    "SERVER_NAME": "app1.example.com",
    "USE_REAL_IP": "no",
    "REAL_IP_HEADER": "X-Forwarded-For",
    "REAL_IP_FROM": "",
    "USE_IPV6": "no",
    "MULTISITE": "yes",
    "DISABLE_DEFAULT_SERVER": "no",
    "IS_LOADING": "no",
    "LISTEN_HTTP": "yes",
    "DENY_HTTP_STATUS": "444",
    "all": {"HTTP_PORT": "8080", "HTTPS_PORT": "8443"},
    "resolve_ssl_ecdh_curve": lambda value: value,
    # The SAME callable Templator injects (`gen/Templator.py:487`), not a stub: `default-server-http.conf`
    # reads the reserved id and the curated plugin subset out of `utils/default_server.py` through it,
    # and a lookalike that returned a hand-typed list would render an allowlist this file invented.
    "import": import_module,
    # Same rule, second callable: `default-server-http.conf` includes the ui plugin's fragment,
    # which asks `has_variable(all, "USE_UI", "yes")` whether the bootstrap UI belongs in the
    # default server.
    "has_variable": Templator.has_variable,
}


def render(template: str, **overrides) -> str:
    env = Environment(  # same knobs as Templator._load_jinja_env
        loader=FileSystemLoader(str(CONFS)),
        lstrip_blocks=True,
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    return inline_lua(env.get_template(template).render({**DEFAULTS, **overrides}))


CALLERS = ("server-http/ssl-certificate-lua.conf", "default-server-http.conf")


@pytest.mark.parametrize("template", CALLERS)
def test_the_phase_runner_is_rendered(template):
    """Both callers, one rule. A caller that stops running the phase serves whatever static
    certificate it happens to have, for every name, with no error anywhere."""
    got = render(template)
    assert "ssl_certificate_by_lua_block {" in got
    # Not just the opening directive: the include has to bring the body with it. The runner became
    # a function of the phase name when the default server gained `ssl_certificate_default`, so the
    # phase is named at the invocation and the call site is generic.
    assert "call_plugin(plugin_obj, phase)" in got
    assert 'run_certificate_phase("ssl_certificate")' in got
    assert "set_priv_key(ret.status[2])" in got


@pytest.mark.parametrize("template", CALLERS)
def test_the_runner_is_included_once_not_twice(template):
    assert render(template).count("ssl_certificate_by_lua_block {") == 1


@pytest.mark.parametrize("template", CALLERS)
def test_the_static_certificate_stays_as_the_fallback(template):
    """The runner returns without calling `set_cert` when no plugin resolves anything, so NGINX
    falls back to these. They are not superseded by the hook."""
    got = render(template)
    assert "ssl_certificate /var/lib/bunkerweb/default-server-cert.pem;" in got
    assert "ssl_certificate_key /var/lib/bunkerweb/default-server-cert.key;" in got


def test_the_default_server_still_runs_the_client_hello_phase():
    """`DISABLE_DEFAULT_SERVER_STRICT_SNI` closes an unknown SNI in `ssl_client_hello_default`,
    a phase earlier than the certificate hook. Losing it would let the new hook serve a name the
    operator asked to refuse."""
    got = render("default-server-http.conf")
    assert "ssl_client_hello_by_lua_block {" in got
    assert 'call_plugin(plugin_obj, "ssl_client_hello_default")' in got


@pytest.mark.skipif(which("lua") is None and which("luajit") is None, reason="no stand-alone lua/luajit on PATH")
@pytest.mark.parametrize("template", CALLERS)
def test_the_runner_block_is_valid_lua(tmp_path, template):
    """The default server wraps the file in a function it calls with `true`: nothing else in the tree
    would catch a syntax error there until an instance failed to start."""
    body = re.search(r"^[ \t]*ssl_certificate_by_lua_block \{\n(.*?)\n\t?\}$", render(template), re.S | re.M)
    assert body
    script = tmp_path / "block.lua"
    script.write_text(body.group(1), encoding="utf-8")
    lua = which("lua") or which("luajit")
    result = subprocess.run([lua, "-e", f"local ok, err = loadfile('{script}'); if not ok then error(err) end"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_runner_carries_one_flag_and_no_jinja():
    """A file two server blocks share cannot mean two things at render time."""
    source = RUNNER.read_text(encoding="utf-8")
    assert not re.search(r"\{\{|\{%|\{#", source)
    assert source.count("local with_default_certificate = ...\n") == 1


def test_only_the_default_server_passes_the_flag():
    """The flag is the whole of what keeps `ssl_certificate_default` out of a service block. A second
    template passing it would hand a real service the default server's certificate as a fallback --
    the implementation trap the conception names."""
    includers = sorted(
        path.relative_to(ROOT).as_posix()
        for pattern in ("*.conf", "*.lua")
        for path in (ROOT / "src").rglob(pattern)
        if '{% include "bw-lua/ssl-certificate.lua" %}' in path.read_text(encoding="utf-8", errors="ignore")
    )
    assert includers == ["src/common/confs/default-server-http.conf"], includers
    block = (CONFS / "default-server-http.conf").read_text(encoding="utf-8")
    assert re.search(r'return \(function\(\.\.\.\)\n\{% include "bw-lua/ssl-certificate\.lua" %\}\n\s*end\)\(true\)', block)
