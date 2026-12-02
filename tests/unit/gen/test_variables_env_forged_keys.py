"""``Templator._write_config`` refuses a value that would declare another setting in ``variables.env``.

The file is line-oriented (``KEY=VALUE`` per line). The Configurator refuses a value with an embedded
line break on the environment path, but the scheduler renders straight from the database and never
goes through it, so a stored ``x\\nAPI_TOKEN=stolen`` reached the file as two declarations whatever the
plugin regex said. A ``file`` setting legitimately holds a multi-line PEM block, whose lines are inert,
and a trailing line break (Kubernetes block scalars) is not a continuation: both stay writable.
"""

import logging
from pathlib import Path

import pytest

from env_file import parse_env_file

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
CORE = ROOT / "src" / "common" / "core"
SETTINGS = ROOT / "src" / "common" / "settings.json"

PEM = "-----BEGIN CERTIFICATE-----\nMIIBkTCB+wIJAK==\nQUJDREVGR0g=\nAQAB==\n-----END CERTIFICATE-----"


@pytest.fixture
def render(tmp_path, monkeypatch):
    import Templator as T  # type: ignore  (src/common/gen is on sys.path, see conftest)
    from Configurator import Configurator  # type: ignore

    monkeypatch.setattr(T, "sep", str(tmp_path))
    output = tmp_path / "out"
    output.mkdir()
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    pro_plugins = tmp_path / "pro-plugins"
    pro_plugins.mkdir()

    variables = {"SERVER_NAME": "www.example.com", "MULTISITE": "no"}
    config = Configurator(str(SETTINGS), str(CORE), str(plugins), str(pro_plugins), dict(variables), logging.getLogger("forged-keys")).get_config(None)

    def make(**overrides):
        full = config.copy()
        full.update(overrides)
        return (
            T.Templator(str(CONFS), str(CORE), str(plugins), str(pro_plugins), str(output), "/etc/nginx", config, config.copy(), full),
            output / "variables.env",
        )

    return make


@pytest.mark.parametrize(
    "value",
    [
        "x\nAPI_TOKEN=stolen",
        "x\rAPI_TOKEN=stolen",
        "x\r\nAPI_TOKEN=stolen",
        "x\x0bAPI_TOKEN=stolen",
        "x\u2028API_TOKEN=stolen",
        "a\nb\nAPI_TOKEN=stolen\nc",
        "x\nwww.example.com_API_TOKEN=stolen",
        "x\nREVERSE_PROXY_URL_1=/stolen",
    ],
)
def test_a_value_forging_a_known_setting_is_refused(render, value):
    templator, target = render(DNS_RESOLVERS=value)

    with pytest.raises(ValueError) as refused:
        templator._write_config()

    assert "DNS_RESOLVERS" in str(refused.value)
    assert "stolen" not in str(refused.value), "the refusal quoted the value"
    assert not target.exists(), "variables.env was written although a value forged a setting"


def test_a_pem_block_in_a_value_is_still_written(render):
    templator, target = render(CUSTOM_SSL_CERT_DATA=PEM)

    templator._write_config()

    # A value with a line break is written on one `bw-b64:` line (env_file.format_env_line) and read back whole.
    assert "-----BEGIN" not in target.read_text()
    assert parse_env_file(target)["CUSTOM_SSL_CERT_DATA"] == PEM


@pytest.mark.parametrize("value", ["value\n", "value\r\n", "value\n\n"])
def test_a_trailing_line_break_is_not_a_continuation(render, value):
    templator, target = render(DNS_RESOLVERS=value)

    templator._write_config()

    # The trailing break was never part of the setting: it is dropped on write, so every reader sees the same value.
    assert "\nDNS_RESOLVERS=value\n" in target.read_bytes().decode()
    assert parse_env_file(target)["DNS_RESOLVERS"] == "value"


def test_an_ordinary_configuration_still_writes(render):
    templator, target = render()

    templator._write_config()

    assert "SERVER_NAME=www.example.com\n" in target.read_text()
