"""Every POST the UI registers, classified, and what a reader may do with each (dev f7b1ede2d, adapted).

Dev drove its full Flask app through a `LoadedMain` harness that 1.7's unit venv cannot import
(`main.py` needs the whole UI), and its read-only-database matrix leaned on the retired `DB` handle.
This keeps the part that catches the 4e224d760 class of bug: a POST that only queries, resolved as a
`write` for the reader role, which shows a reader an empty table.

- `MANIFEST` is an explicit inventory. A new POST route in `app/routes/*.py`, `main.py` or a core
  plugin's UI blueprint fails `test_the_manifest_lists_every_post_route` until it is classified.
- The shipped `BiscuitMiddleware` then runs with a real reader token over every entry, each route
  registered under its real endpoint name and rule.

`/preferences/*` is self-service too (PO decision 2026-11-17, Kaneo BW-2188): both routes stamp
`current_user` and never read a username from the request, so the Biscuit policy lets every role reach them.
"""

import ast
from pathlib import Path

import pytest
from flask import Flask
from flask_login import LoginManager

from test_mfa_pending_access import _as, biscuit_module, keypair  # noqa: F401 (fixtures)

UI = Path(__file__).resolve().parents[3] / "src" / "ui"
CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"

# class -> what a reader token gets from POST:
#   read_post    the POST only queries: reaches the view
#   self_service acts on the caller's own account or preferences: reaches the view
#   write        stores or changes something: refused before the view runs
#   public       login and setup: no session token yet, so the check does not run
MANIFEST = {
    ("bans.bans_stats", "/bans/stats"): "read_post",
    ("bans.bans_timeseries", "/bans/timeseries"): "read_post",
    ("bans.bans_fetch", "/bans/fetch"): "read_post",
    ("bans.bans_ban", "/bans/ban"): "write",
    ("bans.bans_unban", "/bans/unban"): "write",
    ("bans.bans_runtime_leases", "/bans/runtime_leases"): "read_post",
    ("bans.bans_crowdsec_unban", "/bans/crowdsec_unban"): "write",
    ("bans.bans_update_duration", "/bans/update_duration"): "write",
    ("cache.cache_delete_bulk", "/cache/delete"): "write",
    ("certificates.certificates_create", "/certificates/create"): "write",
    ("certificates.certificates_update", "/certificates/update"): "write",
    ("certificates.certificates_upload", "/certificates/upload"): "write",
    ("certificates.certificates_attach", "/certificates/attach"): "write",
    ("certificates.certificates_detach", "/certificates/detach"): "write",
    ("certificates.certificates_action", "/certificates/action"): "write",
    ("configs.configs_convert", "/configs/convert"): "write",
    ("configs.configs_delete", "/configs/delete"): "write",
    ("configs.configs_new", "/configs/new"): "write",
    ("configs.configs_edit", "/configs/<string:service>/<string:config_type>/<string:name>"): "write",
    ("configs.configs_import", "/configs/import"): "write",
    ("crowdsec.crowdsec_unban", "/crowdsec/unban"): "write",
    ("global_settings.global_settings_page", "/global-config"): "write",
    ("global_settings.global_settings_page", "/global-settings"): "write",
    ("global_settings.global_settings_plugin_page", "/global-settings/plugins/<string:plugin>"): "write",
    ("home.home_dashboard", "/home/dashboard"): "read_post",
    ("instances.instances_new", "/instances/new"): "write",
    ("instances.instances_enroll", "/instances/<string:hostname>/enroll"): "write",
    ("instances.instances_rotate", "/instances/<string:hostname>/rotate"): "write",
    ("instances.instances_revoke", "/instances/<string:hostname>/revoke"): "write",
    ("instances.instances_action", "/instances/<string:action>"): "write",
    ("jobs.jobs_run", "/jobs/run"): "write",
    ("login.login_page", "/login"): "public",
    ("login.login_webauthn_options", "/login/webauthn/options"): "public",
    ("login.login_webauthn_verify", "/login/webauthn/verify"): "public",
    ("plugins.delete_plugin", "/plugins/delete"): "write",
    ("plugins.enable_plugin", "/plugins/enable"): "write",
    ("plugins.plugins_refresh", "/plugins/refresh"): "write",
    ("plugins.upload_plugin", "/plugins/upload"): "write",
    ("plugins.install_catalog_plugin", "/plugins/catalog/install"): "write",
    ("plugins.update_catalog_plugin", "/plugins/catalog/update"): "write",
    ("plugins.custom_plugin_page", "/plugins/<string:plugin>"): "write",
    ("preferences.dismiss_notice", "/preferences/notice"): "self_service",
    ("preferences.set_home_cards", "/preferences/home-cards"): "self_service",
    ("preferences.set_ui_display", "/preferences/ui"): "self_service",
    ("pro.pro_key", "/pro/key"): "write",
    ("pro.force_check", "/pro/force-check"): "write",
    ("pro.force_update", "/pro/force-update"): "write",
    ("pro.refresh_ui", "/pro/refresh-ui"): "write",
    ("profile.totp_refresh", "/profile/totp-refresh"): "self_service",
    ("profile.totp_disable", "/profile/totp-disable"): "self_service",
    ("profile.totp_enable", "/profile/totp-enable"): "self_service",
    ("profile.edit_profile", "/profile/edit"): "self_service",
    ("profile.wipe_old_sessions", "/profile/wipe-other-sessions"): "self_service",
    ("profile.revoke_one_session", "/profile/revoke-session"): "self_service",
    ("profile.webauthn_register_options", "/profile/webauthn/register/options"): "self_service",
    ("profile.webauthn_register_verify", "/profile/webauthn/register/verify"): "self_service",
    ("profile.webauthn_rename", "/profile/webauthn/rename"): "self_service",
    ("profile.webauthn_delete", "/profile/webauthn/delete"): "self_service",
    ("redirects.redirects_create", "/redirects/create"): "write",
    ("redirects.redirects_update", "/redirects/update"): "write",
    ("redirects.redirects_delete", "/redirects/delete"): "write",
    ("redirects.redirects_attach", "/redirects/attach"): "write",
    ("redirects.redirects_detach", "/redirects/detach"): "write",
    ("reports.reports_dashboard", "/reports/dashboard"): "read_post",
    ("reports.reports_fetch", "/reports/fetch"): "read_post",
    ("reports.reports_filters", "/reports/filters"): "read_post",
    ("reports.report_data_fetch", "/reports/data"): "read_post",
    ("resource_groups.resource_groups_save", "/groups/save"): "write",
    ("resource_groups.resource_groups_clone", "/groups/clone"): "write",
    ("resource_groups.resource_groups_delete", "/groups/delete"): "write",
    ("services.services_fetch", "/services/fetch"): "read_post",
    ("services.services_convert", "/services/convert"): "write",
    ("services.services_mode_convert", "/services/<string:service>/mode"): "write",
    ("services.services_delete", "/services/delete"): "write",
    ("services.services_resource_detach", "/services/<string:service>/resources/detach"): "write",
    ("services.services_resource_attach", "/services/<string:service>/resources/attach"): "write",
    ("services.services_service_page", "/services/<string:service>"): "write",
    ("services.services_new_create", "/services/new/create"): "write",
    ("services.services_plugin_page", "/services/<string:service>/plugins/<string:plugin>"): "write",
    ("services.services_template_page", "/services/<string:service>/templates/<string:template>"): "write",
    ("services.services_service_import", "/services/import"): "write",
    ("setup.setup_page", "/setup"): "public",
    ("templates.templates_import", "/templates/import"): "write",
    ("templates.templates_create", "/templates/create"): "write",
    ("templates.templates_catalog_install", "/templates/catalog/install"): "write",
    ("templates.templates_catalog_update", "/templates/catalog/update"): "write",
    ("templates.templates_update", "/templates/<template_id>/update"): "write",
    ("templates.templates_delete_multiple", "/templates/delete"): "write",
    ("templates.templates_delete", "/templates/<template_id>/delete"): "write",
    ("totp.totp_page", "/totp"): "self_service",
    ("totp.totp_webauthn_options", "/totp/webauthn/options"): "self_service",
    ("totp.totp_webauthn_verify", "/totp/webauthn/verify"): "self_service",
    ("upstreams.upstreams_create", "/upstreams/create"): "write",
    ("upstreams.upstreams_update", "/upstreams/update"): "write",
    ("upstreams.upstreams_delete", "/upstreams/delete"): "write",
    ("upstreams.upstreams_attach", "/upstreams/attach"): "write",
    ("upstreams.upstreams_detach", "/upstreams/detach"): "write",
    ("web_cache.web_cache_purge", "/web-cache/purge"): "write",
    ("workflows.workflows_create", "/workflows/create"): "write",
    ("workflows.workflows_update", "/workflows/update"): "write",
    ("workflows.workflows_clone", "/workflows/clone"): "write",
    ("workflows.workflows_delete", "/workflows/delete"): "write",
    ("workflows.workflows_attach", "/workflows/attach"): "write",
    ("workflows.workflows_detach", "/workflows/detach"): "write",
    ("workflows.workflows_test", "/workflows/<string:workflow_id>/test"): "read_post",
    ("workflows.workflows_validate", "/workflows/<string:workflow_id>/validate"): "read_post",
    ("workflows.workflows_save", "/workflows/<string:workflow_id>/save"): "write",
    ("set_theme", "/set_theme"): "self_service",
    ("set_language", "/set_language"): "self_service",
    ("set_columns_preferences", "/set_columns_preferences"): "self_service",
    ("clear_notifications", "/clear_notifications"): "self_service",
}

KNOWN_CLASSES = {"read_post", "self_service", "write", "public"}


def _post_routes():
    """`{(endpoint, rule)}` for every POST view the UI and the core plugins' UI blueprints register."""
    found = set()
    files = [*sorted((UI / "app" / "routes").glob("*.py")), UI / "main.py", *sorted(CORE.glob("*/ui/blueprints/*.py"))]
    for path in files:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if isinstance(decorator, ast.Call) and ast.unparse(decorator.func).endswith(".route") and "POST" in ast.unparse(decorator):
                    owner = ast.unparse(decorator.func).rsplit(".", 1)[0]
                    # `main.py` registers on the app itself: its endpoints carry no blueprint prefix
                    found.add((node.name if owner == "app" else f"{owner}.{node.name}", decorator.args[0].value))
    return found


def test_the_manifest_lists_every_post_route():
    actual = _post_routes()

    assert actual - set(MANIFEST) == set(), "unclassified POST routes: classify them in MANIFEST"
    assert set(MANIFEST) - actual == set(), "stale MANIFEST entries"
    assert set(MANIFEST.values()) <= KNOWN_CLASSES


@pytest.fixture
def app(biscuit_module, keypair, tmp_path):  # noqa: F811
    public_key = tmp_path / "biscuit.pub"
    public_key.write_text(str(keypair.public_key))

    application = Flask("bw_ui_reader_matrix_test")
    application.secret_key = "test"
    application.config.update(BISCUIT_PUBLIC_KEY_PATH=str(public_key), CHECK_PRIVATE_IP=False)
    # `current_user` needs a login manager to answer "anonymous" for a request that has no token yet
    LoginManager(application).user_loader(lambda _id: None)
    biscuit_module.BiscuitMiddleware(application)

    views = {}
    for endpoint, rule in MANIFEST:
        # One view per endpoint: a view that serves two rules (`/global-settings`, `/global-config`) is one function
        view = views.setdefault(endpoint, lambda **_: "reached")
        application.add_url_rule(rule, endpoint=endpoint, view_func=view, methods=["POST"], strict_slashes=False)
    return application


def _url(app, endpoint, rule):
    route = next(r for r in app.url_map.iter_rules() if r.endpoint == endpoint and r.rule == rule)
    return route.build({name: "x" for name in route.arguments})[1]


def _entries(*classes, **marks):
    return [pytest.param(endpoint, rule, id=f"{endpoint}:{rule}", **marks) for (endpoint, rule), cls in MANIFEST.items() if cls in classes]


@pytest.mark.parametrize("endpoint,rule", _entries("read_post", "self_service"))
def test_a_reader_reaches_every_read_or_self_service_post(app, biscuit_module, keypair, endpoint, rule):  # noqa: F811
    response = _as(app, biscuit_module, keypair, "reader").post(_url(app, endpoint, rule))

    assert response.status_code == 200, f"POST {rule} ({endpoint}) refused to a reader: {response.get_data(as_text=True)!r}"


@pytest.mark.parametrize("endpoint,rule", _entries("write"))
def test_a_reader_is_refused_every_write_before_the_view(app, biscuit_module, keypair, endpoint, rule):  # noqa: F811
    response = _as(app, biscuit_module, keypair, "reader").post(_url(app, endpoint, rule))

    assert response.status_code == 403, f"POST {rule} ({endpoint}) let a reader write"
    assert b"reached" not in response.data


@pytest.mark.parametrize("endpoint,rule", _entries("read_post", "self_service", "write"))
def test_a_writer_reaches_every_post(app, biscuit_module, keypair, endpoint, rule):  # noqa: F811
    assert _as(app, biscuit_module, keypair, "writer").post(_url(app, endpoint, rule)).status_code == 200


@pytest.mark.parametrize("endpoint,rule", _entries("public"))
def test_login_and_setup_run_without_a_session_token(app, endpoint, rule):
    assert app.test_client().post(_url(app, endpoint, rule)).status_code == 200


def test_every_preferences_route_is_self_service():
    """The `/preferences/` policy opens the whole prefix to a reader: a route added under it must be
    self-service (act on `current_user` only), or live elsewhere."""
    assert {cls for (_, rule), cls in MANIFEST.items() if rule.startswith("/preferences/")} == {"self_service"}


def test_the_preferences_routes_never_take_the_account_from_the_request():
    source = (UI / "app" / "routes" / "preferences.py").read_text(encoding="utf-8")

    assert "request.view_args" not in source
    assert not any(token in source for token in ('body.get("username")', 'body.get("user")', 'form["username"]', "<string:username>", "<username>"))


@pytest.mark.parametrize("path", ["/preferences", "/preferences-evil/notice", "/preferencesx", "/set_theme-evil"])
def test_a_reader_is_refused_a_path_that_only_resembles_a_self_service_one(app, biscuit_module, keypair, path):  # noqa: F811
    assert _as(app, biscuit_module, keypair, "reader").post(path).status_code == 403


def test_an_unrouted_preferences_path_gives_a_reader_nothing_a_routed_one_does_not(app, biscuit_module, keypair):  # noqa: F811
    """No `url_rule` (a 404 path): the resource falls back to `request.path`, which the policy then
    accepts for the prefix. The middleware lets it through to Flask's 404 and no view runs, so the
    reader reaches nothing it could not already reach through a registered `/preferences/*` route."""
    response = _as(app, biscuit_module, keypair, "reader").post("/preferences/not-a-route")

    assert response.status_code == 404
    assert b"reached" not in response.data
