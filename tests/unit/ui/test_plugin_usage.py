"""The Plugins usage page, design port part A, lane P-PLUGINS-USAGE (wave 29). Rows PL-3, PL-4 and PL-7 of `report-DESIGN-SYNC2-A.md`.

The page lists, for one plugin, every service that uses it (own values or inherited, running or not), and a Global tab with every
plugin and how many services run, override or inherit it. A hundred services must not mean a hundred API calls or a hundred rows: the
server reads the settings and the services once, and cuts the rows into pages.

Four halves, like the other design-port tests:

- the model (`routes/plugin_usage.py`): own value or inherited, own on/off or global, running or not;
- the route: one settings read and one services read, whatever the number of services, paged, sorted, filtered;
- the markup, rendered for real over a stub of the dashboard shell;
- the script and the plugin list (`plugin-settings-nav.js`, `plugin-usage.js`), the REAL files run over a ``domino`` document.
  Skipped when node or ``domino`` is absent: point ``BW_TEST_DOMINO`` at a ``domino`` package. Skipped, it proves nothing.

``BW_USAGE_UI_ROOT`` points the whole file at another copy of ``src/ui/app`` (used to run it against the tree without the page, for the
RED proof).
"""

import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from shutil import which
from subprocess import run
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from flask import Flask
from jinja2 import ChainableUndefined, ChoiceLoader, DictLoader, Environment, FileSystemLoader

REPO_ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_USAGE_UI_ROOT") or REPO_ROOT / "src" / "ui" / "app")
TEMPLATES = APP / "templates"
SCRIPT_PAGE = APP / "static" / "js" / "pages" / "plugin-usage.js"
SCRIPT_LIST = APP / "static" / "js" / "components" / "plugin-settings-nav.js"
STYLE = APP / "static" / "css" / "pages" / "plugin-usage.css"
EN_JSON = REPO_ROOT / "src" / "ui" / "app" / "static" / "locales" / "en.json"
DOMINO = Path(os.environ.get("BW_TEST_DOMINO") or REPO_ROOT / "node_modules" / "domino")
needs_dom = pytest.mark.skipif(which("node") is None or not DOMINO.is_dir(), reason="node and a domino package are required (BW_TEST_DOMINO)")

sys.path.insert(0, str(REPO_ROOT / "src" / "ui"))
from app.api_client import ApiClientError  # noqa: E402

EN = json.loads(EN_JSON.read_text(encoding="utf-8"))


def _english(key, **variables):
    node = EN
    for part in key.split("."):
        node = node[part]
    return re.sub(r"{{(\w+)}}", lambda match: str(variables.get(match.group(1), "")), node)


def _flat(tree, prefix=""):
    for key, value in tree.items():
        if isinstance(value, dict):
            yield from _flat(value, f"{prefix}{key}.")
        else:
            yield f"{prefix}{key}"


KEYS = set(_flat(EN))


# ---------------------------------------------------------------------------------------------
# Fixtures: a few plugins, a settings read as the API answers it with `full=False`, and services
# ---------------------------------------------------------------------------------------------
def _setting(context="multisite", default="", **extra):
    return {"context": context, "default": default, "id": "x", "label": "x", "help": "", "type": "text", "regex": "^.*$", **extra}


PLUGINS = {
    "general": {
        "name": "General",
        "type": "core",
        "settings": {"SERVER_NAME": _setting(), "USE_TEMPLATE": _setting(), "SECURITY_MODE": _setting(default="block")},
    },
    "antibot": {
        "name": "Antibot",
        "type": "core",
        "settings": {"USE_ANTIBOT": _setting(default="no"), "ANTIBOT_TIME_RESOLVE": _setting(default="60")},
    },
    "limit": {
        "name": "Limit",
        "type": "core",
        "settings": {"USE_LIMIT_REQ": _setting(default="yes"), "USE_LIMIT_CONN": _setting(default="yes"), "LIMIT_REQ_RATE": _setting(default="2r/s")},
    },
    "errors": {"name": "Errors", "type": "core", "settings": {"INTERCEPTED_ERROR_CODES": _setting(default="400 404")}},
    "realip": {"name": "Real IP", "type": "core", "settings": {"USE_REAL_IP": _setting(context="global", default="no")}},
    "slack": {"name": "Slack alerts", "type": "external", "enabled": False, "settings": {"USE_SLACK": _setting(default="no")}},
    "empty": {"name": "No settings", "type": "core", "settings": {}},
}


def _row(value, *, own=True, method="ui", template=None):
    return {"value": value, "global": not own, "method": method, "default": "", "template": template}


def _config(**extra):
    config = {
        "USE_ANTIBOT": _row("yes", own=False),
        "SERVER_NAME": _row("a.test b.test c.test d.test e.test", own=False),
        # a: stored its own switch (off). b: stored another antibot value only. c: a copy of the global value, so not its own.
        # d: a template supplies "no", so not its own either, but it is what the service runs. e: only identity keys stored.
        "a.test_USE_ANTIBOT": _row("no"),
        "b.test_ANTIBOT_TIME_RESOLVE": _row("30"),
        "c.test_USE_ANTIBOT": _row("yes", own=False),
        "d.test_USE_ANTIBOT": _row("no", method="default", template="low"),
        "e.test_SERVER_NAME": _row("e.test"),
        "e.test_USE_TEMPLATE": _row("low"),
        "e.test_IS_DRAFT": _row("no"),
    }
    config.update(extra)
    return config


SERVICES = ["a.test", "b.test", "c.test", "d.test", "e.test"]


def _routes_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    name = "app.routes._plugin_usage_under_test"
    spec = importlib.util.spec_from_file_location(name, APP / "routes" / "plugin_usage.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, name: module}):
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def usage():
    return _routes_module()


def _use(model, plugin, service):
    return next(use for use in model[plugin]["uses"] if use["service"] == service)


# ---------------------------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------------------------
def test_a_stored_value_is_an_override_and_an_inherited_or_template_one_is_not(usage):
    catalog = usage.plugin_catalog(PLUGINS)
    model = usage.build_usage(catalog, _config(), SERVICES)

    assert {s: _use(model, "antibot", s)["over"] for s in SERVICES} == {"a.test": True, "b.test": True, "c.test": False, "d.test": False, "e.test": False}


def test_own_on_off_is_a_stored_switch_not_any_stored_value(usage):
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), _config(), SERVICES)

    assert {s: _use(model, "antibot", s)["own"] for s in SERVICES} == {"a.test": True, "b.test": False, "c.test": False, "d.test": False, "e.test": False}


def test_a_service_runs_what_it_runs_with_not_what_it_stored(usage):
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), _config(), SERVICES)

    # global on; a stored off; b inherits on; c inherits on; d is switched off by its template; e inherits on.
    assert {s: _use(model, "antibot", s)["on"] for s in SERVICES} == {"a.test": False, "b.test": True, "c.test": True, "d.test": False, "e.test": True}
    assert model["antibot"]["state"] == "on"
    assert (model["antibot"]["active"], model["antibot"]["disabled"]) == (3, 2)
    assert (model["antibot"]["over"], model["antibot"]["inherit"], model["antibot"]["own"]) == (2, 3, 1)


def test_identity_keys_a_service_always_stores_are_not_an_override_of_general(usage):
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), _config(), SERVICES)

    assert model["general"]["over"] == 0 and model["general"]["inherit"] == 5


def test_a_default_the_global_config_leaves_out_decides_when_nothing_is_stored(usage):
    config = {"SERVER_NAME": _row("a.test", own=False)}
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), config, ["a.test"])

    assert model["antibot"]["state"] == "off" and not _use(model, "antibot", "a.test")["on"]  # USE_ANTIBOT defaults to no
    assert model["limit"]["state"] == "on" and _use(model, "limit", "a.test")["on"]  # a manifest map: USE_LIMIT_REQ defaults to yes


def test_a_plugin_with_a_switch_map_is_on_when_any_declared_key_is(usage):
    config = {"USE_LIMIT_REQ": _row("no", own=False), "USE_LIMIT_CONN": _row("no", own=False), "a.test_USE_LIMIT_CONN": _row("yes")}
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), config, ["a.test", "b.test"])

    assert model["limit"]["state"] == "off"
    assert _use(model, "limit", "a.test")["on"] and _use(model, "limit", "a.test")["own"]
    assert not _use(model, "limit", "b.test")["on"]


def test_a_plugin_that_cannot_be_switched_off_is_always_on(usage):
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), _config(), SERVICES)

    assert model["errors"]["state"] == "always" and model["general"]["state"] == "always"  # a manifest "always", and no switch at all
    assert all(use["on"] and not use["own"] for use in model["errors"]["uses"])


def test_a_plugin_that_is_not_installed_runs_nowhere(usage):
    config = _config(USE_SLACK=_row("yes", own=False))
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), config, SERVICES)

    assert model["slack"]["state"] == "off" and model["slack"]["active"] == 0


def test_a_global_only_plugin_has_no_service_rows_and_a_plugin_without_settings_is_not_listed(usage):
    catalog = usage.plugin_catalog(PLUGINS)
    model = usage.build_usage(catalog, _config(), SERVICES)

    assert "empty" not in [plugin["id"] for plugin in catalog]
    assert model["realip"]["uses"] == [] and not next(p for p in catalog if p["id"] == "realip")["per_service"]


def test_the_longest_service_name_owns_a_key_when_one_name_starts_another(usage):
    config = {"app_USE_ANTIBOT": _row("yes"), "app_staging_USE_ANTIBOT": _row("no")}
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), config, ["app", "app_staging"])

    assert _use(model, "antibot", "app")["on"] and not _use(model, "antibot", "app_staging")["on"]
    assert _use(model, "antibot", "app")["own"] and _use(model, "antibot", "app_staging")["own"]


def test_a_numbered_setting_of_a_family_counts_for_its_plugin(usage):
    plugins = {"proxy": {"name": "Proxy", "type": "core", "settings": {"USE_PROXY": _setting(default="no"), "PROXY_URL": _setting(multiple="p")}}}
    model = usage.build_usage(usage.plugin_catalog(plugins), {"a.test_PROXY_URL_2": _row("/x")}, ["a.test"])

    assert _use(model, "proxy", "a.test")["over"] and not _use(model, "proxy", "a.test")["own"]


# ---------------------------------------------------------------------------------------------
# Query handling, filters, sort, pages
# ---------------------------------------------------------------------------------------------
def test_a_query_value_the_page_cannot_render_reads_as_unset(usage):
    catalog = usage.plugin_catalog(PLUGINS)
    query = usage.parse_query(
        {"tab": "nope", "plugin": "../../etc", "settings": "x", "onoff": "x", "state": "x", "sort": "x", "dir": "x", "per_page": "7", "page": "abc"}, catalog
    )

    assert (query["tab"], query["plugin"], query["settings"], query["onoff"], query["state"]) == ("services", "", "", "", "")
    assert (query["sort"], query["dir"], query["per_page"], query["page"]) == ("service", "asc", usage.DEFAULT_PER_PAGE, 1)


def test_the_page_opens_on_antibot_when_it_can_be_set_per_service_else_on_the_first_such_plugin(usage):
    catalog = usage.plugin_catalog(PLUGINS)

    assert usage.default_plugin(catalog) == "antibot"
    assert usage.default_plugin([p for p in catalog if p["id"] != "antibot"]) == "errors"  # alphabetical by name: Errors, General, Limit...


def _uses(usage, **query):
    model = usage.build_usage(usage.plugin_catalog(PLUGINS), _config(), SERVICES)
    full = usage.parse_query({k: str(v) for k, v in query.items()}, usage.plugin_catalog(PLUGINS))
    return [use["service"] for use in usage.filter_uses(model["antibot"]["uses"], full)]


def test_each_filter_cuts_the_rows_it_names(usage):
    assert _uses(usage, settings="over") == ["a.test", "b.test"]
    assert _uses(usage, settings="inherit") == ["c.test", "d.test", "e.test"]
    assert _uses(usage, onoff="own") == ["a.test"]
    assert _uses(usage, onoff="global") == ["b.test", "c.test", "d.test", "e.test"]
    assert _uses(usage, state="off") == ["a.test", "d.test"]
    assert _uses(usage, state="on") == ["b.test", "c.test", "e.test"]
    assert _uses(usage, q="C.TE") == ["c.test"]
    assert _uses(usage, settings="over", state="on") == ["b.test"]


def test_sorting_breaks_every_tie_by_service_name_in_the_direction_asked(usage):
    assert _uses(usage, sort="settings") == ["a.test", "b.test", "c.test", "d.test", "e.test"]
    assert _uses(usage, sort="settings", dir="desc") == ["e.test", "d.test", "c.test", "b.test", "a.test"]
    assert _uses(usage, sort="state") == ["a.test", "d.test", "b.test", "c.test", "e.test"]
    assert _uses(usage, sort="onoff") == ["a.test", "b.test", "c.test", "d.test", "e.test"]


def test_paging_cuts_the_rows_and_keeps_the_page_in_range(usage):
    rows = list(range(60))

    assert usage.paginate(rows, 1, 25) == (rows[:25], 1, 3)
    assert usage.paginate(rows, 3, 25) == (rows[50:], 3, 3)
    assert usage.paginate(rows, 99, 25)[1:] == (3, 3)
    assert usage.paginate([], 4, 25) == ([], 1, 1)


def test_the_global_tab_filters_plugins_by_type_state_and_overrides(usage):
    catalog = usage.plugin_catalog(PLUGINS)
    model = usage.build_usage(catalog, _config(), SERVICES)

    def pick(**query):
        return [p["id"] for p in usage.filter_plugins(catalog, model, usage.parse_query(query, catalog))]

    assert pick(type="external") == ["slack"]
    assert pick(gstate="always") == ["errors", "general"]
    assert pick(over="global") == ["realip"]
    assert pick(over="over") == ["antibot"]
    assert "realip" not in pick(over="inherit")
    assert pick(q="real") == ["realip"]


# ---------------------------------------------------------------------------------------------
# The route: one read of the settings and one of the services, however many services there are
# ---------------------------------------------------------------------------------------------
def _fleet(count):
    return [f"svc-{n:03d}.example.test" for n in range(count)]


@pytest.fixture
def routes(usage, monkeypatch):
    api = Mock()
    api.get_global_settings.return_value = _config()
    api.get_services.return_value = [{"id": s} for s in SERVICES]
    bw_config = Mock()
    bw_config.get_plugins.return_value = PLUGINS
    rendered = {}

    def render(template, **context):
        rendered["template"] = template
        rendered.update(context)
        return "ok"

    for name, value in {
        "API_CLIENT": api,
        "BW_CONFIG": bw_config,
        "render_template": render,
        "translated": lambda key, **variables: None,
        "plugin_text": lambda plugin, path, fallback="": fallback,
        "flash": Mock(),
    }.items():
        monkeypatch.setattr(usage, name, value)
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(usage.plugin_usage)
    return app, api, rendered


def _get(app, usage, query=""):
    with app.test_request_context("/plugin-usage" + query):
        usage.plugin_usage_page.__wrapped__()


def test_sixty_services_cost_one_settings_read_and_one_services_read_and_a_page_of_rows(usage, routes):
    app, api, rendered = routes
    fleet = _fleet(60)
    api.get_services.return_value = [{"id": s} for s in fleet]
    api.get_global_settings.return_value = {"USE_ANTIBOT": _row("yes", own=False), **{f"{s}_ANTIBOT_TIME_RESOLVE": _row("30") for s in fleet[::2]}}

    _get(app, usage)

    assert api.get_global_settings.call_count == 1 and api.get_services.call_count == 1
    assert api.get_global_settings.call_args.kwargs == {"full": False, "methods": True, "with_drafts": True, "global_only": False}
    assert rendered["template"] == "plugin_usage.html"
    assert (rendered["total"], len(rendered["rows"]), rendered["pages"], rendered["page"]) == (60, 25, 3, 1)
    assert (rendered["first"], rendered["last"]) == (1, 25)
    assert rendered["service_count"] == 60 and rendered["selected_usage"]["over"] == 30

    _get(app, usage, "?page=3")
    assert (len(rendered["rows"]), rendered["first"], rendered["last"]) == (10, 51, 60)
    assert api.get_global_settings.call_count == 2  # one more request, one more read: never one per row

    _get(app, usage, "?per_page=100&settings=over")
    assert (rendered["total"], len(rendered["rows"]), rendered["pages"]) == (30, 30, 1)


def test_the_reserved_default_server_is_not_one_of_the_services(usage, routes):
    app, api, rendered = routes
    api.get_services.return_value = [{"id": "a.test"}, {"id": "default-server", "method": "wizard"}]

    _get(app, usage)

    assert rendered["service_count"] == 1 and [row["service"] for row in rendered["rows"]] == ["a.test"]


def test_a_draft_service_is_listed_and_marked(usage, routes):
    app, api, rendered = routes
    api.get_services.return_value = [{"id": "a.test", "is_draft": True}, {"id": "b.test"}]

    _get(app, usage)

    assert {row["service"]: row["draft"] for row in rendered["rows"]} == {"a.test": True, "b.test": False}


def test_the_template_column_is_the_service_layers(usage, routes):
    app, api, rendered = routes
    api.get_global_settings.return_value = _config(**{"a.test_USE_TEMPLATE": _row("low medium")})

    _get(app, usage)

    assert {row["service"]: row["templates"] for row in rendered["rows"]}["a.test"] == ["low", "medium"]
    assert {row["service"]: row["templates"] for row in rendered["rows"]}["b.test"] == []


def test_the_api_down_renders_an_empty_page_and_says_so(usage, routes):
    app, api, rendered = routes
    api.get_global_settings.side_effect = (
        ApiClientError("boom", status_code=500) if "status_code" in ApiClientError.__init__.__code__.co_varnames else ApiClientError("boom")
    )

    _get(app, usage)

    assert rendered["total"] == 0 and rendered["service_count"] == 0
    assert usage.flash.call_args.args[1] == "error"


def test_the_global_tab_counts_every_plugin_from_the_same_two_reads(usage, routes):
    app, api, rendered = routes

    _get(app, usage, "?tab=global&per_page=10")

    assert api.get_global_settings.call_count == 1 and api.get_services.call_count == 1
    ids = [plugin["id"] for plugin in rendered["rows"]]
    assert ids == ["antibot", "errors", "general", "limit", "realip", "slack"]
    assert (rendered["enabled_count"], rendered["disabled_count"]) == (4, 2)  # antibot, errors, general, limit on; realip, slack off


def test_links_keep_the_query_and_leave_a_default_out(usage, routes):
    app, api, rendered = routes
    with app.test_request_context("/plugin-usage?plugin=limit&state=off&sort=state&dir=desc&page=2"):
        usage.plugin_usage_page.__wrapped__()
        href = rendered["href"]
        assert parse_qs(urlparse(href(page=3)).query) == {"plugin": ["limit"], "state": ["off"], "sort": ["state"], "dir": ["desc"], "page": ["3"]}
        assert parse_qs(urlparse(href(state="", sort="service", dir="asc", page=1)).query) == {"plugin": ["limit"]}
        assert "tab" not in href() and "per_page" not in href()
        assert parse_qs(urlparse(href(tab="global")).query)["tab"] == ["global"]


# ---------------------------------------------------------------------------------------------
# The markup
# ---------------------------------------------------------------------------------------------
class _Shell:
    SOURCE = "{% block page_head %}{% endblock %}{% block head %}{% endblock %}<main>{% block content %}{% endblock %}</main>{% block scripts %}{% endblock %}"


def _env():
    env = Environment(loader=ChoiceLoader([DictLoader({"dashboard.html": _Shell.SOURCE}), FileSystemLoader(TEMPLATES)]), autoescape=True)
    env.globals.update(
        url_for=lambda endpoint, **kwargs: "/" + endpoint.replace(".", "/") + (f"?{urlencode(kwargs)}" if kwargs else ""),
        style_nonce="n",
        script_nonce="n",
    )
    env.globals["_"] = _english
    return env


def _page(usage, routes, query="", fleet=None, **api):
    app, client, rendered = routes
    if fleet is not None:
        client.get_services.return_value = [{"id": s} for s in fleet]
        client.get_global_settings.return_value = {"USE_ANTIBOT": _row("yes", own=False), **{f"{s}_ANTIBOT_TIME_RESOLVE": _row("30") for s in fleet[::3]}}
    with app.test_request_context("/plugin-usage" + query):
        usage.plugin_usage_page.__wrapped__()
        context = {k: v for k, v in rendered.items() if k != "template"}
        return _env().get_template("plugin_usage.html").render(**context)


def test_the_services_tab_is_a_plugin_list_and_a_page_of_rows(usage, routes):
    html = _page(usage, routes, fleet=_fleet(60))

    assert html.count("<li data-plugin-list-item ") == 6  # the plugins that declare a setting
    assert re.search(r'<a class="pu-rail-item active"[^>]*aria-current="page"', html)
    assert len(re.findall(r"<tr data-service=", html)) == 25
    assert _english("plugin_usage.paging.range", first=1, last=25, total=60) in html
    assert _english("plugin_usage.paging.page", page=1, pages=3) in html


def test_a_column_head_is_a_link_that_says_how_it_is_sorted(usage, routes):
    html = _page(usage, routes, "?sort=state&dir=desc", fleet=_fleet(5))

    # The head of the column sorted descending links to the ascending order, which is the default and so is left out.
    link = re.search(r'<th scope="col"\s+aria-sort="descending">\s*<a class="pu-sort"\s+href="([^"]*)"', html).group(1)
    assert "sort=state" in link and "dir=" not in link
    assert html.count('aria-sort="none"') == 2
    assert re.search(r'aria-sort="ascending"', html) is None


def test_the_pager_links_carry_the_query_and_the_ends_are_disabled(usage, routes):
    html = _page(usage, routes, "?state=on&page=2", fleet=_fleet(60))

    assert re.search(r'href="[^"]*page=3[^"]*"\s+rel="next"', html) and "state=on" in re.search(r'href="([^"]*)"\s+rel="next"', html).group(1)
    assert re.search(r'href="([^"]*)"\s+rel="prev"', html)
    last = _page(usage, routes, "?page=3", fleet=_fleet(60))
    assert 'rel="next"' not in last and 'aria-disabled="true"' in last


def test_the_filters_are_a_get_form_with_the_current_choice_selected(usage, routes):
    html = _page(usage, routes, "?settings=over&onoff=own&state=off&per_page=50", fleet=_fleet(5))

    form = re.search(r'<form id="pu-filters"[^>]*>', html).group(0)
    assert 'method="get"' in form
    assert (
        re.search(r'<option value="over" selected>', html)
        and re.search(r'<option value="own" selected>', html)
        and re.search(r'<option value="off" selected>', html)
    )
    assert re.search(r'<option value="50" selected>', html) and 'form="pu-filters"' in html
    assert '<details class="pu-adv" open>' in html  # a filter is on: the panel stays open


def test_a_service_name_is_data_never_markup(usage, routes):
    html = _page(usage, routes, fleet=["<img src=x onerror=alert(1)>.test"])

    assert "<img src=x" not in html and "&lt;img src=x" in html


def test_a_global_only_plugin_says_every_setting_is_global(usage, routes):
    html = _page(usage, routes, "?plugin=realip", fleet=_fleet(7))

    assert _english("plugin_usage.head.all_global", plugin="Real IP", count=7) in html
    assert "pu-table" not in html


def test_the_global_tab_lists_every_plugin_with_its_counts(usage, routes):
    html = _page(usage, routes, "?tab=global", fleet=_fleet(9))

    assert len(re.findall(r'<tr data-plugin="', html)) == 6
    assert re.search(r'<tr data-plugin="realip">', html) and "pu-badge is-global" in html
    assert re.search(r'<a class="pu-tab active"[^>]*aria-current="page"[^>]*><i class="bx bx-globe"', html)


def test_a_row_links_to_the_plugin_settings_of_its_own_service(usage, routes):
    html = _page(usage, routes, fleet=["a.test"])

    assert 'href="/services/services_plugin_page?service=a.test&amp;plugin=antibot"' in html


def test_an_empty_filter_result_says_so_inside_the_table(usage, routes):
    html = _page(usage, routes, "?q=zzz", fleet=_fleet(5))

    assert _english("plugin_usage.empty.services") in html and 'rel="next"' not in html


def test_every_catalog_key_the_page_asks_for_exists(usage):
    source = (TEMPLATES / "plugin_usage.html").read_text(encoding="utf-8") + (APP / "routes" / "plugin_usage.py").read_text(encoding="utf-8")
    asked = {k for k in re.findall(r'"([a-z_]+\.[a-z0-9_.]*[a-z0-9_])"', source) if k.split(".")[0] in {"plugin_usage", "plugins", "plugin", "navigation"}}
    asked = {k for k in asked if not k.endswith(("_page", ".html"))}
    asked |= {f"plugin_usage.dot.{state}" for state in ("on", "off", "always")}
    assert sorted(k for k in asked if k not in KEYS) == []


def test_the_stylesheet_uses_logical_properties_only_so_the_right_to_left_locales_mirror_it():
    css = STYLE.read_text(encoding="utf-8")

    physical = re.findall(
        r"(?<![\w-])(margin-(?:left|right)|padding-(?:left|right)|border-(?:left|right)|(?:left|right)\s*:|text-align:\s*(?:left|right))", css
    )
    assert physical == []
    assert not re.search(r"box-shadow:\s*inset\s+-?\d+px\s+0", css)
    assert "prefers-reduced-motion" in css and "forced-colors" in css and ":focus-visible" in css


# ---------------------------------------------------------------------------------------------
# The page inside the real shell (L-USAGE-500)
# ---------------------------------------------------------------------------------------------
# The page answered HTTP 500 on a real stack: its plugin list went to the template as `plugins`, which is also the dict of every installed
# plugin that `before_request` hands every page and that `menu.html` loops over (`plugins.items()`). The markup tests above render over a stub
# of the dashboard shell, so none of them ever ran the sidebar.
SHELL_PLUGINS = {"antibot": {"name": "Antibot", "type": "core", "page": True}, "limit": {"name": "Limit", "type": "core", "page": True}}


def _shell_page(usage, routes, query=""):
    app, _client, rendered = routes
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True, undefined=ChainableUndefined)
    env.filters["to_iso"] = str
    env.globals.update(
        url_for=lambda endpoint, **kwargs: "/" + endpoint.replace(".", "/") + (f"?{urlencode(kwargs)}" if kwargs else ""),
        endpoint_exists=lambda endpoint: False,
        plugin_text=lambda plugin, path, fallback="": fallback,
        get_flashed_messages=lambda **kwargs: [],
        csrf_token=lambda: "t",
        current_user=SimpleNamespace(is_authenticated=True, admin=True, get_id=lambda: "admin"),
        request=SimpleNamespace(path="/plugin-usage", blueprint="plugin_usage", args={}),
        style_nonce="n",
        script_nonce="n",
        _=_english,
    )
    with app.test_request_context("/plugin-usage" + query):
        usage.plugin_usage_page.__wrapped__()
        route_context = {k: v for k, v in rendered.items() if k != "template"}
        # What `before_request` gives every page, then what the route passes: the route wins, as in Flask's `update_template_context`.
        shared = {
            "plugins": SHELL_PLUGINS,
            "current_endpoint": "plugin-usage",
            "theme": "light",
            "theme_mode": "light",
            "language": "en",
            "bw_version": "1.7.0",
            "extra_pages": [],
            "extra_scripts": [],
            "extra_styles": [],
            "supported_languages": [{"code": "en", "name": "English", "flag": "us.svg"}],
            "is_pro_version": False,
        }
        return env.get_template("plugin_usage.html").render(**{**shared, **route_context})


def test_the_page_renders_inside_the_real_shell_and_the_sidebar_keeps_its_plugins(usage, routes):
    html = _shell_page(usage, routes)

    assert "Antibot" in html and 'aria-current="page"' in html
    assert html.count('href="/plugins/antibot"') >= 1, "the sidebar lists the installed plugins on this page like on any other"
    assert html.count('href="/plugins/limit"') >= 1


# ---------------------------------------------------------------------------------------------
# The sidebar entry
# ---------------------------------------------------------------------------------------------
def test_the_sidebar_has_one_entry_for_the_page_in_the_configure_group_after_plugins():
    menu = (TEMPLATES / "menu.html").read_text(encoding="utf-8")
    lines = [line.strip() for line in menu.split("] %}")[0].splitlines()]

    entry = next(line for line in lines if line.startswith('"plugin-usage": {"url"'))
    assert "url_for('plugin_usage')" in entry
    configure = lines[next(i for i, line in enumerate(lines) if '"header": "configure"' in line) :]
    keys = [re.match(r'"([a-z-]+)": \{"url"', line).group(1) for line in configure[1:] if re.match(r'"([a-z-]+)": \{"url"', line)]
    assert keys[keys.index("plugins") + 1] == "plugin-usage"


def test_the_page_is_registered_with_the_other_blueprints():
    main = (APP.parent / "main.py").read_text(encoding="utf-8")

    assert "from app.routes.plugin_usage import plugin_usage" in main
    assert re.search(r"BLUEPRINTS = \([\s\S]*?\n    plugin_usage,\n", main)


# ---------------------------------------------------------------------------------------------
# The scripts, run over a domino document
# ---------------------------------------------------------------------------------------------
DRIVER = r"""
const fs = require("fs");
const [dominoPath, scriptPath, htmlFile, body] = process.argv.slice(2);
const domino = require(dominoPath);
const win = domino.createWindow(fs.readFileSync(htmlFile, "utf8"));
const document = win.document;
const key = (type, k) => { const e = document.createEvent("Event"); e.initEvent(type, true, true); e.key = k; return e; };
const load = () => new Function("window", "document", fs.readFileSync(scriptPath, "utf8"))(win, document);
const out = new Function("win", "document", "load", "key", body)(win, document, load, key);
console.log(JSON.stringify(out));
"""

LIST_HTML = """<body><nav data-plugin-list>
<input type="search" data-plugin-list-search>
<ul data-plugin-list-items>
<li data-plugin-list-item data-plugin-name="antibot"><a id="a1" href="/x?plugin=antibot" aria-current="page">Antibot</a></li>
<li data-plugin-list-item data-plugin-name="bad behavior"><a id="a2" href="/x?plugin=badbehavior">Bad behavior</a></li>
<li data-plugin-list-item data-plugin-name="blacklist"><a id="a3" href="/x?plugin=blacklist">Blacklist</a></li>
</ul><p data-plugin-list-empty hidden>none</p></nav></body>"""


def _node(tmp_path, script, html, body):
    page = tmp_path / "page.html"
    page.write_text(html, encoding="utf-8")
    driver = tmp_path / "driver.js"
    driver.write_text(DRIVER, encoding="utf-8")
    done = run(["node", str(driver), str(DOMINO), str(script), str(page), body], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@needs_dom
def test_the_plugin_list_filters_as_you_type_and_says_when_nothing_matches(tmp_path):
    out = _node(
        tmp_path,
        SCRIPT_LIST,
        LIST_HTML,
        """
        load();
        const s = document.querySelector("[data-plugin-list-search]");
        const shown = () => [...document.querySelectorAll("[data-plugin-list-item]")].filter(li => !li.hasAttribute("hidden")).map(li => li.getAttribute("data-plugin-name"));
        const type = v => { s.value = v; const e = document.createEvent("Event"); e.initEvent("input", true, true); s.dispatchEvent(e); };
        const result = {all: shown()};
        type("BA"); result.ba = shown(); result.emptyAfterBa = document.querySelector("[data-plugin-list-empty]").hasAttribute("hidden");
        type("zzz"); result.none = shown(); result.emptyAfterNone = document.querySelector("[data-plugin-list-empty]").hasAttribute("hidden");
        type(""); result.back = shown();
        return result;
        """,
    )

    assert out["all"] == ["antibot", "bad behavior", "blacklist"]
    assert out["ba"] == ["bad behavior"] and out["emptyAfterBa"] is True
    assert out["none"] == [] and out["emptyAfterNone"] is False
    assert out["back"] == out["all"]


@needs_dom
def test_the_arrow_keys_walk_the_visible_plugins_and_return_to_the_search_box(tmp_path):
    out = _node(
        tmp_path,
        SCRIPT_LIST,
        LIST_HTML,
        """
        load();
        const root = document.querySelector("[data-plugin-list]");
        const s = document.querySelector("[data-plugin-list-search]");
        let focused = null;
        document.querySelectorAll("a, input").forEach(el => { Object.defineProperty(el, "focus", { value: () => { focused = el; } }); });
        const press = (from, k) => { focused = from; const e = key("keydown", k); from.dispatchEvent(e); return {focus: focused.id || focused.tagName, prevented: e.defaultPrevented}; };
        const a = id => document.getElementById(id);
        const result = {};
        result.fromSearch = press(s, "ArrowDown");
        result.next = press(a("a1"), "ArrowDown");
        result.end = press(a("a3"), "ArrowDown");
        result.prev = press(a("a3"), "ArrowUp");
        result.toSearch = press(a("a1"), "ArrowUp");
        result.home = press(a("a3"), "Home");
        result.last = press(a("a1"), "End");
        result.caret = press(s, "End");
        a("a2").parentNode.setAttribute("hidden", "");
        result.skipsHidden = press(a("a1"), "ArrowDown");
        return result;
        """,
    )

    assert out["fromSearch"] == {"focus": "a1", "prevented": True}
    assert out["next"]["focus"] == "a2" and out["end"]["focus"] == "a3" and out["prev"]["focus"] == "a2"
    assert out["toSearch"]["focus"] == "INPUT"
    assert out["home"]["focus"] == "a1" and out["last"]["focus"] == "a3"
    assert out["caret"]["prevented"] is False  # End inside the text box keeps moving the caret
    assert out["skipsHidden"]["focus"] == "a3"


@needs_dom
def test_a_page_without_a_plugin_list_or_a_settings_form_is_left_alone(tmp_path):
    out = _node(tmp_path, SCRIPT_LIST, "<body><p>x</p></body>", "load(); return {api: typeof win.BWPluginList};")

    assert out == {"api": "object"}


@needs_dom
def test_a_filter_submits_its_form_as_soon_as_it_changes(tmp_path):
    html = """<body><form id="pu-filters"><input type="search" name="q" data-pu-search><select name="state" data-pu-auto><option value="">a</option><option value="on">b</option></select></form>
    <select name="per_page" form="pu-filters" data-pu-auto><option>25</option><option>50</option></select></body>"""
    out = _node(
        tmp_path,
        SCRIPT_PAGE,
        html,
        """
        const form = document.getElementById("pu-filters"); let sent = 0; form.requestSubmit = () => { sent += 1; };
        load();
        const fire = (el, type) => { const e = document.createEvent("Event"); e.initEvent(type, true, true); el.dispatchEvent(e); };
        fire(form.querySelector("select"), "change"); const afterFilter = sent;
        fire(document.querySelector("select[name=per_page]"), "change"); const afterSize = sent;
        const q = form.querySelector("input"); q.value = "abc"; fire(q, "search"); const keepsText = sent;
        q.value = ""; fire(q, "search");
        return {afterFilter, afterSize, keepsText, afterClear: sent};
        """,
    )

    assert out == {"afterFilter": 1, "afterSize": 2, "keepsText": 2, "afterClear": 3}


def test_neither_script_writes_markup_or_english_copy():
    for script in (SCRIPT_PAGE, SCRIPT_LIST):
        source = script.read_text(encoding="utf-8")
        assert "innerHTML" not in source and "insertAdjacentHTML" not in source
    assert not re.search(r"""["'][A-Z][a-z]+ [a-z ]+["']""", SCRIPT_PAGE.read_text(encoding="utf-8").split("\n", 3)[3])
