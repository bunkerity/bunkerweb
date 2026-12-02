"""Several status codes can share one custom error page: the page gets one exact location, not one per code."""

from pathlib import Path

import jinja2

TEMPLATE = Path(__file__).resolve().parents[3] / "src/common/core/errors/confs/server-http/errors.conf"


def render(**overrides):
    settings = dict(
        ERRORS="", INTERCEPTED_ERROR_CODES="400 403 404", ROOT_FOLDER="", MULTISITE="no", SERVER_NAME="app.example.com", INJECT_HEAD="", INJECT_BODY=""
    )
    settings.update(overrides)
    env = jinja2.Environment(lstrip_blocks=True, trim_blocks=True, keep_trailing_newline=True)
    return env.from_string(TEMPLATE.read_text()).render(**settings)


def location_block(output, name):
    return output.split(f"location {name} {{", 1)[1].split("\n}", 1)[0]


def test_shared_custom_error_page_has_one_exact_location():
    output = render(ERRORS="400=/blocked.html 401=/Blocked.html 403=/blocked.html 404=/blocked.html")
    assert output.count("location = /blocked.html {") == 1
    assert output.count("location = /Blocked.html {") == 1
    assert "internal;" in location_block(output, "= /blocked.html")
    assert "error_page 400 /blocked.html;" in output
    for code in (403, 404):
        assert f"error_page {code} @bwcustomerror{code};" in output
        assert "rewrite ^ /blocked.html break;" in location_block(output, f"@bwcustomerror{code}")


def test_distinct_pages_each_keep_their_location():
    output = render(ERRORS="403=/a.html 404=/b.html")
    assert output.count("location = /a.html {") == 1
    assert output.count("location = /b.html {") == 1
