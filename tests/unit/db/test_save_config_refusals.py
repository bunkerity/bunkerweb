"""A save that ``save_config`` refused, or could only do in part, is never reported as a success.

Every caller reads a set as "saved" and a string as "not saved". The data-loss guards returned the set of plugins collected
so far, and a failure in one service's pass was logged while the other services were committed.
"""

import threading

import pytest

from db_methods.config_save import DatabaseConfigSaveMixin  # type: ignore
from fixtures.seed import add_global_value, add_service, add_service_setting, make_core_plugin, make_general_settings

pytestmark = pytest.mark.multiengine

SERVICE = "app1.example.com"
REFUSED = "Refused to save, nothing was written: "  # db_methods.common.SAVE_REFUSAL_PREFIX


@pytest.fixture
def seeded(db):
    db.init_tables([make_general_settings(), make_core_plugin("alpha")])
    db.initialize_db("1.7.0", "Docker")
    return db


@pytest.mark.parametrize("saver", ["ui", "api"])
def test_the_whole_service_wipe_guard_answers_a_refusal(seeded, saver):
    add_service(seeded, SERVICE, method="ui")
    add_service_setting(seeded, service_id=SERVICE, setting_id="ALPHA_MS", value="only-row", method="ui")

    ret = seeded.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE}, saver)

    assert isinstance(ret, str) and ret.startswith(REFUSED) and SERVICE in ret, ret


def test_the_scheduler_global_wipe_guard_answers_a_refusal(seeded):
    add_global_value(seeded, setting_id="ALPHA_GLOBAL", value="declared", method="scheduler")

    ret = seeded.save_config({}, "scheduler", skip_service_management=True)

    assert isinstance(ret, str) and ret.startswith(REFUSED), ret
    assert seeded.get_config()["ALPHA_GLOBAL"] == "declared"


def test_the_missing_server_name_guard_answers_a_refusal(seeded):
    add_service(seeded, SERVICE, method="ui")

    ret = seeded.save_config({"MULTISITE": "yes"}, "ui")

    assert isinstance(ret, str) and ret.startswith(REFUSED), ret


def test_the_autoconf_teardown_guard_still_answers_a_set(seeded):
    """Left as it was on purpose: the controller retries a refused save for as long as the foreign service exists."""
    add_service(seeded, SERVICE, method="ui")
    add_service(seeded, "app2.example.com", method="autoconf")

    assert isinstance(seeded.save_config({"MULTISITE": "yes", "SERVER_NAME": ""}, "autoconf"), set)


def test_a_failed_service_pass_writes_nothing(seeded, monkeypatch):
    original = DatabaseConfigSaveMixin._sc_process_service

    def failing(self, ctx, service_name, *args, **kwargs):
        # The dry run that precedes the writes calls the same pass from the saving thread: only the real one fails here.
        if service_name == "b.example.com" and threading.current_thread() is not threading.main_thread():
            raise RuntimeError("boom")
        return original(self, ctx, service_name, *args, **kwargs)

    monkeypatch.setattr(DatabaseConfigSaveMixin, "_sc_process_service", failing)

    ret = seeded.save_config(
        {"MULTISITE": "yes", "SERVER_NAME": "a.example.com b.example.com", "a.example.com_ALPHA_MS": "kept", "b.example.com_ALPHA_MS": "lost"}, "ui"
    )

    assert isinstance(ret, str) and "b.example.com" in ret, ret
    assert not {service["id"] for service in seeded.get_services()} & {"a.example.com", "b.example.com"}
