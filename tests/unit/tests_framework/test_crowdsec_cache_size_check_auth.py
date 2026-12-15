"""`tests/core/crowdsec-cache-size/check.py` must not spend its Basic-auth budget on the validation loop.

The API charges every request that carries `Authorization: Basic` to a bucket of 10 per minute (`API_RATE_LIMIT_AUTH`),
so the 26 validation calls the script sends answered 429 from the 15th on (CI run 49341565350, group F). It has to log
in once and send the bearer token.
"""

import runpy
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "tests/core/crowdsec-cache-size/check.py"
BASIC_LIMIT_PER_MINUTE = 10
DUMP = "lua_shared_dict crowdsec_cache 50m;\nlua_shared_dict crowdsec_metadata 12m;\n"


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = str(payload)

    def json(self):
        return self._payload


@pytest.fixture
def api(monkeypatch):
    """A fake `requests` module that records each call and answers like the validator."""
    calls = []

    def post(url, **kwargs):
        calls.append({"url": url, **kwargs})
        if url.endswith("/auth"):
            return FakeResponse(200, {"token": "biscuit-token"})
        value = kwargs["json"]["value"]
        return FakeResponse(200, {"valid": value in ("1m", "24m", "100M")})

    fake = ModuleType("requests")
    setattr(fake, "post", post)
    monkeypatch.setitem(sys.modules, "requests", fake)
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(stdout=DUMP, stderr=""))
    return calls


def test_validation_loop_sends_the_bearer_token(api, capsys):
    runpy.run_path(str(SCRIPT), run_name="__main__")

    assert "CROWDSEC_CACHE_SIZE_OK" in capsys.readouterr().out
    basic = [call for call in api if call.get("auth")]
    assert len(basic) <= BASIC_LIMIT_PER_MINUTE, f"{len(basic)} Basic-auth requests in one run, the API allows {BASIC_LIMIT_PER_MINUTE} a minute"
    validations = [call for call in api if call["url"].endswith("/global_settings/validate")]
    assert validations, "the script validated nothing"
    assert all(call["headers"] == {"Authorization": "Bearer biscuit-token"} for call in validations)
