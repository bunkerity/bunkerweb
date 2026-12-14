"""Two ways a template write still committed a location collision.

1. A *global* template layer reaches every service, whatever its own ``USE_TEMPLATE`` says: the
   service inherits the unprefixed (global) keys the layer writes, and only its own prefixed keys
   override them. The inline check once selected "the services that list the template", so a global
   edit that made a numbered redirect collide with the proxy of a service with its own or an empty
   list committed ``duplicate location``.
2. ``^/taken`` and ``~ ^/taken`` are one rendered location, but the attached-resource comparison
   (``inline_location_conflict`` and both resolvers) matched the raw attached path against a rendered
   claim key, so the pair slipped through every writer that goes through it.

The oracle for 2 is the real templates plus NGINX's own duplicate rule (``ngx_http_join_exact_locations``):
two ``location`` lines are refused when both are exact (``=``) with one name, or both are prefix
locations (plain or ``^~``) with one name. Two regex locations are never compared by NGINX; this code
base refuses them when modifier and operand are identical, because the second one is dead configuration.
"""

from importlib import import_module
from pathlib import Path
from re import compile as re_compile

import pytest

jinja2 = pytest.importorskip("jinja2")

from fixtures.seed import add_service, add_service_setting, session  # type: ignore  # noqa: E402
from location_claims import rendered_location  # type: ignore  # noqa: E402
from redirect_resolver import RedirectConflictError, expand_service_redirects  # type: ignore  # noqa: E402
from test_location_guard_templates import (  # type: ignore  # noqa: E402
    SERVICE,
    _assert_lock_released,
    _expand_as_generator,
    _redirect,
    _seed,
    _template,
    _use_template,
)
from test_template_location_guard import OTHER_SERVICE, _count_statements, _edit, _proxy_at, _steps  # type: ignore  # noqa: E402
from model import Settings  # type: ignore  # noqa: E402
from upstream_resolver import UpstreamConflictError, expand_service_upstreams  # type: ignore  # noqa: E402

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"
PROXY_INLINE = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://inline:8080"}
REDIRECT = {"REDIRECT_TO_1": "https://elsewhere.example.com"}


def _redirect_layer(path: str) -> dict:
    return REDIRECT | {"REDIRECT_FROM_1": path}


def _service_proxy(db, path: str, service: str = SERVICE) -> None:
    for key, value in (PROXY_INLINE | {"REVERSE_PROXY_URL": path}).items():
        add_service_setting(db, service_id=service, setting_id=key, value=value)


# --- outcome 1: a global layer reaches services with their own or an empty list -------------------


@pytest.mark.parametrize("own", ["other", ""])
def test_a_global_template_edit_reaches_a_service_with_its_own_or_an_empty_list(db, own):
    _seed(db)
    _template(db, "other", {"USE_REVERSE_PROXY": "yes"})
    _template(db, "t", _redirect_layer("/free"))
    _use_template(db, "t", service=False)
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value=own)
    _service_proxy(db, "/taken")

    error = _edit(db, "t", _redirect_layer("/taken"))

    assert error.startswith("Cannot save these settings: ") and f"{SERVICE} would serve /taken through both" in error
    assert _template_value(db, "t", "REDIRECT_FROM_1") == "/free"
    _expand_as_generator(db)
    assert _edit(db, "t", _redirect_layer("/open")) == ""
    _assert_lock_released(db)


def test_a_global_template_edit_that_the_service_overrides_is_accepted(db):
    _seed(db)
    _template(db, "other", {"USE_REVERSE_PROXY": "yes"})
    _template(db, "t", _redirect_layer("/free"))
    _use_template(db, "t", service=False)
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="other")
    _service_proxy(db, "/taken")
    add_service_setting(db, service_id=SERVICE, setting_id="REDIRECT_FROM", suffix=1, value="/own")
    add_service_setting(db, service_id=SERVICE, setting_id="REDIRECT_TO", suffix=1, value="https://elsewhere.example.com")

    assert _edit(db, "t", _redirect_layer("/taken")) == ""


def test_creating_a_template_the_global_list_names_reaches_a_service_with_its_own_list(db):
    _seed(db)
    _template(db, "other", {"USE_REVERSE_PROXY": "yes"})
    _use_template(db, "late", service=False)
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="other")
    _service_proxy(db, "/taken")
    layer = _redirect_layer("/taken")

    assert "would serve /taken through both" in db.create_template("late", name="late", settings=layer, steps=_steps(layer))
    assert db.get_template_details("late") is None


def test_a_service_template_edit_is_still_limited_to_the_services_that_name_it(db):
    """T is not in the global list: a service with its own list (not T) is untouched by the edit."""
    _seed(db)
    add_service(db, OTHER_SERVICE)
    _template(db, "g", {"USE_REVERSE_PROXY": "yes"})
    _template(db, "other", _redirect_layer("/free"))
    _template(db, "t", _redirect_layer("/free"))
    _use_template(db, "g", service=False)
    # SERVICE collides on its own through "other"; OTHER_SERVICE is the only one using t.
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="other")
    _service_proxy(db, "/free")
    add_service_setting(db, service_id=OTHER_SERVICE, setting_id="USE_TEMPLATE", value="t")

    assert _edit(db, "t", _redirect_layer("/moved")) == ""


def test_a_template_in_the_global_default_list_reaches_every_service(db):
    """The list is the global value or the setting's own default: both are the global layer."""
    _seed(db)
    _template(db, "other", {"USE_REVERSE_PROXY": "yes"})
    _template(db, "t", _redirect_layer("/free"))
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="other")
    _service_proxy(db, "/taken")
    with session(db) as s:
        s.get(Settings, "USE_TEMPLATE").default = "t"

    assert "would serve /taken through both" in _edit(db, "t", _redirect_layer("/taken"))


def test_a_global_edit_adds_no_query_per_service_with_its_own_list(db):
    _seed(db)
    _template(db, "other", {"USE_REVERSE_PROXY": "yes"})
    _template(db, "t", _redirect_layer("/free"))
    _use_template(db, "t", service=False)
    counts = {}
    served = 0
    for services in (5, 50):
        for index in range(served, services):
            name = f"s{index}.example.com"
            add_service(db, name)
            add_service_setting(db, service_id=name, setting_id="USE_TEMPLATE", value="other" if index % 2 else "")
            _service_proxy(db, "/proxied", service=name)
        served = services
        with _count_statements(db) as seen:
            assert _edit(db, "t", _redirect_layer(f"/free-{services}")) == ""
        counts[services] = len(seen)
    print(f"statements for one global template edit, by services with their own list: {counts}")
    assert counts[5] == counts[50]


def _template_value(db, template_id: str, key: str) -> str:
    return next(item["default"] for item in db.get_template_details(template_id)["settings"] if item["key"] == key)


# --- outcome 2: two spellings of one location ----------------------------------------------------

# What `rendered_location` folds: an anchored value (`^x`, `x$`) is the regex location `~ x`, the
# whitespace between an explicit modifier and its operand is one separator, whatever it is made of,
# and `^~` is no distinct location: NGINX compares prefix locations by name, with or without it.
SAME_LOCATION = [
    ("^/taken", "~ ^/taken"),
    ("~ ^/taken", "^/taken"),
    ("/taken$", "~ /taken$"),
    ("~  ^/taken", "^/taken"),
    ("~\t^/taken", "~ ^/taken"),
    ("^~ /taken", "^~   /taken"),
    ("^/taken", "^/taken"),
    ("^~ /taken", "/taken"),
    ("/taken", "^~ /taken"),
    ("^~\t/taken", "/taken"),
    # No modifier word: NGINX reads a leading `=` or `~` of the single operand as the modifier itself
    # (ngx_http_core_location, the one-argument form), and the templates do not stop it.
    ("=/taken", "= /taken"),
    ("~/taken", "~ /taken"),
    ("~*/taken", "~* /taken"),
    # Two named locations of one name: NGINX keeps them apart from static ones, and we refuse the pair as a dead duplicate.
    ("@taken", "@taken"),
]
# Spellings that look alike and are two locations: another modifier, an anchor, a case rule. `=` and a
# plain prefix of one name are accepted by NGINX (it joins them into one exact-plus-inclusive entry).
DIFFERENT_LOCATION = [
    ("^/taken", "^/other"),
    ("~ ^/taken", "~* ^/taken"),
    ("^/taken", "/taken"),
    ("= /taken", "/taken"),
    ("= /taken", "^~ /taken"),
    ("^~ /taken", "~ /taken"),
    ("/taken$", "/taken"),
    ("~ /taken", "~* /taken"),
    ("/taken", "/taken/"),
    ("/taken", "/Taken"),
    ("~* ^/taken", "~* ^/Taken"),
    ("=/taken", "/taken"),
    ("~/taken", "~* /taken"),
    ("~/taken", "/taken"),
    # A named location (no modifier, a leading `@`) is not a static prefix of the same text.
    ("@taken", "^~ @taken"),
    ("@taken", "= @taken"),
    ("@taken", "@Taken"),
]
# Pairs that only differ inside an operand. The operand regex refuses whitespace at write time, so
# they cannot go through a writer; the resolvers and the claim key read stored values as they are.
SAME_OPERAND_WHITESPACE = [("~ ^/a  b", "~  ^/a  b"), ("~\t^/a\tb", "~ ^/a\tb"), ("^/a  b", "~ ^/a  b"), ("^~ /a  b", "/a  b")]
DIFFERENT_OPERAND_WHITESPACE = [("~ ^/a  b", "~ ^/a b"), ("~ ^/a  b", "~ ^/a\tb"), ("/a  b", "/a b"), ("^~ /a  b", "^~ /a b")]
# A prefix operand that starts with a modifier word is still a prefix location, not that modifier.
PREFIX_OPERAND_LOOKS_LIKE_MODIFIER = [("^~ ~ /a", "~ /a"), ("^~ = /a", "= /a"), ("^~ ~* /a", "~* /a")]

_LOCATION_LINE = re_compile(r'^location (?:(~\*|~|=|\^~) )?"(.*)" \{$')


def _nginx_refuses(first: str, second: str) -> bool:
    """Two rendered ``location`` lines of one server block, judged by NGINX's duplicate rule.

    ``ngx_http_join_exact_locations`` refuses two exact locations, or two inclusive (prefix, with or
    without ``^~``) ones, of one name. Regex locations never reach it; the extra rule for them is this
    code base's: an identical modifier and operand is dead configuration, so it is refused too.
    """
    kinds = {"^~": "prefix", "=": "exact", "~": "regex", "~*": "regex*"}

    def identity(line: str) -> tuple:
        modifier, operand = _LOCATION_LINE.match(line).groups()
        if modifier is None:  # one argument: NGINX itself strips a leading =, ~* or ~ off the name
            for glued in ("=", "~*", "~"):
                if operand.startswith(glued):
                    return kinds[glued], operand[len(glued) :]  # noqa: E203
            return ("named" if operand.startswith("@") else "prefix"), operand  # ngx_http_core_location sets `named`
        return kinds[modifier], operand

    return identity(first) == identity(second)


def _render_locations(template: str, path_setting: str, trigger: dict, value: str) -> list:
    environment = jinja2.Environment(undefined=jinja2.ChainableUndefined, keep_trailing_newline=True)
    environment.globals["import"] = import_module
    rendered = environment.from_string((CORE / template).read_text(encoding="utf-8")).render(
        USE_REVERSE_PROXY="yes",
        USE_GRPC="yes",
        SERVER_NAME="www.example.com",
        REVERSE_PROXY_CUSTOM_HOST="",
        GRPC_CUSTOM_HOST="",
        GRPC_SSL_SNI="no",
        USE_MODSECURITY="no",
        USE_MTLS="no",
        USE_PROXY_CACHE="no",
        USE_UI="no",
        all=dict(trigger, **{path_setting: value}),
    )
    return [line for line in rendered.splitlines() if line.startswith("location ")]


def _nginx_sees_one_location(attached: str, inline: str) -> bool:
    """The real templates, judged by NGINX's rule: a redirect at ``attached`` and a proxy at ``inline`` collide."""
    redirect = _render_locations("redirect/confs/server-http/redirect.conf", "REDIRECT_FROM", {"REDIRECT_TO": "https://e.example.com"}, attached)
    proxy = _render_locations("reverseproxy/confs/server-http/reverse-proxy.conf", "REVERSE_PROXY_URL", {"REVERSE_PROXY_HOST": "http://b:80"}, inline)
    assert len(redirect) == 1 and len(proxy) == 1
    return _nginx_refuses(redirect[0], proxy[0])


@pytest.mark.parametrize(
    ("attached", "inline"),
    SAME_LOCATION
    + DIFFERENT_LOCATION
    + SAME_OPERAND_WHITESPACE
    + DIFFERENT_OPERAND_WHITESPACE
    + PREFIX_OPERAND_LOOKS_LIKE_MODIFIER
    + [(inline, attached) for attached, inline in SAME_LOCATION + DIFFERENT_LOCATION],
)
def test_the_claim_helper_agrees_with_what_the_templates_render(attached, inline):
    """The premise of the fix: ``rendered_location`` equality is NGINX's own duplicate-location rule."""
    assert (rendered_location("", attached) == rendered_location("", inline)) is _nginx_sees_one_location(attached, inline)


def _attached_redirect(db, path: str) -> None:
    assert db.attach_redirect(_redirect(db, from_path=path), SERVICE) == ""


@pytest.mark.parametrize(("attached", "inline"), SAME_LOCATION)
def test_a_template_edit_cannot_claim_a_second_spelling_of_an_attached_location(db, attached, inline):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t")
    _attached_redirect(db, attached)

    error = _edit(db, "t", _proxy_at(inline))

    assert "already serves" in error and "through an attached resource" in error
    assert _template_value(db, "t", "REVERSE_PROXY_URL") == "/free"
    _expand_as_generator(db)
    _assert_lock_released(db)


@pytest.mark.parametrize(("attached", "inline"), DIFFERENT_LOCATION)
def test_a_template_edit_on_a_different_location_is_accepted(db, attached, inline):
    _seed(db)
    _template(db, "t", _proxy_at("/free"))
    _use_template(db, "t")
    _attached_redirect(db, attached)

    assert _edit(db, "t", _proxy_at(inline)) == ""
    _expand_as_generator(db)


@pytest.mark.parametrize(("attached", "inline"), SAME_LOCATION)
def test_a_settings_save_cannot_claim_a_second_spelling_of_an_attached_location(db, attached, inline):
    _seed(db)
    _attached_redirect(db, attached)

    error = db.save_config(_proxy_at(inline), "ui", skip_service_management=True)

    assert isinstance(error, str) and "through an attached resource" in error
    _expand_as_generator(db)


@pytest.mark.parametrize(("attached", "inline"), DIFFERENT_LOCATION)
def test_a_settings_save_on_a_different_location_is_accepted(db, attached, inline):
    _seed(db)
    _attached_redirect(db, attached)

    assert isinstance(db.save_config(_proxy_at(inline), "ui", skip_service_management=True), set)
    _expand_as_generator(db)


@pytest.mark.parametrize(("attached", "inline"), SAME_LOCATION)
def test_attaching_a_redirect_on_a_second_spelling_of_an_inline_location_is_refused(db, attached, inline):
    _seed(db)
    _service_proxy(db, inline)

    assert "already serves" in db.attach_redirect(_redirect(db, from_path=attached), SERVICE)
    _expand_as_generator(db)


@pytest.mark.parametrize(("attached", "inline"), SAME_LOCATION)
def test_moving_an_attached_redirect_onto_a_second_spelling_of_an_inline_location_is_refused(db, attached, inline):
    _seed(db)
    _service_proxy(db, inline)
    resource_id = _redirect(db, from_path="/elsewhere")
    assert db.attach_redirect(resource_id, SERVICE) == ""

    assert "already serves" in db.update_redirect(resource_id, from_path=attached)
    _expand_as_generator(db)


@pytest.mark.parametrize("path", ["/taken$", "/taken/$"])
def test_attaching_a_pool_on_a_regex_spelling_of_an_inline_location_is_refused(db, path):
    """A pool path only has to start with `/`, so `/taken$` is a regex location like `~ /taken$`."""
    _seed(db)
    _service_proxy(db, f"~ {path}")
    resource_id, error = db.create_upstream(name="pool", servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""

    assert "already serves" in db.attach_upstream(resource_id, SERVICE, match_path=path)
    _expand_as_generator(db)


def test_attaching_a_pool_on_a_prefix_nginx_already_serves_through_a_modifier_is_refused(db):
    """A pool at `/taken` and an inline proxy at `^~ /taken` are two inclusive locations of one name."""
    _seed(db)
    _service_proxy(db, "^~ /taken")
    resource_id, error = db.create_upstream(name="pool", servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""

    assert "already serves" in db.attach_upstream(resource_id, SERVICE, match_path="/taken")
    _expand_as_generator(db)


def test_attaching_a_pool_next_to_an_exact_location_of_the_same_name_is_accepted(db):
    """NGINX joins `= /taken` and `/taken` into one entry, so the pair is no duplicate."""
    _seed(db)
    _service_proxy(db, "= /taken")
    resource_id, error = db.create_upstream(name="pool", servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""

    assert db.attach_upstream(resource_id, SERVICE, match_path="/taken") == ""
    _expand_as_generator(db)


def test_two_attached_redirects_cannot_share_a_rendered_location(db):
    _seed(db)
    _attached_redirect(db, "^/taken")

    assert "already serves" in db.attach_redirect(_redirect(db, name="second", from_path="~ ^/taken"), SERVICE)


# --- the resolvers are the generator's own check: same decision on the same data ------------------


class _Redirects:
    def __init__(self, *paths):
        self.rules = [
            {"name": f"r{index}", "from_path": path, "to_url": "https://e.example.com", "append_request_uri": False, "status_code": 301}
            for index, path in enumerate(paths)
        ]

    def get_service_redirects(self):
        return {SERVICE: self.rules}


class _Pools:
    def __init__(self, *paths):
        self.pools = [{"name": f"p{index}", "protocol": "http", "match_path": path, "servers": [], "keepalive": 0} for index, path in enumerate(paths)]

    def get_service_upstreams(self):
        return {SERVICE: self.pools}


def _config(**extra) -> dict:
    return {"MULTISITE": "yes", "SERVER_NAME": SERVICE} | extra


@pytest.mark.parametrize(("attached", "inline"), SAME_LOCATION)
def test_the_redirect_resolver_refuses_a_second_spelling_of_an_inline_proxy(attached, inline):
    config = _config(**{f"{SERVICE}_REVERSE_PROXY_HOST": "http://b:80", f"{SERVICE}_REVERSE_PROXY_URL": inline})

    with pytest.raises(RedirectConflictError):
        expand_service_redirects(config, _Redirects(attached))


@pytest.mark.parametrize(("attached", "inline"), DIFFERENT_LOCATION)
def test_the_redirect_resolver_keeps_a_different_location(attached, inline):
    config = _config(**{f"{SERVICE}_REVERSE_PROXY_HOST": "http://b:80", f"{SERVICE}_REVERSE_PROXY_URL": inline})

    expand_service_redirects(config, _Redirects(attached))


@pytest.mark.parametrize(("first", "second"), SAME_LOCATION + SAME_OPERAND_WHITESPACE)
def test_the_redirect_resolver_refuses_two_spellings_among_attached_rules(first, second):
    with pytest.raises(RedirectConflictError):
        expand_service_redirects(_config(), _Redirects(first, second))


@pytest.mark.parametrize(("first", "second"), DIFFERENT_LOCATION + DIFFERENT_OPERAND_WHITESPACE + PREFIX_OPERAND_LOOKS_LIKE_MODIFIER)
def test_the_redirect_resolver_keeps_two_different_attached_rules(first, second):
    expand_service_redirects(_config(), _Redirects(first, second))


@pytest.mark.parametrize("pool", ["/taken$", "/taken/$"])
def test_the_upstream_resolver_refuses_a_regex_spelling_of_an_inline_redirect_or_proxy(pool):
    redirect = _config(**{f"{SERVICE}_REDIRECT_TO": "https://e.example.com", f"{SERVICE}_REDIRECT_FROM": f"~ {pool}"})
    proxy = _config(**{f"{SERVICE}_REVERSE_PROXY_HOST": "http://b:80", f"{SERVICE}_REVERSE_PROXY_URL": f"~ {pool}"})

    for config in (redirect, proxy):
        with pytest.raises(UpstreamConflictError):
            expand_service_upstreams(config, _Pools(pool))


def test_the_upstream_resolver_refuses_a_prefix_spelled_with_a_modifier():
    config = _config(**{f"{SERVICE}_REDIRECT_TO": "https://e.example.com", f"{SERVICE}_REDIRECT_FROM": "^~ /taken"})

    with pytest.raises(UpstreamConflictError):
        expand_service_upstreams(config, _Pools("/taken"))


def test_the_upstream_resolver_keeps_an_exact_location_of_the_same_name():
    config = _config(**{f"{SERVICE}_REDIRECT_TO": "https://e.example.com", f"{SERVICE}_REDIRECT_FROM": "= /taken"})

    expand_service_upstreams(config, _Pools("/taken"))


def test_the_upstream_resolver_keeps_a_different_regex():
    config = _config(**{f"{SERVICE}_REDIRECT_TO": "https://e.example.com", f"{SERVICE}_REDIRECT_FROM": "~* /taken$"})

    expand_service_upstreams(config, _Pools("/taken$"))


def test_the_fold_matches_nginx_over_every_modifier_anchor_and_separator():
    """Every pair of spellings of five operands, four modifiers and three separators: refused iff NGINX refuses it.

    The oracle is the real templates read through :func:`_nginx_refuses`, in both directions of the
    pair and in two families, so a pair is newly refused only when NGINX (or the dead-regex rule)
    would refuse it, and no distinct pair is refused. The operands include inner whitespace, and a
    prefix operand that begins with a modifier word.
    """
    operands = ("/a", "^/a", "/a$", "^/a  b", "~ /a")
    values = [*operands[:3], "/a  b", "=/a", "~/a", "~*/a", "=/a$"] + [
        f"{modifier}{separator}{operand}" for modifier in ("~", "~*", "=", "^~") for separator in (" ", "  ", "\t") for operand in operands
    ]
    redirect = {
        value: _render_locations("redirect/confs/server-http/redirect.conf", "REDIRECT_FROM", {"REDIRECT_TO": "https://e.example.com"}, value)
        for value in values
    }
    proxy = {
        value: _render_locations("reverseproxy/confs/server-http/reverse-proxy.conf", "REVERSE_PROXY_URL", {"REVERSE_PROXY_HOST": "http://b:80"}, value)
        for value in values
    }
    assert all(len(lines) == 1 for lines in (*redirect.values(), *proxy.values()))

    wrong = [
        (a, b) for a in values for b in values if (rendered_location("", a) == rendered_location("", b)) is not _nginx_refuses(redirect[a][0], proxy[b][0])
    ]

    assert wrong == []
    assert any(a != b and rendered_location("", a) == rendered_location("", b) for a in values for b in values), "the matrix folds nothing"
