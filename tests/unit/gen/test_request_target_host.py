"""The request target and the Host header must name the same host, and an error page runs nothing custom.

``http.conf`` empties the default ``X-Forwarded-Host`` on a disagreement and ``server.conf`` answers it
with 400 before any custom or plugin config. ``error_page`` brings a refused request back through the
server directives (bare path, code 400), so both server templates stop there once it carries a status.

The maps are evaluated with nginx's rules (regular expressions in order, then ``default``) by Python's
``re``, which reads these PCRE patterns once ``\\z`` is spelled ``\\Z``. The live specs exercise nginx.
"""

import re

import pytest

SERVER = "www.example.com"
SINGLE = {"MULTISITE": "no", "SERVER_NAME": SERVER}
MULTI = {"MULTISITE": "yes", "SERVER_NAME": SERVER}
MODES = pytest.mark.parametrize("mode,prefix", [(SINGLE, ""), (MULTI, f"{SERVER}/")], ids=["single", "multisite"])

PROXIES = {
    "reverseproxy": ("REVERSE_PROXY", "proxy_set_header", "http://backend:8080", "server-http/reverse-proxy.conf"),
    "grpc": ("GRPC", "grpc_set_header", "grpc://backend:50051", "server-http/grpc.conf"),
}

# (what $host holds, what the client sent as Host)
AGREE = [
    ("app.example", "app.example"),
    ("app.example", "APP.Example"),
    ("app.example", "app.example."),
    ("app.example", "app.example:8443"),
    ("app.example", "App.example.:443"),
    ("app.example", "app.example:"),
    ("[::1]", "[::1]"),
    ("[::1]", "[::1]:443"),
    ("[fe80::a]", "[FE80::A]:"),
    ("192.0.2.1", "192.0.2.1:80"),
    ("app.example", ""),
    ("_", ""),
]
DISAGREE = [
    ("app.example", "other.example"),
    ("app.example", "app.example.org"),
    ("app.example.org", "app.example"),
    ("app.example", "xapp.example"),
    ("app.example", "appxexample"),
    ("app.example", "app.example.."),
    ("app.example", "app.example:80a"),
    ("app.example", "app.example:80:80"),
    ("app.example", "app.example/"),
    ("app.example", "app.example\n"),
    ("[::1]", "::1"),
    ("[::1]", "[::2]"),
    # a separator inside either value is never read as agreement
    ("app.example", "app.example|"),
    ("app.example", "other|app.example"),
    ("app.example", "|"),
    ("app.example|app.example", ""),
    ("a|b", "a|b"),
]


def evaluate(http_conf, target, **variables):
    """The value nginx gives ``$target`` for a request carrying ``variables``."""
    block = re.search(rf"^map\s+(\"[^\"]*\"|\S+)\s+\${target}\s*\{{(.*?)^\}}", http_conf, re.M | re.S)
    assert block, f"http.conf declares no map for ${target}"

    def expand(text):
        return re.sub(r"\$(\w+)", lambda name: variables[name.group(1)], text.strip('"'))

    subject, default = expand(block.group(1)), None
    for line in block.group(2).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = re.fullmatch(r'("[^"]*"|\S+)\s+("[^"]*"|\S+)\s*;', line).groups()
        key = key.strip('"')
        if key == "default":
            default = value
        elif key == "":
            if subject == "":
                return expand(value)
        else:
            assert key.startswith("~"), f"unexpected exact key {key!r}"
            flags, pattern = (re.I, key[2:]) if key.startswith("~*") else (0, key[1:])
            if re.search(pattern.replace(r"\z", r"\Z"), subject, flags):
                return expand(value)
    return expand(default)


@pytest.fixture(scope="module")
def http_conf(render_tree):
    return render_tree(**SINGLE)["http.conf"]


# --------------------------------------------------------------------------- the map


@pytest.mark.parametrize("host,http_host", AGREE)
def test_agreement_forwards_the_host_header_or_the_selected_host(http_conf, host, http_host):
    assert evaluate(http_conf, "bw_forwarded_host", host=host, http_host=http_host) == (http_host or host)


@pytest.mark.parametrize("host,http_host", DISAGREE)
def test_disagreement_is_empty(http_conf, host, http_host):
    assert evaluate(http_conf, "bw_forwarded_host", host=host, http_host=http_host) == ""


def test_one_variable_and_no_re_evaluation(http_conf):
    # every extra name weighs on nginx's variables hash
    assert "bw_host_mismatch" not in http_conf
    assert "volatile" not in re.search(r"\$bw_forwarded_host \{[^}]*\}", http_conf).group(0)


# --------------------------------------------------------------------------- the server templates

GUARD = re.compile(r'^\tif \(\$status ~ "([^"]+)"\) \{\n\t\tbreak;\n\t\}\n', re.M)


def guard(conf):
    found = list(GUARD.finditer(conf))
    assert len(found) == 1, conf
    return found[0]


@MODES
def test_nothing_else_runs_for_an_error_page_on_a_service(render_tree, mode, prefix):
    server = render_tree(**mode)[f"{prefix}server.conf"]
    stop = guard(server)
    refusal = re.search(r'^\tif \(\$bw_forwarded_host = ""\) \{\n\t\treturn 400;\n\t\}\n', server, re.M)
    assert refusal, server
    assert server.index(f"include /etc/nginx/{prefix}set-lua.conf;") < stop.start() < stop.end() < refusal.start()
    includes = [match.start() for match in re.finditer(r"^\s*include .*server-http/", server, re.M)]
    assert len(includes) >= 2 and refusal.end() < min(includes)


@MODES
def test_nothing_custom_runs_for_an_error_page_on_the_default_server(render_tree, mode, prefix):
    server = render_tree(**mode)["default-server-http.conf"]
    stop = guard(server)
    # the core configs stay ahead: a request refused before any phase only goes through them once
    assert server.index("include /etc/nginx/default-server-http/*.conf;") < stop.start()
    assert stop.end() < server.index("include /etc/bunkerweb/configs/default-server-http/*.conf;")


@MODES
def test_the_default_server_refuses_a_disagreement(render_tree, mode, prefix):
    server = render_tree(**mode)["default-server-http.conf"]
    refusal = re.search(r'^\tif \(\$bw_forwarded_host = ""\) \{\n\t\treturn 400;\n\t\}\n', server, re.M)
    assert refusal, server
    # after the core configs (a disabled default server keeps its own answer) and the error page guard
    assert server.index("include /etc/nginx/default-server-http/*.conf;") < guard(server).end() < refusal.start()
    assert refusal.end() < server.index("include /etc/bunkerweb/configs/default-server-http/*.conf;")


@MODES
def test_the_setup_ui_receives_the_checked_host(render_tree, mode, prefix):
    conf = render_tree(**mode, UI_HOST="http://bw-ui:7000")["default-server-http/ui.conf"]
    forwarded = re.findall(r"^\s*proxy_set_header X-Forwarded-Host (.*);$", conf, re.M)
    assert forwarded and forwarded == ["$bw_forwarded_host"] * len(re.findall(r"^\s*proxy_pass \$backendui", conf, re.M))


@MODES
def test_the_setup_redirects_leave_a_refused_request_its_error_page(render_tree, mode, prefix):
    # the server-level access phase also runs for the error page
    conf = render_tree(**mode, UI_HOST="http://bw-ui:7000")["default-server-http/ui.conf"]
    refused = re.search(r'if ngx_var\.bw_forwarded_host == "" then\s+return\s+end', conf)
    assert refused and refused.end() < conf.index("ngx.redirect(")


@pytest.mark.parametrize("template", ["server.conf", "default-server-http.conf"])
@pytest.mark.parametrize("status,stops", [("000", False), ("009", False), ("200", True), ("400", True), ("497", True), ("502", True)])
def test_the_guard_only_stops_a_request_that_has_a_status(render_tree, template, status, stops):
    assert bool(re.search(guard(render_tree(**SINGLE)[template]).group(1), status)) is stops


def test_streams_are_left_alone(render_tree):
    stream = render_tree(**SINGLE)["stream.conf"]
    assert "bw_forwarded_host" not in stream and "$status ~" not in stream


# --------------------------------------------------------------------------- the proxy templates


def forwarded_hosts(render_tree, mode, prefix, plugin, **variables):
    setting, directive, backend, template = PROXIES[plugin]
    settings = {**mode, f"USE_{setting}": "yes", f"{setting}_HOST": backend, **variables}
    return re.findall(rf"^\s*{directive} X-Forwarded-Host (.*);$", render_tree(**settings)[prefix + template], re.M | re.I)


@MODES
@pytest.mark.parametrize("plugin", PROXIES)
def test_default_forwarded_host(render_tree, mode, prefix, plugin):
    assert forwarded_hosts(render_tree, mode, prefix, plugin) == ["$bw_forwarded_host"]


@pytest.mark.parametrize("plugin", PROXIES)
def test_custom_host_and_own_header_still_win(render_tree, plugin):
    setting = PROXIES[plugin][0]
    assert forwarded_hosts(render_tree, SINGLE, "", plugin, **{f"{setting}_CUSTOM_HOST": "backend.internal"}) == ['"backend.internal"']
    assert forwarded_hosts(render_tree, SINGLE, "", plugin, **{f"{setting}_HEADERS": "X-Forwarded-Host $http_host"}) == ["$http_host"]
