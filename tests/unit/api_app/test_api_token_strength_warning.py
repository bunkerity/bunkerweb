"""A short operator-set API_TOKEN is warned about when the configuration loads, never refused."""

from unittest.mock import MagicMock

import pytest
from pydantic_settings import SettingsConfigDict

from test_biscuit_run_limit import VERSION  # noqa: F401 - import bootstrap

import app.config as config_module
from app.config import ApiConfig


@pytest.fixture
def config_type(tmp_path, monkeypatch):
    yaml = tmp_path / "api.yml"
    yaml.write_text("{}\n")
    env = tmp_path / "api.env"
    env.write_text("")
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    for name in ApiConfig.model_fields:
        monkeypatch.delenv(name, raising=False)
    logger = MagicMock()
    monkeypatch.setattr(config_module, "getLogger", lambda *_: logger)

    class LocalConfig(ApiConfig):
        model_config = SettingsConfigDict(yaml_file=str(yaml), env_file=str(env), secrets_dir=str(secrets))

    return LocalConfig, logger


@pytest.mark.parametrize("token", ["s3cr3t", "9", "Q7" * 7, "é" * 8, "é" * 15, "😀" * 15])  # 8 é are 16 bytes: characters are counted, not bytes
def test_a_short_token_is_warned_about_and_still_accepted(config_type, token):
    cls, logger = config_type

    assert cls(API_TOKEN=token).API_TOKEN == token

    logger.warning.assert_called_once()
    message = logger.warning.call_args.args[0]
    assert "API_TOKEN" in message and "16" in message
    assert token not in message  # the value itself is never logged


@pytest.mark.parametrize("token", ["x" * 16, "a-long-enough-token-value-1234567890", None, "", "é" * 16, "😀" * 16])
def test_a_long_enough_or_unset_token_is_not_warned_about(config_type, token):
    cls, logger = config_type

    cls(API_TOKEN=token) if token is not None else cls()

    logger.warning.assert_not_called()


def test_the_environment_value_is_checked_too(config_type, monkeypatch):
    cls, logger = config_type
    monkeypatch.setenv("API_TOKEN", "short")

    assert cls().API_TOKEN == "short"

    logger.warning.assert_called_once()
