"""Large SSO cookies fit in a single Gunicorn header field (#4268)."""

import pytest

from test_ui_max_requests_default import load


@pytest.mark.parametrize(
    "config,setting",
    [
        ("ui/utils/gunicorn.conf.py", "UI_LIMIT_REQUEST_FIELD_SIZE"),
        ("ui/utils/tmp-gunicorn.conf.py", "UI_LIMIT_REQUEST_FIELD_SIZE"),
    ],
)
@pytest.mark.parametrize("override,expected", [(None, 32768), ("65536", 65536)])
def test_header_field_size(monkeypatch, config, setting, override, expected):
    monkeypatch.delenv(setting, raising=False)
    if override is not None:
        monkeypatch.setenv(setting, override)
    assert load(monkeypatch, config)["limit_request_field_size"] == expected
