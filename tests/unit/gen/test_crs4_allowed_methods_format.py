"""`tx.allowed_methods` must be written in the format of the CRS version that reads it.

CRS 4.31 changed rule 911100 to compare whole ``|METHOD|`` entries: the space-separated list BunkerWeb wrote before
matches nothing, so 911100 flags every request, and BunkerWeb turns that rule into ``allow``, which skips the whole
CRS. CRS 3 still reads the space-separated list. Rendered through the real Configurator and Templator.
"""

import re

import pytest

from _t4_helpers import full_renderer  # type: ignore

PER_SERVICE = "www.example.com/server-http/modsecurity-rules.conf.modsec"
GLOBAL = "http/modsecurity-rules-global-crs.conf.modsec"
DEFAULT = {"3": "GET POST HEAD QUERY", "4": "|GET| |POST| |HEAD| |QUERY|", "nightly": "|GET| |POST| |HEAD| |QUERY|"}
CUSTOM = {"3": "GET PROPFIND", "4": "|GET| |PROPFIND|", "nightly": "|GET| |PROPFIND|"}


@pytest.fixture(scope="module")
def render():
    with full_renderer() as renderer:
        yield renderer


def _allowed_methods(text):
    return re.findall(r"tx\.allowed_methods=([^'\"]*)", text)


@pytest.mark.parametrize("version", ["3", "4", "nightly"])
@pytest.mark.parametrize("methods,expected", [(None, DEFAULT), ("GET|PROPFIND", CUSTOM)])
def test_per_service_rules_follow_the_crs_version(render, version, methods, expected):
    settings = {"SERVER_NAME": "www.example.com", "MULTISITE": "yes", "USE_MODSECURITY": "yes", "MODSECURITY_CRS_VERSION": version}
    if methods:
        settings["www.example.com_ALLOWED_METHODS"] = methods

    assert _allowed_methods(render(**settings)[PER_SERVICE]) == [expected[version]]


@pytest.mark.parametrize("version", ["3", "4", "nightly"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
@pytest.mark.parametrize("methods,expected", [(None, DEFAULT), ("GET|PROPFIND", CUSTOM)])
def test_global_rules_follow_the_crs_version(render, version, multisite, methods, expected):
    settings = {
        "SERVER_NAME": "www.example.com",
        "MULTISITE": multisite,
        "USE_MODSECURITY": "yes",
        "USE_MODSECURITY_GLOBAL_CRS": "yes",
        "MODSECURITY_CRS_VERSION": version,
    }
    if methods:
        settings["ALLOWED_METHODS"] = methods

    assert _allowed_methods(render(**settings)[GLOBAL]) == [expected[version]]


@pytest.mark.parametrize("version", ["3", "4"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_global_method_list_is_set_after_the_users_crs_files(render, version, multisite):
    """A ``tx.allowed_methods`` in the wrong format, set in a user's ``modsec-crs`` file, must not outlive BunkerWeb's."""
    text = render(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes", MODSECURITY_CRS_VERSION=version)[
        GLOBAL
    ]

    # *.modsec-crs is the last include of the files loaded before the CRS rules
    assert text.index("*.modsec-crs") < text.index('"id:9800400,') < text.index(f"coreruleset-v{version}/rules/*.conf")


@pytest.mark.parametrize("scope,path", [("no", PER_SERVICE), ("yes", GLOBAL)], ids=["per-service", "global"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_a_removed_900200_does_not_remove_the_method_list(render, multisite, scope, path):
    """``SecRuleRemoveById 900200`` in a user's file applies to the whole rule set, so BunkerWeb's list needs an ID of its own.

    Without it, a user's old-format ``tx.allowed_methods`` stays in force and CRS 4 is skipped on every request.
    """
    files = render(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS=scope, MODSECURITY_CRS_VERSION="4")
    if multisite == "no":
        path = path.removeprefix("www.example.com/")

    assert re.findall(r'"id:(\d+),[^"]*tx\.allowed_methods=', files[path]) == ["9800400"]


def test_global_method_list_is_still_rendered_without_the_crs(render):
    text = render(SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes", USE_MODSECURITY_CRS="no")[GLOBAL]

    assert _allowed_methods(text) == [DEFAULT["4"]]
    assert "coreruleset" not in text
