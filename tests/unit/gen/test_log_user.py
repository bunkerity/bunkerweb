"""The user slot of the default access log (1.6.20).

The slot used to print ``$remote_user``, the text of the client's ``Authorization: Basic`` header,
valid or not. It prints ``$bw_log_user`` now: a name the server set after a login (``$auth_user``,
copied by core into ``$bw_auth_user``) or, when the server set nothing, the client's Basic name,
and only when it fits ``[A-Za-z0-9.@+_%-]{1,256}``, else ``-``.

What is pinned here, on the rendered tree:

* the default ``log_format`` is the old one with ``$remote_user`` swapped for ``$bw_log_user``;
* the maps sit in ``http.conf`` before the ``log_format`` loop, and nothing mentions them in a
  stream conf or declares them with ``set`` in a server block;
* a custom ``LOG_FORMAT`` is rendered untouched, a numbered ``ACCESS_LOG_N`` without its own format
  follows the new default, on the environment path (``render_tree``) and on the scheduler's
  database path (``render_db_tree``);
* nothing in ``src/`` ever writes or ``set``s ``$remote_user``;
* the maps, evaluated with nginx's own rules, give the three branches of the design.

The maps are evaluated by a small stand-in for nginx's ``map`` (exact keys, then regular
expressions in order, then ``default``). It proves the rendered text says what the design says; the
real engine is exercised by the ``nginx -t`` and live specs.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

OLD_DEFAULT = '$host $remote_addr - $request_id $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"'
NEW_DEFAULT = OLD_DEFAULT.replace("$remote_user", "$bw_log_user")
CUSTOM = "$remote_addr CUSTOM [$time_local] $remote_user $auth_user"

SINGLE = {"MULTISITE": "no", "SERVER_NAME": "www.example.com"}
MULTI = {"MULTISITE": "yes", "SERVER_NAME": "www.example.com"}


# --------------------------------------------------------------------------- helpers


def log_formats(http_conf):
    """``{suffix: format}`` for every ``log_format logf<suffix> '<format>';``."""
    return {suffix: fmt for suffix, fmt in re.findall(r"^log_format logf(\S*) '(.*)';$", http_conf, re.M)}


def parse_maps(http_conf):
    """``{target variable: (source, [(key, value)])}`` for the ``map`` blocks of ``http.conf``."""
    maps = {}
    for source, target, body in re.findall(r"^map\s+(\S+)\s+\$(\w+)\s*\{(.*?)^\}", http_conf, re.M | re.S):
        entries = []
        for line in body.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r'("(?:[^"\\]|\\.)*"|\S+)\s+("(?:[^"\\]|\\.)*"|\S+)\s*;', line)
            assert match, f"cannot read map entry {line!r}"
            entries.append(tuple(token[1:-1] if token.startswith('"') else token for token in match.groups()))
        maps[target] = (source, entries)
    return maps


class Nginx:
    """Evaluates the rendered maps the way nginx does, with the request variables in ``env``."""

    def __init__(self, http_conf):
        self.maps = parse_maps(http_conf)

    def var(self, name, env):
        if name in env:
            return env[name]
        if name not in self.maps:
            return ""
        source, entries = self.maps[name]
        subject = "" if source == '""' else self.var(source.lstrip("$"), env)
        exact = [(key, value) for key, value in entries if key != "default" and not key.startswith("~")]
        regexes = [(key, value) for key, value in entries if key.startswith("~")]
        default = [value for key, value in entries if key == "default"]
        chosen = None
        for key, value in exact:
            if key.lower() == subject.lower():
                chosen = value
                break
        if chosen is None:
            for key, value in regexes:
                flags = re.I if key.startswith("~*") else 0
                # PCRE's \z is Python's \Z; both are an end that a final newline does not satisfy.
                pattern = key[2:] if key.startswith("~*") else key[1:]
                if re.search(pattern.replace(r"\z", r"\Z"), subject, flags):
                    chosen = value
                    break
        if chosen is None and default:
            chosen = default[0]
        if chosen is None:
            return ""
        return self.var(chosen[1:], env) if chosen.startswith("$") else chosen

    def log_user(self, server=None, basic=None):
        """The slot for a request: ``server`` is what a plugin wrote, ``basic`` the client's Basic name."""
        env = {}
        if server is not None:
            env["bw_auth_user"] = server
        if basic is not None:
            env["remote_user"] = basic
        else:
            env["remote_user"] = ""  # nginx has no $remote_user without a header; a map sees "".
        return self.var("bw_log_user", env)


@pytest.fixture(scope="module")
def http_conf(render_tree):
    return render_tree(**SINGLE)["http.conf"]


@pytest.fixture(scope="module")
def nginx(http_conf):
    return Nginx(http_conf)


# --------------------------------------------------------------------------- default format


def test_settings_default_is_the_old_default_with_the_new_slot():
    import json

    settings = json.loads((ROOT / "src" / "common" / "settings.json").read_text())
    assert settings["LOG_FORMAT"]["default"] == NEW_DEFAULT


def test_default_log_format_prints_the_guarded_user_in_the_old_position(http_conf):
    assert log_formats(http_conf) == {"": NEW_DEFAULT}
    old_tokens, new_tokens = OLD_DEFAULT.split(" "), NEW_DEFAULT.split(" ")
    assert [i for i, (a, b) in enumerate(zip(old_tokens, new_tokens)) if a != b] == [4]
    assert len(old_tokens) == len(new_tokens)


def test_maps_sit_before_the_log_format_loop(http_conf):
    first_log_format = http_conf.index("log_format ")
    for target in ("auth_user", "bw_auth_user", "bw_log_user"):
        declaration = re.search(rf"^map\s+\S+\s+\${target}\s*\{{", http_conf, re.M)
        assert declaration, target
        assert declaration.start() < first_log_format, target


def test_maps_are_declared_when_access_log_is_off(render_tree):
    conf = render_tree(**SINGLE, ACCESS_LOG="off")["http.conf"]
    assert "log_format" not in conf
    assert {"auth_user", "bw_auth_user", "bw_log_user"} <= set(parse_maps(conf))


def test_the_two_declarations_are_empty_maps(http_conf):
    maps = parse_maps(http_conf)
    assert maps["auth_user"] == ('""', [("default", "")])
    assert maps["bw_auth_user"] == ('""', [("default", "")])


# --------------------------------------------------------------------------- custom and numbered formats


@pytest.mark.parametrize("extra", [{}, {"ACCESS_LOG_1": "/var/log/bunkerweb/access_1.log", "LOG_FORMAT_1": "$remote_addr [$auth_user]"}], ids=["one", "two"])
def test_custom_log_format_is_rendered_untouched(render_tree, extra):
    conf = render_tree(**SINGLE, LOG_FORMAT=CUSTOM, **extra)["http.conf"]
    formats = log_formats(conf)
    assert formats[""] == CUSTOM
    if extra:
        assert formats["_1"] == "$remote_addr [$auth_user]"


def test_environment_path_numbered_log_with_its_own_format_is_untouched_and_the_first_log_follows_the_default(render_tree):
    conf = render_tree(**SINGLE, ACCESS_LOG_1="/var/log/bunkerweb/access_1.log", LOG_FORMAT_1="$remote_addr [$auth_user]")["http.conf"]
    assert log_formats(conf) == {"": NEW_DEFAULT, "_1": "$remote_addr [$auth_user]"}


# A numbered access log without its own format gets the LOG_FORMAT default of settings.json on both render paths. The
# environment path (gen/main.py --variables) does not materialise LOG_FORMAT_N, and rendered `log_format logf_1 '';`
# there until 1.6.20, with the old default and with a custom primary format alike (a defect of the base commit).
# The fallback is the setting's default, never the primary's custom text.


def test_environment_path_numbered_log_without_a_format_gets_the_default(render_tree):
    conf = render_tree(**SINGLE, ACCESS_LOG_1="/var/log/bunkerweb/access_1.log")["http.conf"]
    assert log_formats(conf) == {"": NEW_DEFAULT, "_1": NEW_DEFAULT}


def test_environment_path_numbered_log_without_a_format_gets_the_default_not_the_custom_primary(render_tree):
    conf = render_tree(**SINGLE, LOG_FORMAT=CUSTOM, ACCESS_LOG_1="/var/log/bunkerweb/access_1.log")["http.conf"]
    assert log_formats(conf) == {"": CUSTOM, "_1": NEW_DEFAULT}


def test_environment_path_several_numbered_logs_each_fall_back_on_their_own(render_tree):
    conf = render_tree(
        **SINGLE,
        ACCESS_LOG_1="/var/log/bunkerweb/access_1.log",
        ACCESS_LOG_2="/var/log/bunkerweb/access_2.log",
        LOG_FORMAT_2="$remote_addr [$auth_user]",
    )["http.conf"]
    assert log_formats(conf) == {"": NEW_DEFAULT, "_1": NEW_DEFAULT, "_2": "$remote_addr [$auth_user]"}


def test_the_template_fallback_text_is_the_settings_default():
    import json

    template = (ROOT / "src" / "common" / "confs" / "http.conf").read_text()
    fallback = re.search(r"\{% set default_log_format = '(.*)' %\}", template)
    assert fallback, "http.conf lost its default_log_format fallback"
    settings = json.loads((ROOT / "src" / "common" / "settings.json").read_text())
    assert fallback.group(1) == settings["LOG_FORMAT"]["default"]


def test_database_path_numbered_access_log_without_a_format_follows_the_new_default(render_db_tree):
    tree = render_db_tree({"ACCESS_LOG_1": "/var/log/bunkerweb/access_1.log"}, {"www.example.com": {}})
    assert log_formats(tree["http.conf"]) == {"": NEW_DEFAULT, "_1": NEW_DEFAULT}


def test_database_path_numbered_log_gets_the_new_default_next_to_a_custom_global_format(render_db_tree):
    tree = render_db_tree({"LOG_FORMAT": CUSTOM, "ACCESS_LOG_1": "/var/log/bunkerweb/access_1.log"}, {"www.example.com": {}})
    assert log_formats(tree["http.conf"]) == {"": CUSTOM, "_1": NEW_DEFAULT}


def test_database_path_custom_format_is_untouched(render_db_tree):
    tree = render_db_tree(
        {"LOG_FORMAT": CUSTOM, "ACCESS_LOG_1": "/var/log/bunkerweb/access_1.log", "LOG_FORMAT_1": "$remote_addr [$auth_user]"},
        {"www.example.com": {}},
    )
    assert log_formats(tree["http.conf"]) == {"": CUSTOM, "_1": "$remote_addr [$auth_user]"}


# --------------------------------------------------------------------------- where the variables live


def test_no_stream_conf_mentions_the_variables(render_tree):
    tree = render_tree(**SINGLE, SERVER_TYPE="http")
    streams = [name for name in tree if "stream" in name]
    assert streams, "the render has no stream conf to check"
    for name in streams:
        assert not re.search(r"auth_user|bw_log_user", tree[name]), name


def test_no_server_block_declares_the_variables_with_set(render_tree):
    for tree in (render_tree(**MULTI), render_tree(**SINGLE), render_tree(**MULTI, USE_API="yes")):
        for name, text in tree.items():
            assert not re.search(r"\bset\s+\$(?:auth_user|bw_auth_user|bw_log_user)\b", text), name


def test_the_declaration_lives_in_http_conf_only(render_tree):
    tree = render_tree(**MULTI, USE_API="yes")
    carriers = sorted(name for name, text in tree.items() if re.search(r"^map\s+\S+\s+\$(?:auth_user|bw_auth_user|bw_log_user)\b", text, re.M))
    assert carriers == ["http.conf"]


# --------------------------------------------------------------------------- nothing writes $remote_user

SOURCES = [
    path
    for pattern in ("*.lua", "*.conf", "*.json")
    for base in ("src/bw", "src/common/confs", "src/common/core", "src/common/gen", "src/ui/app", "src/api/app", "src/linux", "src/all-in-one")
    for path in (ROOT / base).rglob(pattern)
    if path.is_file()
]
WRITES = [
    re.compile(r"\bset\s+\$remote_user\b"),
    re.compile(r"\bvar\.remote_user\s*=(?!=)"),
    re.compile(r"""\bvar\[\s*["']remote_user["']\s*\]\s*=(?!=)"""),
    re.compile(r"""\bset_by_lua\S*\s+\$remote_user\b"""),
    re.compile(r"\bmap\s+\S+\s+\$remote_user\b"),
]


def test_the_scan_sees_the_sources():
    assert any(path.name == "access-lua.conf" for path in SOURCES)
    assert any(path.name == "authbasic.lua" for path in SOURCES)


@pytest.mark.parametrize("path", [p for p in SOURCES], ids=lambda p: str(p.relative_to(ROOT)))
def test_no_source_writes_or_sets_remote_user(path):
    text = path.read_text(errors="replace")
    for pattern in WRITES:
        assert not pattern.search(text), f"{path.relative_to(ROOT)} matches {pattern.pattern}"


def test_no_rendered_conf_writes_or_sets_remote_user(render_tree):
    for tree in (render_tree(**SINGLE), render_tree(**MULTI, USE_API="yes")):
        for name, text in tree.items():
            for pattern in WRITES:
                assert not pattern.search(text), f"{name} matches {pattern.pattern}"


# --------------------------------------------------------------------------- the maps, branch by branch


@pytest.mark.parametrize("name", ["alice", "a@b.c", "a+b", "a%20b", "a_b-c.d", "A" * 256, "0"])
def test_server_identity_in_the_class_is_printed(nginx, name):
    assert nginx.log_user(server=name) == name


@pytest.mark.parametrize("name", ["a b", "a|b", "auth0|123", "é", "naïve", "a\x00b", "a\\b", 'a"b', "A" * 257, "A" * 300, "alice\n", "\n", " "])
def test_server_identity_outside_the_class_prints_a_dash(nginx, name):
    assert nginx.log_user(server=name) == "-"


@pytest.mark.parametrize("basic", ["mallory", "a@b.c", "x" * 256])
def test_a_present_but_invalid_server_identity_never_gives_the_slot_to_the_client(nginx, basic):
    # The client's Basic name is valid, the server's identity is not: the slot is `-`, not the client's text.
    assert nginx.log_user(server="auth0|123", basic=basic) == "-"
    assert nginx.log_user(server="A" * 300, basic=basic) == "-"


@pytest.mark.parametrize("basic", ["mallory", "bob"])
def test_the_server_identity_wins_over_the_client_basic_name(nginx, basic):
    assert nginx.log_user(server="alice", basic=basic) == "alice"


@pytest.mark.parametrize("basic", ["mallory", "a@b.c", "a+b", "x" * 256])
def test_without_a_server_identity_a_fitting_basic_name_is_printed(nginx, basic):
    assert nginx.log_user(server="", basic=basic) == basic
    assert nginx.log_user(basic=basic) == basic


@pytest.mark.parametrize("basic", ["a b", "a|b", "é", "x" * 257, "x" * 300, "mallory\n", "a\\b", 'a"b'])
def test_without_a_server_identity_a_basic_name_outside_the_class_prints_a_dash(nginx, basic):
    assert nginx.log_user(basic=basic) == "-"


def test_nobody_prints_a_dash(nginx):
    assert nginx.log_user() == "-"
    assert nginx.log_user(server="", basic="") == "-"
