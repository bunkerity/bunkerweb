"""The CrowdSec burst check reads the sender's address from the file CrowdSec acquires, which UDP syslog fills.

One line of a 30-request burst can be late or lost there while CrowdSec still got enough of them to ban, so the
address must not depend on one particular request's line.
"""

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "core" / "logformat" / "crowdsec.py"
_ADDRESS = "192.168.0.1"


def _load():
    spec = importlib.util.spec_from_file_location("logformat_crowdsec", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _line(number):
    return f'www.example.com {_ADDRESS} - {"a" * 32} - [28/Dec/2026:10:40:11 +0000] "GET /cs-burst-hostile-{number} HTTP/1.1" 404 39139 "-" "agent"'


@pytest.mark.parametrize("arrived,expected", [(range(1, 12), True), ((), False)])
def test_the_address_does_not_depend_on_one_line_of_the_burst(monkeypatch, arrived, expected):
    module = _load()
    monkeypatch.setattr(module, "get", lambda *_args, **_kwargs: 404)
    monkeypatch.setattr(module, "run", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(module, "read_log", lambda: [_line(number) for number in arrived])
    monkeypatch.setattr(module, "decisions", lambda: {_ADDRESS})
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    assert module.do_burst("hostile", "decision") is expected
