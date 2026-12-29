"""With MULTISITE=no a template's custom configs are global: there is no per-service key and no per-service folder."""

import pytest

from fixtures.seed import add_custom_config_row, add_global_value, seed_minimal

pytestmark = pytest.mark.multiengine

DATA = 'SecAction "id:1,phase:1,pass"'


@pytest.fixture
def templated(db):
    seed_minimal(db)
    assert (
        db.create_template(
            "tpl",
            plugin_id=None,
            name="Template",
            settings={"USE_REVERSE_PROXY": "yes"},
            steps=[{"title": "t", "settings": ["USE_REVERSE_PROXY"], "configs": ["modsec/anomaly_score.conf"]}],
            configs=[{"type": "modsec", "name": "anomaly_score", "data": DATA}],
        )
        == ""
    )
    return db


@pytest.mark.parametrize("method", ["scheduler", "api", "ui"])
def test_single_site_template_configs_are_global(templated, method):
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl", method=method)

    [config] = templated.get_custom_configs()

    assert (config["service_id"], config["type"], config["name"]) == (None, "modsec", "anomaly_score")
    assert (config["method"], config["template"], config["data"]) == ("default", "tpl", DATA.encode())
    assert list(templated.get_custom_configs(as_dict=True)) == ["modsec_anomaly_score"]


@pytest.mark.parametrize("method", ["scheduler", "api", "ui", "manual"])
def test_a_global_user_config_replaces_the_single_site_template_config(templated, method):
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl")
    add_custom_config_row(templated, type="modsec", name="anomaly_score", data=b"# mine", method=method)

    [config] = templated.get_custom_configs()

    assert (config["template"], config["method"], config["data"]) == (None, method, b"# mine")


def test_a_service_scoped_row_does_not_replace_the_single_site_template_config(templated):
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl")
    add_custom_config_row(templated, type="modsec", service_id="app1.example.com", name="anomaly_score", data=b"# mine")

    assert [(c["service_id"], c["template"]) for c in templated.get_custom_configs()] == [("app1.example.com", None), (None, "tpl")]


def test_multisite_keeps_template_configs_on_the_services(templated):
    add_global_value(templated, setting_id="MULTISITE", value="yes")
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl")

    assert [(c["service_id"], c["template"]) for c in templated.get_custom_configs()] == [("app1.example.com", "tpl")]


@pytest.mark.parametrize("method", ["scheduler", "api", "ui"])
def test_single_site_template_config_is_found_without_a_service(templated, method):
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl", method=method)

    config = templated.get_custom_config("modsec", "anomaly_score")

    assert (config["service_id"], config["template"], config["method"], config["data"]) == (None, "tpl", "default", DATA.encode())
    assert templated.get_custom_config("modsec", "anomaly_score", service_id="app1.example.com") == {}
    assert templated.get_custom_config("modsec", "other") == {}


def test_multisite_template_config_is_found_on_the_service_only(templated):
    add_global_value(templated, setting_id="MULTISITE", value="yes")
    add_global_value(templated, setting_id="USE_TEMPLATE", value="tpl")

    assert templated.get_custom_config("modsec", "anomaly_score", service_id="app1.example.com")["template"] == "tpl"
    assert templated.get_custom_config("modsec", "anomaly_score") == {}
