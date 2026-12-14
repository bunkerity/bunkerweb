"""An invalid CrowdSec AppSec endpoint disables AppSec only (port of dev ``b031cdf5f``).

Two defects, both reaching the whole bouncer from one bad value:

* ``lib/bouncer.lua`` ``init`` parsed ``APPSEC_URL`` with an unguarded ``url.parse`` and used ``u.host`` blindly, so a
  value the parser rejects (or an endpoint with no host) raised out of ``init`` and the Local API checks of the same
  configuration never ran.
* ``crowdsec.lua`` ``init`` called ``bouncer.init`` outside ``pcall``, so one service's raised error aborted
  ``init_by_lua`` for every service.
"""

import shutil

import pytest
import test_crowdsec_init_health_lua as init_health  # type: ignore
from _crowdsec_lua_helpers import LUA  # type: ignore
from test_crowdsec_bouncer_live_bootstrap_lua import HELPERS, run as bouncer_run  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None or shutil.which("lua") is None, reason="no lua interpreter on PATH")


@pytest.mark.parametrize("appsec_url", ["http://bad_host:7422", "ftp://appsec.example", "http://", "not a url"])
def test_an_invalid_appsec_endpoint_keeps_the_local_api_checks(tmp_path, appsec_url):
    out = bouncer_run(
        tmp_path,
        f"""
{HELPERS}
local called,ok,err=pcall(boot)
if not called then emit({{raised=ok}}) return end
emit({{ok=ok,err=err,first=allowed(),requests=REQUESTS,logs=LOGS}})
""",
        conf={"APPSEC_URL": appsec_url, "MODE": "live"},
    )
    assert "raised" not in out, out
    assert out["ok"] is True, out.get("err")
    assert len(out["requests"]) == 1
    assert out["requests"][0]["link"].startswith("https://lapi.example/")
    assert any(level == "ERR" and "AppSec" in message for level, message in out["logs"]), out["logs"]
    assert not any("APPSEC is enabled" in message for _, message in out["logs"])


def test_a_valid_appsec_endpoint_stays_enabled(tmp_path):
    out = bouncer_run(
        tmp_path,
        f"""
{HELPERS}
assert(boot())
emit({{logs=LOGS}})
""",
        conf={"APPSEC_URL": "http://appsec.example:7422"},
    )
    assert ["NOTICE", "APPSEC is enabled on 'appsec.example:7422'"] in out["logs"]


def test_a_service_whose_bouncer_init_raises_is_the_only_one_skipped(monkeypatch):
    # Make the stubbed bouncer of the init-health harness raise for one rendered configuration.
    harness = init_health.HARNESS.replace(
        "INIT_CALLS[#INIT_CALLS + 1] = conf_file return",
        'INIT_CALLS[#INIT_CALLS + 1] = conf_file if conf_file:find("a.example.com", 1, true) then error("scope init failed") end return',
    )
    assert harness != init_health.HARNESS
    monkeypatch.setattr(init_health, "HARNESS", harness)
    res = init_health.run(
        'show("INIT", plugin():init())',
        files={"a.example.com": "API_URL=http://a:8080\n", "b.example.com": "API_URL=http://bbbb:8080\n"},
        USE_CROWDSEC='{ ["a.example.com"] = { USE_CROWDSEC = "yes" }, ["b.example.com"] = { USE_CROWDSEC = "yes" } }',
    )
    assert res.returncode == 0, res.stderr
    result = init_health.field(res.stdout, "INIT")
    assert result.startswith("true|1 bouncer(s) initialized for 1 service(s)"), result
    assert "skipping service(s) a.example.com" in result
    assert any("error while initializing bouncer for service a.example.com" in line for line in init_health.fields(res.stdout, "LOG"))
