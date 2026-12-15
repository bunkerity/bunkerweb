"""The location guard must read the values a service *renders*, template-provided ones included.

A service whose reverse proxy at ``/`` comes from its template (``USE_TEMPLATE=medium`` gives
``USE_REVERSE_PROXY=yes``, ``REVERSE_PROXY_URL=/``) used to accept an upstream attached at ``/``:
``db_methods/locations.py`` read only the stored global and service rows, while ``get_config`` —
and therefore the render-time mirror in ``utils/location_claims.py`` — overlays the template
defaults. The attach answered 201 and every later generation raised ``UpstreamConflictError``,
which froze the configuration of *every* service until the attachment was removed.
"""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event, get_ident
from time import monotonic, sleep

import pytest
import upstream_resolver  # type: ignore
from db_methods import config_save, templates  # type: ignore
from db_methods.resource_groups import DatabaseResourceGroupsMixin  # type: ignore
from fixtures.seed import FIXED_DT, add_global_value, add_service, add_service_setting, add_setting, seed_minimal, session
from config_snapshots import expand_location_resources, read_database_config  # type: ignore
from db_methods.locations import TransactionLocationConfig  # type: ignore
from location_claims import claimed_paths  # type: ignore
from model import Global_values, Plugins, Redirects, ResourceAttachments, Services, Services_settings, Settings, Template_settings  # type: ignore
from redirect_resolver import RedirectConflictError, config_servers, scan_prefixes  # type: ignore
from resource_group_resolver import expand_config_groups  # type: ignore
from upstream_resolver import UpstreamConflictError, expand_service_upstreams  # type: ignore
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

SERVICE = "app1.example.com"
PROXY_SETTINGS = ["USE_REVERSE_PROXY", "REVERSE_PROXY_HOST", "REVERSE_PROXY_URL"]
REDIRECT_SETTINGS = ["REDIRECT_TO", "REDIRECT_FROM"]


def _seed(db, *, multisite: str | None = "yes") -> None:
    """Seed the location settings and the two plugins the mixins flag."""
    seed_minimal(db)
    with session(db) as s:
        s.add(Plugins(id="reverseproxy", name="Reverse proxy", description="d", version="1.0"))
        s.add(Plugins(id="redirect", name="Redirect", description="d", version="1.0"))
    add_setting(db, "REVERSE_PROXY_HOST", context="multisite", multiple="reverse-proxy")
    add_setting(db, "GRPC_HOST", context="multisite", multiple="grpc")
    add_setting(db, "GRPC_URL", context="multisite", multiple="grpc", default="/")
    add_setting(db, "REDIRECT_TO", context="multisite", multiple="redirect")
    add_setting(db, "REDIRECT_FROM", context="multisite", multiple="redirect", default="/")
    if multisite is not None:
        add_global_value(db, setting_id="MULTISITE", value=multisite)


def _template(db, template_id: str, settings: dict) -> None:
    error = db.create_template(template_id, name=template_id, settings=settings, steps=[{"title": "S", "settings": list(settings)}])
    assert error == ""


def _proxy_template(db, template_id="medium", url="/") -> None:
    _template(db, template_id, {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://upstream-server:8080", "REVERSE_PROXY_URL": url})


def _redirect_template(db, template_id="bounce", source="/") -> None:
    _template(db, template_id, {"REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": source})


def _pool(db, name="shop-backend") -> str:
    resource_id, error = db.create_upstream(name=name, servers=[{"host": "10.0.0.1:8080"}])
    assert error == ""
    return resource_id


def _redirect(db, *, name="docs", from_path="/") -> str:
    resource_id, error = db.create_redirect(name=name, from_path=from_path, to_url="https://docs.example.com")
    assert error == ""
    return resource_id


def _use_template(db, template_id: str, *, service: bool = True) -> None:
    if service:
        add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value=template_id)
    else:
        add_global_value(db, setting_id="USE_TEMPLATE", value=template_id)


@pytest.mark.parametrize("scope", ["service", "global"])
def test_an_upstream_cannot_take_the_path_a_template_proxy_serves(db, scope):
    _seed(db)
    _proxy_template(db)
    _use_template(db, "medium", service=scope == "service")
    pool = _pool(db)

    error = db.attach_upstream(pool, SERVICE, match_path="/")
    assert f"Cannot attach upstream “shop-backend”: {SERVICE} already serves / through its own reverse proxy settings" in error
    # A path the template does not claim stays free.
    assert db.attach_upstream(pool, SERVICE, match_path="/api") == ""


def test_the_template_provided_refusal_matches_the_explicit_one(db):
    """The same pair with the proxy on the service itself: one message family, one decision."""
    _seed(db)
    add_service(db, "other.example.com")
    add_service_setting(db, service_id="other.example.com", setting_id="REVERSE_PROXY_HOST", value="http://upstream-server:8080")
    _proxy_template(db)
    _use_template(db, "medium")

    explicit = db.attach_upstream(_pool(db), "other.example.com", match_path="/")
    inherited = db.attach_upstream(_pool(db, "other-backend"), SERVICE, match_path="/")

    assert explicit != ""
    assert explicit.replace("other.example.com", "S").replace("other-backend", "P").replace("shop-backend", "P") == inherited.replace(SERVICE, "S").replace(
        "other-backend", "P"
    ).replace("shop-backend", "P")


def test_a_redirect_cannot_take_the_path_a_template_proxy_serves(db):
    _seed(db)
    _proxy_template(db)
    _use_template(db, "medium")

    assert "already serves / through its own reverse proxy settings" in db.attach_redirect(_redirect(db), SERVICE)
    assert db.attach_redirect(_redirect(db, name="blog", from_path="/blog"), SERVICE) == ""


def test_an_upstream_cannot_take_the_path_a_template_redirect_serves(db):
    _seed(db)
    _redirect_template(db)
    _use_template(db, "bounce")
    pool = _pool(db)

    assert "already serves / through its own redirect settings" in db.attach_upstream(pool, SERVICE, match_path="/")
    assert db.attach_upstream(pool, SERVICE, match_path="/api") == ""


def test_a_redirect_cannot_take_the_path_a_template_redirect_serves(db):
    _seed(db)
    _redirect_template(db)
    _use_template(db, "bounce")

    assert "already serves / through its own redirect settings" in db.attach_redirect(_redirect(db), SERVICE)
    assert db.attach_redirect(_redirect(db, name="blog", from_path="/blog"), SERVICE) == ""


def test_a_template_grpc_location_blocks_an_http_pool(db):
    _seed(db)
    add_setting(db, "USE_GRPC", context="multisite", default="no")
    _template(db, "rpc", {"USE_GRPC": "yes", "GRPC_HOST": "grpc://backend:50051", "GRPC_URL": "/rpc"})
    _use_template(db, "rpc")

    assert "already serves /rpc through its own gRPC settings" in db.attach_upstream(_pool(db), SERVICE, match_path="/rpc")


def test_an_explicit_service_value_beats_the_template_one(db):
    """The renderer lets a stored service value win, so the template's ``/`` is not served."""
    _seed(db)
    _proxy_template(db)
    _use_template(db, "medium")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/legacy")

    pool = _pool(db)
    assert db.attach_upstream(pool, SERVICE, match_path="/") == ""
    assert "already serves /legacy through its own reverse proxy settings" in db.attach_upstream(_pool(db, "second"), SERVICE, match_path="/legacy")


def test_a_blank_service_host_switches_the_template_location_off(db):
    _seed(db)
    _proxy_template(db)
    _use_template(db, "medium")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="")

    assert db.attach_upstream(_pool(db), SERVICE, match_path="/") == ""


def test_the_last_template_layer_wins(db):
    _seed(db)
    _proxy_template(db, "base", "/")
    _template(db, "narrow", {"REVERSE_PROXY_URL": "/app"})
    _use_template(db, "base narrow")
    pool = _pool(db)

    assert db.attach_upstream(pool, SERVICE, match_path="/") == ""
    assert "already serves /app through its own reverse proxy settings" in db.attach_upstream(_pool(db, "second"), SERVICE, match_path="/app")


def test_a_template_the_service_does_not_use_claims_nothing(db):
    _seed(db)
    _proxy_template(db)
    add_service(db, "other.example.com")
    add_service_setting(db, service_id="other.example.com", setting_id="USE_TEMPLATE", value="medium")

    assert db.attach_upstream(_pool(db), SERVICE, match_path="/") == ""


def test_the_guard_reads_what_get_config_renders(db):
    """The two readers must agree: whatever get_config resolves for the service is what the guard claims."""
    _seed(db)
    _proxy_template(db, "base", "/")
    _redirect_template(db, "bounce", "/moved")
    _use_template(db, "base bounce")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own")

    rendered = claimed_paths(db.get_config(methods=False), ["", f"{SERVICE}_"])
    pool = _pool(db)
    for path, label in rendered.items():
        assert f"already serves {path} through its own {label} settings" in db.attach_upstream(pool, SERVICE, match_path=path)
    assert db.attach_upstream(pool, SERVICE, match_path="/free") == ""


@pytest.mark.parametrize("family", ["upstream", "redirect"])
def test_switching_a_service_onto_a_template_that_claims_an_attached_path_is_refused(db, family):
    """The opposite order: the attachment exists first, then the template arrives."""
    _seed(db)
    _proxy_template(db)
    if family == "upstream":
        assert db.attach_upstream(_pool(db), SERVICE, match_path="/") == ""
    else:
        assert db.attach_redirect(_redirect(db), SERVICE) == ""

    error = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "medium"}, "ui")
    assert isinstance(error, str) and "already serves / through an attached resource" in error


def test_switching_onto_a_template_on_a_free_path_is_accepted(db):
    _seed(db)
    _proxy_template(db)
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/api") == ""

    result = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "medium"}, "ui")
    assert not isinstance(result, str) or result == ""


def _scenario_global_stored_over_global_template(db):
    _proxy_template(db, "base", "/")
    _use_template(db, "base", service=False)
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/g")


def _scenario_service_template_over_global_stored(db):
    _proxy_template(db, "base", "/tpl")
    _use_template(db, "base")
    add_global_value(db, setting_id="REVERSE_PROXY_HOST", value="http://global:8080")
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/g")


def _scenario_service_opts_out_of_the_global_template(db):
    _proxy_template(db, "base", "/")
    _use_template(db, "base", service=False)
    add_service_setting(db, service_id=SERVICE, setting_id="USE_TEMPLATE", value="")


def _scenario_two_layers_and_a_redirect(db):
    _proxy_template(db, "base", "/")
    _redirect_template(db, "bounce", "/moved")
    _use_template(db, "bounce base")
    add_service_setting(db, service_id=SERVICE, setting_id="REDIRECT_TO", value="https://own.example.com")


def _scenario_suffixed_template_member(db):
    _template(db, "multi", {"REVERSE_PROXY_HOST": "http://a:8080", "REVERSE_PROXY_URL": "/a"})
    _use_template(db, "multi")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="http://b:8080", suffix=1)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/b", suffix=1)


def _global_suffixed_templates(db):
    _template(
        db,
        "paths",
        {
            "USE_REVERSE_PROXY": "yes",
            "REVERSE_PROXY_HOST_1": "http://backend:8080",
            "REVERSE_PROXY_URL_1": "/proxy",
            "REDIRECT_TO_1": "https://elsewhere.example.com",
            "REDIRECT_FROM_1": "/redirect",
        },
    )
    _template(db, "later", {"REVERSE_PROXY_URL_1": "/taken"})
    _template(db, "unrelated", {"SECURITY_MODE": "detect"})


def _scenario_global_suffix_with_own_template(db):
    _global_suffixed_templates(db)
    _use_template(db, "paths later", service=False)
    _use_template(db, "unrelated")


def _scenario_global_suffix_with_empty_template_list(db):
    _global_suffixed_templates(db)
    _use_template(db, "paths later", service=False)
    _use_template(db, "")


def _scenario_service_suffix_materializes_missing_trigger(db):
    _scenario_global_suffix_with_own_template(db)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own", suffix=1)


def _scenario_empty_template_list_materializes_from_global_layers(db):
    _scenario_global_suffix_with_empty_template_list(db)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own", suffix=1)


def _scenario_global_stored_suffix_over_global_layers(db):
    _scenario_global_suffix_with_own_template(db)
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/stored", suffix=1)


def _scenario_service_layers_over_inherited_stored_suffix(db):
    _global_suffixed_templates(db)
    add_global_value(db, setting_id="REVERSE_PROXY_HOST", value="http://global:8080", suffix=1)
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/stored", suffix=1)
    _use_template(db, "paths later")


def _scenario_service_blank_path_falls_back_to_global_path(db):
    _scenario_global_suffix_with_own_template(db)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="http://own:8080", suffix=1)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="", suffix=1)


def _scenario_legacy_null_suffix_is_unsuffixed(db):
    _proxy_template(db, "base", "/tpl")
    _use_template(db, "base")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own")
    with session(db) as s:
        s.scalar(select(Services_settings).where(Services_settings.setting_id == "REVERSE_PROXY_URL")).suffix = None


@pytest.mark.parametrize(
    "scenario",
    [
        _scenario_global_stored_over_global_template,
        _scenario_service_template_over_global_stored,
        _scenario_service_opts_out_of_the_global_template,
        _scenario_two_layers_and_a_redirect,
        _scenario_suffixed_template_member,
        _scenario_global_suffix_with_own_template,
        _scenario_global_suffix_with_empty_template_list,
        _scenario_service_suffix_materializes_missing_trigger,
        _scenario_empty_template_list_materializes_from_global_layers,
        _scenario_global_stored_suffix_over_global_layers,
        _scenario_service_layers_over_inherited_stored_suffix,
        _scenario_service_blank_path_falls_back_to_global_path,
        _scenario_legacy_null_suffix_is_unsuffixed,
    ],
)
def test_the_guard_and_the_renderer_resolve_the_same_locations(db, scenario):
    """Pin both snapshots across ordered layers, explicit overrides and suffix materialization."""
    _seed(db)
    scenario(db)

    # The resolvers scan the whole merged config with the global prefix first, then the service's own.
    prefixes = ["", f"{SERVICE}_"]
    raw_claims = claimed_paths(db.get_non_default_settings(), prefixes)
    rendered = claimed_paths(db.get_config(), prefixes)
    with session(db) as s:
        pending = TransactionLocationConfig(db, s)
        saved = pending.snapshots[1]
        guarded = pending.inline_locations(SERVICE)

    assert config_servers(saved) == [SERVICE]
    assert claimed_paths(saved, scan_prefixes(SERVICE, saved["MULTISITE"] == "yes")) == rendered
    assert guarded == raw_claims | rendered


@pytest.mark.parametrize(
    "default,global_layer,service_layer,stored,expected_mode,expected_service_mode",
    [
        pytest.param("no", None, None, None, "no", None, id="default-no"),
        pytest.param("yes", None, None, None, "yes", None, id="default-yes"),
        pytest.param("no", "yes", None, None, "yes", "yes", id="global-layer-enables"),
        pytest.param("yes", "no", None, None, "no", None, id="global-layer-disables"),
        pytest.param("yes", None, "no", None, "yes", "no", id="service-layer-no"),
        pytest.param("yes", None, "yes", None, "yes", "yes", id="service-layer-yes"),
        pytest.param("no", None, "yes", None, "no", None, id="service-layer-cannot-enable-fleet"),
        pytest.param("no", "yes", None, "no", "no", None, id="stored-no-beats-layer-yes"),
        pytest.param("no", "no", None, "yes", "yes", "no", id="stored-yes-beats-layer-no"),
        pytest.param("no", None, "no", "yes", "yes", "no", id="stored-yes-with-service-layer-no"),
        pytest.param("yes", None, "yes", "no", "no", None, id="stored-no-with-service-layer-yes"),
    ],
)
def test_the_guard_and_renderer_agree_on_mode_roster_and_aliases(db, default, global_layer, service_layer, stored, expected_mode, expected_service_mode):
    _seed(db, multisite=stored)
    with session(db) as s:
        s.get(Settings, "MULTISITE").default = default
    names = f"{SERVICE} global-alias.example.com"
    add_global_value(db, setting_id="SERVER_NAME", value=names)
    own_names = f"{SERVICE} own-alias.example.com"
    add_service_setting(db, service_id=SERVICE, setting_id="SERVER_NAME", value=own_names)
    add_global_value(db, setting_id="REVERSE_PROXY_HOST", value="http://global:8080")
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/global")
    if global_layer is not None:
        _template(db, "global", {"MULTISITE": global_layer})
        _use_template(db, "global", service=False)
    if service_layer is not None:
        _template(db, "own", {"MULTISITE": service_layer, "SERVER_NAME": "placeholder.example.com", "REVERSE_PROXY_URL": "/own"})
        _use_template(db, "own")

    rendered = db.get_config(methods=False)
    with session(db) as s:
        guarded = TransactionLocationConfig(db, s).snapshots[1]

    assert guarded["MULTISITE"] == rendered["MULTISITE"] == expected_mode
    assert guarded.get(f"{SERVICE}_MULTISITE") == rendered.get(f"{SERVICE}_MULTISITE") == expected_service_mode
    assert guarded.get(f"{SERVICE}_SERVER_NAME") == rendered.get(f"{SERVICE}_SERVER_NAME")
    if (stored or default) == "yes":
        assert config_servers(guarded) == [SERVICE]
        assert guarded[f"{SERVICE}_SERVER_NAME"] == own_names
    else:
        assert config_servers(guarded) == (names.split() if expected_mode == "yes" else [names])
    assert config_servers(guarded) == config_servers(rendered)
    for server in config_servers(rendered):
        prefixes = scan_prefixes(server, expected_mode == "yes")
        expected_path = "/own" if server == SERVICE and service_layer is not None and expected_mode == "yes" else "/global"
        assert claimed_paths(guarded, prefixes) == claimed_paths(rendered, prefixes) == {expected_path: "reverse proxy"}


@pytest.mark.parametrize("mode,template_mode", [("yes", "no"), ("no", "yes")])
def test_the_guard_and_renderer_prefer_a_legacy_service_mode_row_to_its_template(db, mode, template_mode):
    _seed(db)
    _template(db, "own", {"MULTISITE": template_mode, "REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/own"})
    _use_template(db, "own")
    add_service_setting(db, service_id=SERVICE, setting_id="MULTISITE", value=mode)

    rendered = db.get_config(methods=False)
    with session(db) as s:
        guarded = TransactionLocationConfig(db, s).snapshots[1]

    assert guarded["MULTISITE"] == rendered["MULTISITE"] == "yes"
    assert guarded[f"{SERVICE}_MULTISITE"] == rendered[f"{SERVICE}_MULTISITE"] == mode
    prefixes = scan_prefixes(SERVICE, multisite=True)
    assert claimed_paths(guarded, prefixes) == claimed_paths(rendered, prefixes) == {"/own": "redirect"}


@pytest.mark.parametrize(
    "family,settings,path",
    [
        pytest.param("reverse proxy", {"REVERSE_PROXY_HOST": "http://backend:8080", "REVERSE_PROXY_URL": "/proxy"}, "/proxy", id="reverse-proxy"),
        pytest.param("gRPC", {"GRPC_HOST": "grpc://backend:50051", "GRPC_URL": "/rpc"}, "/rpc", id="grpc"),
        pytest.param("redirect", {"REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/move"}, "/move", id="redirect"),
        pytest.param("PHP", {"REMOTE_PHP": "backend"}, "/", id="remote-php"),
        pytest.param("PHP", {"LOCAL_PHP": "/run/php.sock"}, "/", id="local-php"),
    ],
)
@pytest.mark.parametrize("source", ["default", "global-template", "service-template", "global-stored", "service-stored"])
def test_the_guard_and_renderer_agree_on_location_setting_sources(db, family, settings, path, source):
    _seed(db)
    if family == "PHP":
        add_setting(db, "LOCAL_PHP", context="multisite")
        add_setting(db, "REMOTE_PHP", context="multisite")
    if source == "default":
        with session(db) as s:
            for key, value in settings.items():
                s.get(Settings, key).default = value
    elif source.endswith("template"):
        _template(db, "locations", settings)
        _use_template(db, "locations", service=source == "service-template")
    else:
        for key, value in settings.items():
            if source == "global-stored":
                add_global_value(db, setting_id=key, value=value)
            else:
                add_service_setting(db, service_id=SERVICE, setting_id=key, value=value)

    rendered = db.get_config(methods=False)
    with session(db) as s:
        guarded = TransactionLocationConfig(db, s).snapshots[1]

    prefixes = scan_prefixes(SERVICE, multisite=True)
    assert claimed_paths(guarded, prefixes) == claimed_paths(rendered, prefixes) == {path: family}


def test_the_guard_and_renderer_inherit_the_default_template_list(db):
    _seed(db)
    _proxy_template(db, "base", "/base")
    _template(db, "later", {"REVERSE_PROXY_URL": "/later"})
    with session(db) as s:
        s.get(Settings, "USE_TEMPLATE").default = "base later"

    rendered = db.get_config(methods=False)
    with session(db) as s:
        guarded = TransactionLocationConfig(db, s).snapshots[1]

    assert guarded["USE_TEMPLATE"] == rendered["USE_TEMPLATE"] == "base later"
    prefixes = scan_prefixes(SERVICE, multisite=True)
    assert claimed_paths(guarded, prefixes) == claimed_paths(rendered, prefixes) == {"/later": "reverse proxy"}


@pytest.mark.parametrize("service_template", ["unrelated", ""], ids=["own-list", "empty-list"])
@pytest.mark.parametrize("path,label", [("/taken", "reverse proxy"), ("/redirect", "redirect")])
@pytest.mark.parametrize("global_only", [False, True], ids=["full-save", "global-save"])
def test_switching_global_template_suffixes_onto_an_attached_path_is_refused(db, service_template, path, label, global_only):
    _seed(db)
    _global_suffixed_templates(db)
    _use_template(db, service_template)
    assert db.attach_upstream(_pool(db), SERVICE, match_path=path) == ""

    config = {"USE_TEMPLATE": "paths later"}
    if not global_only:
        config.update(MULTISITE="yes", SERVER_NAME=SERVICE)
    result = db.save_config(config, "ui", skip_service_management=global_only)

    assert isinstance(result, str) and f"Cannot save these {label} settings: {SERVICE} already serves {path} through an attached resource" in result
    assert not db.get_config(methods=False)["USE_TEMPLATE"]
    assert path not in claimed_paths(db.get_config(methods=False), ["", f"{SERVICE}_"])


def test_switching_global_template_keeps_a_service_override_of_its_suffix(db):
    _seed(db)
    _global_suffixed_templates(db)
    _use_template(db, "unrelated")
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="http://own:8080", suffix=1)
    add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_URL", value="/own", suffix=1)
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""

    result = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, "USE_TEMPLATE": "paths later"}, "ui")

    assert isinstance(result, set)
    assert claimed_paths(db.get_config(methods=False), ["", f"{SERVICE}_"]) == {"/own": "reverse proxy", "/redirect": "redirect"}


@pytest.mark.parametrize("remove", [False, True], ids=["retained-foreign-service", "removed-owned-service"])
def test_global_template_switch_checks_services_that_survive_reconciliation(db, remove):
    _seed(db)
    _global_suffixed_templates(db)
    owner = "ui" if remove else "autoconf"
    add_service(db, "other.example.com", method=owner)
    assert db.attach_upstream(_pool(db), "other.example.com", match_path="/taken") == ""

    result = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, "USE_TEMPLATE": "paths later"}, "ui")

    if remove:
        assert isinstance(result, set)
        assert "other.example.com" not in {service["id"] for service in db.get_services()}
    else:
        assert isinstance(result, str) and "other.example.com already serves /taken through an attached resource" in result
        assert not db.get_config(methods=False)["USE_TEMPLATE"]


def test_global_path_only_save_checks_an_existing_trigger(db):
    _seed(db)
    add_global_value(db, setting_id="REDIRECT_TO", value="https://elsewhere.example.com")
    add_global_value(db, setting_id="REDIRECT_FROM", value="/free", method="ui")
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""

    result = db.save_config({"REDIRECT_FROM": "/taken"}, "ui", skip_service_management=True)

    assert isinstance(result, str) and f"{SERVICE} already serves /taken through an attached resource" in result
    assert db.get_config(methods=False)["REDIRECT_FROM"] == "/free"


@pytest.mark.parametrize("override", ["REVERSE_PROXY_URL", "REVERSE_PROXY_BUFFERING"], ids=["path", "slot-sibling"])
def test_removing_an_override_checks_the_inherited_path(db, override):
    _seed(db)
    _global_suffixed_templates(db)
    _use_template(db, "paths later", service=False)
    _use_template(db, "unrelated")
    add_setting(db, "REVERSE_PROXY_BUFFERING", context="multisite", multiple="reverse-proxy")
    value = "/own" if override == "REVERSE_PROXY_URL" else "yes"
    add_service_setting(db, service_id=SERVICE, setting_id=override, value=value, suffix=1, method="ui")
    add_service_setting(db, service_id=SERVICE, setting_id="SECURITY_MODE", value="detect", method="ui")
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""

    result = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_SECURITY_MODE": "detect"}, "ui")

    assert isinstance(result, str) and f"{SERVICE} already serves /taken through an attached resource" in result
    assert db.get_config(methods=False)[f"{SERVICE}_{override}_1"] == value


def test_publishing_a_draft_checks_its_attachments(db):
    _seed(db)
    _global_suffixed_templates(db)
    draft = "draft.example.com"
    add_service(db, draft, is_draft=True, method="ui")
    add_service_setting(db, service_id=draft, setting_id="USE_TEMPLATE", value="unrelated")
    assert db.attach_upstream(_pool(db), draft, match_path="/taken") == ""
    assert isinstance(db.save_config({"MULTISITE": "yes", "USE_TEMPLATE": "paths later"}, "scheduler", skip_service_management=True), set)
    assert db.get_config(methods=False)["USE_TEMPLATE"] == "paths later"

    result = db.save_config({"MULTISITE": "yes", "SERVER_NAME": f"{SERVICE} {draft}"}, "ui")

    assert isinstance(result, str) and f"{draft} already serves /taken through an attached resource" in result
    assert draft not in db.get_config(methods=False)["SERVER_NAME"].split()


def test_single_site_uses_the_same_name_as_resource_expansion(db):
    _seed(db, multisite="no")
    add_service(db, "default-server", method="wizard")
    _proxy_template(db, url="/taken")
    add_global_value(db, setting_id="SERVER_NAME", value=f"{SERVICE} alias.example.com")
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""

    result = db.save_config({"USE_TEMPLATE": "medium"}, "ui", skip_service_management=True)

    # The resolvers use the combined single-site name, so the pool keyed by SERVICE is inactive.
    assert isinstance(result, set)
    assert db.get_config(methods=False)["SERVER_NAME"] == f"{SERVICE} alias.example.com"


def test_template_roster_can_select_a_drafts_attachment(db):
    _seed(db, multisite=None)
    draft = "draft.example.com"
    add_service(db, draft, is_draft=True)
    assert db.attach_upstream(_pool(db), draft, match_path="/taken") == ""
    before = db.get_config(methods=False)
    assert draft not in before["SERVER_NAME"].split()
    assert expand_service_upstreams(before, db) == before
    _template(
        db,
        "select-draft",
        {
            "MULTISITE": "yes",
            "SERVER_NAME": f"{SERVICE} {draft}",
            "USE_REVERSE_PROXY": "yes",
            "REVERSE_PROXY_HOST": "http://inline:8080",
            "REVERSE_PROXY_URL": "/taken",
        },
    )

    result = db.save_config({"USE_TEMPLATE": "select-draft"}, "ui", skip_service_management=True)

    assert isinstance(result, str) and f"{draft} already serves /taken through an attached resource" in result
    assert db.get_config(methods=False) == before


def test_drafted_mode_override_does_not_hide_a_template_claim(db):
    _seed(db, multisite=None)
    add_global_value(db, setting_id="SERVER_NAME", value=f"{SERVICE} alias.example.com")
    add_global_value(db, setting_id="MULTISITE", value="no")
    with session(db) as s:
        s.scalar(select(Global_values).where(Global_values.setting_id == "MULTISITE")).is_draft = True
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""
    _template(db, "multi", {"MULTISITE": "yes", "REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/taken"})

    result = db.save_config({"USE_TEMPLATE": "multi"}, "ui", skip_service_management=True)

    assert isinstance(result, str) and f"{SERVICE} already serves /taken through an attached resource" in result
    assert db.get_config(methods=False)["USE_TEMPLATE"] == ""
    assert db.get_config(methods=True, with_setting_drafts=True)["MULTISITE"]["is_draft"] is True


@pytest.mark.parametrize("draft_roster", [False, True], ids=["global-only", "unchanged-draft-roster"])
def test_unrelated_save_does_not_read_attachment_claims(db, draft_roster):
    _seed(db)
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""
    add_global_value(db, setting_id="REVERSE_PROXY_HOST", value="http://backend:8080")
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/taken")
    config = {"SECURITY_MODE": "detect"}
    if draft_roster:
        draft = "draft.example.com"
        with session(db) as s:
            s.get(Services, SERVICE).method = "ui"
        add_service(db, draft, is_draft=True, method="ui")
        names = f"{SERVICE} {draft}"
        add_global_value(db, setting_id="SERVER_NAME", value=names)
        config.update({"MULTISITE": "yes", "SERVER_NAME": names, f"{draft}_IS_DRAFT": "yes"})

    reads = []

    def count_read(_connection, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT") and "bw_resource_attachments" in statement:
            reads.append(statement)

    event.listen(db.sql_engine, "before_cursor_execute", count_read)
    try:
        result = db.save_config(config, "ui", skip_service_management=not draft_roster)
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", count_read)

    assert (result, reads) == ({"general"}, [])
    assert db.get_config(methods=False)["SECURITY_MODE"] == "detect"


def test_switching_the_global_template_onto_a_claimed_path_is_refused(db):
    _seed(db)
    _proxy_template(db)
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/") == ""

    error = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, "USE_TEMPLATE": "medium"}, "ui")
    assert isinstance(error, str) and "already serves / through an attached resource" in error


def test_an_explicit_value_in_the_same_save_still_wins_over_the_template(db):
    """The save carries its own ``REVERSE_PROXY_URL``: the template's ``/`` is not what renders."""
    _seed(db)
    _proxy_template(db)
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/") == ""

    result = db.save_config(
        {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "medium", f"{SERVICE}_REVERSE_PROXY_URL": "/elsewhere"}, "ui"
    )
    assert not isinstance(result, str) or result == ""


def test_save_refuses_raw_location_even_when_service_template_moves_it(db):
    _seed(db)
    _proxy_template(db, url="/free")
    _use_template(db, "medium")
    assert db.attach_upstream(_pool(db), SERVICE, match_path="/taken") == ""

    result = db.save_config({"REVERSE_PROXY_HOST": "http://inline:8080", "REVERSE_PROXY_URL": "/taken"}, "ui", skip_service_management=True)

    assert isinstance(result, str) and f"{SERVICE} already serves /taken through an attached resource" in result
    assert db.get_config()[f"{SERVICE}_REVERSE_PROXY_URL"] == "/free"
    assert "REVERSE_PROXY_HOST" not in db.get_non_default_settings()


def test_attach_refuses_service_location_when_global_template_enables_multisite(db):
    _seed(db, multisite=None)
    _template(db, "multi", {"MULTISITE": "yes", "REVERSE_PROXY_HOST": "http://inline:8080", "REVERSE_PROXY_URL": "/taken"})
    _use_template(db, "multi", service=False)
    add_global_value(db, setting_id="REVERSE_PROXY_HOST", value="http://inline:8080")
    add_global_value(db, setting_id="REVERSE_PROXY_URL", value="/free")
    assert db.get_config()[f"{SERVICE}_REVERSE_PROXY_URL"] == "/taken"

    pool = _pool(db)
    error = db.attach_upstream(pool, SERVICE, match_path="/taken")

    assert f"{SERVICE} already serves /taken through its own reverse proxy settings" in error
    assert db.get_upstream_details(pool)["services"] == []


def _expand_as_generator(db):
    raw, effective, _ = read_database_config(db)
    return expand_location_resources(expand_config_groups(raw, db), expand_config_groups(effective, db), db)


def _equivalence_payload(db, source):
    mode = None if source == "global-template-mode" else "no" if source.startswith("single-site") else "yes"
    _seed(db, multisite=mode)
    proxy = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://inline:8080", "REVERSE_PROXY_URL": "/taken"}
    if source == "single-site-alias":
        add_global_value(db, setting_id="SERVER_NAME", value=f"{SERVICE} alias.example.com")
    if source == "draft":
        with session(db) as s:
            s.get(Services, SERVICE).is_draft = True

    if source == "raw-shadowed":
        _proxy_template(db, url="/free")
        return proxy | {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "medium"}, False
    if source == "blank-trigger":
        add_service_setting(db, service_id=SERVICE, setting_id="REVERSE_PROXY_HOST", value="")
    if source == "global-template-mode":
        _template(db, "layer", proxy | {"MULTISITE": "yes"})
        return (proxy | {"REVERSE_PROXY_URL": "/free", "USE_TEMPLATE": "layer"}), True
    if source == "global-template":
        _template(db, "layer", proxy)
        return {"USE_TEMPLATE": "layer"}, True
    if source == "global-suffix":
        _global_suffixed_templates(db)
        _use_template(db, "")
        return {"USE_TEMPLATE": "paths later"}, True
    if source in ("service-template", "service-template-mode"):
        _template(db, "layer", proxy | ({"MULTISITE": "no"} if source == "service-template-mode" else {}))
        return {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "layer"}, False
    if source == "service-stored":
        return {"MULTISITE": "yes", "SERVER_NAME": SERVICE} | {f"{SERVICE}_{key}": value for key, value in proxy.items()}, False
    return proxy, True


@pytest.mark.parametrize("writer", ["save", "attach-upstream", "attach-redirect", "update-redirect"])
@pytest.mark.parametrize(
    "source,path,conflicts",
    [
        pytest.param("global-stored", "/taken", True, id="global-stored"),
        pytest.param("service-stored", "/taken", True, id="service-stored"),
        pytest.param("global-template", "/taken", True, id="global-template"),
        pytest.param("service-template", "/taken", True, id="service-template"),
        pytest.param("global-template-mode", "/taken", True, id="global-template-mode"),
        pytest.param("service-template-mode", "/taken", True, id="service-template-mode"),
        pytest.param("raw-shadowed", "/taken", True, id="raw-shadowed"),
        pytest.param("raw-shadowed", "/free", True, id="resolved-only"),
        pytest.param("raw-shadowed", "/open", False, id="neither-snapshot"),
        pytest.param("blank-trigger", "/taken", False, id="blank-trigger"),
        pytest.param("single-site", "/taken", True, id="single-site"),
        pytest.param("single-site-alias", "/taken", False, id="single-site-alias"),
        pytest.param("draft", "/taken", False, id="draft"),
        pytest.param("global-suffix", "/taken", True, id="global-suffix"),
    ],
)
def test_location_writers_agree_with_generator_expansion(db, monkeypatch, writer, source, path, conflicts):
    payload, skip_services = _equivalence_payload(db, source)

    def save():
        return db.save_config(payload, "ui", skip_service_management=skip_services)

    if writer == "save":
        pool = _pool(db)
        assert db.attach_upstream(pool, SERVICE, match_path=path) == ""
        before = _expand_as_generator(db)
        refused = isinstance(save(), str)
        if refused:
            assert _expand_as_generator(db) == before
            # Persist the exact candidate with only the pre-commit location guard bypassed.
            monkeypatch.setattr(config_save, "saved_location_conflict", lambda *_: "")
            assert isinstance(save(), set)
    else:
        assert isinstance(save(), set)
        pool = writer == "attach-upstream"
        move = writer == "update-redirect"
        resource_id = _pool(db) if pool else _redirect(db, from_path="/previous" if move else path)
        if move:
            assert db.attach_redirect(resource_id, SERVICE) == ""
        before = _expand_as_generator(db)
        if pool:
            refused = bool(db.attach_upstream(resource_id, SERVICE, match_path=path))
        elif move:
            refused = bool(db.update_redirect(resource_id, from_path=path))
        else:
            refused = bool(db.attach_redirect(resource_id, SERVICE))
        if refused:
            assert _expand_as_generator(db) == before
            # Insert the rejected attachment or move directly so production expansion sees it.
            with session(db) as s:
                if move:
                    s.get(Redirects, resource_id).from_path = path
                else:
                    s.add(ResourceAttachments(resource_id=resource_id, service_id=SERVICE, match_path=path if pool else "", creation_date=FIXED_DT))

    try:
        _expand_as_generator(db)
    except (RedirectConflictError, UpstreamConflictError):
        expansion_refuses = True
    else:
        expansion_refuses = False
    assert (refused, expansion_refuses) == (conflicts, conflicts)


@pytest.mark.parametrize("writer", ["save", "attach"])
def test_a_free_path_is_refused_when_expansion_runs_out_of_suffixes(db, monkeypatch, writer):
    _seed(db)
    monkeypatch.setattr(upstream_resolver, "MAX_UPSTREAM_SUFFIX", 0)
    pool = _pool(db)
    inline = {"REVERSE_PROXY_HOST": "http://inline:8080", "REVERSE_PROXY_URL": "/inline"}

    if writer == "save":
        assert db.attach_upstream(pool, SERVICE, match_path="/pool") == ""
        before = _expand_as_generator(db)
        error = db.save_config(inline, "ui", skip_service_management=True)
    else:
        assert isinstance(db.save_config(inline, "ui", skip_service_management=True), set)
        before = _expand_as_generator(db)
        error = db.attach_upstream(pool, SERVICE, match_path="/pool")

    assert error == f"Service {SERVICE} exceeds the 0 location limit"
    assert _expand_as_generator(db) == before


LOCK_REFUSAL = "Could not lock location writes. Retry the operation."
_PG_LOCK_STATEMENTS = (
    "SET TRANSACTION ISOLATION LEVEL READ COMMITTED",
    "SET LOCAL lock_timeout = '5s'",
    "SELECT pg_advisory_xact_lock(1113017423, 1128354889)",
)


def _mysql_lock_name(db) -> str:
    """The expected named-lock key, hashed here: MySQL 9.6+ has no ``MD5()`` on the server."""
    return "bunkerweb:locations:" + hashlib.md5(db.sql_engine.url.database.lower().encode()).hexdigest()


def _dialect(db) -> str:
    name = db.sql_engine.dialect.name
    return "mysql" if name in ("mysql", "mariadb") else name


def _is_lock_statement(dialect: str, statement: str) -> bool:
    if dialect == "sqlite":
        return statement == "BEGIN IMMEDIATE"
    if dialect == "postgresql":
        return "pg_advisory_xact_lock" in statement
    return statement.startswith("SELECT GET_LOCK(")


def _scalar(db, sql: str, params=()):
    """Run one query on a throwaway connection, so the answer never comes from a pooled one."""
    engine = create_engine(db.sql_engine.url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return connection.exec_driver_sql(sql, params).scalar()
    finally:
        engine.dispose()


def _waiting_on_the_server(db, dialect: str) -> bool:
    """Whether a session is queued behind the lock on the database server itself."""
    if dialect == "postgresql":
        return _scalar(db, "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted") >= 1
    if dialect == "mysql":
        return _scalar(db, "SELECT count(*) FROM information_schema.PROCESSLIST WHERE LOCATE('User lock', STATE) = 1") >= 1
    return True


def _assert_lock_released(db) -> None:
    """No advisory or named lock stays behind, on any connection of the database."""
    dialect = _dialect(db)
    if dialect == "postgresql":
        assert _scalar(db, "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'") == 0
    elif dialect == "mysql":
        assert _scalar(db, "SELECT IS_USED_LOCK(%s)", (_mysql_lock_name(db),)) is None
    else:
        engine = create_engine(db.sql_engine.url, poolclass=NullPool, connect_args={"timeout": 0.2})
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                connection.exec_driver_sql("ROLLBACK")
        finally:
            engine.dispose()


def _assert_pool_not_poisoned(db, path: str) -> None:
    """An ordinary guarded save on a pooled connection works and leaves nothing behind."""
    if _dialect(db) == "postgresql":
        with db.sql_engine.connect() as connection:
            assert connection.exec_driver_sql("SHOW lock_timeout").scalar() == "0"
    assert db.attach_upstream(_pool(db, name=f"after{path.replace('/', '-')}"), SERVICE, match_path=path) == ""
    _assert_lock_released(db)


@contextmanager
def _lock_held_elsewhere(db):
    """Hold the engine's location lock on a separate connection, as a competing writer would."""
    dialect = _dialect(db)
    with db.sql_engine.connect() as holder:
        if dialect == "sqlite":
            holder.exec_driver_sql("BEGIN IMMEDIATE")
        elif dialect == "postgresql":
            holder.exec_driver_sql(_PG_LOCK_STATEMENTS[2])
        else:
            assert holder.exec_driver_sql("SELECT GET_LOCK(%s, 5)", (_mysql_lock_name(db),)).scalar_one() == 1
        try:
            yield
        finally:
            if dialect == "mysql":
                assert holder.exec_driver_sql("SELECT RELEASE_LOCK(%s)", (_mysql_lock_name(db),)).scalar_one() == 1
            holder.rollback()


@pytest.mark.parametrize("first", ["attach-upstream", "attach-redirect", "update-redirect", "save"])
def test_location_writers_serialize_from_preflight_through_commit(db, monkeypatch, first):
    dialect = _dialect(db)
    _seed(db)
    if first in ("attach-upstream", "save"):
        resource = _pool(db)

        def write_resource():
            return db.attach_upstream(resource, SERVICE, match_path="/taken")

    elif first == "attach-redirect":
        resource = _redirect(db, from_path="/taken")

        def write_resource():
            return db.attach_redirect(resource, SERVICE)

    else:
        resource = _redirect(db, from_path="/previous")
        assert db.attach_redirect(resource, SERVICE) == ""

        def write_resource():
            return db.update_redirect(resource, from_path="/taken")

    def save():
        inline = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://inline:8080", "REVERSE_PROXY_URL": "/taken"}
        return db.save_config(inline, "ui", skip_service_management=True)

    entered = Event()
    owner = get_ident()
    connections = {}
    timeline = []
    contender = None
    first_write, second_write = (save, write_resource) if first == "save" else (write_resource, save)

    def observe(connection, _cursor, statement, _parameters, _context, _executemany):
        if not _is_lock_statement(dialect, statement):
            return
        writer = "first" if get_ident() == owner else "second"
        connections.setdefault(writer, connection.connection.driver_connection)
        if writer == "second":
            timeline.append("second requested write lock")
            entered.set()

    def observe_commit(_connection):
        writer = "first" if get_ident() == owner else "second"
        timeline.append(f"{writer} committing")

    def run_contender():
        try:
            return second_write()
        finally:
            entered.set()

    def after_preflight():
        nonlocal contender
        if get_ident() == owner and contender is None:
            timeline.append("first finished preflight")
            contender = executor.submit(run_contender)
            assert entered.wait(10), timeline
            if dialect != "sqlite":
                # The statement left the client; wait until the server shows the contender queued
                # behind the first writer, so the first commit below is a real release, not a race.
                deadline = monotonic() + 4
                while not _waiting_on_the_server(db, dialect):
                    assert monotonic() < deadline, timeline
                    sleep(0.05)
                timeline.append("second waiting on the server")

    if first == "save":
        original = config_save.server_type_attachment_conflict

        def pause_after_save_preflight(*args):
            error = original(*args)
            after_preflight()
            return error

        monkeypatch.setattr(config_save, "server_type_attachment_conflict", pause_after_save_preflight)
    else:
        original_inline_locations = TransactionLocationConfig.inline_locations

        def pause_after_resource_preflight(*args, **kwargs):
            claims = original_inline_locations(*args, **kwargs)
            after_preflight()
            return claims

        monkeypatch.setattr(TransactionLocationConfig, "inline_locations", pause_after_resource_preflight)

    event.listen(db.sql_engine, "before_cursor_execute", observe)
    event.listen(db.sql_engine, "commit", observe_commit)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_result = first_write()
            assert contender is not None, first_result
            second_result = contender.result(timeout=10)
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", observe)
        event.remove(db.sql_engine, "commit", observe_commit)

    generator_error = ""
    try:
        _expand_as_generator(db)
    except (RedirectConflictError, UpstreamConflictError) as exc:
        generator_error = str(exc)
    print(f"{dialect} {first}: {timeline}. First result: {first_result!r}. Second result: {second_result!r}. Generator: {generator_error or 'ok'}")
    assert connections["first"] is not connections["second"]
    assert generator_error == ""
    expected = ["first finished preflight", "second requested write lock"]
    if dialect != "sqlite":
        expected.append("second waiting on the server")
    assert timeline[: len(expected) + 1] == [*expected, "first committing"]
    assert "second committing" not in timeline
    if first == "save":
        assert isinstance(first_result, set)
        assert "through its own reverse proxy settings" in second_result
    else:
        assert first_result == ""
        assert f"{SERVICE} already serves /taken through an attached resource" in second_result
    _assert_lock_released(db)
    _assert_pool_not_poisoned(db, "/after")


def test_location_write_timeout_refuses_and_can_retry(db):
    dialect = _dialect(db)
    _seed(db)
    resource = _pool(db)
    with _lock_held_elsewhere(db):
        started = monotonic()
        error = db.attach_upstream(resource, SERVICE, match_path="/taken")
        waited = monotonic() - started
        assert error == LOCK_REFUSAL
        assert db.get_service_upstreams() == {}
    print(f"{dialect}: refused after {waited:.2f}s")
    if dialect != "sqlite":
        assert 3 < waited < 15
    _assert_lock_released(db)
    assert db.attach_upstream(resource, SERVICE, match_path="/taken") == ""
    _assert_lock_released(db)
    _assert_pool_not_poisoned(db, "/after")


def test_a_locked_write_sends_the_documented_lock_statements(db):
    dialect = _dialect(db)
    _seed(db)
    resource = _pool(db)
    statements = []
    lock_calls = []

    def observe(_connection, _cursor, statement, parameters, _context, _executemany):
        statements.append(statement)
        if "GET_LOCK" in statement or "RELEASE_LOCK" in statement:
            lock_calls.append((statement, parameters[0]))

    event.listen(db.sql_engine, "before_cursor_execute", observe)
    try:
        assert db.attach_upstream(resource, SERVICE, match_path="/taken") == ""
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", observe)

    print(
        f"\n{dialect} statements for one locked write:\n"
        + "\n".join(f"{index:3} {' '.join(statement.split())[:220]}" for index, statement in enumerate(statements))
    )
    if dialect == "sqlite":
        assert statements[0] == "BEGIN IMMEDIATE"
    elif dialect == "postgresql":
        assert tuple(statements[:3]) == _PG_LOCK_STATEMENTS
    else:
        assert statements[0] == "SELECT GET_LOCK(%s, 5)"
        assert statements[-1] == "SELECT RELEASE_LOCK(%s)"
        assert [name for _, name in lock_calls] == [_mysql_lock_name(db)] * 2
        assert len(_mysql_lock_name(db)) <= 64  # GET_LOCK refuses a longer name
        assert [statement for statement in statements if "GET_LOCK" in statement or "RELEASE_LOCK" in statement] == [statements[0], statements[-1]]
    _assert_lock_released(db)


def _race_writers(db, monkeypatch, first_write, second_write, pause_with):
    """Run ``first_write`` and pause it once its checks are done; start ``second_write`` there.

    ``pause_with(after_preflight)`` patches the one call the first writer reaches after its
    checks. Returns both results and the timeline of lock requests and commits.
    """
    dialect = _dialect(db)
    entered = Event()
    owner = get_ident()
    timeline = []
    connections = {}
    contender = None

    def observe(connection, _cursor, statement, _parameters, _context, _executemany):
        if not _is_lock_statement(dialect, statement):
            return
        writer = "first" if get_ident() == owner else "second"
        connections.setdefault(writer, connection.connection.driver_connection)
        if writer == "second":
            timeline.append("second requested write lock")
            entered.set()

    def observe_commit(_connection):
        timeline.append(f"{'first' if get_ident() == owner else 'second'} committing")

    def run_contender():
        try:
            return second_write()
        finally:
            entered.set()

    def after_preflight():
        nonlocal contender
        if get_ident() != owner or contender is not None:
            return
        timeline.append("first finished preflight")
        contender = executor.submit(run_contender)
        assert entered.wait(10), timeline
        if dialect != "sqlite":
            deadline = monotonic() + 4
            while not _waiting_on_the_server(db, dialect):
                assert monotonic() < deadline, timeline
                sleep(0.05)
            timeline.append("second waiting on the server")

    pause_with(after_preflight)
    event.listen(db.sql_engine, "before_cursor_execute", observe)
    event.listen(db.sql_engine, "commit", observe_commit)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            first_result = first_write()
            assert contender is not None, first_result
            second_result = contender.result(timeout=10)
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", observe)
        event.remove(db.sql_engine, "commit", observe_commit)

    print(f"{dialect}: {timeline}. First result: {first_result!r}. Second result: {second_result!r}")
    expected = ["first finished preflight", "second requested write lock"]
    if dialect != "sqlite":
        expected.append("second waiting on the server")
    assert timeline[: len(expected) + 1] == [*expected, "first committing"], timeline
    assert "second committing" not in timeline, timeline
    # The first writer takes no lock of its own on the unfixed delete paths, so this one comes last.
    assert connections["first"] is not connections["second"]
    return first_result, second_result


def _pause_before_delete(monkeypatch):
    """A delete reaches ``Session.delete`` only once its attachment or reference check passed."""
    original = Session.delete

    def pause(after_preflight):
        def delete(self, *args, **kwargs):
            after_preflight()
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Session, "delete", delete)

    return pause


def _pause_after_attach_checks(monkeypatch):
    original = TransactionLocationConfig.inline_locations

    def pause(after_preflight):
        def inline_locations(*args, **kwargs):
            claims = original(*args, **kwargs)
            after_preflight()
            return claims

        monkeypatch.setattr(TransactionLocationConfig, "inline_locations", inline_locations)

    return pause


def _attachments(db) -> list:
    with session(db) as s:
        return list(s.scalars(select(ResourceAttachments.resource_id)).all())


@pytest.mark.parametrize("family", ["redirect", "upstream"])
@pytest.mark.parametrize("first", ["delete", "attach"])
def test_deleting_a_resource_serializes_with_attaching_it(db, monkeypatch, family, first):
    _seed(db)
    resource = _redirect(db, from_path="/taken") if family == "redirect" else _pool(db)
    noun = family.capitalize()

    def delete_resource():
        return db.delete_redirect(resource) if family == "redirect" else db.delete_upstream(resource)

    def attach_resource():
        return db.attach_redirect(resource, SERVICE) if family == "redirect" else db.attach_upstream(resource, SERVICE, match_path="/taken")

    if first == "delete":
        first_result, second_result = _race_writers(db, monkeypatch, delete_resource, attach_resource, _pause_before_delete(monkeypatch))
        # The delete won: the attach must find the resource gone, never attach to it and be erased.
        assert (first_result, second_result) == ("", f"{noun} not found")
        assert _attachments(db) == []
    else:
        first_result, second_result = _race_writers(db, monkeypatch, attach_resource, delete_resource, _pause_after_attach_checks(monkeypatch))
        # The attach won: the delete must see the attachment and refuse.
        assert (first_result, second_result) == ("", f"{noun} is attached to a service")
        assert _attachments(db) == [resource]
    _assert_lock_released(db)


def _pause_after_save_checks(monkeypatch):
    original = config_save.server_type_attachment_conflict

    def pause(after_preflight):
        def server_type_attachment_conflict(*args):
            error = original(*args)
            after_preflight()
            return error

        monkeypatch.setattr(config_save, "server_type_attachment_conflict", server_type_attachment_conflict)

    return pause


@pytest.mark.parametrize("kind", ["template", "group"])
def test_deleting_a_referenced_object_serializes_with_a_settings_save(db, monkeypatch, kind):
    """A save that starts referencing a template or a group must not be followed by that object's delete."""
    _seed(db)
    if kind == "template":
        _proxy_template(db, "medium")
        delete, setting, refusal = (lambda: db.delete_template("medium")), {"USE_TEMPLATE": "medium"}, "Template is currently used by the global settings"
    else:
        add_setting(db, "BLACKLIST_IP", context="multisite", type="multivalue")
        assert db.create_resource_group("office", name="office", entries=[{"kind": "ip", "value": "1.2.3.4"}]) == ""
        delete, setting, refusal = (
            (lambda: db.delete_resource_group("office")),
            {"BLACKLIST_IP": "@office"},
            "Resource group office is currently referenced by a setting",
        )

    first_result, second_result = _race_writers(
        db, monkeypatch, lambda: db.save_config(setting, "ui", skip_service_management=True), delete, _pause_after_save_checks(monkeypatch)
    )

    # The save won, so the delete must see the reference and refuse: nothing may point at what is gone.
    assert isinstance(first_result, set)
    assert second_result == refusal
    _assert_lock_released(db)


def _wrap_group_validation(monkeypatch, module):
    """Pause a writer right after it validated its ``@group`` references, before it commits."""
    original = module.validate_resource_group_refs

    def pause(after_preflight):
        def validate(*args, **kwargs):
            error = original(*args, **kwargs)
            after_preflight()
            return error

        monkeypatch.setattr(module, "validate_resource_group_refs", validate)

    return pause


def _pause_after_group_rewrite_checks(monkeypatch):
    """A group entry rewrite has read the references it must keep usable and has not written yet."""
    original = DatabaseResourceGroupsMixin._get_resource_group_references

    def pause(after_preflight):
        def references(*args, **kwargs):
            found = original(*args, **kwargs)
            after_preflight()
            return found

        monkeypatch.setattr(DatabaseResourceGroupsMixin, "_get_resource_group_references", staticmethod(references))

    return pause


def _reference_is_usable(db) -> bool:
    """Whatever stored setting or template says ``@office`` must resolve to IP entries."""
    with session(db) as s:
        referenced = bool(
            s.scalars(select(Template_settings.template_id).where(Template_settings.default.like("%@office%"))).first()
            or s.scalars(select(Global_values.setting_id).where(Global_values.value.like("%@office%"))).first()
        )
    if not referenced:
        return True
    group = db.get_resource_groups().get("office")
    return bool(group and any(entry["kind"] == "ip" for entry in group["entries"]))


@pytest.mark.parametrize("group_op", ["delete", "rewrite"])
@pytest.mark.parametrize("writer", ["create-template", "update-template", "save"])
@pytest.mark.parametrize("first", ["writer", "group"])
def test_a_group_reference_survives_group_deletes_and_rewrites(db, monkeypatch, writer, group_op, first):
    """A write that validated ``@office`` must commit before the group loses it, and the reverse."""
    _seed(db)
    add_setting(db, "BLACKLIST_IP", context="multisite", type="multivalue")
    assert db.create_resource_group("office", name="office", entries=[{"kind": "ip", "value": "1.2.3.4"}]) == ""
    settings = {"BLACKLIST_IP": "@office"}
    steps = [{"title": "S", "settings": ["BLACKLIST_IP"]}]
    if writer == "update-template":
        assert db.create_template("t", name="t", settings={"BLACKLIST_IP": "1.1.1.1"}, steps=steps) == ""

    def write_reference():
        if writer == "create-template":
            return db.create_template("t", name="t", settings=settings, steps=steps)
        if writer == "update-template":
            return db.update_template("t", settings=settings, steps=steps)
        return db.save_config(settings, "ui", skip_service_management=True)

    def change_group():
        if group_op == "delete":
            return db.delete_resource_group("office")
        return db.update_resource_group("office", entries=[{"kind": "country", "value": "FR"}])

    pause_writer = _wrap_group_validation(monkeypatch, config_save if writer == "save" else templates)
    pause_group = _pause_before_delete(monkeypatch) if group_op == "delete" else _pause_after_group_rewrite_checks(monkeypatch)
    if first == "writer":
        first_result, second_result = _race_writers(db, monkeypatch, write_reference, change_group, pause_writer)
        # The reference was validated and committed first, so the group change must refuse.
        assert first_result == "" or isinstance(first_result, set)
        assert second_result == (
            "Resource group office is currently referenced by a setting"
            if group_op == "delete"
            else "Resource group @office must keep ip entries while referenced by settings of that type"
        )
    else:
        first_result, second_result = _race_writers(db, monkeypatch, change_group, write_reference, pause_group)
        # The group changed first, so the write must see an unusable group and refuse.
        assert first_result == ""
        assert second_result == (
            "Unknown resource group @office referenced by BLACKLIST_IP"
            if group_op == "delete"
            else "Resource group @office has no ip entries required by BLACKLIST_IP"
        )
    assert _reference_is_usable(db)
    _assert_lock_released(db)


@pytest.mark.parametrize(
    "rule,kept_kind,missing",
    [("ip:@office", "ip", ""), ("ip:@office", "country", "ip"), ("ip:@office AND country:@office", "ip", "country")],
)
def test_editing_a_group_referenced_by_a_rule_reads_the_kind_from_its_terms(db, rule, kept_kind, missing):
    """``BLACKLIST_RULE`` has no single kind: the edit check must take it from each term, not raise ``KeyError``."""
    _seed(db)
    add_setting(db, "BLACKLIST_RULE", context="multisite", type="text", multiple="blacklist-rule")
    add_global_value(db, setting_id="BLACKLIST_RULE", value=rule)
    entries = [{"kind": "ip", "value": "1.2.3.4"}, {"kind": "country", "value": "FR"}]
    assert db.create_resource_group("office", name="office", entries=entries) == ""

    error = db.update_resource_group("office", entries=[{"kind": kept_kind, "value": "5.6.7.8" if kept_kind == "ip" else "DE"}])

    assert error == (f"Resource group @office must keep {missing} entries while referenced by settings of that type" if missing else "")


@pytest.mark.parametrize("writer", ["create-template", "update-template", "update-group"])
def test_template_and_group_writes_refuse_when_the_location_lock_is_held(db, writer):
    _seed(db)
    add_setting(db, "BLACKLIST_IP", context="multisite", type="multivalue")
    assert db.create_resource_group("office", name="office", entries=[{"kind": "ip", "value": "1.2.3.4"}]) == ""
    steps = [{"title": "S", "settings": ["BLACKLIST_IP"]}]
    assert db.create_template("t", name="t", settings={"BLACKLIST_IP": "1.1.1.1"}, steps=steps) == ""
    writes = {
        "create-template": lambda: db.create_template("u", name="u", settings={"BLACKLIST_IP": "@office"}, steps=steps),
        "update-template": lambda: db.update_template("t", settings={"BLACKLIST_IP": "@office"}, steps=steps),
        "update-group": lambda: db.update_resource_group("office", entries=[{"kind": "ip", "value": "5.6.7.8"}]),
    }

    with _lock_held_elsewhere(db):
        assert writes[writer]() == LOCK_REFUSAL

    _assert_lock_released(db)
    # Nothing was written, and the same write goes through once the lock is free.
    assert writes[writer]() == ""
    _assert_lock_released(db)
