"""What the server lets a user edit is not shown as locked.

* RAW editor, clone of a service managed by autoconf: the clone is a new service, so no setting keeps the source's
  owner. The numbered ones (`REVERSE_PROXY_HOST_1`) did.
* A custom config stored by the setup wizard (method `wizard`) stays editable on the template page and in the RAW
  editor, as `is_editable_method` allows.
"""

import re
from pathlib import Path

import pytest
from jinja2 import Environment

from app.utils import EDITABLE_METHODS, is_editable_method  # type: ignore  (src/ui on path via the ui conftest)

APP = Path(__file__).resolve().parents[3] / "src" / "ui" / "app"
RAW_TEMPLATE = (APP / "templates" / "models" / "plugins_settings_raw.html").read_text(encoding="utf-8")
# The lock rule of one setting, as shipped: the pane has one copy for plain settings and one for numbered ones.
LOCK_RULES = re.findall(r"\{% set setting_config = config\.get.*?\{% if disabled %\}.*?\{% endif %\}", RAW_TEMPLATE, re.S)


@pytest.mark.parametrize("copy, setting", [(0, "USE_GZIP"), (1, "REVERSE_PROXY_HOST_1")], ids=["plain", "numbered"])
def test_a_clone_of_an_autoconf_service_locks_nothing(copy, setting):
    assert len(LOCK_RULES) == 2
    source = "{% set disabled_settings = namespace(items=[]) %}" + LOCK_RULES[copy] + "{{ disabled_settings.items }}"

    rendered = (
        Environment(autoescape=False)
        .from_string(source)
        .render(
            config={setting: {"value": "x", "method": "autoconf", "global": False}},
            setting=setting,
            setting_data={"default": ""},
            current_endpoint="services",
            clone="app.example.com",
            is_editable_method=is_editable_method,
        )
    )

    assert rendered.strip() == "[]"


@pytest.mark.parametrize("script", ["template-settings-page.js", "settings-raw.js"])
def test_the_config_editor_allows_every_method_the_server_allows(script):
    source = (APP / "static" / "js" / "pages" / script).read_text(encoding="utf-8")
    condition = re.search(r"\} else if \(([^)]*method !==[^)]*)\) \{\s*editor\.setReadOnly\(true\);", source)

    assert condition, "the read-only rule of the editor was not found"
    assert set(re.findall(r'method !== "(\w+)"', condition.group(1))) == EDITABLE_METHODS | {"default"}
