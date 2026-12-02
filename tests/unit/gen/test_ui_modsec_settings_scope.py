"""The Web UI's settings-form ModSecurity exceptions name the fields that need them and nothing else.

``ui.conf`` (per-service CRS) and ``ui.modsec-crs`` (global CRS) carry the same rules: 9802113 (profile password),
9802114 (SQLi and XSS skipped for the listed settings fields), 9802115 (a listed field named in the query string is scored),
9802116 (the template editor's ``template`` argument) and, for the custom configs of the built-in templates, 9802119 and 9802120
(markers: easy mode), 9802121 (the exemption, service editor routes in easy mode only) and 9802122 (the query-string score). libmodsecurity v3 takes only a literal target in
``ctl:ruleRemoveTargetByTag`` (a regex target breaks ``nginx -t``, ``ARGS_POST`` removes nothing), so the rule lists one
``ARGS:<name>`` per field. These tests pin that list against ``plugin.json``, the routing against the Flask routes, and the
host check of the global file for a UI reached by a name, by an IP, and for a service that is not the UI.
"""

import json
import re
from importlib import import_module
from pathlib import Path

import pytest

jinja2 = pytest.importorskip("jinja2")

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"
PER_SERVICE = CORE / "ui" / "confs" / "modsec-crs" / "ui.conf"
GLOBAL = CORE / "ui" / "confs" / "http" / "ui.modsec-crs"
SETTINGS_RULES = (9802113, 9802114, 9802115, 9802116)
CUSTOM_CONF_RULES = (9802121, 9802122)  # host-gated like SETTINGS_RULES; 9802119 and 9802120 are the easy-mode markers
MULTIPLE_MAX = 10  # form_multiple_max in both files

# Fields whose legitimate values the CRS SQLi/XSS rules block (spec tests/ui/modsecurity-false-positives.yml, L11/L23 probes).
REQUIRED_FIELDS = {"INJECT_HEAD", "INJECT_BODY", "PERMISSIONS_POLICY", "ALLOWED_METHODS", "AUTH_BASIC_PASSWORD"}
# Fields that must keep the ordinary inspection: the CSRF token, identifiers, and the settings the spec shows pass the CRS.
INSPECTED_FIELDS = {
    "csrf_token",
    "SERVER_NAME",
    "OLD_SERVER_NAME",
    "IS_DRAFT",
    "USE_TEMPLATE",
    "CUSTOM_HEADER_1",
    "REVERSE_PROXY_HOST",
    "CUSTOM_CONF_SERVER_HTTP_other",  # a custom config the built-in templates do not ship
}
TEMPLATES = CORE / "templates" / "templates"


def render(path: Path, **variables) -> str:
    """Render with the Templator's whitespace flags and its real ``has_variable`` / ``import`` globals."""
    from Templator import Templator

    environment = jinja2.Environment(undefined=jinja2.ChainableUndefined, lstrip_blocks=True, trim_blocks=True, keep_trailing_newline=True)
    environment.globals["import"] = import_module
    environment.globals["has_variable"] = Templator.has_variable
    return environment.from_string(path.read_text(encoding="utf-8")).render(variables)


def global_ctx(services: dict) -> dict:
    """``services`` maps a service id to its settings (without the id prefix)."""
    all_vars = {"MULTISITE": "yes", "SERVER_NAME": " ".join(services)}
    for service_id, settings in services.items():
        all_vars.update({f"{service_id}_{key}": value for key, value in settings.items()})
    return {"all": all_vars, **all_vars}


def rules(rendered: str) -> dict:
    """Map rule id -> the logical SecRule text (continuations joined, chain followers appended)."""
    out, logical, current = {}, "", None
    for raw in rendered.splitlines():
        line = raw.strip()
        if not logical and (not line or line.startswith("#")):
            continue
        logical += line[:-1] if line.endswith("\\") else line + "\n"
        if line.endswith("\\"):
            continue
        match = re.search(r"\bid:(\d+)", logical)
        if match:
            current = int(match.group(1))
            out[current] = logical
        elif current is not None:
            out[current] += logical  # a chain follower
        logical = ""
    return out


def ctl_targets(rule: str) -> list:
    return re.findall(r"ctl:ruleRemoveTargetByTag=(attack-[a-z]+);([^,\"]+)", rule)


def settings_routes(rendered: str) -> "re.Pattern":
    """The path regex that 9802114 tests (the first element of its chain)."""
    return re.compile(re.search(r'SecRule REQUEST_FILENAME "@rx ([^"]+)" \\\n\s*"id:9802114', rendered).group(1))


def plugin_settings() -> dict:
    found = {}
    for path in sorted(CORE.glob("*/plugin.json")):
        found.update(json.loads(path.read_text(encoding="utf-8"))["settings"])
    return found


@pytest.fixture(scope="module")
def per_service():
    return render(PER_SERVICE, USE_UI="yes", SERVER_NAME="www.example.com")


@pytest.fixture(scope="module")
def global_dns():
    return render(GLOBAL, **global_ctx({"ui": {"USE_UI": "yes", "SERVER_NAME": "ui.example.com"}}))


def renderings(per_service, global_dns):
    return {"per-service": per_service, "global": global_dns}


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_exception_names_fields_and_never_a_whole_collection(which, per_service, global_dns):
    rendered = renderings(per_service, global_dns)[which]
    targets = ctl_targets(rules(rendered)[9802114])
    assert targets, "rule 9802114 removes nothing"
    for tag, target in targets:
        assert tag in {"attack-sqli", "attack-xss"}
        assert re.fullmatch(r"ARGS:[A-Za-z0-9_-]+", target), f"not a literal field target: {target}"
    names = {target.split(":", 1)[1] for _, target in targets}
    assert REQUIRED_FIELDS <= names
    assert not names & INSPECTED_FIELDS
    # both tags for every field
    sqli = {t for tag, t in targets if tag == "attack-sqli"}
    xss = {t for tag, t in targets if tag == "attack-xss"}
    assert sqli == xss
    assert not re.search(r"\bARGS_POST\b|;ARGS[,\"]|ARGS:/", "\n".join(rules(rendered).values())), "a bare collection, ARGS_POST or a regex target is back"


def test_both_files_carry_the_same_field_list(per_service, global_dns):
    assert sorted(ctl_targets(rules(per_service)[9802114])) == sorted(ctl_targets(rules(global_dns)[9802114]))


def test_every_secret_setting_and_every_listed_name_is_a_real_setting(per_service):
    settings = plugin_settings()
    names = {target.split(":", 1)[1] for _, target in ctl_targets(rules(per_service)[9802114])}
    names = {name for name in names if not name.startswith("CUSTOM_CONF_")}  # custom configs are not settings (test below)
    listed_bases = {re.sub(r"_\d+$", "", name) if re.sub(r"_\d+$", "", name) in settings else name for name in names}
    assert listed_bases <= set(settings), f"unknown settings: {sorted(listed_bases - set(settings))}"
    # a secret can hold any character: every password-type setting is listed, multiples up to the bound
    for name, setting in settings.items():
        if setting.get("type") != "password":
            continue
        expected = {name} | ({f"{name}_{i}" for i in range(1, MULTIPLE_MAX + 1)} if setting.get("multiple") else set())
        assert expected <= names, f"{name}: not excepted ({sorted(expected - names)[:3]})"


def template_custom_conf_names() -> set:
    """Every argument name the easy-mode service form can post for a built-in template's custom config.

    ``template_steps_body.html`` names the editor ``CUSTOM_CONF_<type, upper case>_<file name without .conf>`` for each
    ``<type>/<file>.conf`` a template lists as a ``configs`` entry (the template and each step). The form receives the entries from the
    database, which stores the type with hyphens turned into underscores: ``modsec-crs/api.conf`` is ``modsec_crs/api.conf`` there, so
    the posted name is ``CUSTOM_CONF_MODSEC_CRS_api`` and not a name with a hyphen. The files under
    ``<template>/configs/`` are read as well: a config shipped but not listed yet is one edit from being offered.
    """
    entries = set()
    for path in sorted(TEMPLATES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        entries.update(data.get("configs", []))
        for step in data.get("steps", []):
            entries.update(step.get("configs", []))
    for path in sorted(TEMPLATES.glob("*/configs/*/*.conf")):
        entries.add(f"{path.parent.name}/{path.name}")
    return {f"CUSTOM_CONF_{entry.split('/')[0].replace('-', '_').upper()}_{entry.split('/')[1].removesuffix('.conf')}" for entry in entries}


def listed_names(rendered: str, rule_id: int = 9802114) -> set:
    return {target.split(":", 1)[1] for _, target in ctl_targets(rules(rendered)[rule_id])}


def test_the_easy_form_names_a_custom_config_as_the_derivation_above_assumes():
    """The names come from this formula in the template; if the form names the editors differently, update the derivation and the rule lists."""
    html = (ROOT / "src" / "ui" / "app" / "templates" / "models" / "template_steps_body.html").read_text(encoding="utf-8")
    assert 'data-name="CUSTOM_CONF_{{ step_config.split("/")[0] |upper }}_{{ step_config.split("/")[1] .replace(".conf", "") }}"' in html
    # step_config is the database's key, not the template file's: the type is stored as ``config_type.replace("-", "_").lower()``
    # (so modsec-crs/api.conf reaches the form as modsec_crs/api.conf) and get_templates builds ``f"{config.type}/{config.name}.conf"``
    db_methods = ROOT / "src" / "common" / "db" / "db_methods"
    assert 'config_type = config_type.strip().replace("-", "_").lower()' in (db_methods / "initialization.py").read_text(encoding="utf-8")
    assert 'key = f"{config.type}/{config.name}.conf"' in (db_methods / "templates.py").read_text(encoding="utf-8")


def test_the_built_in_templates_have_custom_configs_and_the_names_are_derived_from_them():
    names = template_custom_conf_names()
    assert names >= {"CUSTOM_CONF_MODSEC_api", "CUSTOM_CONF_MODSEC_CRS_api", "CUSTOM_CONF_MODSEC_anomaly_score"}, sorted(names)


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_every_custom_config_a_built_in_template_can_post_is_excepted_and_nothing_else_is(which, per_service, global_dns):
    """A template that gains a custom config fails here until its argument name is added to ``form_custom_confs`` in both files."""
    rendered = renderings(per_service, global_dns)[which]
    assert listed_names(rendered, 9802121) == template_custom_conf_names()
    assert {target for _, target in ctl_targets(rules(rendered)[9802121])} == {f"ARGS:{name}" for name in template_custom_conf_names()}


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_shared_settings_list_holds_no_custom_config_name(which, per_service, global_dns):
    """The custom configs have their own rule: they are not exempt on /global-config, /global-settings or outside easy mode."""
    rendered = renderings(per_service, global_dns)[which]
    assert not {name for name in listed_names(rendered) if name.startswith("CUSTOM_CONF_")}
    scored = re.search(r'ARGS_GET_NAMES "@rx \^\(\?:([^)]+)\)\$"', rules(rendered)[9802115]).group(1).split("|")
    assert not [name for name in scored if name.startswith("CUSTOM_CONF_")]


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_custom_config_scoring_rule_names_exactly_the_excepted_names(which, per_service, global_dns):
    rule = rules(renderings(per_service, global_dns)[which])[9802122]
    scored = set(re.search(r'ARGS_GET_NAMES "@rx \^\(\?:([^)]+)\)\$"', rule).group(1).split("|"))
    assert scored == template_custom_conf_names()
    assert "phase:2" in rule and "setvar:" in rule.rstrip().splitlines()[-1] and rule.count("setvar:") == 1


SERVICE_EDITOR_ROUTING = [
    ("/services/new", True),
    ("/services/www.example.com", True),
    ("/services/2001:db8::1", True),
    ("/services/export", True),
    ("/global-config", False),
    ("/global-settings", False),
    ("/services/convert", False),
    ("/services/delete", False),
    ("/services/import", False),
    ("/services/fetch", False),
    ("/services/", False),
    ("/services/a/b", False),
    ("/profile/edit", False),
    # 1.7: the template steps page saves in `template` mode, which consumes custom configs without a `mode` argument; the plugin pages do not
    ("/services/a/templates/low", True),
    ("/services/a/templates/low/x", False),
    ("/services/a/plugins/antibot", False),
    ("/global-settings/plugins/antibot", False),
]


def service_routes(rendered: str) -> "re.Pattern":
    return re.compile(re.search(r'SecRule REQUEST_FILENAME "@rx ([^"]+)" \\\n\s*"id:9802121', rendered).group(1))


@pytest.mark.parametrize("which", ["per-service", "global"])
@pytest.mark.parametrize("path,excepted", SERVICE_EDITOR_ROUTING)
def test_the_custom_config_exception_covers_the_service_editor_routes_only(which, path, excepted, per_service, global_dns):
    rendered = renderings(per_service, global_dns)[which]
    assert bool(service_routes(rendered).search(path)) is excepted
    # the scoring rule uses the same routes
    assert re.search(r'SecRule REQUEST_FILENAME "@rx ([^"]+)" \\\n\s*"id:9802122', rendered).group(1) == service_routes(rendered).pattern


@pytest.mark.parametrize("which", ["per-service", "global"])
@pytest.mark.parametrize("rule_id", [9802121, 9802122])
def test_the_custom_config_rules_need_post_urlencoded_and_easy_mode(which, rule_id, per_service, global_dns):
    rendered = renderings(per_service, global_dns)[which]
    rule = rules(rendered)[rule_id]
    assert '"@streq POST"' in rule
    assert content_type_pattern(rule).pattern == content_type_pattern(rules(rendered)[9802114]).pattern
    assert 'SecRule TX:bw_ui_easy_mode "@eq 1"' in rule
    # the host check of the global file is part of the chain, and the easy-mode test comes before the last element
    assert ('SecRule TX:bw_ui_any_host "@eq 1"' in rule) is (which == "global")
    assert rule.index("Content-Type") < rule.index("bw_ui_easy_mode")


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_easy_mode_markers_follow_the_handler_default(which, per_service, global_dns):
    """The handler reads ``request.args.get("mode", "easy")`` and consumes custom configs in ``mode == "easy"`` only.

    So easy mode is: no ``mode`` argument, or exactly one and it is ``easy``. An empty, repeated or other value is not.
    """
    source = (ROOT / "src" / "ui" / "app" / "routes" / "services.py").read_text(encoding="utf-8")
    assert 'mode = resolve_save_mode(request.args.get("mode"), "easy")' in source
    assert source.count('if mode in ("easy", "template"):\n        db_templates = API_CLIENT.get_templates()') == 1
    found = rules(renderings(per_service, global_dns)[which])
    assert '&ARGS_GET:mode "@eq 0"' in found[9802119] and "setvar:tx.bw_ui_easy_mode=1" in found[9802119]
    assert '&ARGS_GET:mode "@eq 1"' in found[9802120] and 'ARGS_GET:mode "@streq easy"' in found[9802120] and "setvar:tx.bw_ui_easy_mode=1" in found[9802120]
    assert found[9802120].rstrip().splitlines()[-1].startswith("SecRule ARGS_GET:mode") and "setvar:" in found[9802120].rstrip().splitlines()[-1]
    rendered = renderings(per_service, global_dns)[which]
    assert rendered.index("id:9802119") < rendered.index("id:9802121") and rendered.index("id:9802120") < rendered.index("id:9802121")


def test_the_scoring_rule_scores_names_and_no_character_class(per_service, global_dns):
    for rendered in (per_service, global_dns):
        rule = rules(rendered)[9802115]
        assert "phase:2" in rule
        assert "ARGS_GET_NAMES" in rule
        assert "csrf_token" not in rule
        names_rule = rule.split("ARGS_GET_NAMES", 1)[1]
        assert "[" not in names_rule, "a character class would score legitimate values (an IPv6 service id in clone=)"
        names = re.search(r'ARGS_GET_NAMES "@rx \^\(\?:([^)]+)\)\$"', rule).group(1).split("|")
        assert REQUIRED_FIELDS <= set(names)
        # exactly the names 9802114 excepts: no pattern for a suffix, so an unlisted one is not scored
        assert sorted(names) == sorted({target.split(":", 1)[1] for _, target in ctl_targets(rules(rendered)[9802114])})
        assert "AUTH_BASIC_PASSWORD_10" in names and "AUTH_BASIC_PASSWORD_11" not in names and "INJECT_HEAD_3" not in names
        # the setvar sits on the last chain element
        assert rule.count("setvar:") == 1 and "setvar:" in rule.rstrip().splitlines()[-1]


ROUTING = [
    # (path, excepted)
    ("/global-config", True),
    ("/global-settings", True),
    ("/services/new", True),
    ("/services/www.example.com", True),
    ("/services/2001:db8::1", True),
    ("/services/export", True),  # GET-only route: a POST is the editor of a service named export
    ("/services/convert", False),
    ("/services/delete", False),
    ("/services/import", False),
    ("/services/fetch", False),
    ("/services/", False),
    ("/services/a/b", False),
    ("/services", False),
    # 1.7: the plugin and template pages post the same settings fields
    ("/global-settings/plugins/antibot", True),
    ("/services/a/plugins/antibot", True),
    ("/services/www.example.com/templates/low", True),
    ("/services/a/plugins/antibot/x", False),
    ("/services/a/other/x", False),
    ("/services/convert/plugins/x", False),
    ("/global-settings/plugins", False),
    ("/services/export/csv", False),
    ("/global-config/x", False),
    ("/instances/new", False),
    ("/profile/edit", False),
]


@pytest.mark.parametrize("path,excepted", ROUTING)
def test_the_settings_rules_follow_the_app_routing(path, excepted, per_service):
    assert bool(settings_routes(per_service).search(path)) is excepted


def test_the_routing_matches_the_flask_routes():
    """The static POST handlers of /services are exactly the names the lookahead leaves out."""
    source = (ROOT / "src" / "ui" / "app" / "routes" / "services.py").read_text(encoding="utf-8")
    routes = re.findall(r'@services\.route\("/services/([a-z-]+)", methods=\[([^\]]*)\]\)', source)
    post_handlers = {name for name, methods in routes if "POST" in methods}
    assert post_handlers == {"convert", "delete", "fetch", "import"}
    assert {name for name, methods in routes if "POST" not in methods} == {"export"}


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_profile_exception_is_chained_to_post(which, per_service, global_dns):
    rule = rules(renderings(per_service, global_dns)[which])[9802113]
    assert "@endsWith /profile/edit" in rule
    assert '"@streq POST"' in rule
    assert {target.split(":", 1)[1] for _, target in ctl_targets(rule)} == {"new_password", "new_password_confirm", "password"}


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_template_editor_exception_is_one_argument(which, per_service, global_dns):
    rule = rules(renderings(per_service, global_dns)[which])[9802116]
    assert {target for _, target in ctl_targets(rule)} == {"ARGS:template"}
    assert '"@streq POST"' in rule


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_template_editor_exception_applies_to_multipart_bodies_only(which, per_service, global_dns):
    """The editor posts FormData (template_edit.js) and the handler reads request.form: a urlencoded or JSON body gets no exemption."""
    pattern = content_type_pattern(rules(renderings(per_service, global_dns)[which])[9802116])
    for value in ("multipart/form-data", "multipart/form-data; boundary=----x", "Multipart/Form-Data ;boundary=x"):
        assert pattern.search(value.lower()), value
    for value in (
        "",
        "application/x-www-form-urlencoded",
        "application/json",
        "text/plain",
        "multipart/form-datax",
        "multipart/mixed; boundary=x",
        "text/plain; x=multipart/form-data",
    ):
        assert not pattern.search(value.lower()), value


def content_type_pattern(rule: str) -> "re.Pattern":
    """The content type test chained to a rule, applied as ModSecurity does (``t:lowercase`` first)."""
    found = re.findall(r'SecRule REQUEST_HEADERS:Content-Type "@rx ([^"]+)" "t:none,t:lowercase[,a-z]*"', rule)
    assert len(found) == 1, "the exception must test the content type exactly once"
    return re.compile(found[0])


@pytest.mark.parametrize("which", ["per-service", "global"])
@pytest.mark.parametrize("rule_id", [9802113, 9802114])
def test_the_form_exceptions_apply_to_urlencoded_bodies_only(which, rule_id, per_service, global_dns):
    """libmodsecurity v3 puts multipart fields into ARGS too: the settings and profile forms post urlencoded, nothing else gets the exemption."""
    rule = rules(renderings(per_service, global_dns)[which])[rule_id]
    pattern = content_type_pattern(rule)
    for value in (
        "application/x-www-form-urlencoded",
        "application/x-www-form-urlencoded; charset=UTF-8",
        "Application/X-WWW-Form-Urlencoded ;charset=utf-8",
    ):
        assert pattern.search(value.lower()), value
    for value in (
        "",
        "multipart/form-data; boundary=x",
        "application/json",
        "text/plain",
        "application/x-www-form-urlencodedx",
        "text/plain; x=application/x-www-form-urlencoded",
    ):
        assert not pattern.search(value.lower()), value
    # the content type is tested before the last chain element, in the global file the host test stays last
    assert rule.rstrip().splitlines()[-1].startswith("SecRule TX:bw_ui_any_host" if which == "global" else "SecRule REQUEST_HEADERS:Content-Type")


@pytest.mark.parametrize("which", ["per-service", "global"])
def test_the_scoring_rule_has_the_content_type_condition_of_9802114(which, per_service, global_dns):
    """9802115 never scores a POST that 9802114 does not exempt, and its setvar stays on the last element."""
    rendered = renderings(per_service, global_dns)[which]
    rule = rules(rendered)[9802115]
    assert content_type_pattern(rule).pattern == content_type_pattern(rules(rendered)[9802114]).pattern
    assert rule.index("Content-Type") < rule.index("ARGS_GET_NAMES")
    assert rule.rstrip().splitlines()[-1].startswith("SecRule ARGS_GET_NAMES")
    assert rule.count("setvar:") == 1 and "setvar:" in rule.rstrip().splitlines()[-1]


def test_ids_are_unique_and_inside_the_ledger(per_service, global_dns):
    for rendered in (per_service, global_dns):
        found = [int(i) for i in re.findall(r"\bid:(\d+)", rendered)]
        assert len(found) == len(set(found)), "a rule id is used twice in one file"
        for rule_id in SETTINGS_RULES + CUSTOM_CONF_RULES + (9802119, 9802120):
            assert found.count(rule_id) == 1


# ---- global file: the host check -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "services,present",
    [
        ({"ui": {"USE_UI": "yes", "SERVER_NAME": "ui.example.com"}}, True),
        ({"ui": {"USE_UI": "yes", "SERVER_NAME": "10.0.0.5"}}, True),
        ({"ui": {"USE_UI": "yes", "SERVER_NAME": "[2001:db8::1]"}}, True),
        ({"ui": {"USE_UI": "yes", "SERVER_NAME": "ui.example.com 10.0.0.5"}}, True),
        ({"app": {"USE_UI": "no", "SERVER_NAME": "app.example.com"}}, False),
    ],
    ids=["dns", "ipv4", "ipv6", "dns+ip", "not-ui"],
)
def test_global_file_emits_the_settings_rules_for_a_dns_or_ip_ui_only(services, present):
    ids = {int(i) for i in re.findall(r"\bid:(\d+)", render(GLOBAL, **global_ctx(services)))}
    assert (set(SETTINGS_RULES + CUSTOM_CONF_RULES) <= ids) is present
    if not present:
        assert not ids & set(SETTINGS_RULES + CUSTOM_CONF_RULES + (9802119, 9802120))


def test_global_file_host_check_covers_both_kinds_of_host():
    """One variable gates the four rules; the UI's DNS names and its IPs each set it."""
    rendered = render(GLOBAL, **global_ctx({"ui": {"USE_UI": "yes", "SERVER_NAME": "ui.example.com 10.0.0.5"}}))
    found = rules(rendered)
    assert 'REQUEST_HEADERS:Host "@rx ^(?:ui\\.example\\.com)' in found[9802117]
    assert 'REQUEST_HEADERS:Host "@rx ^(?:10\\.0\\.0\\.5)' in found[9802118]
    for rule_id in (9802117, 9802118):
        assert "setvar:tx.bw_ui_any_host=1" in found[rule_id]
    for rule_id in SETTINGS_RULES + CUSTOM_CONF_RULES:
        assert 'SecRule TX:bw_ui_any_host "@eq 1"' in found[rule_id], rule_id
    assert rendered.index("id:9802117") < rendered.index("id:9802114")


def test_global_file_ip_only_ui_has_no_dns_marker():
    found = rules(render(GLOBAL, **global_ctx({"ui": {"USE_UI": "yes", "SERVER_NAME": "10.0.0.5"}})))
    assert 9802117 not in found and 9802118 in found


def test_global_file_chunked_hosts_use_one_marker_for_both_kinds():
    many = " ".join(f"host{i}.example.com" for i in range(900))
    rendered = render(GLOBAL, **global_ctx({"ui": {"USE_UI": "yes", "SERVER_NAME": f"{many} 10.0.0.5"}}))
    found = rules(rendered)
    for rule_id in SETTINGS_RULES + CUSTOM_CONF_RULES:
        assert 'SecRule TX:bw_ui_any_host "@eq 1"' in found[rule_id], rule_id
    assert "setvar:tx.bw_ui_any_host=1" in found[9802200]
    assert "setvar:tx.bw_ui_any_host=1" in found[9802300]  # the IP host
    assert 9802117 not in found and 9802118 not in found
    # the marker rules come before the rules that test the variable
    assert rendered.index("id:9802200") < rendered.index("id:9802114") and rendered.index("id:9802300") < rendered.index("id:9802114")
