"""The Reports country pane label is built server-side and SearchPanes sets it as HTML: a country code must reach it escaped.

The code comes from the stored report (a custom GeoIP database can return any string); it was interpolated raw into the label's
text, its ``data-i18n`` attribute and the flag ``src``.
"""

import re

import pytest

import test_reports_dashboard as reports_tests

reports_route = reports_tests.reports_route
route_app = reports_tests.route_app

PAYLOADS = ['x"><img src=y onerror=window.pwned=1>', "<script>window.vfprobe=1</script>", "a<b"]


def _pane(route_app, code):
    module, _, app = route_app
    with app.test_request_context():
        return module.build_search_panes_options({"country": {code: {"count": 1, "total": 1}}})["country"][0]


@pytest.mark.parametrize("code", PAYLOADS)
def test_country_pane_label_has_no_injected_markup(route_app, code):
    option = _pane(route_app, code)
    assert option["value"] == code
    assert re.findall(r"<([a-zA-Z]+)", option["label"]) == ["img", "span"], option["label"]


def test_country_pane_label_keeps_a_plain_code(route_app):
    label = _pane(route_app, "FR")["label"]
    assert '/fr.svg"' in label and 'data-i18n="country.FR">FR</span>' in label
