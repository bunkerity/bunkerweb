"""One setting has one value under a template, whoever saves it.

Order: the service's own value, then a value set globally, then the template, then the default. A template selected on the
service (not the global one) comes before the global value (``docs/concepts.md``, "Templates and settings you configure
yourself"). The environment cases go through the real ``Configurator`` then ``save_config``, as ``gen/save_config.py`` does;
the API cases build the snapshot the way ``routers/services.py`` does.
"""

import json
import logging
from pathlib import Path
from sys import path as sys_path

import pytest

from config_snapshots import read_database_config
from fixtures.seed import make_core_plugin, make_general_settings, session
from model import Global_values, Services_settings

sys_path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "common" / "gen"))

from Configurator import Configurator  # type: ignore  # noqa: E402

pytestmark = pytest.mark.slow

LOGGER = logging.getLogger("template-values-test")
LOGGER.addHandler(logging.NullHandler())


def _setting(setting_id, kind, default, regex="^.*$", context="multisite", **extra):
    return {"id": setting_id, "context": context, "default": default, "help": "h", "label": "L", "regex": regex, "type": kind, **extra}


SETTINGS = {
    "MAX_SIZE": _setting("max-size", "text", "10m"),
    "AUTO_FLAG": _setting("auto-flag", "check", "no", "^(yes|no)$"),
    "USE_REVERSE_PROXY": _setting("use-reverse-proxy", "check", "no", "^(yes|no)$"),
    "REVERSE_PROXY_HOST": _setting("reverse-proxy-host", "text", "", multiple="reverse-proxy"),
    "REVERSE_PROXY_URL": _setting("reverse-proxy-url", "text", "/", multiple="reverse-proxy"),
    "REVERSE_PROXY_WS": _setting("reverse-proxy-ws", "check", "no", "^(yes|no)$", multiple="reverse-proxy"),
}

TEMPLATES = {
    "low": {"MAX_SIZE": "100m", "AUTO_FLAG": "yes", "USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://template:8080", "REVERSE_PROXY_URL": "/"},
    "high": {"MAX_SIZE": "1m"},
}


def _general():
    return make_general_settings() | {"USE_TEMPLATE": _setting("use-template", "multivalue", "", separator=" ")}


class Stack:
    """A database with the two templates, and the three ways of saving into it."""

    def __init__(self, db, root: Path):
        self.db = db
        self.root = root
        db.init_tables([_general(), make_core_plugin("alpha", settings=SETTINGS)])
        db.initialize_db("1.7.0", "Docker")
        for name, settings in TEMPLATES.items():
            assert db.create_template(name, name=name, settings=settings, steps=[{"title": "S", "settings": list(settings)}]) == ""

        (root / "settings.json").write_text(json.dumps(_general()))
        for folder in ("core/alpha", "plugins", "pro"):
            (root / folder).mkdir(parents=True)
        (root / "core" / "alpha" / "plugin.json").write_text(json.dumps(make_core_plugin("alpha", settings=SETTINGS)))

    def env(self, **variables):
        """One scheduler start with these variables: Configurator, then the save ``gen/save_config.py`` does."""
        env = {"MULTISITE": "yes", "SERVER_NAME": "app1.test app2.test"} | {key.replace("__", ".", 1): value for key, value in variables.items()}
        path = self.root / "variables.env"
        path.write_text("".join(f"{key}={value}\n" for key, value in env.items()))
        configurator = Configurator(
            str(self.root / "settings.json"), str(self.root / "core"), str(self.root / "plugins"), str(self.root / "pro"), str(path), LOGGER
        )
        settings = configurator.get_config(self.db)
        ret = self.db.save_config(settings, "scheduler", changed=False, explicit_keys=configurator.explicit_keys)
        assert not isinstance(ret, str), ret

    def set_global(self, **variables):
        """``PATCH /global_settings``."""
        ret = self.db.save_config(variables, "api", skip_service_management=True, partial=True)
        assert not isinstance(ret, str), ret

    def patch_service(self, service, method="api", **variables):
        """``PATCH /services/{service}``: the stored snapshot plus the sent variables."""
        config = self.db.get_non_default_settings(methods=False, with_drafts=True)
        config.update({f"{service}_{key}": value for key, value in variables.items()})
        ret = self.db.save_config(config, method, explicit_keys={f"{service}_{key}" for key in variables})
        assert not isinstance(ret, str), ret

    def value(self, key, service="app1.test"):
        return self.db.get_config()[f"{service}_{key}"]

    def rows(self, setting_id, service="app1.test"):
        with session(self.db) as s:
            query = s.query(Services_settings).filter_by(service_id=service, setting_id=setting_id)
            return {row.suffix: (row.value, row.method) for row in query}

    def global_rows(self, setting_id):
        with session(self.db) as s:
            return {row.suffix: (row.value, row.method) for row in s.query(Global_values).filter_by(setting_id=setting_id)}


@pytest.fixture
def stack(db, tmp_path):
    return Stack(db, tmp_path)


class TestGlobalValueUnderGlobalTemplate:
    """BW-3325: a global value the user set comes before the global template, for every writer."""

    def test_an_api_global_value_reaches_the_services(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.set_global(MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "5m"
        assert stack.value("MAX_SIZE", "app2.test") == "5m"
        assert stack.db.get_config(service="app1.test")["MAX_SIZE"] == "5m"

    def test_an_env_global_value_is_not_copied_into_the_services(self, stack):
        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "5m"
        assert stack.rows("MAX_SIZE") == {}

    def test_a_service_patch_then_takes_effect(self, stack):
        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m")
        stack.patch_service("app1.test", MAX_SIZE="7m")

        assert stack.value("MAX_SIZE") == "7m"
        assert stack.value("MAX_SIZE", "app2.test") == "5m"
        assert stack.rows("MAX_SIZE", "app2.test") == {}

    def test_the_copies_an_earlier_version_stored_are_removed(self, stack):
        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m")
        with session(stack.db) as s:
            s.query(Services_settings).filter_by(setting_id="MAX_SIZE").delete()
            for service in ("app1.test", "app2.test"):
                s.add(Services_settings(service_id=service, setting_id="MAX_SIZE", value="5m", suffix=0, method="scheduler"))

        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m")

        assert stack.rows("MAX_SIZE") == {}
        assert stack.value("MAX_SIZE") == "5m"

    def test_a_scheduler_pass_does_not_shadow_an_api_global_value(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.set_global(MAX_SIZE="5m")
        stack.env(USE_TEMPLATE="low")

        assert stack.rows("MAX_SIZE") == {}
        assert stack.global_rows("MAX_SIZE") == {0: ("5m", "api")}
        assert stack.value("MAX_SIZE") == "5m"

    def test_without_a_global_value_the_template_applies(self, stack):
        stack.env(USE_TEMPLATE="low")

        assert stack.value("MAX_SIZE") == "100m"
        assert stack.rows("MAX_SIZE") == {}
        assert stack.global_rows("MAX_SIZE") == {}

    def test_a_drafted_global_value_is_not_in_force(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.set_global(MAX_SIZE="5m")
        ret = stack.db.save_config({"MAX_SIZE": "5m"}, "api", skip_service_management=True, partial=True, draft_settings={"MAX_SIZE": True})
        assert not isinstance(ret, str), ret

        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m", app1__test_MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "5m"
        assert stack.rows("MAX_SIZE") == {0: ("5m", "scheduler")}


class TestServiceValueEqualToTheTemplate:
    """BW-3296: a service sets the template's value back over a global value."""

    def test_from_the_environment_it_survives_a_save_and_a_restart(self, stack):
        for _ in range(2):
            stack.env(USE_TEMPLATE="low", AUTO_FLAG="no", app1__test_AUTO_FLAG="yes")

            assert stack.value("AUTO_FLAG") == "yes"
            assert stack.value("AUTO_FLAG", "app2.test") == "no"
            assert stack.rows("AUTO_FLAG") == {0: ("yes", "scheduler")}

    def test_from_the_api_it_is_stored(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.set_global(AUTO_FLAG="no")
        stack.patch_service("app1.test", AUTO_FLAG="yes")

        assert stack.value("AUTO_FLAG") == "yes"
        assert stack.value("AUTO_FLAG", "app2.test") == "no"

    def test_from_autoconf_it_is_stored(self, stack):
        stack.env(USE_TEMPLATE="low", AUTO_FLAG="no")
        ret = stack.db.save_config(
            {"MULTISITE": "yes", "SERVER_NAME": "auto.test", "auto.test_SERVER_NAME": "auto.test", "auto.test_AUTO_FLAG": "yes"}, "autoconf"
        )
        assert not isinstance(ret, str), ret

        assert stack.value("AUTO_FLAG", "auto.test") == "yes"

    def test_an_env_service_value_equal_to_the_global_one_is_kept(self, stack):
        stack.env(USE_TEMPLATE="low", AUTO_FLAG="no", app1__test_AUTO_FLAG="no")

        assert stack.value("AUTO_FLAG") == "no"
        assert stack.rows("AUTO_FLAG") == {0: ("no", "scheduler")}


class TestWhatTheOperatorDeclaredStays:
    """A value or a template declared on a service stays in force whatever happens to the global values later."""

    def _save_what_was_read(self, stack):
        read = stack.db.get_config(methods=True)
        config = {key: data["value"] for key, data in read.items() if data.get("method", "default") != "default" or data.get("template")}
        ret = stack.db.save_config(config, "ui")
        assert not isinstance(ret, str), ret

    def test_an_env_value_equal_to_the_template_outlives_a_later_global_value(self, stack):
        env = {"USE_TEMPLATE": "low", "app1__test_MAX_SIZE": "100m"}
        stack.env(**env)
        stack.set_global(MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "100m"
        assert stack.value("MAX_SIZE", "app2.test") == "5m"

        stack.env(**env)
        assert stack.rows("MAX_SIZE") == {0: ("100m", "scheduler")}

        stack.env(USE_TEMPLATE="low")
        assert stack.rows("MAX_SIZE") == {}
        assert stack.value("MAX_SIZE") == "5m"

    def test_the_global_template_named_through_the_api_is_a_selection(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.patch_service("app1.test", USE_TEMPLATE="low")
        stack.set_global(MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "100m"
        assert stack.value("MAX_SIZE", "app2.test") == "5m"

        self._save_what_was_read(stack)
        assert stack.value("MAX_SIZE") == "100m"

    def test_the_base_and_zero_forms_of_one_slot_make_one_row(self, stack):
        stack.env(USE_TEMPLATE="low", app1__test_REVERSE_PROXY_HOST="http://template:8080", app1__test_REVERSE_PROXY_HOST_0="http://own:8080")

        assert stack.rows("REVERSE_PROXY_HOST") == {0: ("http://own:8080", "scheduler")}

    def test_an_autoconf_label_equal_to_the_inherited_value_is_pinned(self, stack):
        stack.env(USE_TEMPLATE="low")
        labels = {"MULTISITE": "yes", "SERVER_NAME": "auto.test", "auto.test_SERVER_NAME": "auto.test", "auto.test_MAX_SIZE": "100m"}
        assert not isinstance(stack.db.save_config(labels.copy(), "autoconf"), str)
        stack.set_global(MAX_SIZE="5m")

        assert stack.value("MAX_SIZE", "auto.test") == "100m"

    @pytest.mark.parametrize("own", ["high", ""], ids=["another template", "opted out"])
    def test_the_web_ui_changing_a_choice_to_the_global_template_selects_it(self, stack, own):
        stack.env(USE_TEMPLATE="low")
        stack.patch_service("app1.test", method="ui", USE_TEMPLATE=own)
        read = stack.db.get_config(methods=True)
        config = {key: data["value"] for key, data in read.items() if data.get("method", "default") != "default" or data.get("template")}
        # On a template change the web UI drops what the old template gave.
        config = {key: value for key, value in config.items() if not (key.startswith("app1.test_") and read[key].get("method") == "default")}
        ret = stack.db.save_config(config | {"app1.test_USE_TEMPLATE": "low"}, "ui")
        assert not isinstance(ret, str), ret
        stack.set_global(MAX_SIZE="5m")

        assert stack.value("MAX_SIZE") == "100m"

    def test_an_env_value_of_a_numbered_slot_equal_to_the_template_stays(self, stack):
        assert (
            stack.db.create_template(
                "slots",
                name="slots",
                settings={"REVERSE_PROXY_HOST_1": "http://one", "REVERSE_PROXY_URL_1": "/one"},
                steps=[{"title": "S", "settings": ["REVERSE_PROXY_HOST_1", "REVERSE_PROXY_URL_1"]}],
            )
            == ""
        )
        stack.env(USE_TEMPLATE="slots", app1__test_REVERSE_PROXY_HOST_1="http://one")
        stack.set_global(REVERSE_PROXY_HOST_1="http://other")

        assert stack.value("REVERSE_PROXY_HOST_1") == "http://one"
        assert stack.value("REVERSE_PROXY_HOST_1", "app2.test") == "http://other"

    def test_a_template_the_web_ui_only_read_back_is_not_a_selection(self, stack):
        stack.env(USE_TEMPLATE="low")
        self._save_what_was_read(stack)
        stack.set_global(MAX_SIZE="5m")

        assert stack.rows("USE_TEMPLATE") == {}
        assert stack.value("MAX_SIZE") == "5m"


class TestTemplateNamedOnTheService:
    """A template selected on the service comes before the global value."""

    def test_the_template_value_applies(self, stack):
        stack.env(USE_TEMPLATE="low", MAX_SIZE="5m", app2__test_USE_TEMPLATE="high")

        assert stack.value("MAX_SIZE", "app2.test") == "1m"
        assert stack.value("MAX_SIZE") == "5m"
        assert stack.rows("MAX_SIZE", "app2.test") == {}

    def test_saving_another_service_does_not_pin_the_global_value_on_it(self, stack):
        stack.env(MAX_SIZE="5m", app2__test_USE_TEMPLATE="high")
        stack.patch_service("app1.test", AUTO_FLAG="yes")

        assert stack.rows("MAX_SIZE", "app2.test") == {}
        assert stack.value("MAX_SIZE", "app2.test") == "1m"
        assert stack.value("MAX_SIZE") == "5m"

    def test_a_value_the_user_sets_on_it_is_kept(self, stack):
        stack.env(MAX_SIZE="5m", app2__test_USE_TEMPLATE="high")
        stack.patch_service("app2.test", MAX_SIZE="5m")

        assert stack.value("MAX_SIZE", "app2.test") == "5m"


class TestTemplateSlotOfAMultipleGroup:
    """BW-3324: the template's location must not duplicate one the user declared."""

    OWN = {"app1__test_USE_REVERSE_PROXY": "yes", "app1__test_REVERSE_PROXY_HOST_1": "http://own:8080", "app1__test_REVERSE_PROXY_URL_1": "/"}

    def _hosts(self, stack, service="app1.test"):
        config = stack.db.get_config()
        prefix = f"{service}_REVERSE_PROXY_HOST"
        return {key[len(service) + 1 :]: value for key, value in config.items() if key.startswith(prefix) and value}

    def test_the_colliding_template_slot_is_dropped(self, stack):
        for _ in range(2):
            stack.env(USE_TEMPLATE="low", **self.OWN)

            assert self._hosts(stack) == {"REVERSE_PROXY_HOST_1": "http://own:8080"}
            assert self._hosts(stack, "app2.test") == {"REVERSE_PROXY_HOST": "http://template:8080"}
            assert stack.rows("REVERSE_PROXY_HOST") == {1: ("http://own:8080", "scheduler")}

    def test_it_is_dropped_for_a_template_named_on_the_service(self, stack):
        stack.env(app1__test_USE_TEMPLATE="low", **self.OWN)

        assert self._hosts(stack) == {"REVERSE_PROXY_HOST_1": "http://own:8080"}

    def test_it_is_dropped_for_rules_set_from_the_api(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.patch_service("app1.test", REVERSE_PROXY_HOST_1="http://own:8080", REVERSE_PROXY_URL_1="/")

        assert self._hosts(stack) == {"REVERSE_PROXY_HOST_1": "http://own:8080"}

    def test_it_is_kept_beside_a_rule_on_another_path(self, stack):
        stack.env(USE_TEMPLATE="low", **(self.OWN | {"app1__test_REVERSE_PROXY_URL_1": "/api"}))

        assert self._hosts(stack) == {"REVERSE_PROXY_HOST": "http://template:8080", "REVERSE_PROXY_HOST_1": "http://own:8080"}

    def test_the_user_can_still_override_the_template_slot_itself(self, stack):
        stack.env(USE_TEMPLATE="low", app1__test_REVERSE_PROXY_HOST="http://own:8080")

        assert self._hosts(stack) == {"REVERSE_PROXY_HOST": "http://own:8080"}

    def test_a_single_site_global_rule_drops_it_too(self, stack):
        stack.env(
            MULTISITE="no",
            SERVER_NAME="app1.test",
            USE_TEMPLATE="low",
            REVERSE_PROXY_HOST_1="http://own:8080",
            REVERSE_PROXY_URL_1="/",
        )
        config = stack.db.get_config()

        assert config["REVERSE_PROXY_HOST"] == ""
        assert config["REVERSE_PROXY_HOST_1"] == "http://own:8080"
        assert stack.global_rows("REVERSE_PROXY_HOST") == {1: ("http://own:8080", "scheduler")}


class TestWebUiRoundTrip:
    """The web UI posts back what it read: template values and the blank of a dropped slot included."""

    def _save_what_was_read(self, stack, without=()):
        """The snapshot ``models/config.py`` builds from ``reportable_config``, saved as ``ui``."""
        read = stack.db.get_config(methods=True)
        config = {key: data["value"] for key, data in read.items() if data.get("method", "default") != "default" or data.get("template")}
        for key in [key for key in config if key.endswith(without)] if without else []:
            del config[key]
        ret = stack.db.save_config(config, "ui")
        assert not isinstance(ret, str), ret

    def test_it_stores_no_global_or_template_value_on_a_service(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.set_global(MAX_SIZE="5m")
        self._save_what_was_read(stack)

        assert stack.rows("MAX_SIZE") == {}
        assert stack.rows("REVERSE_PROXY_HOST") == {}
        assert stack.value("MAX_SIZE") == "5m"

    def test_the_template_slot_comes_back_once_the_colliding_rule_is_gone(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.patch_service("app1.test", method="ui", REVERSE_PROXY_HOST_1="http://own:8080", REVERSE_PROXY_URL_1="/", MAX_SIZE="7m")
        self._save_what_was_read(stack)

        assert stack.rows("REVERSE_PROXY_HOST") == {1: ("http://own:8080", "ui")}

        self._save_what_was_read(stack, without=("app1.test_REVERSE_PROXY_HOST_1", "app1.test_REVERSE_PROXY_URL_1"))

        assert stack.value("REVERSE_PROXY_HOST") == "http://template:8080"


class TestNginxAndVariablesUseOneValue:
    """BW-3326: the bare names the NGINX templates read hold the values written to ``variables.env``."""

    @pytest.mark.parametrize(
        "variables",
        [
            {"MAX_SIZE": "5m", "app2__test_USE_TEMPLATE": "low"},
            {"MAX_SIZE": "5m", "USE_TEMPLATE": "low", "app2__test_USE_TEMPLATE": "high"},
        ],
        ids=["template on a service", "another template on a service"],
    )
    def test_a_template_named_on_a_service(self, stack, variables):
        stack.env(**variables)
        config, full_config, _ = read_database_config(stack.db, for_render=True)

        expected = "100m" if variables["app2__test_USE_TEMPLATE"] == "low" else "1m"
        assert full_config["app2.test_MAX_SIZE"] == expected
        # A block renders the global keys overridden by the service's own (``Templator._get_server_config``).
        assert config.get("app2.test_MAX_SIZE", config.get("MAX_SIZE")) == expected
        assert config.get("app1.test_MAX_SIZE", config.get("MAX_SIZE")) == "5m"

    def test_the_global_template_does_not_leak_into_a_service_with_its_own(self, stack):
        stack.env(USE_TEMPLATE="low", app2__test_USE_TEMPLATE="high")
        config, full_config, _ = read_database_config(stack.db, for_render=True)

        # What each block renders: the global keys overridden by the service's own (``Templator._get_server_config``).
        for service in ("app1.test", "app2.test"):
            rendered = {key: config.get(f"{service}_{key}", config.get(key)) for key in SETTINGS}
            assert {key: value for key, value in rendered.items() if value is not None and value != full_config[f"{service}_{key}"]} == {}
        assert full_config["app2.test_USE_REVERSE_PROXY"] == "no"

    def test_every_stored_key_renders_the_effective_value(self, stack):
        stack.env(MAX_SIZE="5m", USE_TEMPLATE="low", AUTO_FLAG="no", app2__test_USE_TEMPLATE="high", app1__test_AUTO_FLAG="yes")
        config, full_config, _ = read_database_config(stack.db, for_render=True)

        assert {key: value for key, value in config.items() if key != "DATABASE_URI" and full_config.get(key, value) != value} == {}


class TestEchoesAreNotChoices:
    """The global settings page posts each service's current value beside the new global one."""

    @pytest.mark.parametrize("previous", [None, "5m"], ids=["from the template", "from an earlier global value"])
    def test_a_new_global_value_from_the_web_ui_reaches_the_services(self, stack, previous):
        stack.env(USE_TEMPLATE="low")
        if previous:
            stack.set_global(MAX_SIZE=previous)
        read = stack.db.get_config(methods=True)
        config = {key: data["value"] for key, data in read.items() if data.get("method", "default") != "default" or data.get("template")}
        ret = stack.db.save_config(config | {"MAX_SIZE": "7m"}, "ui")
        assert not isinstance(ret, str), ret

        assert stack.rows("MAX_SIZE") == {}
        assert stack.value("MAX_SIZE") == "7m"

    def test_a_blank_the_user_stored_on_a_template_slot_is_kept(self, stack):
        stack.env(USE_TEMPLATE="low")
        stack.patch_service("app1.test", method="ui", REVERSE_PROXY_HOST="")
        stack.patch_service("app1.test", method="ui", REVERSE_PROXY_HOST_1="http://own:8080", REVERSE_PROXY_URL_1="/")

        assert stack.rows("REVERSE_PROXY_HOST") == {0: ("", "ui"), 1: ("http://own:8080", "ui")}
