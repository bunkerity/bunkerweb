"""The easy-mode service form names a template's custom config the way the save handler parses it.

The form (``plugins_settings_easy.html``) posts one ``CUSTOM_CONF_<TYPE>_<name>`` argument per editor and reads the stored
config back under ``<service>_<type>_<name>``. The handler (``routes/services.py``) matches the argument with ``CUSTOM_CONF_RX``
and stores ``type.lower()`` and ``name``. A template file lists ``modsec-crs/api.conf`` (hyphen), but the form is rendered from the
database, which stores the type underscored (``modsec_crs``): the entry the form receives is ``modsec_crs/api.conf``. A name with a
hyphen (``CUSTOM_CONF_MODSEC-CRS_api``) is therefore never posted by the form, and the handler would not parse it.
"""

import json
import re
from pathlib import Path

import pytest

jinja2 = pytest.importorskip("jinja2")

ROOT = Path(__file__).resolve().parents[3]
HTML = (ROOT / "src" / "ui" / "app" / "templates" / "models" / "plugins_settings_easy.html").read_text(encoding="utf-8")
UTILS = (ROOT / "src" / "ui" / "app" / "routes" / "utils.py").read_text(encoding="utf-8")
SERVICES = (ROOT / "src" / "ui" / "app" / "routes" / "services.py").read_text(encoding="utf-8")
TEMPLATES = ROOT / "src" / "common" / "core" / "templates" / "templates"
DB_TYPES = {"http", "server_http", "default_server_http", "stream", "server_stream", "modsec", "modsec_crs", "crs_plugins_before", "crs_plugins_after"}

CUSTOM_CONF_RX = re.compile(re.search(r'CUSTOM_CONF_RX = re_compile\(\s*r"([^"]+)"', UTILS).group(1))


def posted_name(step_config: str) -> str:
    """Render the ``data-name`` the template gives the editor of ``step_config``."""
    raw = re.search(r'data-name="(CUSTOM_CONF_\{\{.*?\}\}_\{\{.*?\}\})"', HTML).group(1)
    return jinja2.Environment().from_string(raw).render(step_config=step_config)


def stored_lookup_key(step_config: str, configs: dict) -> str | None:
    """Evaluate the ``configs.get(...)`` expression the template uses to find the saved copy of an editor."""
    expression = re.search(r"step_config_value = (configs\.get\(.+?\)) %\}", HTML).group(1)
    return jinja2.Environment().from_string("{{ " + expression + " }}").render(step_config=step_config, current_endpoint="svc.example.com", configs=configs)


def form_entry(entry: str) -> str:
    """The entry as the form receives it: the database stores the type as ``config_type.replace("-", "_").lower()``."""
    directory, filename = entry.split("/")
    return f"{directory.replace('-', '_').lower()}/{filename}"


def template_entries() -> list:
    entries = set()
    for path in sorted(TEMPLATES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        entries.update(data.get("configs", []))
        for step in data.get("steps", []):
            entries.update(step.get("configs", []))
    return sorted(entries)


def test_the_form_gets_its_entries_from_the_database_key():
    database = (ROOT / "src" / "common" / "db" / "Database.py").read_text(encoding="utf-8")
    assert 'config_type = config_type.strip().replace("-", "_").lower()' in database
    assert 'key = f"{config.type}/{config.name}.conf"' in database


def test_the_built_in_templates_list_a_modsec_crs_config():
    assert "modsec-crs/api.conf" in template_entries()


@pytest.mark.parametrize("entry", template_entries())
def test_the_posted_name_round_trips_to_the_handlers_parsed_type(entry):
    directory, filename = entry.split("/")
    name = posted_name(form_entry(entry))
    match = CUSTOM_CONF_RX.match(name)
    assert match, f"the save handler does not recognise {name}"
    # what the handler stores for it, and the directory the type maps back to
    assert match["type"].lower() in DB_TYPES
    assert match["type"].lower().replace("_", "-") == directory
    assert match["name"] == filename.removesuffix(".conf")


@pytest.mark.parametrize("entry", template_entries())
def test_the_editor_reads_the_copy_the_handler_stores(entry):
    """The handler keys a stored config ``<service>_<type>_<name>`` (``type`` lower case, underscored); the editor must look it up under the same key."""
    match = CUSTOM_CONF_RX.match(posted_name(form_entry(entry)))
    key = f"svc.example.com_{match['type'].lower()}_{match['name']}"
    assert stored_lookup_key(form_entry(entry), {key: "stored"}) == "stored", key


def test_the_handler_consumes_the_parsed_type_in_easy_mode():
    assert "key = f\"{conf_match['type'].lower()}_{conf_match['name']}\"" in SERVICES
    assert re.search(r"CUSTOM_CONF_RX\.match\(variable\)", SERVICES)
