"""What the compose shelf renders, and -- the whole point of the slice -- what it POSTS.

`Database.save_config` deletes the row for any in-scope key the payload omits
(`db_methods/config_save.py:592`), so the shelf's markup and `shelf_plugin_scope` must agree
exactly: over-claiming destroys data, under-claiming merely preserves it. The anti-drift test
below asserts that biconditional in both directions over the REAL shipped manifests, because
every hand-typed fixture in this chantier so far has been the wrong shape in the one way that
mattered (`country`'s multiselect keys, `redirect`'s `multiple` one, `limit`'s two).
"""

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from conftest import english  # what a converted template renders for a key
import pytest
from jinja2 import Environment, FileSystemLoader

from app.models.plugin_activation import is_plugin_active_for_service
from app.models.save_scope import control_keys
from app.utils import get_activation_map, get_blacklisted_settings, get_filtered_settings, is_editable_method, is_plugin_active

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = REPO_ROOT / "src" / "ui" / "app" / "templates"
CORE_PLUGINS = REPO_ROOT / "src" / "common" / "core"

# `shelf_plugin_scope` lives in app/routes/services.py, which cannot be imported bare (see
# test_save_scope.py's loader docstring). Reuse that loader rather than writing a third copy;
# importing the module by name works because pytest puts this directory on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_save_scope import _import_services_module  # noqa: E402

_services = _import_services_module()
shelf_plugin_scope = _services.shelf_plugin_scope


def _real_plugins():
    """Every shipped plugin in the shape `BW_CONFIG.get_plugins()` returns, `general` included.

    `general` has no plugin.json -- db_methods/initialization.py:320-331 synthesizes it from
    settings.json at boot -- and it is the row that must render "Always on" rather than a
    switch, so leaving it out would skip the one row `_SYNTHESIZED_ALWAYS_ON` exists for.
    """
    plugins = {
        "general": {
            "id": "general",
            "name": "General",
            "description": "The general settings for the server",
            "version": "0.1",
            "stream": "partial",
            "type": "core",
            "settings": json.loads((REPO_ROOT / "src" / "common" / "settings.json").read_text(encoding="utf-8")),
        }
    }
    for manifest_path in sorted(CORE_PLUGINS.glob("*/plugin.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        plugins[manifest.get("id") or manifest_path.parent.name] = manifest | {"type": "core"}
    return plugins


REAL_PLUGINS = _real_plugins()
# Read off the same manifests rather than transcribed, so a manifest edit shows up as a test
# result instead of as silent drift. Mirrors iter_plugin_activations' extraction.
REAL_ACTIVATION_MAP = {
    plugin_id: data["extensions"]["activation"]
    for plugin_id, data in REAL_PLUGINS.items()
    if isinstance(data.get("extensions"), dict) and data["extensions"].get("activation") is not None
}


def _seeded_config(global_page=False):
    """`config` in the shape the pages actually pass, NOT an empty dict.

    `get_config` seeds every setting from its own default before layering stored values
    (`db_methods/config_read.py:309-316`), and with `service=` set it then drops every
    global-context key (`:411-416`). That matters: `is_plugin_active` defaults an ABSENT key
    to the INACTIVE value (`app/utils.py:372`), so an empty dict silently reports `limit`,
    `blacklist`, `whitelist`, `modsecurity` -- every plugin whose activation key defaults to
    "yes" -- as OFF, and a shelf tested against it would never render the on-by-default rows
    at all.
    """
    config = {}
    for data in REAL_PLUGINS.values():
        for setting, setting_data in (data.get("settings") or {}).items():
            if not global_page and setting_data.get("context") != "multisite":
                continue
            config[setting] = {"value": setting_data.get("default", ""), "method": "default", "global": False}
    return config


def _config(overrides=None, global_page=False):
    return _seeded_config(global_page) | {key: {"method": "ui", "global": False} | value for key, value in (overrides or {}).items()}


PLUGIN_TYPES = {
    "core": {"icon": "<i class='bx bx-shield'></i>", "title-class": " border-dark"},
    "external": {"icon": "<i class='bx bx-plug'></i>"},
    "pro": {"title-class": " border-primary"},
}

# `<input>` never carries an end tag, so it must not move the nesting depth.
VOID_TAGS = {"input", "img", "br", "hr", "meta", "link"}


class _ShelfParser(HTMLParser):
    """Split the rendered page into shelf rows and everything after them.

    stdlib rather than a regex: rows nest spans, anchors and inputs, and the last row is
    immediately followed by the trailing control-key inputs -- a `split()` on the row marker
    would attribute those to the last row and make the anti-drift assertion vacuous.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = {}
        self.outside = []
        self.flat = []
        self._plugin = None
        self._depth = 0
        self._position = 0

    def handle_startendtag(self, tag, attrs):
        # Default would also fire handle_endtag; nothing in the shelf is self-closing, and
        # letting it through would unbalance the depth counter for `<input/>`.
        self.handle_starttag(tag, attrs)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self._position += 1
        self.flat.append((tag, attributes))
        if self._plugin is None:
            if "data-shelf-row" in attributes:
                self._plugin = attributes.get("data-plugin")
                self.rows[self._plugin] = {"attrs": attributes, "posts": [], "names": [], "tags": [], "position": self._position}
                self._depth = 1
            elif attributes.get("name"):
                self.outside.append((self._position, attributes["name"]))
            return

        row = self.rows[self._plugin]
        row["tags"].append((tag, attributes))
        if attributes.get("name"):
            row["names"].append(attributes["name"])
            if "data-shelf-post" in attributes:
                row["posts"].append(attributes["name"])
        if tag not in VOID_TAGS:
            self._depth += 1

    def handle_data(self, data):
        # Converted templates carry their copy as text, not as a `data-i18n` attribute, so a row's
        # reason is only visible if the parser collects what is between the tags.
        text = data.strip()
        if text and self._plugin is not None:
            self.rows[self._plugin].setdefault("text", []).append(text)

    def handle_endtag(self, tag):
        self.flat.append(("/" + tag, {}))
        if self._plugin is None or tag in VOID_TAGS:
            return
        self._depth -= 1
        if self._depth == 0:
            self._plugin = None


def parse_shelf(html):
    parser = _ShelfParser()
    parser.feed(html)
    return parser


def browser_payload(parser):
    """What `request.form.to_dict()` sees when this markup is submitted untouched.

    Serialises the way a browser does, which is the ONLY view that can prove the two
    properties everything else here is a proxy for: an unchecked checkbox contributes
    NOTHING, a checked one contributes its `value` attribute (not "on", not "yes"), a
    `<select>` with no selected option contributes its FIRST option, and `to_dict()` keeps
    the FIRST value for a repeated name.
    """
    payload = {}
    first_option = {}
    select = None
    for tag, attributes in parser.flat:
        if tag == "select":
            select = attributes.get("name")
            continue
        if tag == "/select":
            select = None
            continue
        if tag == "option" and select:
            first_option.setdefault(select, attributes.get("value", ""))
            if "selected" in attributes:
                payload.setdefault(select, attributes.get("value", ""))
            continue
        if tag == "input" and attributes.get("name"):
            if attributes.get("type") == "checkbox" and "checked" not in attributes:
                continue
            payload.setdefault(attributes["name"], attributes.get("value", ""))
    for name, value in first_option.items():
        payload.setdefault(name, value)
    return payload


@pytest.fixture
def render_shelf():
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals.update(
        plugin_text=lambda plugin_id, key, fallback="": fallback,  # the i18n.py helpers, English-only here
        setting_text=lambda setting_id, field, fallback="": fallback,
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
        get_filtered_settings=get_filtered_settings,
        is_plugin_active=is_plugin_active,
        is_plugin_active_for_service=is_plugin_active_for_service,
        # Registered as a real Jinja global in src/ui/main.py:762, like the three above -- the
        # provenance ladder uses it for the `edited here` rung, so no host page has to pass it.
        is_editable_method=is_editable_method,
        plugin_types=PLUGIN_TYPES,
    )

    def _render(
        config=None,
        global_page=False,
        is_readonly=False,
        is_pro_version=False,
        service_id="app.example.com",
        plugins=None,
        attachments=None,
        activation_map=None,
    ):
        # `config` is a set of OVERRIDES layered on the seeded defaults, mirroring get_config.
        return env.get_template("models/compose_shelf.html").render(
            plugins=plugins or REAL_PLUGINS,
            config=_config(config, global_page),
            activation_map=REAL_ACTIVATION_MAP if activation_map is None else activation_map,
            shelf_plugin_scope=shelf_plugin_scope,
            control_keys=control_keys,
            blacklisted_settings=get_blacklisted_settings(global_page),
            global_page=global_page,
            is_pro_version=is_pro_version,
            is_readonly=is_readonly,
            service_id="" if global_page else service_id,
            attachments=attachments or {},
        )

    return _render


def _expected_scope(plugin_id, config=None, *, global_page=False, is_pro_version=False, is_readonly=False):
    if is_readonly:
        return set()
    config = _config(config, global_page)
    is_stream = (not global_page) and (config.get("SERVER_TYPE") or {}).get("value", "http") == "stream"
    return shelf_plugin_scope(
        plugin_id,
        REAL_PLUGINS[plugin_id],
        config,
        global_page=global_page,
        is_pro_version=is_pro_version,
        blacklisted=get_blacklisted_settings(global_page),
        is_stream=is_stream,
        activation_map=REAL_ACTIVATION_MAP,
    )


# --------------------------------------------------------------------------------------
# THE anti-drift guard. Everything else in this file is a detail of how the shelf gets here.
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case",
    [
        {"id": "empty-service", "config": {}},
        {"id": "stream-service", "config": {"SERVER_TYPE": {"value": "stream", "method": "ui"}}},
        {
            "id": "scheduler-locked",
            "config": {"USE_ANTIBOT": {"value": "captcha", "method": "scheduler"}, "USE_BROTLI": {"value": "yes", "method": "scheduler"}},
        },
        {"id": "global-page", "config": {}, "global_page": True},
        {"id": "readonly", "config": {}, "is_readonly": True},
    ],
    ids=lambda case: case["id"],
)
def test_row_posts_exactly_the_declared_scope(case, render_shelf):
    """A row renders enabled postable inputs IFF `shelf_plugin_scope` is non-empty, and it
    posts EXACTLY that set -- both directions, over every shipped manifest.

    Over-claiming is silent data loss (an in-scope key the form never sends is deleted);
    under-claiming only preserves. Asserting equality catches both, and asserting it per
    plugin rather than over the union catches a row that posts a *neighbour's* key."""
    kwargs = {k: v for k, v in case.items() if k != "id"}
    parser = parse_shelf(render_shelf(**kwargs))
    assert parser.rows, "the settings-driven loop rendered no rows at all"

    for plugin_id, row in parser.rows.items():
        expected = _expected_scope(plugin_id, **kwargs)
        assert set(row["posts"]) == expected, f"{plugin_id}: posts {sorted(row['posts'])}, scope {sorted(expected)}"
        # Nothing may post under a name that is not marked as a shelf key either: an
        # unmarked `name=` would evade the check above while still reaching the payload.
        assert set(row["names"]) == expected, f"{plugin_id}: unmarked posting input(s) {sorted(set(row['names']) - expected)}"
        # One name may be repeated exactly twice, and only as the checkbox + its fallback.
        for name in set(row["posts"]):
            assert row["posts"].count(name) <= 2


NO_OP_CASES = [
    {"id": "empty-service", "config": {}},
    {"id": "stream-service", "config": {"SERVER_TYPE": {"value": "stream", "method": "ui"}}},
    {"id": "everything-on", "config": {"USE_BROTLI": {"value": "yes"}, "USE_ANTIBOT": {"value": "captcha"}, "INJECT_BODY": {"value": "<b>x</b>"}}},
    {"id": "limit-half-off", "config": {"USE_LIMIT_REQ": {"value": "no"}, "USE_LIMIT_CONN": {"value": "yes"}}},
    {"id": "antibot-value-outside-select", "config": {"USE_ANTIBOT": {"value": "legacy-challenge"}}},
    # IS_DRAFT is blacklisted, so `restore_unowned_settings` never puts it back and
    # routes/services.py pops it: a shelf that posts "no" for a drafted service PUBLISHES it.
    # The one control key whose wrong value is silently destructive rather than merely absent.
    {"id": "draft-service", "config": {"IS_DRAFT": {"value": "yes"}}},
    {"id": "global-page", "config": {}, "global_page": True},
    {"id": "readonly", "config": {}, "is_readonly": True},
    # The dual-source hazard: `is_plugin_active` re-reads get_activation_map() internally and
    # returns {} on a scan failure. Whatever the row's map says, the row must stay self-
    # consistent -- a checkbox rendered unchecked beside its own live keys posts the fallback
    # and silently turns the plugin off on a save that touched nothing.
    {"id": "activation-map-lost", "config": {}, "activation_map": {}},
]


@pytest.mark.parametrize("case", NO_OP_CASES, ids=lambda case: case["id"])
def test_an_untouched_save_posts_exactly_what_is_already_stored(case, render_shelf):
    """The property every other test here is a proxy for: submitting this markup without
    touching a single control must write NOTHING new.

    A shelf that silently flips a value on save is worse than one that deletes a row, because
    nothing in the UI reports it. Serialised the way a browser does (see `browser_payload`),
    so it catches the failures the markup-shape assertions cannot: an unchecked box whose keys
    are live, a `<select>` with nothing selected, a fallback that outruns its own box."""
    kwargs = {key: value for key, value in case.items() if key != "id"}
    stored = _config(kwargs.get("config"), kwargs.get("global_page", False))
    payload = browser_payload(parse_shelf(render_shelf(**kwargs)))
    assert payload, "an untouched save that posts nothing at all is not a no-op either"
    for key, value in payload.items():
        # OLD_SERVER_NAME is the rename pair's "before", read off SERVER_NAME by design.
        source = "SERVER_NAME" if key == "OLD_SERVER_NAME" else key
        assert value == stored.get(source, {}).get("value", ""), f"{key} would change from {stored.get(source, {}).get('value')!r} to {value!r}"


def test_a_scan_failure_inside_a_helper_cannot_flip_a_switch(monkeypatch, tmp_path, render_shelf):
    """The dual-source hazard, reproduced in the only direction that bites.

    `get_activation_map()` swallows a scan failure and returns {} (app/utils.py), dropping
    every plugin to the USE_<ID> tier-3 convention -- and `is_plugin_active` /
    `is_plugin_active_for_service` call it INTERNALLY, so a row that took its declaration from
    the context map and its checked state from that helper would disagree with itself. For
    `limit` the helper looks for `USE_LIMIT`, finds nothing, reports inactive: the switch
    renders unchecked beside its own live keys and the adjacent fallback posts
    USE_LIMIT_REQ=no. An untouched save silently disables the request rate limiter.

    Rendering with the context map INTACT while the helper's internal one is empty is the only
    arrangement that exposes it -- an empty context map makes the row render no switch at all
    and the probe goes vacuous."""
    import plugin_extensions  # type: ignore  # on sys.path via the ui conftest

    # All three roots, not just core: the other two point at /etc/bunkerweb/... which is absent
    # in a checkout but PRESENT inside a built image, where leaving them unpatched would make
    # the premise assert below fail rather than the probe run.
    for root in ("CORE_PLUGINS_PATH", "PRO_PLUGINS_PATH", "EXTERNAL_PLUGINS_PATH"):
        monkeypatch.setattr(plugin_extensions, root, str(tmp_path))
    get_activation_map.cache_clear()
    assert get_activation_map() == {}, "probe premise: the helper's internal map must be empty"
    assert REAL_ACTIVATION_MAP["limit"], "probe premise: the context map must still be populated"

    stored = _config(None)
    payload = browser_payload(parse_shelf(render_shelf()))
    for key, value in payload.items():
        source = "SERVER_NAME" if key == "OLD_SERVER_NAME" else key
        assert value == stored.get(source, {}).get("value", ""), f"{key} would change from {stored.get(source, {}).get('value')!r} to {value!r}"


def test_workflows_never_renders_a_row(render_shelf):
    """`workflows` is resource-backed but has zero multisite settings, so the settings-driven
    loop drops it. A hardcoded row list is exactly how it would sneak back in."""
    parser = parse_shelf(render_shelf())
    assert "workflows" not in parser.rows
    for zero_multisite in ("backup", "certificates", "db", "geoip", "jobs", "pro", "redis", "templates", "workflows"):
        assert zero_multisite not in parser.rows


def test_every_shelf_eligible_plugin_renders_a_row(render_shelf):
    """The complement of the test above: the loop must not silently drop a plugin that does
    have multisite settings."""
    parser = parse_shelf(render_shelf())
    expected = {plugin for plugin, data in REAL_PLUGINS.items() if get_filtered_settings(data["settings"], False)}
    assert set(parser.rows) == expected


# --------------------------------------------------------------------------------------
# The control shapes of D2's table, each on the real plugin that has that shape.
# --------------------------------------------------------------------------------------


def test_check_setting_renders_a_switch_with_an_adjacent_inactive_fallback(render_shelf):
    """An unchecked checkbox posts NOTHING, so the fallback is not optional -- and it must sit
    immediately after its own box: `request.form.to_dict()` keeps the FIRST value, so a
    fallback moved to the end of the form would land after the trailing control inputs and a
    switched-off USE_UI would lose to the stale control value."""
    row = parse_shelf(render_shelf()).rows["brotli"]
    tags = [(tag, attrs) for tag, attrs in row["tags"] if attrs.get("name") == "USE_BROTLI"]
    assert len(tags) == 2
    (first_tag, first_attrs), (second_tag, second_attrs) = tags
    assert first_tag == "input" and first_attrs.get("type") == "checkbox"
    assert second_tag == "input" and second_attrs.get("type") == "hidden"
    assert second_attrs["value"] == "no"
    # Adjacent: nothing carrying a name may sit between the two.
    start, stop = row["tags"].index(tags[0]) + 1, row["tags"].index(tags[1])
    assert not [attrs for _, attrs in row["tags"][start:stop] if attrs.get("name")]


def test_switch_is_checked_and_posts_the_current_value_when_already_active(render_shelf):
    """A save that touches nothing must write nothing new, so an already-on switch carries the
    STORED value, not a canonical one."""
    config = {"USE_ANTIBOT": {"value": "no", "method": "ui"}, "USE_BROTLI": {"value": "yes", "method": "ui"}}
    row = parse_shelf(render_shelf(config=config)).rows["brotli"]
    box = next(attrs for tag, attrs in row["tags"] if attrs.get("type") == "checkbox")
    assert "checked" in box
    assert box["value"] == "yes"


def test_switch_is_unchecked_and_offers_the_active_value_when_inactive(render_shelf):
    row = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "no", "method": "ui"}})).rows["brotli"]
    box = next(attrs for tag, attrs in row["tags"] if attrs.get("type") == "checkbox")
    assert "checked" not in box
    assert box["value"] == "yes"


def test_multi_key_plugin_renders_one_switch_and_posts_every_declared_key(render_shelf):
    """`limit` declares USE_LIMIT_REQ + USE_LIMIT_CONN, both defaulting to "yes". Posting only
    the first would leave the second in scope and unposted -- its row deleted, its "yes"
    default restored, the connection limiter silently back on."""
    row = parse_shelf(render_shelf()).rows["limit"]
    boxes = [attrs for _, attrs in row["tags"] if attrs.get("type") == "checkbox"]
    assert len(boxes) == 1, "one switch per row, whatever the key count"
    assert set(row["posts"]) == _expected_scope("limit")
    siblings = [attrs for _, attrs in row["tags"] if "data-shelf-sibling" in attrs]
    assert siblings, "the non-first declared keys must render as siblings the JS can flip"
    for sibling in siblings:
        assert sibling["data-shelf-inactive"] == REAL_ACTIVATION_MAP["limit"][sibling["name"]]


def test_multiselect_and_multiple_activation_keys_post_nothing(render_shelf):
    """Locked with the PO: a count and a chevron, never a switch. `_in_scope` base-matches, so
    claiming REDIRECT_TO would drag every stored REDIRECT_TO_<n> into scope for a row that
    posts none of them."""
    parser = parse_shelf(
        render_shelf(config={"REDIRECT_TO": {"value": "https://a/", "method": "ui"}, "REDIRECT_TO_1": {"value": "https://b/", "method": "ui"}})
    )
    for plugin_id in ("redirect", "country"):
        assert parser.rows[plugin_id]["posts"] == []
        assert parser.rows[plugin_id]["attrs"]["data-shelf-kind"] == "delegated"


def test_select_with_several_remaining_values_renders_a_picker(render_shelf):
    """USE_ANTIBOT is a 9-value select; a switch cannot express it. The <select> is itself the
    postable input -- a real select always posts, so it needs no fallback."""
    row = parse_shelf(render_shelf(config={"USE_ANTIBOT": {"value": "captcha", "method": "ui"}})).rows["antibot"]
    assert row["attrs"]["data-shelf-kind"] == "picker"
    selects = [attrs for tag, attrs in row["tags"] if tag == "select"]
    assert len(selects) == 1 and selects[0]["name"] == "USE_ANTIBOT"
    options = [attrs for tag, attrs in row["tags"] if tag == "option"]
    assert {option["value"] for option in options} == set(REAL_PLUGINS["antibot"]["settings"]["USE_ANTIBOT"]["select"])
    assert [option for option in options if "selected" in option][0]["value"] == "captcha"


def test_free_text_activation_keys_render_an_opener_and_post_nothing(render_shelf):
    """The §D2/T1 contradiction, resolved at the scope rather than in the markup: `type`/`regex`
    admit every string, so no active value is derivable and the shelf must not invent one.

    Posting the stored value back to keep the keys in scope was the first answer and it was worse
    than the deletion it avoided -- `check_variables` normalises CRLF and `edit_service` trims
    (`common_utils.py:163`; `text` is not in `NO_TRIM_TYPES`), so a multi-line INJECT_BODY comes
    back changed, `_is_default_value` stops matching the global, and config_save materialises a
    real `ui` row that permanently decouples the service from it. `shelf_plugin_scope` now drops
    `text` at source, so the row owns nothing and posts nothing, exactly as §D2 said."""
    config = {"INJECT_BODY": {"value": "<b>hi</b>\r\n", "method": "ui"}, "INJECT_HEAD": {"value": "", "method": "ui"}}
    row = parse_shelf(render_shelf(config=config)).rows["inject"]
    assert row["attrs"]["data-shelf-kind"] == "opener"
    assert row["posts"] == [] == list(_expected_scope("inject", config))
    assert [attrs for _, attrs in row["tags"] if attrs.get("name")] == [], "an opener must emit no named input at all"


# No PRO plugin ships in this repo (`find src -name plugin.json -not -path "src/common/core/*"`
# is empty), so the licence gate at services.py:530-531 and this partial's `pro_locked` have no
# real manifest to exercise. A minimal stand-in is the only way to reach them; it is shaped
# exactly like a core `check` plugin so the ONLY thing under test is the `type: "pro"` gate.
PRO_PLUGIN = {
    "id": "waf_extra",
    "name": "WAF Extra",
    "type": "pro",
    "stream": "yes",
    "version": "1.0",
    "settings": {"USE_WAF_EXTRA": {"id": "use-waf-extra", "context": "multisite", "default": "no", "type": "check", "label": "WAF Extra"}},
}


@pytest.mark.parametrize("licensed", [False, True])
def test_a_pro_plugin_is_postable_only_with_an_active_licence(licensed, render_shelf):
    """Without a licence every field renders disabled, so claiming the key in scope would
    delete its row on the first save. The row must go quiet, not half-quiet."""
    plugins = REAL_PLUGINS | {"waf_extra": PRO_PLUGIN}
    parser = parse_shelf(render_shelf(plugins=plugins, is_pro_version=licensed))
    row = parser.rows["waf_extra"]
    expected = shelf_plugin_scope(
        "waf_extra",
        PRO_PLUGIN,
        _config(None),
        global_page=False,
        is_pro_version=licensed,
        blacklisted=get_blacklisted_settings(False),
        activation_map=REAL_ACTIVATION_MAP,
    )
    assert set(row["posts"]) == expected
    assert expected == ({"USE_WAF_EXTRA"} if licensed else set())
    assert row["attrs"]["data-shelf-kind"] == ("switch" if licensed else "locked")
    # An unlicensed PRO plugin must never read live, whatever its settings say.
    assert row["attrs"]["data-shelf-on"] == "false"


def test_always_on_plugins_render_no_control(render_shelf):
    parser = parse_shelf(render_shelf())
    for plugin_id in ("ssl", "headers", "misc", "sessions", "general"):
        assert parser.rows[plugin_id]["attrs"]["data-shelf-kind"] == "always"
        assert parser.rows[plugin_id]["posts"] == []


def test_stream_service_locks_http_only_plugins(render_shelf):
    """`plugin_data["stream"]` has three values and only the literal "no" excludes; a `partial`
    plugin must keep its switch."""
    parser = parse_shelf(render_shelf(config={"SERVER_TYPE": {"value": "stream", "method": "ui"}}))
    assert parser.rows["brotli"]["attrs"]["data-shelf-kind"] == "locked"
    assert parser.rows["brotli"]["posts"] == []
    assert parser.rows["limit"]["attrs"]["data-shelf-kind"] == "switch"


def test_stream_locked_rows_say_why(render_shelf):
    """`errors` and `headers` declare `extensions.activation: "always"` AND `stream: no`, so
    they are the only case where the stream branch is not redundant with the empty scope:
    without it running FIRST the row would claim "Always on" on an L4 service where the
    plugin's confs are never emitted."""
    for plugin_id in ("errors", "headers"):
        assert REAL_ACTIVATION_MAP[plugin_id] == "always", "fixture premise"
        assert REAL_PLUGINS[plugin_id]["stream"] == "no", "fixture premise"
    parser = parse_shelf(render_shelf(config={"SERVER_TYPE": {"value": "stream", "method": "ui"}}))
    for plugin_id in ("brotli", "errors", "headers"):
        row = parser.rows[plugin_id]
        assert row["attrs"]["data-shelf-kind"] == "locked", f"{plugin_id} is stream: no"
        assert english("tooltip.stream_support.no") in row.get("text", []), f"{plugin_id} gives no reason"
    # An http service keeps them all, and `partial` is never excluded on either.
    http = parse_shelf(render_shelf())
    assert http.rows["headers"]["attrs"]["data-shelf-kind"] == "always"
    assert english("tooltip.stream_support.no") not in http.rows["brotli"].get("text", [])


def test_a_non_ui_editable_method_leaves_the_row_unpostable(render_shelf):
    config = {"USE_BROTLI": {"value": "yes", "method": "scheduler"}}
    row = parse_shelf(render_shelf(config=config)).rows["brotli"]
    assert row["posts"] == []
    assert row["attrs"]["data-shelf-kind"] == "locked"


# --------------------------------------------------------------------------------------
# Control keys -- the surface must post them itself, because restore_unowned_settings never
# restores a `restore_skip` key.
# --------------------------------------------------------------------------------------


def test_service_page_posts_every_control_key_after_the_shelf_body(render_shelf):
    """Omitting IS_DRAFT publishes a draft service; omitting SERVER_NAME *and*
    OLD_SERVER_NAME makes edit_service raise IndexError inside the executor thread. They must
    come after the body: first-value-wins is what lets the `ui` plugin's USE_UI switch beat
    the trailing USE_UI fallback."""
    parser = parse_shelf(render_shelf(config={"SERVER_NAME": {"value": "app.example.com"}, "IS_DRAFT": {"value": "yes"}}))
    outside = dict((name, position) for position, name in parser.outside)
    assert set(outside) == set(control_keys(False))
    last_row_position = max(row["position"] for row in parser.rows.values())
    assert min(outside.values()) > last_row_position


def test_the_service_mode_control_key_carries_the_stored_declaration(render_shelf):
    """The hidden input has to carry the STORED value, not an empty string.

    SERVICE_MODE is blacklisted, so `check_variables` drops it from `variables_to_check` ONLY
    because the posted value equals `db_config` (routes/services.py compares them before the
    call). An empty or wrong value would take the other branch and be refused as "not editable"
    on every ordinary save -- and the row would be deleted, which is the defect this key was
    added to `control_keys()` to fix.
    """
    html = render_shelf(config={"SERVICE_MODE": {"value": "redirect_only"}})
    emitted = re.search(r'<input type="hidden"\s+name="SERVICE_MODE"\s+value="([^"]*)"', html)
    assert emitted, "the service form no longer posts SERVICE_MODE -- an ordinary save now deletes the declaration"
    assert emitted.group(1) == "redirect_only"


def test_the_service_mode_control_key_falls_back_to_standard(render_shelf):
    """A service that never declared a mode posts the setting's own default, not "".

    `get_config(full=True)` always materialises SERVICE_MODE from `misc/plugin.json`, so this is
    what an ordinary service renders.
    """
    emitted = re.search(r'<input type="hidden"\s+name="SERVICE_MODE"\s+value="([^"]*)"', render_shelf())
    assert emitted and emitted.group(1) == "standard"


def test_global_page_posts_no_control_keys(render_shelf):
    """At global scope SERVER_NAME is the service LIST -- posting it would rewrite it."""
    parser = parse_shelf(render_shelf(global_page=True))
    assert parser.outside == []
    assert control_keys(True) == ()


def test_control_keys_are_emitted_even_when_readonly(render_shelf):
    """A hidden input is not disabled by a readonly page, and a crafted POST that omits
    IS_DRAFT still publishes the service."""
    parser = parse_shelf(render_shelf(is_readonly=True, config={"IS_DRAFT": {"value": "yes"}}))
    assert set(name for _, name in parser.outside) == set(control_keys(False))
    assert not any(row["posts"] for row in parser.rows.values())


def _include_closure(page_name, seen=None):
    """Every template reachable from `page_name` through literal `{% include "..." %}`.

    Transitive on purpose: the established shape is a one-line include of a per-mode partial
    (`service_settings.html` included one per pane), so T7 will almost certainly reach this shelf
    through a compose partial of its own rather than directly. A guard that greps the two page files for the literal name would go
    permanently silent on exactly that commit. Only literal includes are followed -- an
    `{% include some_var %}` would escape this, and none exists today.
    """
    seen = seen if seen is not None else set()
    if page_name in seen:
        return seen
    seen.add(page_name)
    path = TEMPLATES / page_name
    if not path.is_file():
        return seen
    for included in re.findall(r"{%-?\s*include\s+[\"']([^\"']+)[\"']", path.read_text(encoding="utf-8")):
        _include_closure(included, seen)
    return seen


_PANE_RX = re.compile(r'id="navs-modes-(?P<pane>[a-z]+)"[^>]*>(?P<body>.*?)</div>', re.DOTALL)
_JINJA_COMMENT_RX = re.compile(r"{#.*?#}", re.DOTALL)


def _markup(source):
    """The template minus its Jinja comments -- a comment naming `save-settings` (which the
    compose pane's header does, to say it must not use it) renders nothing and binds nothing."""
    return _JINJA_COMMENT_RX.sub("", source)


def _panes(page_name):
    """`{pane id: include closure}` for one host page's mode panes.

    Shape-sensitive by design: a page whose panes stop matching this regex returns nothing, and
    every caller asserts it found some. A silently-empty scan is how this file would go green
    while the page it guards changed underneath it.
    """
    source = (TEMPLATES / page_name).read_text(encoding="utf-8")
    panes = {}
    for match in _PANE_RX.finditer(source):
        closure = set()
        for included in re.findall(r"{%-?\s*include\s+[\"']([^\"']+)[\"']", match.group("body")):
            _include_closure(included, closure)
        panes[match.group("pane")] = closure
    return panes


def test_the_host_page_must_post_the_shelf_through_a_real_form():
    """A page that reaches this shelf must submit it with a REAL form, and must not hand it to
    the monolith's synthetic one.

    The monolith's `getFormFromSettings` ignored its `elem` argument and harvested fixed
    selectors -- `getTemplateContainer(currentTemplate)` and `$("div[id^='navs-plugins-']")` --
    so merely LOADING that file could not reach the shelf, and both host pages already loaded it
    for raw mode. The hazard is the TRIGGER: the
    monolith binds `$(".save-settings").on("click", ...)` (:2025), calls `getFormFromSettings`
    (:2200) and submits it natively (:2214). Copy that class onto a compose Save button and
    `currentMode === "compose"` matches no branch (:1203-1325), so the POST carries only
    csrf_token + IS_DRAFT + OLD_SERVER_NAME while routes/services.py still hands it the full
    shelf scope -- every in-scope key unposted, every one of them deleted.

    SCOPED TO THE SHELF'S OWN PANE, not to the whole page. The original form of this guard
    banned `save-settings` anywhere in the closure while the monolith loaded, which no page can
    satisfy: raw mode still saves THROUGH the monolith, so
    models/plugins_settings_raw.html carries that class by necessity. What actually keeps it
    harmless is that it lives in a different `tab-pane`, which is `display:none` while compose
    is active -- so the reachable-button test is per pane, plus a page-level check that no such
    button sits outside the panes where it would be clickable from compose."""
    for page_name in ("service_settings.html", "global_settings.html"):
        panes = _panes(page_name)
        assert panes, f"{page_name}: the pane scanner matched nothing -- its markup shape changed"
        shelf_panes = [pane for pane, closure in panes.items() if "models/compose_shelf.html" in closure]
        if not shelf_panes:
            continue
        source = _markup((TEMPLATES / page_name).read_text(encoding="utf-8"))
        for pane in shelf_panes:
            sources = {name: _markup((TEMPLATES / name).read_text(encoding="utf-8")) for name in panes[pane] if (TEMPLATES / name).is_file()}
            blob = "\n".join(sources.values())
            assert "<form" in blob, f"{page_name}#{pane} reaches the shelf but renders no form to post it"
            offenders = [name for name, text in sources.items() if "save-settings" in text]
            assert not offenders, f"{page_name}#{pane} carries save-settings in {offenders}: the shelf would be submitted through getFormFromSettings"
        # Outside every pane -- a floating or sticky Save rendered by the page body itself stays
        # clickable while the compose pane is the visible one.
        outside = _PANE_RX.sub("", source)
        assert "save-settings" not in outside, f"{page_name} renders a save-settings button outside the mode panes"


# --------------------------------------------------------------------------------------
# Folding and filters
# --------------------------------------------------------------------------------------


def test_folded_rows_are_hidden_with_display_none_only(render_shelf):
    """Detaching or rebuilding a folded row stops its hidden inputs posting while its keys
    stay in scope, which deletes them. The fold is a style, never a DOM edit."""
    parser = parse_shelf(render_shelf())
    folded = [row for row in parser.rows.values() if "data-shelf-folded" in row["attrs"]]
    assert folded, "an all-defaults service has inactive plugins to fold"
    for row in folded:
        assert row["attrs"]["style"].replace(" ", "") == "display:none"
        assert set(row["attrs"]) & {"hidden", "disabled"} == set()
    # A folded row that is in scope still posts every one of its keys -- `brotli` defaults to
    # "no", so it is folded, and it is the case that would silently lose its row.
    brotli = parser.rows["brotli"]
    assert "data-shelf-folded" in brotli["attrs"]
    assert set(brotli["posts"]) == _expected_scope("brotli")


def test_the_shelf_script_only_ever_hides_rows():
    """The fold and the filter must be `display:none` and nothing else. A `remove()`,
    `detach()` or `innerHTML` rebuild stops a row's hidden inputs posting while its keys stay
    in scope, and `save_config` deletes every in-scope key the form did not post. There is no
    JS test framework in this repo, so this reads the source -- crude, but it fails on exactly
    the edit that would cause the data loss."""
    source = (REPO_ROOT / "src" / "ui" / "app" / "static" / "js" / "components" / "compose-shelf.js").read_text(encoding="utf-8")
    body = "\n".join(line for line in source.splitlines() if not line.strip().startswith("//"))
    assert "row.style.display" in body, "the row visibility pass must be a display change on the row itself"
    for forbidden in (".remove(", ".detach(", "innerHTML", "removeChild", "replaceChildren", ".disabled =", 'setAttribute("disabled', "removeAttribute"):
        assert forbidden not in body, f"the shelf script must not {forbidden} a row"


def test_rows_carry_the_filter_facets(render_shelf):
    config = {"USE_BROTLI": {"value": "yes", "method": "ui"}}
    parser = parse_shelf(render_shelf(config=config))
    assert parser.rows["brotli"]["attrs"]["data-shelf-on"] == "true"
    assert parser.rows["brotli"]["attrs"]["data-shelf-changed"] == "true"
    assert parser.rows["gzip"]["attrs"]["data-shelf-on"] == "false"
    assert parser.rows["gzip"]["attrs"]["data-shelf-changed"] == "false"


def test_shelf_renders_counts_and_the_three_way_filter(render_shelf):
    html = render_shelf()
    assert 'data-shelf-filter="on"' in html and 'data-shelf-filter="all"' in html and 'data-shelf-filter="changed"' in html
    assert 'id="compose-shelf-counts"' in html


def test_attachment_makes_a_resource_backed_plugin_read_live(render_shelf):
    """`is_plugin_active_for_service` short-circuits on an attached resource, so the dot must
    say live even with USE_REVERSE_PROXY=no -- while the switch, which reflects the setting
    itself, stays off so an untouched save writes nothing."""
    attachments = {"upstream": {"items": [{"id": "pool"}], "error": None}}
    row = parse_shelf(render_shelf(attachments=attachments)).rows["reverseproxy"]
    assert row["attrs"]["data-shelf-on"] == "true"
    box = next(attrs for _, attrs in row["tags"] if attrs.get("type") == "checkbox")
    assert "checked" not in box


# --------------------------------------------------------------------------------------
# The provenance ladder (plan D3, T4). The conditions OVERLAP, so what is under test here
# is the ORDER as much as the predicates: `from <tpl>` and `default` both hold on a
# template overlay, `from global` and `default` both hold on an inherited untouched
# default, `edited here` and `managed via api` both hold on a service's own `api` row.
# --------------------------------------------------------------------------------------


def chip_of(parser, plugin_id):
    """The one provenance chip on a row, as ``(rung, mixed, per-key breakdown)``.

    ``None`` when the row carries no chip at all -- a real state (an always-on plugin
    declares no activation key, so there is nothing whose provenance could be reported)
    and one several mutations below collapse INTO, which is why it is a value rather than
    an exception."""
    row = parser.rows[plugin_id]
    chips = [attrs for _, attrs in row["tags"] if attrs.get("data-shelf-provenance")]
    assert len(chips) <= 1, f"{plugin_id}: {len(chips)} chips, the ladder must yield exactly one"
    if not chips:
        return None
    return (chips[0]["data-shelf-provenance"], "data-shelf-provenance-mixed" in chips[0], chips[0]["data-shelf-provenance-keys"])


def test_from_global_and_default_are_told_apart_by_the_method_not_by_the_value(render_shelf):
    """`entry["global"] == True` does NOT mean "from global": `get_config` seeds every
    declared setting with `global: True, method: "default"` (config_read.py:310-316), so a
    plain untouched plugin default satisfies it too. `method != "default"` is the only term
    that separates them, and without it the `default` chip never renders at all.

    The second half is the defect the per-plugin page ships today: `plugin_settings_body.html:85`
    tests `setting_value != setting_default` instead, so a global explicitly set BACK to the
    plugin default renders no chip -- the service is coupled to a global someone is actively
    managing and the UI says nothing. `USE_BROTLI` defaults to "no", so the second case is a
    `ui`-method global whose value is exactly the default: a value comparison cannot see it."""
    untouched = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "no", "method": "default", "global": True}}))
    assert chip_of(untouched, "brotli") == ("default", False, "USE_BROTLI: Default")

    explicit = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "no", "method": "ui", "global": True}}))
    assert chip_of(explicit, "brotli") == ("global", False, "USE_BROTLI: From global")

    differing = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "yes", "method": "ui", "global": True}}))
    assert chip_of(differing, "brotli") == ("global", False, "USE_BROTLI: From global")


@pytest.mark.parametrize("inherited", [False, True], ids=["service-overlay", "global-overlay"])
def test_a_template_overlay_outranks_both_global_and_default(inherited, render_shelf):
    """A template overlay is written with `method: "default"` (config_read.py:353, :398), so it
    satisfies the `default` rung too -- and it OVERWRITES an inherited global entry, blocked
    only by a service's own non-default row (config_read.py:392). Real precedence is
    own row > template > global inheritance > plugin default, so a ladder that reached
    `default` (or `global`) first would mislabel every templated service.

    Both overlay shapes are exercised: the per-service one carries `global: False` (shape H)
    and the global-level one `global: True` (shape G)."""
    config = {"USE_BROTLI": {"value": "yes", "method": "default", "global": inherited, "template": "low"}}
    parser = parse_shelf(render_shelf(config=config))
    assert chip_of(parser, "brotli") == ("template", False, "USE_BROTLI: From template")


def test_an_own_api_row_reads_managed_via_api_rather_than_edited_here(render_shelf):
    """Both hold: `api` IS in EDITABLE_METHODS (app/utils.py:138-139), so a service's own `api`
    row is simultaneously "edited here" and "managed via api". The api rung wins because the
    operator can change it here but whatever writes it through the API will write it again --
    and that is what the shipped per-plugin page's badge already says
    (plugin_settings_body.html:69-77)."""
    parser = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "yes", "method": "api", "global": False}}))
    assert chip_of(parser, "brotli") == ("api", False, "USE_BROTLI: Managed via API")
    # ...and a ui/wizard row, which only the `edited here` rung matches, still reaches it.
    for method in ("ui", "wizard"):
        edited = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "yes", "method": method, "global": False}}))
        assert chip_of(edited, "brotli") == ("edited", False, "USE_BROTLI: Edited here"), method


def test_an_attachment_outranks_every_per_key_rung(render_shelf):
    """The seventh source the read model cannot see: `src/common/gen/main.py:142-149` expands
    attached redirects and upstreams into flat settings at GENERATION time, so `get_config`
    reports REDIRECT_TO empty while the redirect is live. A per-key chip would say `default`
    on a row that is demonstrably doing something.

    Derived as the disagreement between `is_plugin_active_for_service` and `is_plugin_active`,
    which differ on exactly the attachment short-circuit (plugin_activation.py:40-42) -- the
    same row with no attachment must fall straight back to the per-key ladder."""
    attached = parse_shelf(render_shelf(attachments={"redirect": {"items": [{"id": "r1"}], "error": None}}))
    assert chip_of(attached, "redirect") == ("attachment", False, "REDIRECT_TO: Default")

    detached = parse_shelf(render_shelf(attachments={"redirect": {"items": [], "error": "workflows API is gone"}}))
    assert chip_of(detached, "redirect") == ("default", False, "REDIRECT_TO: Default")

    # A plugin with no resource family is never attributed to one, whatever is attached.
    assert chip_of(attached, "brotli") == ("default", False, "USE_BROTLI: Default")


def test_clone_outranks_every_db_derived_rung(render_shelf):
    """`clone` is not a DB field: `routes/services.py:1001` injects it on /services/new?clone=,
    and that page rewrites every rendered method to "default"
    (plugin_settings_body.html:21-27) -- so every DB-derived rung collapses there and dropping
    this one loses the page's only "this differs from the source" signal.

    Unreachable from the shelf TODAY (D0.1 defers /services/new to its own slice, so the shelf
    is the edit surface only), which is exactly why it is pinned here: the rung costs one
    branch, and the slice that reuses this partial for creation would otherwise lose the chip
    silently rather than visibly."""
    config = {"USE_BROTLI": {"value": "yes", "method": "ui", "global": True, "clone": True}}
    parser = parse_shelf(render_shelf(config=config))
    assert chip_of(parser, "brotli") == ("clone", False, "USE_BROTLI: Cloned")


def test_a_row_the_scope_refused_says_who_set_it(render_shelf):
    """scheduler / autoconf / manual on this page's own scope match NO other rung, so without
    an explicit one the row falls off the end of the ladder and renders bare -- on precisely
    the row the operator most needs an explanation for, since it is the one
    `shelf_plugin_scope` refused to make postable.

    The `managed` rung uses the SAME `global_page or not entry["global"]` term as the scope's
    `disabled` formula, so the two cannot drift: chip `managed` <=> kind `locked`."""
    for method in ("scheduler", "autoconf", "manual"):
        parser = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "yes", "method": method, "global": False}}))
        assert chip_of(parser, "brotli") == ("managed", False, "USE_BROTLI: Set externally"), method
        assert parser.rows["brotli"]["attrs"]["data-shelf-kind"] == "locked"
        assert parser.rows["brotli"]["posts"] == []
        # The method itself is named, not just "somebody else".
        # the chip names the method inside its own translated text now, not in a data-i18n-options
        assert english("compose.provenance.managed", method=method) in parser.rows["brotli"].get("text", []), method


def test_no_rendered_row_is_ever_left_bare(render_shelf):
    """The complement of the test above: every method a stored row can carry must land on some
    rung. A ladder missing one leaves that row with no chip at all, and "no chip" is a state
    the shelf legitimately has -- so the exact set of chipless rows is pinned rather than
    merely counted, or a mutation that drops a rung would hide inside it.

    The six are the always-on plugins that declare no activation key at all (`extensions.
    activation: "always"` with no USE_<ID>/USE_<NAME> setting, plus the synthesized `general`):
    there is nothing whose provenance could be reported, and the row already says "Always on"."""
    for method in ("default", "ui", "api", "wizard", "scheduler", "autoconf", "manual"):
        for global_flag in (False, True):
            parser = parse_shelf(render_shelf(config={"USE_BROTLI": {"value": "yes", "method": method, "global": global_flag}}))
            assert chip_of(parser, "brotli") is not None, f"{method} global={global_flag} reaches no rung"
    parser = parse_shelf(render_shelf())
    assert sorted(plugin_id for plugin_id in parser.rows if chip_of(parser, plugin_id) is None) == [
        "errors",
        "general",
        "headers",
        "misc",
        "sessions",
        "ssl",
    ]


def test_global_scope_has_no_from_global_rung(render_shelf):
    """There is nothing to inherit from on /global-settings, so an explicitly set global reads
    `edited here` there and `from global` only on a service page. Same
    `global_page or not entry["global"]` asymmetry `shelf_plugin_scope` and
    plugin_settings_body.html:20 use for `disabled`, so the chip and the control agree."""
    config = {"USE_BROTLI": {"value": "yes", "method": "ui", "global": True}}
    assert chip_of(parse_shelf(render_shelf(config=config, global_page=True)), "brotli") == ("edited", False, "USE_BROTLI: Edited here")
    assert chip_of(parse_shelf(render_shelf(config=config)), "brotli") == ("global", False, "USE_BROTLI: From global")


def test_a_multi_key_row_shows_the_strongest_rung_and_says_the_keys_disagree(render_shelf):
    """A shelf row covers a WHOLE PLUGIN. `limit` declares three keys, and they can resolve
    from three different places at once. The chip reports the strongest rung the ladder
    reached and marks itself `mixed` with the full per-key breakdown, because an unqualified
    "edited here" over three keys would claim a precision the data does not carry."""
    config = {
        "USE_LIMIT_REQ": {"value": "no", "method": "ui", "global": False},
        "USE_LIMIT_REQ_GLOBAL": {"value": "no", "method": "default", "global": True},
        "USE_LIMIT_CONN": {"value": "yes", "method": "ui", "global": True},
    }
    rung, mixed, detail = chip_of(parse_shelf(render_shelf(config=config)), "limit")
    assert (rung, mixed) == ("edited", True)
    assert detail == "USE_LIMIT_REQ: Edited here; USE_LIMIT_REQ_GLOBAL: Default; USE_LIMIT_CONN: From global"

    # Agreeing keys are NOT mixed -- otherwise the marker would be noise on every multi-key row.
    agreed = {key: {"value": "no", "method": "ui", "global": False} for key in REAL_ACTIVATION_MAP["limit"]}
    assert chip_of(parse_shelf(render_shelf(config=agreed)), "limit")[1] is False


CHANGED_CASES = [
    {"id": "untouched", "config": {}},
    {"id": "edited-here", "config": {"USE_BROTLI": {"value": "yes", "method": "ui", "global": False}}},
    {"id": "from-global", "config": {"USE_BROTLI": {"value": "yes", "method": "ui", "global": True}}},
    {"id": "template-overlay", "config": {"USE_BROTLI": {"value": "yes", "method": "default", "global": False, "template": "low"}}},
    {"id": "api-row", "config": {"USE_BROTLI": {"value": "yes", "method": "api", "global": False}}},
    {"id": "scheduler-row", "config": {"USE_BROTLI": {"value": "yes", "method": "scheduler", "global": False}}},
    {"id": "attachment", "config": {}, "attachments": {"redirect": {"items": [{"id": "r1"}], "error": None}}},
    {"id": "global-page", "config": {"USE_BROTLI": {"value": "yes", "method": "ui", "global": True}}, "global_page": True},
]


@pytest.mark.parametrize("case", CHANGED_CASES, ids=lambda case: case["id"])
def test_the_changed_filter_means_exactly_the_chip(case, render_shelf):
    """WHICH default "Changed" means, settled: not the plugin default -- from an attachment, a
    template, global settings, the API, or an edit here. Reading it off the chip is what makes
    the answer sayable at all, because `entry["default"]` is TWO different things (the plugin
    default on an inherited key, the GLOBAL VALUE on a service's own row,
    config_read.py:249), so `value != default` computes a different question per row.

    T3 shipped it as "any declared key has a non-default method", which disagreed with the
    chip on two rows: a template overlay carries `method: "default"` and an attachment-backed
    row has no stored key at all, so both read UNCHANGED while their chip said otherwise."""
    kwargs = {key: value for key, value in case.items() if key != "id"}
    parser = parse_shelf(render_shelf(**kwargs))
    for plugin_id, row in parser.rows.items():
        chip = chip_of(parser, plugin_id)
        expected = chip is not None and chip[0] != "default"
        assert (row["attrs"]["data-shelf-changed"] == "true") is expected, f"{plugin_id}: chip {chip}"


def test_the_chip_is_display_only(render_shelf):
    """ABSOLUTE CONSTRAINT: a chip may not move a key in or out of scope, and may not add an
    input. The whole provenance span must contribute nothing to the payload -- an in-scope key
    the form does not post is DELETED, and a key the form posts that the scope does not claim
    is a write nobody authorised."""
    cases = [
        {},
        {"config": {"USE_BROTLI": {"value": "yes", "method": "api", "global": False}}},
        {"config": {"USE_BROTLI": {"value": "yes", "method": "default", "global": False, "template": "low"}}},
        {"attachments": {"redirect": {"items": [{"id": "r1"}], "error": None}}},
        {"global_page": True},
    ]
    for kwargs in cases:
        parser = parse_shelf(render_shelf(**kwargs))
        for plugin_id, row in parser.rows.items():
            assert set(row["posts"]) == _expected_scope(plugin_id, kwargs.get("config"), global_page=kwargs.get("global_page", False))
        # Nothing the chip renders is a form control or carries a name.
        for row in parser.rows.values():
            inside = False
            for tag, attrs in row["tags"]:
                if attrs.get("class") == "shelf-provenance" or "shelf-chip" in (attrs.get("class") or ""):
                    inside = True
                if inside:
                    assert tag not in ("input", "select", "textarea", "button"), tag
                    assert not attrs.get("name"), attrs
                if tag == "a":  # the trailing chevron closes the provenance region
                    inside = False


def test_rendering_never_mutates_a_config_entry(render_shelf):
    """`get_config` hands out SHARED dict objects across services (config_read.py:193-202), and
    treating one as this row's own is what shipped the global-settings short-circuit bug fixed
    in e78f065b7. The ladder is pure reads -- no `entry | {...}`, no `.update()`, and no
    `entry["file_name"]` either, which is absent from three of the five entry shapes."""
    from copy import deepcopy

    config = _config({"USE_BROTLI": {"value": "yes", "method": "ui", "global": True}})
    before = deepcopy(config)
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    env.globals.update(
        plugin_text=lambda plugin_id, key, fallback="": fallback,  # the i18n.py helpers, English-only here
        setting_text=lambda setting_id, field, fallback="": fallback,
        url_for=lambda endpoint, **kwargs: "/" + endpoint,
        get_filtered_settings=get_filtered_settings,
        is_plugin_active=is_plugin_active,
        is_plugin_active_for_service=is_plugin_active_for_service,
        is_editable_method=is_editable_method,
        plugin_types=PLUGIN_TYPES,
    )
    env.get_template("models/compose_shelf.html").render(
        plugins=REAL_PLUGINS,
        config=config,
        activation_map=REAL_ACTIVATION_MAP,
        shelf_plugin_scope=shelf_plugin_scope,
        control_keys=control_keys,
        blacklisted_settings=get_blacklisted_settings(False),
        global_page=False,
        is_pro_version=False,
        is_readonly=False,
        service_id="app.example.com",
        attachments={},
    )
    assert config == before


def test_every_ladder_rung_has_an_english_label():
    """New i18n keys go in en.json only (the en-only policy; the other locales are backfilled
    by a later translation pass). A rung whose key is missing renders its Jinja fallback in
    English forever and never gets translated, which is invisible until a translator looks."""
    source = (TEMPLATES / "models" / "compose_shelf.html").read_text(encoding="utf-8")
    provenance = json.loads((REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json").read_text(encoding="utf-8"))["compose"]["provenance"]
    # The chip's `data-i18n` interpolates the rung, so the key set IS the ladder. Read both
    # off the template rather than transcribed, or a new rung drifts past this silently.
    ladder = set(json.loads(re.search(r"set provenance_ladder = (\[[^\]]+\])", source).group(1).replace("'", '"')))
    assert ladder == set(provenance), f"missing en.json keys: {sorted(ladder - set(provenance))}"
    assert ladder == set(re.findall(r'^\s+"([a-z]+)": \{"icon"', source, re.M)), "every rung needs an icon/class/title too"
    assert "{{method}}" in provenance["managed"], "the externally-set chip must name the method that set it"


# ---------------------------------------------------------------- design tiles, type filter, fold
def _tiles(html):
    """{label: value} of the four totals over the shelf, in order."""
    block = html.split('id="compose-shelf-tiles"', 1)[1].split('id="compose-shelf"', 1)[0]
    labels = re.findall(r'class="bw-raw-tile-label">([^<]*)<', block)
    values = re.findall(r'class="bw-raw-tile-value">([^<]*)<', block)
    return list(zip((label.strip() for label in labels), (int(value) for value in values)))


def test_tiles_are_read_off_the_rows(render_shelf):
    html = render_shelf(
        global_page=True,
        config={"SERVER_NAME": {"value": "a.example.com default-server b.example.com", "method": "scheduler", "global": True}},
    )
    parser = parse_shelf(html)
    rows = parser.rows.values()
    total = len(rows)
    on = sum(1 for row in rows if row["attrs"]["data-shelf-on"] == "true")
    tiles = _tiles(html)
    assert [value for _label, value in tiles] == [total, on, total - on, 2], "the reserved default-server is not a service"


def test_service_tile_counts_overridden_rows(render_shelf):
    html = render_shelf(config={"USE_ANTIBOT": {"value": "captcha", "method": "ui", "global": False}})
    changed = sum(1 for row in parse_shelf(html).rows.values() if row["attrs"]["data-shelf-changed"] == "true")
    assert changed >= 1
    assert _tiles(html)[-1][1] == changed


def test_rows_fold_with_inline_display_none_only(render_shelf):
    """Bootstrap's `d-flex` is `display:flex !important` and beat the fold's inline `display: none`,
    so every folded row showed. The row gets its flex from settings.css instead."""
    html = render_shelf()
    for match in re.finditer(r"<div class=\"([^\"]*\bshelf-row\b[^\"]*)\"", html):
        assert "d-flex" not in match.group(1).split()
    assert 'data-shelf-folded style="display: none"' in html


def test_type_filter_never_posts(render_shelf):
    html = render_shelf(plugins={**REAL_PLUGINS, "extplug": {**REAL_PLUGINS["antibot"], "type": "external"}})
    select = re.search(r"<select[^>]*id=\"compose-shelf-type\"[^>]*>", html)
    assert select and " name=" not in select.group(0)
    for row in parse_shelf(html).rows.values():
        assert row["attrs"].get("data-shelf-type")
