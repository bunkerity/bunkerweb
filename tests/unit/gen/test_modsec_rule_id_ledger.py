"""BunkerWeb's own ModSecurity rules stay inside the ID ledger, and no rule ID is loaded twice.

BunkerWeb owns 9,800,000-9,899,999 (CRS plugin range). OSS core uses one 1,000-ID block per component:
modsecurity 9,800,000, antibot 9,801,000, ui 9,802,000, api template 9,803,000. The CRS setup overrides
(900001, 900110, 900200, 900230, 900990) are the sanctioned crs-setup pattern and keep their IDs.
1-99,999 is local-use only and 1,000,000-8,999,999 belongs to other vendors, so nothing shipped may sit there.
A duplicate ID makes libmodsecurity refuse the whole configuration, so the rendered files that one mode loads
together are checked for it too.

The per-service UI and API exclusions declare ``phase:1`` explicitly, like their global-mode twins. libmodsecurity v3
already defaults a rule without a phase to phase 1, so this is consistency, and the test keeps the two variants aligned.
"""

import fnmatch
import logging
import re
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
CORE = ROOT / "src" / "common" / "core"
CRS_SETUP_IDS = {900001, 900110, 900200, 900230, 900990}
BLOCKS = {
    "modsecurity": 9800000,
    "antibot": 9801000,
    "ui": 9802000,
    "templates": 9803000,
}
PHASE_1_FILES = [
    CORE / "ui" / "confs" / "modsec-crs" / "ui.conf",
    CORE / "templates" / "templates" / "api" / "configs" / "modsec-crs" / "api.conf",
]
# Every ID BunkerWeb shipped before the move. None may remain, as a rule or as a reference to one.
OLD_IDS = {1000, 1010, 200000, 200001, 200002, 200003, 200004, 200005, 200006, *range(1007770, 1007784), *range(2007771, 2007779)}
REFERENCE = re.compile(r"(?:ruleRemoveById|ruleRemoveTargetById|SecRuleRemoveById|SecRuleUpdateActionById|SecRuleUpdateTargetById|modsecurity-body-)[= ]?(\d+)")


def rule_directives(path: Path):
    """Yield every SecRule/SecAction as one logical line (continuations joined, comments dropped)."""
    yield from rule_directives_of(path.read_text(encoding="utf-8"))


def rule_directives_of(text: str):
    logical = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not logical and line.startswith("#"):
            continue
        logical += line[:-1] + " " if line.endswith("\\") else line
        if line.endswith("\\"):
            continue
        if re.match(r"(?:SecRule|SecAction)\b", logical):
            yield logical
        logical = ""


def shipped_rule_files():
    for path in sorted(CORE.rglob("*")):
        relative = path.relative_to(CORE)
        # `<component>/files/` holds the vendored CRS, which keeps its own IDs
        if not path.is_file() or len(relative.parts) < 2 or relative.parts[1] == "files":
            continue
        if not any(part in ("confs", "configs") for part in relative.parts) or path.suffix in {".md", ".json", ".lua", ".py", ".html", ".js"}:
            continue
        if any(True for _ in rule_directives(path)):
            yield path


def rule_ids(text: str):
    return [int(match.group(1)) for directive in rule_directives_of(text) for match in [re.search(r"\bid:'?(\d+)", directive)] if match]


def test_the_scan_finds_the_shipped_rule_files():
    names = {path.name for path in shipped_rule_files()}
    assert {"modsecurity-rules.conf.modsec", "ui.conf", "api.conf", "antibot.conf", "ip-host.conf"} <= names


@pytest.mark.parametrize("path", list(shipped_rule_files()), ids=lambda p: str(p.relative_to(CORE)))
def test_every_shipped_rule_id_lies_in_its_component_block(path):
    component = path.relative_to(CORE).parts[0]
    start = BLOCKS.get(component)
    for rule_id in rule_ids(path.read_text(encoding="utf-8")):
        if rule_id in CRS_SETUP_IDS:
            continue
        assert not 1 <= rule_id <= 99999, f"{path.name}: {rule_id} is in the local-use range"
        assert not 1000000 <= rule_id <= 8999999, f"{path.name}: {rule_id} is in a range owned by other vendors"
        assert start is not None, f"{path.name}: component {component} has no block in the ledger"
        assert start <= rule_id < start + 1000, f"{path.name}: {rule_id} is outside the {component} block {start}-{start + 999}"


def shipped_text_files():
    yield from shipped_rule_files()
    yield ROOT / "src" / "bw" / "lua" / "bunkerweb" / "utils.lua"


@pytest.mark.parametrize("path", list(shipped_text_files()), ids=lambda p: p.name)
def test_nothing_still_names_an_old_bunkerweb_rule_id(path):
    """A ctl, an update or a reason mapping that still names an old ID silently stops matching its rule."""
    text = path.read_text(encoding="utf-8")
    stale = sorted({int(found) for found in REFERENCE.findall(text)} & OLD_IDS)
    assert stale == [], f"{path.name} still references {stale}"
    if path.suffix != ".lua":
        assert sorted(set(rule_ids(text)) & OLD_IDS) == []


def test_the_lua_reason_mapping_accepts_exactly_the_rules_the_confs_stamp():
    lua = (ROOT / "src" / "bw" / "lua" / "bunkerweb" / "utils.lua").read_text(encoding="utf-8")
    assert 'match("^modsecurity%-body%-(980020[0-4])$")' in lua
    stamped = set()
    for path in (CORE / "modsecurity" / "confs").rglob("*.modsec"):
        stamped |= set(re.findall(r"tx\.bunkerweb_reason=modsecurity-body-(\d+)", path.read_text(encoding="utf-8")))
    assert stamped == {f"98002{n:02d}" for n in range(5)}


@pytest.mark.parametrize("path", PHASE_1_FILES, ids=lambda p: p.name)
def test_per_service_exclusions_run_in_phase_1(path):
    checked = 0
    for directive in rule_directives(path):
        if "id:" not in directive:
            continue  # a chained follower inherits the phase of its head
        checked += 1
        # the two query-string scores of the settings forms look at the arguments the body processor filled: phase 2
        wanted = "phase:2" if re.search(r"\bid:(?:9802115|9802122)\b", directive) else "phase:1"
        assert re.search(rf"\b{wanted}\b", directive), f"{path.name}: rule without {wanted}: {directive[:120]}"
    assert checked >= 5


# --- rendered: what one mode really loads together ---------------------------------------------------------------------

CONFS = ROOT / "src" / "common" / "confs"
SETTINGS = ROOT / "src" / "common" / "settings.json"


@pytest.fixture(scope="module")
def render_tree():
    """``render_tree(**variables)`` -> ``{relative path: text}`` of EVERY file the real Configurator + Templator write, memoised.

    The shared ``render_tree`` fixture keeps ``*.conf`` only; the rules files end in ``.modsec`` and ``.modsec-crs``.
    """
    import Templator as T  # type: ignore  (src/common/gen is on sys.path, see conftest)
    from Configurator import Configurator  # type: ignore

    with tempfile.TemporaryDirectory() as root:
        sandbox = Path(root)
        original_sep = T.sep
        T.sep = str(sandbox)
        plugins = sandbox / "plugins"
        plugins.mkdir()
        pro_plugins = sandbox / "pro-plugins"
        pro_plugins.mkdir()
        cache = {}

        def _render(**variables):
            key = tuple(sorted(variables.items()))
            if key not in cache:
                config = Configurator(str(SETTINGS), str(CORE), str(plugins), str(pro_plugins), dict(variables), logging.getLogger("modsec-ledger")).get_config(
                    None
                )
                output = sandbox / f"out{len(cache)}"
                output.mkdir()
                T.Templator(str(CONFS), str(CORE), str(plugins), str(pro_plugins), str(output), "/etc/nginx", config, config.copy(), config.copy()).render()
                cache[key] = {str(path.relative_to(output)): path.read_text() for path in sorted(output.rglob("*")) if path.is_file()}
            return cache[key]

        try:
            yield _render
        finally:
            T.sep = original_sep


BASE = {
    "USE_MODSECURITY": "yes",
    "USE_MODSECURITY_CRS": "yes",
    "MODSECURITY_CRS_VERSION": "4",
    "USE_WHITELIST": "yes",
    "USE_UI": "yes",
    "USE_ANTIBOT": "captcha",
}


def loaded_rule_ids(tree: dict, rules_file: str):
    """IDs of every BunkerWeb-generated rule file that ``rules_file`` includes (CRS and operator files excluded)."""
    ids = []
    for include in re.findall(r"^include /etc/nginx/(\S+)$", tree[rules_file], re.M):
        for name in sorted(tree):
            if fnmatch.fnmatch(name, include):
                ids += rule_ids(tree[name])
    ids += rule_ids(tree[rules_file])
    return ids


def duplicates(ids):
    return sorted({i for i in ids if ids.count(i) > 1})


@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_one_service_loads_each_bunkerweb_rule_id_once(render_tree, multisite):
    tree = render_tree(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY_GLOBAL_CRS="no", **BASE)
    rules_file = next(name for name in tree if name.endswith("server-http/modsecurity-rules.conf.modsec"))
    ids = loaded_rule_ids(tree, rules_file)
    assert 9800010 in ids and 9800203 not in ids
    assert duplicates(ids) == []
    assert not set(ids) & OLD_IDS


@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_global_crs_loads_each_bunkerweb_rule_id_once(render_tree, multisite):
    tree = render_tree(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY_GLOBAL_CRS="yes", **BASE)
    ids = loaded_rule_ids(tree, "http/modsecurity-rules-global-crs.conf.modsec")
    assert 9800010 in ids
    assert duplicates(ids) == []
    assert not set(ids) & OLD_IDS


# --- 787897e85: the antibot and HTTP/3 rules are not loaded twice by a single-site global CRS -------------------------

HTTP3 = {**BASE, "MODSECURITY_CRS_VERSION": "3", "HTTP3": "yes", "SSL_PROTOCOLS": "TLSv1.2 TLSv1.3", "USE_PROXY_PROTOCOL": "no"}
GLOBAL_RULES = "http/modsecurity-rules-global-crs.conf.modsec"


def test_single_site_global_crs_loads_the_antibot_and_http3_rules_once(render_tree):
    tree = render_tree(SERVER_NAME="www.example.com", MULTISITE="no", USE_MODSECURITY_GLOBAL_CRS="yes", **HTTP3)
    ids = loaded_rule_ids(tree, GLOBAL_RULES)
    assert ids.count(9801500) == 1 and ids.count(900230) == 1


@pytest.mark.parametrize("multisite", ["no", "yes"])
def test_a_service_without_global_crs_still_emits_the_antibot_and_http3_rules_once(render_tree, multisite):
    tree = render_tree(SERVER_NAME="www.example.com", MULTISITE=multisite, USE_MODSECURITY_GLOBAL_CRS="no", **HTTP3)
    fragments = "".join(text for name, text in sorted(tree.items()) if fnmatch.fnmatch(name, "*modsec-crs/*.conf"))
    assert len(re.findall(r"\bid:9801500\b", fragments)) == 1
    assert len(re.findall(r"\bid:900230\b", fragments)) == 1


def test_multisite_global_crs_keeps_the_global_antibot_and_http3_rules(render_tree):
    tree = render_tree(SERVER_NAME="www.example.com", MULTISITE="yes", USE_MODSECURITY_GLOBAL_CRS="yes", **HTTP3)
    ids = loaded_rule_ids(tree, GLOBAL_RULES)
    assert ids.count(9801500) == 1 and ids.count(900230) == 1


def test_single_site_global_crs_exempts_the_antibot_uri_only_when_antibot_is_on(render_tree):
    on = render_tree(SERVER_NAME="www.example.com", MULTISITE="no", USE_MODSECURITY_GLOBAL_CRS="yes", **BASE)
    off = render_tree(SERVER_NAME="www.example.com", MULTISITE="no", USE_MODSECURITY_GLOBAL_CRS="yes", **{**BASE, "USE_ANTIBOT": "no"})
    assert loaded_rule_ids(on, GLOBAL_RULES).count(9801500) == 1
    assert loaded_rule_ids(off, GLOBAL_RULES).count(9801500) == 0
