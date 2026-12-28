"""Templates vs. global and service values: ``get_config`` and ``save_config`` follow one precedence contract.

The contract (docs/concepts.md): a value set on the service, then the value of a template selected on the service, then an explicit global
value (whoever wrote it), then the value of a template selected globally, then the plugin default.

The database is driven the way the product drives it: real settings.json and core plugins, ``Configurator`` then
``save_config("scheduler")`` for the environment, ``save_config("api")`` on the API's snapshot, ``save_config("ui")`` on the full effective
values the Web UI posts, and ``save_config("autoconf")`` on labels. Templates are inserted with ``create_template``.
"""

import logging
import sys
from functools import cache
from itertools import product
from json import loads
from pathlib import Path

import pytest
from config_snapshots import read_database_config  # type: ignore

from model import Global_values, Services_settings  # type: ignore

from fixtures.seed import session

SRC = Path(__file__).resolve().parents[3] / "src" / "common"
if str(SRC / "gen") not in sys.path:
    sys.path.append(str(SRC / "gen"))

from Configurator import Configurator  # type: ignore  # noqa: E402

LOG = logging.getLogger("template-precedence")
APPS = ("app1.test", "app2.test")
T_LOW, T_HIGH, DEFAULT = "100m", "10m", "10m"  # MAX_CLIENT_SIZE: template low, template high, plugin default


@cache
def contexts():
    settings = loads((SRC / "settings.json").read_text())
    for plugin in (SRC / "core").glob("*/plugin.json"):
        settings |= loads(plugin.read_text())["settings"]
    return {name: data["context"] for name, data in settings.items()}


def base_name(setting):
    return setting.rsplit("_", 1)[0] if setting.rsplit("_", 1)[-1].isdigit() else setting


def configurator(env, services=APPS, multisite="yes"):
    base = {"MULTISITE": multisite, "SERVER_NAME": " ".join(services)}
    return Configurator(str(SRC / "settings.json"), str(SRC / "core"), str(SRC / "no-plugins"), str(SRC / "no-pro-plugins"), base | env, LOG)


def template(db, name, settings):
    assert db.create_template(name, name=name, settings=settings, steps=[{"title": "S", "settings": list(settings)}]) == ""


def boot(db):
    """First scheduler start: tables, then the templates."""
    conf = configurator({})
    ok, err = db.init_tables([conf.get_settings(), conf.get_plugins("core"), conf.get_plugins("external"), conf.get_plugins("pro")])
    assert not err, err
    assert db.initialize_db(version="1.7.0", integration="Docker") == ""
    for name in ("low", "high"):
        template(db, name, loads((SRC / "core" / "templates" / "templates" / f"{name}.json").read_text())["settings"])


def saved(ret):
    assert not isinstance(ret, str), ret
    return ret


# --- writers ------------------------------------------------------------------------------------------------------------------------------
def env_save(db, env, services=APPS, multisite="yes"):
    conf = configurator(env, services, multisite)
    return saved(db.save_config(conf.get_config(db, first_run=False), "scheduler", changed=False, explicit_keys=conf.explicit_keys))


def api_global(db, variables):
    """PATCH /global_settings"""
    return saved(db.save_config(dict(variables), "api", changed=True, skip_service_management=True, partial=True))


def api_service(db, service, variables):
    """POST / PATCH /services/{service}: the stored snapshot plus the posted keys."""
    token = db.get_config_token()
    conf = db.get_non_default_settings(methods=False, with_drafts=True)
    if service not in conf["SERVER_NAME"].split():
        conf["SERVER_NAME"] = f"{conf['SERVER_NAME']} {service}".strip()
        conf[f"{service}_SERVER_NAME"] = service
    conf.update({f"{service}_{k}": v for k, v in variables.items()})
    posted = {f"{service}_{k}" for k in variables}
    return saved(db.save_config(conf, "api", changed=True, config_token=token, explicit_keys=posted))


def _ui_gen_conf(db, conf, services, changed_service=None):
    """``Config.gen_conf`` of the Web UI."""
    token = db.get_config_token()
    names = []
    for service in services:
        name = service["SERVER_NAME"].split(" ")[0]
        names.append(name)
        for k, v in service.items():
            if name != changed_service and f"{name}_{k}" in conf:
                continue
            if contexts().get(base_name(k)) == "multisite":
                conf[f"{name}_{k}"] = v
    conf["SERVER_NAME"] = " ".join(names)
    return saved(db.save_config(conf, "ui", changed=True, config_token=token))


def ui_service(db, service, variables):
    """Web UI new / edit service: the form posts every effective value of the edited service."""
    services = db.get_services_settings(with_drafts=True)
    edited = next((s for s in services if s["SERVER_NAME"].split(" ")[0] == service), None)
    if edited is None:
        edited = {k: v for k, v in services[0].items() if contexts().get(base_name(k)) != "multisite"} | {"SERVER_NAME": service}
    elif variables.get("USE_TEMPLATE", edited["USE_TEMPLATE"]) != edited["USE_TEMPLATE"]:
        # A template change does not carry what the old template or the plugin defaults gave.
        current = db.get_config(methods=True, with_drafts=True, service=service)
        edited = {k: v for k, v in edited.items() if current.get(k, {}).get("method") != "default"}
    others = [s for s in services if s["SERVER_NAME"].split(" ")[0] != service]
    conf = db.get_non_default_settings(global_only=True, methods=False)
    return _ui_gen_conf(db, conf, others + [edited | variables], changed_service=service)


def ui_global(db, variables):
    """Web UI global settings page: the changed values are pushed onto the services that inherit them."""
    config = db.get_config(methods=True, with_drafts=True)
    posted = dict(variables)
    for variable, value in variables.items():
        for service in config["SERVER_NAME"]["value"].split():
            setting = config.get(f"{service}_{variable}")
            if setting and setting["global"] and (setting["value"] != value or setting["value"] == config.get(variable, {"value": None})["value"]):
                posted[f"{service}_{variable}"] = value
    conf = db.get_non_default_settings(global_only=True, methods=False) | posted
    return _ui_gen_conf(db, conf, db.get_services_settings(with_drafts=True))


def autoconf_save(db, labels, services=APPS, global_env=None):
    conf = {"SERVER_NAME": " ".join(services), "MULTISITE": "yes"} | (global_env or {})
    for service in services:
        conf[f"{service}_SERVER_NAME"] = service
    for service, variables in labels.items():
        conf.update({f"{service}_{k}": v for k, v in variables.items()})
    return saved(db.save_config(conf, "autoconf", changed=False))


# --- readers ------------------------------------------------------------------------------------------------------------------------------
def read(db, service, key):
    """What variables.env, Lua, the jobs, the API and the UI see."""
    value = db.get_config(methods=False)[f"{service}_{key}"]
    assert db.get_config(methods=False, service=service)[key] == value, "the single service view disagrees with the full one"
    return value


def rows(db):
    with session(db) as s:
        return sorted(
            [(r.service_id, r.setting_id, r.suffix or 0, r.value, r.method) for r in s.query(Services_settings)]
            + [("", r.setting_id, r.suffix or 0, r.value, r.method) for r in s.query(Global_values)]
        )


def row(db, service, setting, suffix=0):
    return next(((value, method) for svc, sid, sfx, value, method in rows(db) if (svc, sid, sfx) == (service, setting, suffix)), None)


def inject_row(db, service, setting, value, method="scheduler", is_draft=False, suffix=0):
    """A row an earlier release stored."""
    with session(db) as s:
        s.add(Services_settings(service_id=service, setting_id=setting, value=value, suffix=suffix, method=method, is_draft=is_draft))


def stable(db, save):
    """A second identical save changes no row and reports no change."""
    before = rows(db)
    assert save() == set()
    assert rows(db) == before


# --- a service value equal to the template value, while a global value differs -------------------------------------------------------------
@pytest.mark.parametrize("value", [T_LOW, "20m"])
def test_env_service_value_is_stored_when_a_global_value_differs_from_the_template(db, value):
    boot(db)
    env = {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m", "app1.test_MAX_CLIENT_SIZE": value}
    env_save(db, env)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") == (value, "scheduler")
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == value
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: env_save(db, env))


@pytest.mark.parametrize("writer", [api_service, ui_service], ids=["api", "ui"])
def test_posted_service_value_equal_to_the_template_is_stored_when_a_global_value_differs(db, writer):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m"})
    writer(db, "app3.test", {"MAX_CLIENT_SIZE": T_LOW})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == T_LOW
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    env_save(db, {"USE_TEMPLATE": "high", "MAX_CLIENT_SIZE": "5m"})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == T_LOW


def test_posted_service_value_differing_from_the_template_survives_a_template_switch(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    api_service(db, "app3.test", {"MAX_CLIENT_SIZE": "20m"})
    env_save(db, {"USE_TEMPLATE": "high"})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == "20m"


@pytest.mark.parametrize("writer", [api_service, ui_service], ids=["api", "ui"])
def test_posted_service_value_equal_to_the_inherited_one_is_not_stored(db, writer):
    """The documented limit: it follows a later template change."""
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    writer(db, "app3.test", {"MAX_CLIENT_SIZE": T_LOW})
    assert row(db, "app3.test", "MAX_CLIENT_SIZE") is None
    env_save(db, {"USE_TEMPLATE": "high"})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == T_HIGH


def test_env_service_template_equal_to_the_global_one_keeps_beating_the_global_value(db):
    boot(db)
    env = {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m", "app1.test_USE_TEMPLATE": "low"}
    env_save(db, env)
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == T_LOW
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: env_save(db, env))


def test_suffixed_service_value_equal_to_the_template_is_stored_when_a_global_value_differs(db):
    boot(db)
    template(db, "slots", {"LIMIT_REQ_URL_1": "/login", "LIMIT_REQ_RATE_1": "5r/s"})
    env = {"USE_TEMPLATE": "slots", "LIMIT_REQ_URL_1": "/login", "LIMIT_REQ_RATE_1": "10r/s", "app1.test_LIMIT_REQ_RATE_1": "5r/s"}
    env_save(db, env)
    assert read(db, "app1.test", "LIMIT_REQ_RATE_1") == "5r/s"
    assert read(db, "app2.test", "LIMIT_REQ_RATE_1") == "10r/s"
    stable(db, lambda: env_save(db, env))


# --- a global value written by API or UI under a global template ---------------------------------------------------------------------------
@pytest.mark.parametrize("writer", [api_global, ui_global], ids=["api", "ui"])
def test_posted_global_value_reaches_every_service_under_a_global_template(db, writer):
    boot(db)
    env = {"USE_TEMPLATE": "low", "app2.test_USE_TEMPLATE": "high"}
    env_save(db, env)
    writer(db, {"MAX_CLIENT_SIZE": "5m"})
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == T_HIGH  # a template selected on the service still beats the global value
    env_save(db, env)
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    assert [r for r in rows(db) if r[0] and r[1] == "MAX_CLIENT_SIZE"] == []


def test_ui_global_edit_under_a_global_template_stores_no_service_row(db):
    """The page posts every service's current values: none of them may become a service value."""
    boot(db)
    env_save(db, {})
    ui_global(db, {"USE_TEMPLATE": "low"})
    before = [r for r in rows(db) if r[0] not in ("", "default-server")]
    ui_global(db, {"MAX_CLIENT_SIZE": "5m"})
    assert [r for r in rows(db) if r[0] not in ("", "default-server")] == before
    ui_global(db, {"USE_TEMPLATE": "high"})
    assert [r for r in rows(db) if r[0] not in ("", "default-server")] == before
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    assert read(db, "app1.test", "REFERRER_POLICY") == "no-referrer"


def test_api_save_does_not_pin_a_global_value_on_a_service_with_its_own_template(db):
    boot(db)
    env = {"app2.test_USE_TEMPLATE": "low"}
    env_save(db, env)
    api_global(db, {"MAX_CLIENT_SIZE": "5m"})
    api_service(db, "app3.test", {"REFERRER_POLICY": "same-origin"})
    assert row(db, "app2.test", "MAX_CLIENT_SIZE") is None
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == T_LOW


# --- environment global value under a global template ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("writer", [api_service, ui_service], ids=["api", "ui"])
def test_env_global_value_does_not_lock_the_field_on_services(db, writer):
    boot(db)
    env = {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m"}
    env_save(db, env)
    assert [r for r in rows(db) if r[0] and r[1] == "MAX_CLIENT_SIZE"] == []
    stable(db, lambda: env_save(db, env))
    writer(db, "app1.test", {"MAX_CLIENT_SIZE": "20m"})
    assert row(db, "app1.test", "MAX_CLIENT_SIZE")[0] == "20m"
    env_save(db, env)
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "20m"


@pytest.mark.parametrize("own", ["high", ""], ids=["other-template", "opted-out"])
def test_scheduler_copies_never_give_a_service_the_global_template_it_left(db, own):
    boot(db)
    env = {"USE_TEMPLATE": "low", "app1.test_USE_TEMPLATE": own}
    env_save(db, env)
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == DEFAULT
    assert [r for r in rows(db) if r[0] == "app1.test" and r[1] not in ("SERVER_NAME", "USE_TEMPLATE")] == []
    stable(db, lambda: env_save(db, env))


# --- upgrade: the copies an earlier release stored -----------------------------------------------------------------------------------------
def test_next_scheduler_save_removes_the_copies_an_earlier_release_stored(db):
    boot(db)
    services = APPS + ("app3.test", "app4.test", "app5.test")
    env = {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m", "app5.test_MAX_CLIENT_SIZE": "5m"}
    env_save(db, env, services)
    if row(db, "app5.test", "MAX_CLIENT_SIZE") is None:
        inject_row(db, "app5.test", "MAX_CLIENT_SIZE", "5m")  # declared by the operator
    inject_row(db, "app1.test", "MAX_CLIENT_SIZE", "5m")  # the copy of the global value
    inject_row(db, "app2.test", "MAX_CLIENT_SIZE", "5m", method="api")
    inject_row(db, "app3.test", "MAX_CLIENT_SIZE", "5m", method="autoconf")
    inject_row(db, "app4.test", "MAX_CLIENT_SIZE", "5m", is_draft=True)
    ret = env_save(db, env, services)
    assert "misc" in ret
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") is None
    assert row(db, "app2.test", "MAX_CLIENT_SIZE") == ("5m", "api")
    assert row(db, "app3.test", "MAX_CLIENT_SIZE") == ("5m", "autoconf")
    assert row(db, "app4.test", "MAX_CLIENT_SIZE") == ("5m", "scheduler")
    assert row(db, "app5.test", "MAX_CLIENT_SIZE") == ("5m", "scheduler")
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: env_save(db, env, services))


def test_removed_env_service_value_leaves_no_row_behind(db):
    boot(db)
    env = {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m"}
    env_save(db, env | {"app1.test_MAX_CLIENT_SIZE": T_LOW})
    env_save(db, env)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") is None
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"


# --- autoconf -------------------------------------------------------------------------------------------------------------------------------
def test_autoconf_labels_follow_the_contract_and_are_idempotent(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m"}, services=())
    labels = {"app1.test": {"MAX_CLIENT_SIZE": T_LOW}, "app2.test": {"MAX_CLIENT_SIZE": "5m"}}
    autoconf_save(db, labels)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") == (T_LOW, "autoconf")
    assert row(db, "app2.test", "MAX_CLIENT_SIZE") == ("5m", "autoconf")
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == T_LOW
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: autoconf_save(db, labels))


# --- a template slot that duplicates the location of an operator's slot ----------------------------------------------------------------------
def locations(db, service, group="REVERSE_PROXY"):
    """The location operands the NGINX template renders: one per non-empty ``<group>_HOST[_N]``, the URL defaulting to "/"."""
    config = db.get_config(methods=False, service=service)
    return sorted(config.get(k.replace("_HOST", "_URL"), "/") for k, v in config.items() if k.startswith(f"{group}_HOST") and v)


NUMBERED = {"app1.test_USE_REVERSE_PROXY": "yes", "app1.test_REVERSE_PROXY_HOST_1": "http://app1:8080", "app1.test_REVERSE_PROXY_URL_1": "/"}


@pytest.mark.parametrize(
    "env",
    [
        {"USE_TEMPLATE": "low"} | NUMBERED,
        {"app1.test_USE_TEMPLATE": "low"} | NUMBERED,
        {"USE_TEMPLATE": "low"} | {k: v for k, v in NUMBERED.items() if "URL" not in k},
        {"USE_TEMPLATE": "low"} | NUMBERED | {"app1.test_REVERSE_PROXY_URL_1": "^~ /"},
        {"USE_TEMPLATE": "low", "REVERSE_PROXY_HOST_1": "http://app1:8080"},
    ],
    ids=["global-template", "service-template", "url-default", "prefix-modifier", "global-slot"],
)
def test_template_slot_is_dropped_when_an_operator_slot_has_its_location(db, env):
    boot(db)
    env_save(db, env)
    assert len(locations(db, "app1.test")) == 1
    assert read(db, "app1.test", "REVERSE_PROXY_HOST") == ""
    assert read(db, "app1.test", "REVERSE_PROXY_HOST_1") == "http://app1:8080"
    entry = db.get_config(methods=True)["app1.test_REVERSE_PROXY_HOST"]
    assert (entry["value"], entry["method"], entry["global"]) == ("", "default", False)
    assert entry["template"], "1.7: the editors read this view"
    assert row(db, "app1.test", "REVERSE_PROXY_HOST") is None
    stable(db, lambda: env_save(db, env))


@pytest.mark.parametrize("url", ["/api", "= /"])
def test_template_slot_is_kept_next_to_a_different_location(db, url):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"} | NUMBERED | {"app1.test_REVERSE_PROXY_URL_1": url})
    assert locations(db, "app1.test") == sorted(["/", url])
    assert read(db, "app1.test", "REVERSE_PROXY_HOST") == "http://upstream-server:8080"


@pytest.mark.parametrize("writer", [ui_service, api_service], ids=["ui", "api"])
def test_dropped_template_slot_is_not_stored_by_a_round_trip_and_comes_back(db, writer):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    writer(db, "app3.test", {"REVERSE_PROXY_HOST_1": "http://app1:8080", "REVERSE_PROXY_URL_1": "/"})
    assert locations(db, "app3.test") == ["/"]
    assert row(db, "app3.test", "REVERSE_PROXY_HOST") is None
    writer(db, "app3.test", {})
    assert row(db, "app3.test", "REVERSE_PROXY_HOST") is None
    assert row(db, "app3.test", "REVERSE_PROXY_HOST", 1) == ("http://app1:8080", "api" if writer is api_service else "ui")
    writer(db, "app3.test", {"REVERSE_PROXY_URL_1": "/api"})
    assert locations(db, "app3.test") == ["/", "/api"]
    assert row(db, "app3.test", "REVERSE_PROXY_HOST") is None


def test_grpc_template_slot_is_dropped_the_same_way(db):
    boot(db)
    template(db, "grpc", {"USE_GRPC": "yes", "GRPC_HOST": "grpc://upstream:50051", "GRPC_URL": "/"})
    env_save(db, {"USE_TEMPLATE": "grpc", "app1.test_GRPC_HOST_1": "grpc://app1:50051"})
    assert locations(db, "app1.test", "GRPC") == ["/"]
    assert read(db, "app1.test", "GRPC_HOST") == ""
    assert read(db, "app2.test", "GRPC_HOST") == "grpc://upstream:50051"


def test_single_site_drops_the_duplicate_template_slot(db):
    boot(db)
    env_save(
        db,
        {"USE_TEMPLATE": "low", "REVERSE_PROXY_HOST_1": "http://app1:8080", "REVERSE_PROXY_URL_1": "/"},
        services=("app1.test",),
        multisite="no",
    )
    config = db.get_config(methods=False)
    assert (config["REVERSE_PROXY_HOST"], config["REVERSE_PROXY_HOST_1"]) == ("", "http://app1:8080")


GRPC_ONLY = {"app1.test_USE_GRPC": "yes", "app1.test_GRPC_HOST": "grpc://app1:50051"}
GRPC_TEMPLATE = {"USE_GRPC": "yes", "GRPC_HOST": "grpc://upstream:50051", "GRPC_URL": "/"}


@pytest.mark.parametrize(
    "env",
    [
        {"USE_TEMPLATE": "low"} | GRPC_ONLY,
        {"app1.test_USE_TEMPLATE": "low"} | GRPC_ONLY,
        {"USE_TEMPLATE": "low"} | GRPC_ONLY | {"app1.test_GRPC_URL": "^~ /"},
        {"USE_TEMPLATE": "low", "app1.test_USE_GRPC": "yes", "app1.test_GRPC_HOST_1": "grpc://app1:50051"},
        {"USE_TEMPLATE": "low", "USE_GRPC": "yes", "GRPC_HOST": "grpc://app1:50051"},
    ],
    ids=["global-template", "service-template", "prefix-modifier", "numbered", "global-grpc"],
)
def test_template_proxy_slot_is_dropped_when_a_grpc_location_serves_its_url(db, env):
    boot(db)
    env_save(db, env)
    assert locations(db, "app1.test") == []
    assert len(locations(db, "app1.test", "GRPC")) == 1
    assert read(db, "app1.test", "USE_REVERSE_PROXY") == "yes"
    assert row(db, "app1.test", "REVERSE_PROXY_HOST") is None
    stable(db, lambda: env_save(db, env))


@pytest.mark.parametrize("extra", [{"app1.test_GRPC_URL": "/grpc"}, {"app1.test_USE_GRPC": "no"}], ids=["other-url", "grpc-disabled"])
def test_template_proxy_slot_is_kept_when_no_grpc_location_serves_its_url(db, extra):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"} | GRPC_ONLY | extra)
    assert locations(db, "app1.test") == ["/"]


@pytest.mark.parametrize("url,kept", [("/", False), ("/api", True)])
def test_template_grpc_slot_gives_way_to_a_declared_proxy_location(db, url, kept):
    boot(db)
    template(db, "grpc", GRPC_TEMPLATE)
    proxy = {"app1.test_USE_REVERSE_PROXY": "yes", "app1.test_REVERSE_PROXY_HOST": "http://app1:8080", "app1.test_REVERSE_PROXY_URL": url}
    env_save(db, {"USE_TEMPLATE": "grpc"} | proxy)
    assert locations(db, "app1.test", "GRPC") == (["/"] if kept else [])
    assert locations(db, "app1.test") == [url]
    assert locations(db, "app2.test", "GRPC") == ["/"]


def test_ui_round_trip_of_a_grpc_service_does_not_store_the_dropped_proxy_slot(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    ui_service(db, "app3.test", {"USE_GRPC": "yes", "GRPC_HOST": "grpc://app1:50051"})
    ui_service(db, "app3.test", {})
    assert locations(db, "app3.test") == []
    assert row(db, "app3.test", "REVERSE_PROXY_HOST") is None
    ui_service(db, "app3.test", {"USE_GRPC": "no"})
    assert locations(db, "app3.test") == ["/"]
    assert row(db, "app3.test", "REVERSE_PROXY_HOST") is None


def render(db, tmp_path, monkeypatch):
    """The server configuration of each service, rendered the way gen/main.py feeds the Templator."""
    import Templator as templator  # type: ignore

    monkeypatch.setattr(templator, "sep", str(tmp_path))
    config, full, default = read_database_config(db, for_render=True)
    output, empty = tmp_path / "output", tmp_path / "empty"
    output.mkdir()
    empty.mkdir()
    common = str(SRC / "confs"), str(SRC / "core"), str(empty), str(empty)
    templator.Templator(*common, str(output), "/etc/nginx", config, default, full).render()
    return {app: "".join(conf.read_text() for conf in (output / app / "server-http").glob("*.conf")) for app in APPS}


@pytest.mark.parametrize(
    "stored_template,env",
    [
        (None, {"USE_TEMPLATE": "low"} | NUMBERED),
        (None, {"USE_TEMPLATE": "low"} | GRPC_ONLY),
        (GRPC_TEMPLATE, {"USE_TEMPLATE": "grpc", "app1.test_USE_REVERSE_PROXY": "yes", "app1.test_REVERSE_PROXY_HOST": "http://app1:8080"}),
    ],
    ids=["numbered-proxy", "grpc-only", "proxy-under-grpc-template"],
)
def test_rendered_server_has_one_root_location(db, tmp_path, monkeypatch, stored_template, env):
    boot(db)
    if stored_template:
        template(db, "grpc", stored_template)
    env_save(db, env)
    for app, conf in render(db, tmp_path, monkeypatch).items():
        assert conf.count('location "/" {') == 1, f"{app}: {conf.count('location \"/\" {')} root locations"


# --- single site ----------------------------------------------------------------------------------------------------------------------------
def test_single_site_global_value_beats_the_template_for_env_and_api(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": "5m"}, services=("app1.test",), multisite="no")
    assert db.get_config(methods=False)["MAX_CLIENT_SIZE"] == "5m"
    api_global(db, {"REFERRER_POLICY": "same-origin"})
    assert db.get_config(methods=False)["REFERRER_POLICY"] == "same-origin"


# --- no template: unchanged -----------------------------------------------------------------------------------------------------------------
def test_without_template_the_stored_rows_are_what_they_were(db):
    boot(db)
    env = {"MAX_CLIENT_SIZE": "5m", "app1.test_MAX_CLIENT_SIZE": "20m", "app2.test_MAX_CLIENT_SIZE": "5m", "app2.test_REVERSE_PROXY_HOST_1": "http://a:80"}
    env_save(db, env)
    api_global(db, {"REFERRER_POLICY": "same-origin"})
    api_service(db, "app3.test", {"MAX_CLIENT_SIZE": "7m"})
    ui_service(db, "app4.test", {"MAX_CLIENT_SIZE": "8m"})
    ui_global(db, {"USE_CORS": "yes"})
    env_save(db, env)
    assert [r for r in rows(db) if r[0] != "default-server" and (r[1] != "SERVER_NAME" or r[0])] == [
        ("", "MAX_CLIENT_SIZE", 0, "5m", "scheduler"),
        ("", "MULTISITE", 0, "yes", "scheduler"),
        ("", "REFERRER_POLICY", 0, "same-origin", "api"),
        ("", "USE_CORS", 0, "yes", "ui"),
        ("app1.test", "MAX_CLIENT_SIZE", 0, "20m", "scheduler"),
        ("app1.test", "SERVER_NAME", 0, "app1.test", "scheduler"),
        ("app2.test", "REVERSE_PROXY_HOST", 1, "http://a:80", "scheduler"),
        ("app2.test", "SERVER_NAME", 0, "app2.test", "scheduler"),
        ("app3.test", "MAX_CLIENT_SIZE", 0, "7m", "api"),
        ("app3.test", "SERVER_NAME", 0, "app3.test", "api"),
        ("app4.test", "MAX_CLIENT_SIZE", 0, "8m", "ui"),
        ("app4.test", "SERVER_NAME", 0, "app4.test", "ui"),
    ]


# --- a declared value equal to the inherited one is pinned ----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "base",
    [{"USE_TEMPLATE": "low"}, {"app1.test_USE_TEMPLATE": "low"}, {"USE_TEMPLATE": "low", "MAX_CLIENT_SIZE": T_LOW}],
    ids=["global-template", "service-template", "global-value"],
)
def test_env_value_equal_to_the_inherited_one_survives_a_later_global_change(db, base):
    boot(db)
    env = base | {"app1.test_MAX_CLIENT_SIZE": T_LOW}
    env_save(db, env)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") == (T_LOW, "scheduler")
    stable(db, lambda: env_save(db, env))
    if "MAX_CLIENT_SIZE" not in base:  # an env global value is not the API's to change
        api_global(db, {"MAX_CLIENT_SIZE": "5m"})
        assert read(db, "app1.test", "MAX_CLIENT_SIZE") == T_LOW
        stable(db, lambda: env_save(db, env))


def test_suffixed_env_value_equal_to_the_inherited_one_survives_a_later_global_change(db):
    boot(db)
    template(db, "slots", {"LIMIT_REQ_URL_1": "/login", "LIMIT_REQ_RATE_1": "5r/s"})
    env = {"USE_TEMPLATE": "slots", "app1.test_LIMIT_REQ_RATE_1": "5r/s"}
    env_save(db, env)
    api_global(db, {"LIMIT_REQ_RATE_1": "10r/s"})
    assert read(db, "app1.test", "LIMIT_REQ_RATE_1") == "5r/s"
    assert read(db, "app2.test", "LIMIT_REQ_RATE_1") == "10r/s"
    stable(db, lambda: env_save(db, env))
    env_save(db, {"USE_TEMPLATE": "slots"})
    assert row(db, "app1.test", "LIMIT_REQ_RATE_1", 1) is None
    assert read(db, "app1.test", "LIMIT_REQ_RATE_1") == "10r/s"


def test_base_and_zero_forms_of_one_slot_both_declared_make_one_row(db):
    boot(db)
    env = {"USE_TEMPLATE": "low", "app1.test_REVERSE_PROXY_HOST": "http://upstream-server:8080", "app1.test_REVERSE_PROXY_HOST_0": "http://app1:8080"}
    env_save(db, env)
    assert row(db, "app1.test", "REVERSE_PROXY_HOST") == ("http://app1:8080", "scheduler")
    stable(db, lambda: env_save(db, env))


def test_env_value_removed_again_leaves_the_service_on_the_global_value(db):
    boot(db)
    env = {"USE_TEMPLATE": "low"}
    env_save(db, env | {"app1.test_MAX_CLIENT_SIZE": T_LOW})
    api_global(db, {"MAX_CLIENT_SIZE": "5m"})
    env_save(db, env)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") is None
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: env_save(db, env))


def test_autoconf_label_equal_to_the_inherited_value_is_pinned_until_the_label_goes(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"}, services=())
    labels = {"app1.test": {"MAX_CLIENT_SIZE": T_LOW}, "app2.test": {}}
    autoconf_save(db, labels)
    api_global(db, {"MAX_CLIENT_SIZE": "5m"})
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == T_LOW
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"
    stable(db, lambda: autoconf_save(db, labels))
    autoconf_save(db, {"app1.test": {}, "app2.test": {}})
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") is None
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == "5m"


def test_draft_service_keeps_its_declared_value(db):
    boot(db)
    env = {"USE_TEMPLATE": "low", "app1.test_IS_DRAFT": "yes", "app1.test_MAX_CLIENT_SIZE": T_LOW}
    env_save(db, env)
    assert row(db, "app1.test", "MAX_CLIENT_SIZE") == (T_LOW, "scheduler")
    api_global(db, {"MAX_CLIENT_SIZE": "5m"})
    assert db.get_config(methods=False, with_drafts=True)["app1.test_MAX_CLIENT_SIZE"] == T_LOW
    before = rows(db)
    env_save(db, env)  # a draft service makes every save report a change, with or without a template
    assert rows(db) == before


def test_ui_save_keeps_the_declared_value_and_pins_nothing_else(db):
    boot(db)
    env = {"USE_TEMPLATE": "low", "app1.test_MAX_CLIENT_SIZE": T_LOW}
    env_save(db, env)
    before = [r for r in rows(db) if r[0] not in ("", "default-server")]
    ui_service(db, "app1.test", {})
    ui_global(db, {"MAX_CLIENT_SIZE": "5m"})
    assert [r for r in rows(db) if r[0] not in ("", "default-server")] == before
    assert read(db, "app1.test", "MAX_CLIENT_SIZE") == T_LOW
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"


# --- a template selected by name is pinned --------------------------------------------------------------------------------------------------
def test_api_selecting_the_global_template_by_name_pins_it(db):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    api_service(db, "app3.test", {"USE_TEMPLATE": "low"})
    api_service(db, "app1.test", {"USE_TEMPLATE": "low"})  # an existing service too
    api_global(db, {"MAX_CLIENT_SIZE": "5m"})
    for service in ("app1.test", "app3.test"):
        assert row(db, service, "USE_TEMPLATE") == ("low", "api")
        assert read(db, service, "MAX_CLIENT_SIZE") == T_LOW
    assert row(db, "app2.test", "USE_TEMPLATE") is None
    assert read(db, "app2.test", "MAX_CLIENT_SIZE") == "5m"
    api_service(db, "app3.test", {})
    ui_service(db, "app3.test", {})
    env_save(db, {"USE_TEMPLATE": "high"})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == T_LOW


@pytest.mark.parametrize("own", ["high", ""], ids=["other-template", "opted-out"])
def test_ui_picking_the_global_template_over_its_own_choice_pins_it(db, own):
    boot(db)
    env_save(db, {"USE_TEMPLATE": "low"})
    ui_service(db, "app3.test", {"USE_TEMPLATE": own})
    ui_service(db, "app3.test", {"USE_TEMPLATE": "low"})
    assert row(db, "app3.test", "USE_TEMPLATE") == ("low", "ui")
    ui_global(db, {"MAX_CLIENT_SIZE": "5m"})
    assert read(db, "app3.test", "MAX_CLIENT_SIZE") == T_LOW
    ui_service(db, "app3.test", {})
    assert row(db, "app3.test", "USE_TEMPLATE") == ("low", "ui")


# --- parity: what is read back is the contract, computed here independently -----------------------------------------------------------------
def contract(service_value, service_template, global_value, global_template):
    values = {"low": T_LOW, "high": T_HIGH}
    for candidate in (service_value, values.get(service_template), global_value, values.get(global_template)):
        if candidate is not None:
            return candidate
    return DEFAULT


@pytest.mark.parametrize("writer", ["scheduler", "api", "ui", "autoconf"])
@pytest.mark.parametrize(
    "global_source,global_value",
    [("absent", None)] + [(source, value) for source in ("env", "api", "ui") for value in ("5m", T_LOW)],
    ids=["absent"] + [f"{source}-{value}" for source in ("env", "api", "ui") for value in ("differs", "template")],
)
@pytest.mark.parametrize("global_template", [None, "low"])
def test_read_back_matches_the_contract(db, writer, global_source, global_value, global_template):
    boot(db)
    # own template x service value (absent, equal to each template, equal to the global value, none of them)
    cases = {f"s{i}.test": case for i, case in enumerate(product([None, "high", "low"], [None, T_LOW, T_HIGH, "5m", "7m"]))}
    base = {"USE_TEMPLATE": global_template} if global_template else {}
    if global_source == "env":
        base["MAX_CLIENT_SIZE"] = global_value
    posted = {name: {k: v for k, v in (("USE_TEMPLATE", own), ("MAX_CLIENT_SIZE", value)) if v is not None} for name, (own, value) in cases.items()}

    env_save(db, base, () if writer == "autoconf" else tuple(cases))
    if global_source in ("api", "ui"):
        {"api": api_global, "ui": ui_global}[global_source](db, {"MAX_CLIENT_SIZE": global_value})
    if writer == "scheduler":
        env_save(db, base | {f"{name}_{k}": v for name, values in posted.items() for k, v in values.items()}, tuple(cases))
    elif writer == "autoconf":
        autoconf_save(db, posted, tuple(cases), {"USE_TEMPLATE": global_template} if global_template else None)
    else:
        for name, values in posted.items():
            if values:
                {"api": api_service, "ui": ui_service}[writer](db, name, values)

    config = db.get_config(methods=False)
    wrong = {}
    for name, (own, value) in cases.items():
        # The Web UI form of a new service posts the global template whether the operator picked it or not.
        if writer == "ui" and own == global_template:
            own = None
        # The Web UI's form carries the inherited global value along when the template changes: it is not read as a new value.
        stored_global = global_value is not None and not (global_template and global_value == T_LOW)
        if writer == "ui" and own and stored_global and value == global_value:
            value = None
        # Without any template the environment value is still compared with the environment's own global value, not with
        # the one the API or the UI stored: unchanged behaviour, outside the template contract.
        if writer == "scheduler" and global_source in ("api", "ui") and not (own or global_template) and value == DEFAULT:
            value = None
        expected = contract(value, own, global_value, global_template)
        if config[f"{name}_MAX_CLIENT_SIZE"] != expected:
            wrong[(own, value)] = (config[f"{name}_MAX_CLIENT_SIZE"], expected)
    assert not wrong, f"{{(service template, service value): (read, expected)}} {wrong}"
