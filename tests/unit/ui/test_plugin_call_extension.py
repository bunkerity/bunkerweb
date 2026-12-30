"""``PLUGIN_API.call_extension``: a plugin router route, and nothing outside its prefix."""

from json import dumps
from unittest.mock import MagicMock

import pytest

import plugin_extensions  # type: ignore
from app.api_client import ApiClient, ApiClientError
from app.plugin_api import PluginApi


@pytest.fixture(autouse=True)
def plugins(monkeypatch, tmp_path):
    for plugin_id, extensions in (("sample", {"api": {"module": "api/router.py"}}), ("plain", {"db": {"models": "db/models.py"}})):
        folder = tmp_path / plugin_id
        folder.mkdir()
        (folder / "plugin.json").write_text(dumps({"id": plugin_id, "extensions": extensions}), encoding="utf-8")
    monkeypatch.setattr(plugin_extensions, "_extension_roots", [(tmp_path, "pro")])


def test_the_call_reaches_the_plugin_prefix():
    client = MagicMock()
    result = PluginApi(client).call_extension("sample", "POST", "users/jane doe/bind", json={"a": 1})

    client.call_extension.assert_called_once_with("POST", "/sample/users/jane%20doe/bind", json={"a": 1}, params=None)
    assert result is client.call_extension.return_value


def test_a_leading_slash_is_the_same_path():
    client = MagicMock()
    PluginApi(client).call_extension("sample", "GET", "/items", params={"q": "x/../y"})

    client.call_extension.assert_called_once_with("GET", "/sample/items", json=None, params={"q": "x/../y"})


@pytest.mark.parametrize(
    "path",
    [
        "",
        "..",
        "../users",
        "a/../../users",
        "./a",
        "a//b",
        "//evil.example/a",
        "a/",
        "%2e%2e/users",
        "a%2Fb",
        "a\\b",
        "http://evil.example/a",
        "https:a",
        "items?x=1",
        "items#x",
        "a\nb",
        None,
    ],
)
def test_a_path_that_could_leave_the_prefix_is_refused(path):
    client = MagicMock()
    with pytest.raises(ApiClientError) as error:
        PluginApi(client).call_extension("sample", "GET", path)

    assert error.value.status_code == 400
    client.call_extension.assert_not_called()


@pytest.mark.parametrize("plugin_id,status", [("unknown", 404), ("plain", 404), ("..", 400), ("sample/..", 400), ("", 400), (None, 400)])
def test_only_a_plugin_declaring_a_router_can_be_called(plugin_id, status):
    client = MagicMock()
    with pytest.raises(ApiClientError) as error:
        PluginApi(client).call_extension(plugin_id, "GET", "items")

    assert error.value.status_code == status
    client.call_extension.assert_not_called()


@pytest.mark.parametrize("method", ["PUT", "HEAD", "get", "OPTIONS"])
def test_other_methods_are_refused(method):
    client = MagicMock()
    with pytest.raises(ApiClientError):
        PluginApi(client).call_extension("sample", method, "items")
    client.call_extension.assert_not_called()


def test_params_must_be_a_mapping():
    with pytest.raises(ApiClientError):
        PluginApi(MagicMock()).call_extension("sample", "GET", "items", params="a=1")


def test_the_client_sends_only_what_was_given():
    client = ApiClient("http://api:8888", "token")
    client._request = MagicMock()
    client.call_extension("DELETE", "/sample/items/1")
    client.call_extension("POST", "/sample/items", json={})

    assert client._request.call_args_list[0].args == ("DELETE", "/sample/items/1")
    assert client._request.call_args_list[0].kwargs == {}
    assert client._request.call_args_list[1].kwargs == {"json": {}}
