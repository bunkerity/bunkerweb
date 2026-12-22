"""L-UI-LITERAL: every message `app/models/config.py` can show a user is translated.

`Config.check_variables` and the conflict helpers build their refusals inside the model, where the
route's own `translated(...) or "<English>"` cannot reach them. They are flashed (or queued with
`enqueue_flash`) as they are, so an English literal there is English in every locale. Two guarantees:

* behaviour: in a French / German request each refusal is the catalog text, not the English one;
* a scan of the file: no refusal literal can be added later without going through `translated()`.

The executor tasks that call these functions run outside the request, but `LocaleThreadPoolExecutor`
carries the request's locale into them (`test_config_task_locale.py`), so `translated()` works there.
"""

import ast
from json import loads
from pathlib import Path
from re import compile as re_compile, error as RegexError
from unittest.mock import Mock

import pytest
from flask import Flask, session

from app.i18n import init_i18n
from app.models import config as config_module
from app.models.config import Config, server_name_conflict, service_prefix_conflict
from ui_data_fakes import MemoryUIData as _FakeData

ROOT = Path(__file__).resolve().parents[3]
LOCALES = ROOT / "src" / "ui" / "app" / "static" / "locales"
SOURCE = ROOT / "src" / "ui" / "app" / "models" / "config.py"

NEW_KEYS = [
    "services.flash.original_name_missing",
    "services.flash.service_prefix_conflict",
    "config_check.flash.variable_not_editable_ignored",
    "config_check.flash.variable_not_valid",
    "config_check.flash.variable_managed_by",
    "config_check.flash.server_name_empty",
    "config_check.flash.template_unknown",
    "config_check.flash.template_layer_position",
    "config_check.flash.value_has_newline",
    "config_check.flash.invalid_regex",
    "config_check.flash.greylist_without_entries",
]


def _catalog(language: str) -> dict:
    return loads((LOCALES / f"{language}.json").read_text(encoding="utf-8"))


def _text(language: str, entry: str, /, **variables) -> str:
    node = _catalog(language)
    for part in entry.split("."):
        node = node[part]
    for name, value in variables.items():
        node = node.replace("{{" + name + "}}", str(value))
    return node


@pytest.fixture
def app():
    application = Flask("bw_ui_config_model_literals", root_path=str(ROOT / "src" / "ui"))
    application.config["SECRET_KEY"] = "test"
    init_i18n(application)
    return application


@pytest.fixture(autouse=True)
def _no_blacklist(monkeypatch):
    monkeypatch.setattr("app.models.config.get_blacklisted_settings", lambda global_config: set())


def _config(settings, *, templates=None):
    cfg = Config.__new__(Config)
    cfg._Config__data = _FakeData(TO_FLASH=[])
    cfg._Config__ignore_regex_check = False
    cfg._Config__api_client = Mock(get_templates=lambda: templates or {})
    cfg.get_plugins_settings = lambda: settings  # type: ignore[method-assign]
    return cfg


SETTINGS = {
    "TXT": {"type": "text", "regex": "^.*$", "context": "global"},
    "NUM": {"type": "number", "regex": r"^\d+$", "context": "global"},
    "BAD_REGEX": {"type": "text", "regex": "(", "context": "global"},
    "SERVER_NAME": {"type": "text", "regex": "^.*$", "context": "multisite"},
    "USE_TEMPLATE": {"type": "multivalue", "regex": "^.*$", "context": "multisite", "separator": " "},
    "USE_GREYLIST": {"type": "check", "regex": "^(yes|no)$", "context": "multisite"},
    "GREYLIST_IP": {"type": "multivalue", "regex": "^.*$", "context": "multisite", "separator": " "},
}


def _refusals(app, language, to_check, *, config=None, global_config=False, blacklisted=(), templates=None):
    """The refusal messages `check_variables` gives for `to_check`, in a request of `language`."""
    cfg = _config(SETTINGS, templates=templates)
    variables = dict(to_check)
    refused: list = []
    with app.test_request_context("/"):
        session["language"] = language
        from unittest.mock import patch

        with patch("app.models.config.get_blacklisted_settings", lambda global_config: set(blacklisted)):
            cfg.check_variables(variables, config or {}, dict(to_check), global_config=global_config, refused=refused)
    return refused


# (id, key of the expected catalog entry, check_variables arguments, variables of the message)
CASES = [
    ("not_valid", "config_check.flash.variable_not_valid", {"to_check": {"NUM": "abc"}}, {"key": "NUM"}),
    ("not_editable", "config_check.flash.variable_not_editable_ignored", {"to_check": {"TXT": "x"}, "blacklisted": ["TXT"]}, {"key": "TXT"}),
    (
        "managed_by",
        "config_check.flash.variable_managed_by",
        {"to_check": {"TXT": "y"}, "config": {"TXT": {"value": "x", "method": "autoconf", "global": False}}},
        {"key": "TXT", "method": "autoconf"},
    ),
    ("server_name_empty", "config_check.flash.server_name_empty", {"to_check": {"SERVER_NAME": "  "}}, {}),
    ("newline", "config_check.flash.value_has_newline", {"to_check": {"TXT": "a\nb"}}, {"key": "TXT"}),
    (
        "unknown_template",
        "config_check.flash.template_unknown",
        {"to_check": {"USE_TEMPLATE": "typo"}, "templates": {"known": {}}},
        {"key": "USE_TEMPLATE", "templates": None},  # `templates` is built below: it embeds a translated fragment
    ),
    ("greylist", "config_check.flash.greylist_without_entries", {"to_check": {"USE_GREYLIST": "yes"}}, {}),
]


def _regex_error() -> str:
    try:
        re_compile("(")
    except RegexError as e:
        return str(e)
    raise AssertionError("unreachable")


@pytest.mark.parametrize("language", ["fr", "de"])
@pytest.mark.parametrize("name, key, arguments, variables", CASES, ids=[case[0] for case in CASES])
def test_a_check_variables_refusal_is_in_the_language_of_the_request(app, language, name, key, arguments, variables):
    variables = dict(variables)
    if name == "unknown_template":
        variables["templates"] = _text(language, "config_check.flash.template_layer_position", layer="typo", position=1)

    refused = _refusals(app, language, **arguments)

    assert refused == [_text(language, key, **variables)]
    assert refused != [_text("en", key, **{**variables, "templates": '"typo" at position 1'})]


@pytest.mark.parametrize("language", ["fr", "de"])
def test_an_invalid_setting_regex_refusal_is_in_the_language_of_the_request(app, language):
    cfg = _config({"BAD_REGEX": SETTINGS["BAD_REGEX"]})
    refused: list = []
    with app.test_request_context("/"):
        session["language"] = language
        cfg.check_variables({"BAD_REGEX": "x"}, {}, {"BAD_REGEX": "x"}, refused=refused)

    expected = _text(language, "config_check.flash.invalid_regex", setting="BAD_REGEX", regex="(", error=_regex_error())
    assert refused == [expected]


@pytest.mark.parametrize("language", ["fr", "de"])
def test_the_service_conflicts_are_in_the_language_of_the_request(app, language):
    with app.test_request_context("/"):
        session["language"] = language
        exists = server_name_conflict([{"SERVER_NAME": "app.example.com"}], "app.example.com")
        prefix = service_prefix_conflict([{"SERVER_NAME": "app"}], "app_api")

    assert exists == _text(language, "services.flash.service_already_exists", service="app.example.com")
    assert prefix == _text(language, "services.flash.service_prefix_conflict", name="app_api", other="app")


@pytest.mark.parametrize("language", ["fr", "de"])
def test_an_edit_without_its_original_name_is_refused_in_the_language_of_the_request(app, language):
    cfg = _config(SETTINGS)
    with app.test_request_context("/"):
        session["language"] = language
        message, error = cfg.edit_service("", {"SERVER_NAME": "app.example.com"})
        shared = config_module.original_name_missing()

    assert error == 1
    assert message == shared == _text(language, "services.flash.original_name_missing")


@pytest.mark.parametrize("language", ["en", "fr", "de"])
def test_a_translated_already_exists_refusal_is_recognised_whatever_the_language(app, language):
    """`update_service` flashes that refusal as a warning, not an error: it has to tell it apart by its meaning, not by its English words."""
    with app.test_request_context("/"):
        session["language"] = language
        exists = server_name_conflict([{"SERVER_NAME": "app.example.com"}], "app.example.com")
        other = service_prefix_conflict([{"SERVER_NAME": "app"}], "app_api")

        assert config_module.is_service_exists_refusal(exists) is True
        assert config_module.is_service_exists_refusal(other) is False
        assert config_module.is_service_exists_refusal("The API refused the save.") is False


def test_without_a_request_the_english_text_is_kept():
    """Background code with no app context (and every unit test that calls the model bare) still gets a sentence."""
    assert server_name_conflict([{"SERVER_NAME": "a.test"}], "a.test") == "Service a.test already exists."
    assert config_module.original_name_missing() == "The service was not saved because its original name was not provided."
    assert config_module.is_service_exists_refusal("Service a.test already exists.") is True


@pytest.mark.parametrize("key", NEW_KEYS)
def test_every_new_message_is_really_translated_in_every_locale(key):
    english = _text("en", key)
    untranslated = [code for code in sorted(p.stem for p in LOCALES.glob("*.json")) if code != "en" and _text(code, key) == english]
    assert untranslated == []


# Every user-visible string of the model goes through `translated()`. The ones below are returned by
# `new_service`, `edit_service`, `edit_global_conf` and `delete_service` and no caller shows them: the
# routes replace a success with their own translated text, setup and the import discard it, and
# `Config.delete_service` has no caller in `src/`. They stay English until one does.
UNREACHABLE = {
    "f\"Configuration for {variables['SERVER_NAME'].split(' ')[0]} has been generated.\"",
    "f'Configuration for {old_server_name_splitted[0]} has been edited.'",
    "'The global settings have been edited.'",
    'f"Can\'t delete missing {service_name} configuration."',
    "f'Configuration for {service_name} has been deleted.'",
}


def _is_translated(node) -> bool:
    if isinstance(node, ast.Call):
        func = node.func
        return (func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)) == "translated"
    return isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and any(_is_translated(value) for value in node.values)


def _message_nodes(tree):
    """Every expression of the module that is handed to a user: `report_error(...)` arguments, the first
    element of a `return (message, code)`, a bare `return f"..."` and the module's string constants."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "report_error" and node.args:
            yield node.args[0]
        elif isinstance(node, ast.Return) and node.value is not None:
            value = node.value
            if isinstance(value, ast.Tuple) and value.elts and isinstance(value.elts[0], (ast.Constant, ast.JoinedStr, ast.BoolOp, ast.Call)):
                value = value.elts[0]
            parts = value.values if isinstance(value, ast.BoolOp) else [value]
            if any(isinstance(part, ast.JoinedStr) or (isinstance(part, ast.Constant) and isinstance(part.value, str)) for part in parts):
                yield value
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            yield node.value


def test_no_user_visible_literal_is_left_in_the_model():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    bare = []
    for node in _message_nodes(tree):
        if _is_translated(node) or ast.unparse(node) in UNREACHABLE:
            continue
        bare.append(f"{SOURCE.name}:{node.lineno} {ast.unparse(node)[:80]}")
    assert bare == []


def test_the_unreachable_allowlist_has_no_stale_entry():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    seen = {ast.unparse(node) for node in _message_nodes(tree)}
    assert UNREACHABLE <= seen
