"""DNSBL_LIST can be set per service (dev f4ad0564e, #4018) and DNS_FAILURE_CACHE_TIME is a shipped global setting.

A per-service list must reach the service through Configurator (environment and ``variables.env``),
and a database that already holds a global ``DNSBL_LIST`` must keep that value when the plugin
context changes to multisite, while still accepting a service-level write.
"""

import json
import re
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"
SETTINGS = ROOT / "src" / "common" / "settings.json"
PLUGIN = CORE / "dnsbl" / "plugin.json"

_GEN = str(ROOT / "src" / "common" / "gen")
if _GEN not in sys.path:
    sys.path.append(_GEN)


def test_dnsbl_list_is_a_multisite_setting_with_its_old_default():
    setting = json.loads(PLUGIN.read_text())["settings"]["DNSBL_LIST"]
    assert setting["context"] == "multisite"
    assert setting["default"] == "bl.blocklist.de sbl.spamhaus.org xbl.spamhaus.org"


@pytest.mark.parametrize("from_file", [False, True], ids=["env", "variables.env"])
def test_service_override_and_global_inheritance(tmp_path, quiet_logger, from_file):
    from Configurator import Configurator  # type: ignore

    variables = {
        "MULTISITE": "yes",
        "SERVER_NAME": "api.example.com www.example.com",
        "DNSBL_LIST": "global.bl",
        "api.example.com_DNSBL_LIST": "partner.bl",
    }
    if from_file:
        path = tmp_path / "variables.env"
        path.write_text("".join(f"{key}={value}\n" for key, value in variables.items()))
        variables = str(path)
    config = Configurator(str(SETTINGS), str(CORE), [], [], variables, quiet_logger).get_config(None)
    assert config["DNSBL_LIST"] == "global.bl"
    assert config["api.example.com_DNSBL_LIST"] == "partner.bl"
    assert config["www.example.com_DNSBL_LIST"] == "global.bl"


def test_plugin_upgrade_keeps_global_value_and_accepts_service_writes(db):
    from fixtures.seed import add_global_value, add_service, add_service_setting, make_general_settings, session
    from model import Global_values, Settings  # type: ignore

    shipped = json.loads(PLUGIN.read_text())
    old = deepcopy(shipped)
    old["settings"]["DNSBL_LIST"]["context"] = "global"
    _, err = db.init_tables([make_general_settings(), old])
    assert not err
    add_service(db, "api.example.com")
    add_service(db, "www.example.com")
    add_global_value(db, setting_id="MULTISITE", value="yes")
    add_global_value(db, setting_id="DNSBL_LIST", value="global.bl", method="ui")

    _, err = db.init_tables([make_general_settings(), shipped])
    assert not err
    with session(db) as s:
        assert s.query(Settings).filter_by(id="DNSBL_LIST").one().context == "multisite"
        row = s.query(Global_values).filter_by(setting_id="DNSBL_LIST").one()
        assert (row.value, row.method) == ("global.bl", "ui")
    # Shared validator used by the API, UI and autoconf service write paths.
    assert db.is_valid_setting("DNSBL_LIST", value="global.bl") == (True, "")
    assert db.is_valid_setting("api.example.com_DNSBL_LIST", value="partner.bl", multisite=True) == (True, "")
    add_service_setting(db, service_id="api.example.com", setting_id="DNSBL_LIST", value="partner.bl")
    config = db.get_config()
    assert config["DNSBL_LIST"] == "global.bl"
    assert config["api.example.com_DNSBL_LIST"] == "partner.bl"
    assert config["www.example.com_DNSBL_LIST"] == "global.bl"


# --- DNS_FAILURE_CACHE_TIME (dev 0443a5652) --------------------------------------------------------------


def _failure_setting():
    return json.loads(SETTINGS.read_text())["DNS_FAILURE_CACHE_TIME"]


def test_failure_cache_time_is_a_global_setting_defaulting_to_a_minute():
    setting = _failure_setting()
    assert setting["context"] == "global"
    assert setting["default"] == "60"
    assert setting["type"] == "text"


@pytest.mark.parametrize("value", ["1", "9", "10", "60", "99", "100", "999", "1000", "3599", "3600", "2500"])
def test_failure_cache_time_regex_accepts_one_to_3600(value):
    assert re.fullmatch(_failure_setting()["regex"], value)


@pytest.mark.parametrize("value", ["", "0", "00", "01", "-1", "3601", "3700", "4000", "9999", "10000", "1.5", "1 ", " 1", "abc", "60s", "1\n"])
def test_failure_cache_time_regex_refuses_the_rest(value):
    assert not re.fullmatch(_failure_setting()["regex"], value)


def test_the_failure_memory_dicts_are_declared_for_both_subsystems():
    assert re.search(r"^lua_shared_dict dns_failures \d+m;$", (ROOT / "src/common/confs/http.conf").read_text(), re.M)
    assert re.search(r"^lua_shared_dict dns_failures_stream \d+m;$", (ROOT / "src/common/confs/stream.conf").read_text(), re.M)
