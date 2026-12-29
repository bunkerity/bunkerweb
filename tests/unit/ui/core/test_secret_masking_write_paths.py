"""The masking of secrets for users without `write` holds at the response boundary, and nothing masked is ever written back.

Real Flask app, templates, Config model and isolated persistence. Redaction metadata travels with view-only artifacts.
"""

from importlib import import_module
from io import BytesIO
from json import dumps, loads
from re import search
from zipfile import ZipFile

import pytest

from test_reader_route_matrix import signed_client
from test_reader_secret_masking import MARKERS, PLACEHOLDER, SERVICE, _plugins, _settings_catalog, stack as reader_stack

stack = reader_stack

FORM_MARKER = "__BW_REDACTED"
ENV_MARKER = "# BUNKERWEB_REDACTED "
CORS = {"Sec-Fetch-Mode": "cors"}
GLOBAL_SECRETS = ("REDIS_PASSWORD", "CROWDSEC_API_KEY", "SESSIONS_SECRET", "PRO_LICENSE_KEY")


def _late_login(stack, username, *, writer):
    """A PRO authentication hook (headers-mode SSO): it signs a user in after the core request setup ran, so the user the page is built for changes."""
    from flask_login import login_user

    from _ui_core_main import UiUser

    stack.users[username] = UiUser(username, admin=False, roles=("writer",) if writer else ("reader",), permissions=("read", "write") if writer else ("read",))

    def hook():
        login_user(stack.main.load_user(username))

    stack.app.config["BEFORE_REQUEST_HOOKS"].append(hook)


# ---------------------------------------------------------------- item 2: the identity at the end of the request decides


def test_a_reader_session_signed_in_as_a_writer_by_a_late_hook_gets_the_values(stack):
    _late_login(stack, "bob", writer=True)
    client = signed_client(stack, reader=True)
    response = client.get("/global-settings?mode=advanced")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    for name in GLOBAL_SECRETS:
        assert search(rf'<input[^>]+name="{name}"[^>]+data-original="{MARKERS[name]}"', text), name
    assert f'name="{FORM_MARKER}"' not in text
    assert client.get("/global-settings?as_json=true").get_json()["REDIS_PASSWORD"]["value"] == MARKERS["REDIS_PASSWORD"]


def test_a_writer_session_signed_in_as_a_reader_by_a_late_hook_gets_no_values(stack):
    _late_login(stack, "mallory", writer=False)
    for path in ("/global-settings?mode=advanced", "/global-settings?mode=raw", f"/services/{SERVICE}?mode=advanced", "/global-settings?as_json=true"):
        response = signed_client(stack, reader=False).get(path)
        assert response.status_code == 200, path
        text = response.get_data(as_text=True)
        assert not any(MARKERS[name] in text for name in (*GLOBAL_SECRETS, "AUTH_BASIC_PASSWORD")), path


@pytest.mark.parametrize("path", [f"/services/{SERVICE}", "/pro/key"])
def test_setting_forms_refuse_redaction_metadata_before_queueing_a_write(stack, path):
    response = signed_client(stack, reader=False).post(path, data={"csrf_token": "t", FORM_MARKER: "yes", "PRO_LICENSE_KEY": PLACEHOLDER})
    assert response.status_code == 302
    assert stack.deps.CONFIG_TASKS_EXECUTOR.submitted == []


# ---------------------------------------------------------------- items 3 and 4: what a writer can store


def _import(stack, content, *, writer=True):
    stack.deps.BW_CONFIG.check_variables.side_effect = lambda variables, *a, **kw: dict(variables)
    stack.deps.BW_CONFIG.new_service.return_value = ("created", 0)
    return signed_client(stack, reader=not writer).post(
        "/services/import", data={"csrf_token": "t", "services_file": (BytesIO(content.encode()), "services_export.env")}, content_type="multipart/form-data"
    )


def test_an_export_made_for_a_reader_is_refused_whole_by_the_import(stack):
    export = signed_client(stack, reader=True).get(f"/services/export?services={SERVICE}").get_data(as_text=True)
    assert PLACEHOLDER in export
    stack.db.get_services.return_value = []  # the service no longer exists: the import would create it
    response = _import(stack, export)
    assert response.status_code == 302
    stack.deps.BW_CONFIG.new_service.assert_not_called()
    assert stack.deps.CONFIG_TASKS_EXECUTOR.submitted == [], "refused before the task that writes"


@pytest.mark.parametrize("archive", [False, True])
def test_a_partially_masked_export_is_refused_before_any_write(stack, archive):
    stack.deps.BW_CONFIG.get_plugins_settings.return_value = {**_settings_catalog(), "REVERSE_PROXY_HEADERS": {"type": "text"}}
    config = stack.deps.BW_CONFIG.get_config()
    config[f"{SERVICE}_REVERSE_PROXY_HEADERS"] = "Authorization Bearer sample;X-Env prod"
    del config[f"{SERVICE}_AUTH_BASIC_PASSWORD"]
    stack.deps.BW_CONFIG.get_config.side_effect = None
    stack.deps.BW_CONFIG.get_config.return_value = config
    query = "&include_configs=yes" if archive else ""
    response = signed_client(stack, reader=True).get(f"/services/export?services={SERVICE}{query}")
    artifact = response.get_data()
    if archive:
        with ZipFile(BytesIO(artifact)) as bundle:
            raw = bundle.read("services_export.env").decode()
    else:
        raw = artifact.decode()
    assert ENV_MARKER + f"{SERVICE}_REVERSE_PROXY_HEADERS=Authorization {PLACEHOLDER};X-Env prod" in raw
    assert "Bearer sample" not in raw
    response = signed_client(stack, reader=False).post(
        "/services/import",
        data={"csrf_token": "t", "services_file": (BytesIO(artifact), "export.zip" if archive else "export.env")},
    )
    assert response.status_code == 302
    stack.deps.CONFIG_TASKS_EXECUTOR.submitted == []
    stack.deps.BW_CONFIG.new_service.assert_not_called()


def test_the_import_still_takes_a_plain_literal_placeholder(stack):
    stack.db.get_services.return_value = []
    _import(stack, f"new.example.com_SERVER_NAME=new.example.com\nnew.example.com_AUTH_BASIC_PASSWORD={PLACEHOLDER}\n")
    stack.deps.BW_CONFIG.new_service.assert_called_once()
    assert stack.deps.BW_CONFIG.new_service.call_args.args[0]["AUTH_BASIC_PASSWORD"] == PLACEHOLDER


@pytest.fixture
def template_stack(stack):
    stack.db.get_templates.return_value = {}
    stack.db.get_template_details.return_value = {
        "name": "T",
        "settings": [{"key": "AUTH_BASIC_PASSWORD", "default": "MARK-tpl-8d", "setting_id": "AUTH_BASIC_PASSWORD", "suffix": 0, "step_id": 1, "order": 0}],
        "steps": [{"title": "s", "subtitle": None, "settings": ["AUTH_BASIC_PASSWORD"], "configs": []}],
        "configs": [],
    }
    stack.db.create_template.return_value = ""
    stack.db.update_template.return_value = ""
    return stack


def _save_template(stack, path, template):
    return signed_client(stack, reader=False).post(path, data={"csrf_token": "t", "template": dumps(template)}, headers=CORS)


def test_a_template_saved_from_a_masked_template_is_refused(template_stack):
    masked = loads(signed_client(template_stack, reader=True).get("/templates/t1/json", headers=CORS).get_data(as_text=True))["template"]
    assert masked["settings"]["AUTH_BASIC_PASSWORD"] == PLACEHOLDER
    assert masked["redacted"] is True
    create = _save_template(template_stack, "/templates/create", masked | {"id": "t2"})
    update = _save_template(template_stack, "/templates/t1/update", masked)
    assert (create.status_code, update.status_code) == (400, 400)
    assert "redacted" in create.get_json()["message"].lower()
    template_stack.db.create_template.assert_not_called()
    template_stack.db.update_template.assert_not_called()


def test_a_template_with_a_literal_placeholder_password_is_saved(template_stack):
    clear = {
        "id": "t2",
        "name": "T",
        "settings": {"AUTH_BASIC_PASSWORD": PLACEHOLDER},
        "steps": [{"title": "s", "settings": ["AUTH_BASIC_PASSWORD"]}],
        "configs": [],
    }
    assert _save_template(template_stack, "/templates/create", clear).status_code == 200
    template_stack.db.create_template.assert_called_once()


# ---------------------------------------------------------------- item 5: the BunkerNet instance credential in the cache views


def test_the_bunkernet_instance_id_cache_file_is_super_admin_only(stack):
    stack.db.get_job_cache_file.return_value = {"data": b"MARK-bn-id", "file_name": "instance.id", "plugin_id": "bunkernet", "job_name": "bunkernet-register"}
    for query in ("", "?download=1"):
        path = f"/cache/global/bunkernet/bunkernet-register/instance.id{query}"
        reader = signed_client(stack, reader=True).get(path)
        assert reader.status_code == 403 and b"MARK-bn-id" not in reader.get_data(), path
        assert b"MARK-bn-id" in signed_client(stack, reader=False).get(path).get_data(), path


# ---------------------------------------------------------------- item 6: the stored value, through the real Config


@pytest.fixture
def persisted(stack, db):
    from fixtures.seed import add_global_value, make_general_settings
    from test_reader_secret_masking import _config

    settings = _settings_catalog()
    general = make_general_settings() | settings
    assert db.init_tables([general])[0]
    assert db.initialize_db("1.6.19", "Docker") in ("", None)
    for key in GLOBAL_SECRETS:
        add_global_value(db, setting_id=key, value=MARKERS[key], method="ui")
    config = _config([])
    config._Config__db = db
    stack.deps.BW_CONFIG.check_variables.side_effect = config.check_variables
    stack.deps.BW_CONFIG.edit_global_conf.side_effect = config.edit_global_conf
    stack.db.get_config.side_effect = db.get_config
    stack.db.get_config_token.side_effect = db.get_config_token
    stack.store = db
    return stack


def _form(**changes):
    form = {name: value for name, value in MARKERS.items() if name in (*GLOBAL_SECRETS, "WORKER_PROCESSES")}
    return {"csrf_token": "t"} | form | changes


def test_a_writer_saving_the_form_with_the_passwords_untouched_keeps_the_stored_secrets(persisted):
    response = signed_client(persisted, reader=False).post("/global-settings", data=_form(WORKER_PROCESSES="4"))
    assert response.status_code == 302
    saved = persisted.store.get_config(global_only=True)
    assert saved["WORKER_PROCESSES"] == "4"
    for name in GLOBAL_SECRETS:
        assert saved[name] == MARKERS[name], name


def test_a_writer_posting_a_masked_page_changes_nothing(persisted):
    reader = signed_client(persisted, reader=True).get("/global-settings?mode=raw")
    assert f'name="{FORM_MARKER}"' in reader.get_data(as_text=True)
    assert f"{ENV_MARKER}REDIS_PASSWORD={PLACEHOLDER}" in reader.get_data(as_text=True)
    response = signed_client(persisted, reader=False).post(
        "/global-settings", data=_form(**{FORM_MARKER: "yes", "REDIS_PASSWORD": PLACEHOLDER, "WORKER_PROCESSES": "9"})
    )
    assert response.status_code == 302
    assert persisted.deps.CONFIG_TASKS_EXECUTOR.submitted == []
    assert persisted.store.get_config(global_only=True)["REDIS_PASSWORD"] == MARKERS["REDIS_PASSWORD"]


@pytest.mark.parametrize("password", [PLACEHOLDER, PLACEHOLDER + "\u2063"])
def test_a_writer_can_store_the_literal_placeholder_as_a_password(persisted, password):
    signed_client(persisted, reader=False).post("/global-settings", data=_form(REDIS_PASSWORD=password))
    assert persisted.store.get_config(global_only=True)["REDIS_PASSWORD"] == password
    entry = signed_client(persisted, reader=True).get("/global-settings?as_json=true").get_json()["REDIS_PASSWORD"]
    assert entry["redacted"] is True


def test_a_reader_post_changes_nothing(persisted):
    response = signed_client(persisted, reader=True).post("/global-settings", data=_form(WORKER_PROCESSES="4"))
    assert response.status_code == 403
    assert persisted.deps.CONFIG_TASKS_EXECUTOR.submitted == []
    assert persisted.store.get_config(global_only=True)["REDIS_PASSWORD"] == MARKERS["REDIS_PASSWORD"]


def test_embedded_plugin_page_masks_render_context_and_cards(stack, monkeypatch, tmp_path):
    plugin = import_module("app.routes.plugins")
    ui = tmp_path / "demo" / "ui"
    ui.mkdir(parents=True)
    (ui / "template.html").write_text("{{ config.REDIS_PASSWORD.value }} {{ pre_render.data.info_instance_id.value }}", encoding="utf-8")
    stack.deps.BW_CONFIG.get_plugins.return_value = _plugins() | {"demo": _plugins()["general"] | {"name": "Demo", "type": "pro"}}
    monkeypatch.setattr(plugin, "get_plugin_path", lambda _: ui.parent)
    monkeypatch.setattr(plugin, "run_action", lambda *args, **kwargs: {"status": "ok", "data": {"info_instance_id": {"secret": True, "value": "demo-card"}}})
    reader = signed_client(stack, reader=True).get("/plugins/demo")
    writer = signed_client(stack, reader=False).get("/plugins/demo")
    assert reader.status_code == writer.status_code == 200
    assert MARKERS["REDIS_PASSWORD"] not in reader.get_data(as_text=True)
    assert "demo-card" not in reader.get_data(as_text=True)
    assert MARKERS["REDIS_PASSWORD"] in writer.get_data(as_text=True)
    assert "demo-card" in writer.get_data(as_text=True)
