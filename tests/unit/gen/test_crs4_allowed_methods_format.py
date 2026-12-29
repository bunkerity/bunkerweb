"""`tx.allowed_methods` must be written in the format of the CRS version that reads it.

CRS 4.31+ expects ``|METHOD|`` entries, CRS 3 still reads a list separated by spaces. Rendered through the real
Configurator and Templator.
"""

import re

import pytest

import test_modsec_rule_id_ledger as ledger  # type: ignore

render_all = ledger.render_tree  # the shared gen fixture drops the .modsec files, this one keeps them

PER_SERVICE = "www.example.com/server-http/modsecurity-rules.conf.modsec"
GLOBAL = "http/modsecurity-rules-global-crs.conf.modsec"
DEFAULT = {"3": "GET POST HEAD QUERY", "4": "|GET| |POST| |HEAD| |QUERY|", "nightly": "|GET| |POST| |HEAD| |QUERY|"}
CUSTOM = {"3": "GET PROPFIND", "4": "|GET| |PROPFIND|", "nightly": "|GET| |PROPFIND|"}


def _allowed_methods(text):
    return re.findall(r"tx\.allowed_methods=([^'\"]*)", text)


@pytest.mark.parametrize("version", ["3", "4", "nightly"])
@pytest.mark.parametrize("methods,expected", [(None, DEFAULT), ("GET|PROPFIND", CUSTOM)])
def test_per_service_rules_follow_the_crs_version(render_all, version, methods, expected):
    settings = {"SERVER_NAME": "www.example.com", "MULTISITE": "yes", "USE_MODSECURITY": "yes", "MODSECURITY_CRS_VERSION": version}
    if methods:
        settings["www.example.com_ALLOWED_METHODS"] = methods

    assert _allowed_methods(render_all(**settings)[PER_SERVICE]) == [expected[version]]


@pytest.mark.parametrize("version", ["3", "4", "nightly"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
@pytest.mark.parametrize("methods,expected", [(None, DEFAULT), ("GET|PROPFIND", CUSTOM)])
def test_global_rules_follow_the_crs_version(render_all, version, multisite, methods, expected):
    settings = {
        "SERVER_NAME": "www.example.com",
        "MULTISITE": multisite,
        "USE_MODSECURITY": "yes",
        "USE_MODSECURITY_GLOBAL_CRS": "yes",
        "MODSECURITY_CRS_VERSION": version,
    }
    if methods:
        settings["ALLOWED_METHODS"] = methods

    assert _allowed_methods(render_all(**settings)[GLOBAL]) == [expected[version]]


@pytest.mark.parametrize("version", ["3", "4"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_global_method_list_is_set_after_the_users_crs_files(render_all, version, multisite):
    """A ``tx.allowed_methods`` in the wrong format, set in a user's ``modsec-crs`` file, must not outlive BunkerWeb's."""
    text = render_all(
        SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes", MODSECURITY_CRS_VERSION=version
    )[GLOBAL]

    # *.modsec-crs is the last include of the files loaded before the CRS rules
    assert text.index("*.modsec-crs") < text.index('"id:9800400,') < text.index(f"coreruleset-v{version}/rules/*.conf")


@pytest.mark.parametrize("scope,path", [("no", PER_SERVICE), ("yes", GLOBAL)], ids=["per-service", "global"])
@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_a_removed_900200_does_not_remove_the_method_list(render_all, multisite, scope, path):
    """``SecRuleRemoveById 900200`` in a user's file applies to the whole rule set, so BunkerWeb's list needs an ID of its own.

    Without it, a user's old-format ``tx.allowed_methods`` stays in force and CRS 4 is skipped on every request.
    """
    files = render_all(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS=scope, MODSECURITY_CRS_VERSION="4")
    if multisite == "no":
        path = path.removeprefix("www.example.com/")

    assert re.findall(r'"id:(\d+),[^"]*tx\.allowed_methods=', files[path]) == ["9800400"]


def test_global_method_list_is_still_rendered_without_the_crs(render_all):
    text = render_all(SERVER_NAME="www.example.com", USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes", USE_MODSECURITY_CRS="no")[GLOBAL]

    assert _allowed_methods(text) == [DEFAULT["4"]]
    assert "coreruleset" not in text


@pytest.mark.parametrize(
    "server_names,methods,expected",
    [
        ("", {"ALLOWED_METHODS": "GET|PUT"}, "|GET| |PUT|"),
        ("a.example.com b.example.com", {"a.example.com_ALLOWED_METHODS": "GET|POST", "b.example.com_ALLOWED_METHODS": "POST|PUT"}, "|GET| |POST| |PUT|"),
    ],
    ids=["no-service", "union"],
)
def test_global_crs_writes_every_entry_of_the_union_between_pipes(render_all, server_names, methods, expected):
    files = render_all(SERVER_NAME=server_names, MULTISITE="yes", USE_MODSECURITY="yes", USE_MODSECURITY_GLOBAL_CRS="yes", **methods)

    assert _allowed_methods(files[GLOBAL]) == [expected]
