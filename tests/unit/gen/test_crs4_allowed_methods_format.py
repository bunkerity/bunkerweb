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
