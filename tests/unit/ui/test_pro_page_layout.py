"""The PRO page: a reader cannot act, and the expiry calendar shows only for a license that has an expiry date."""

import re

from test_system_pages_chrome import _pro_context, _render_dashboard_page


def _submit_buttons(html):
    return re.findall(r"<button[^>]*type=\"submit\"[^>]*>", html)


def test_a_reader_gets_every_pro_action_disabled():
    buttons = _submit_buttons(_render_dashboard_page("pro.html", **_pro_context(is_readonly=True)))
    # Activate key, force check, force update, refresh UI plugins
    assert len(buttons) == 4
    assert all(" disabled" in button for button in buttons), buttons


def test_a_writer_gets_every_pro_action_enabled():
    buttons = _submit_buttons(_render_dashboard_page("pro.html", **_pro_context()))
    assert len(buttons) == 4
    assert not any(" disabled" in button for button in buttons), buttons


def test_the_expiry_calendar_needs_an_expiry_date():
    assert 'id="flatpickr-date"' not in _render_dashboard_page("pro.html", **_pro_context())
    html = _render_dashboard_page("pro.html", **_pro_context(is_pro_version=True, pro_status="active", pro_expire="2027-01-31", pro_expires_in="75 days"))
    assert 'id="flatpickr-date"' in html and 'value="2027-01-31"' in html


def test_status_and_trial_drop_the_monospace_face():
    html = _render_dashboard_page("pro.html", **_pro_context())
    assert "courier-prime" not in html
