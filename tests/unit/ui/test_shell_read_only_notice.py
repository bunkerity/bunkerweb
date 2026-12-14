"""Read-only mode is said once, by the shell: a floating notice (flash.html) instead of a warning
toast queued on every page, worded for the case at hand (a read-only account or database)."""

from pathlib import Path

import pytest
from flask import Flask, render_template_string

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "templates"


@pytest.fixture
def render():
    app = Flask(__name__, template_folder=str(TEMPLATES))
    app.secret_key = "test"
    app.jinja_env.globals["_"] = lambda key, **kwargs: key

    def _render(**context):
        with app.test_request_context("/home"):
            return render_template_string('{% include "flash.html" %}', **{"theme": "light", "pro_diamond_url": "", "current_endpoint": "home"} | context)

    return _render


def test_a_read_only_account_gets_the_notice_not_a_toast(render):
    html = render(user_readonly=True, db_readonly=False)
    assert 'id="ro-toast"' in html
    assert "shell.read_only.user" in html
    assert "shell.read_only.database" not in html
    assert "You are in read-only mode" not in html


def test_a_read_only_database_names_the_database(render):
    html = render(user_readonly=False, db_readonly=True)
    assert "shell.read_only.database" in html


def test_a_writer_sees_no_notice(render):
    assert 'id="ro-toast"' not in render(user_readonly=False, db_readonly=False)


def test_the_profile_page_stays_free_of_it(render):
    html = render(user_readonly=True, db_readonly=False, current_endpoint="profile")
    assert 'id="ro-toast"' not in html
