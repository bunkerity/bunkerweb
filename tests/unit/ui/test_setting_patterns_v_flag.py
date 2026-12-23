"""Plugin setting regexes reach the browser as a `pattern` it really checks.

Browsers compile `pattern` with the `v` flag and silently ignore one they refuse, so a field
whose regex has a bare `-` or `{` in a class, or a Python-only escape such as `\\"`, was never
checked client-side (REDIRECT_FROM, the reverse-proxy / gRPC header and host settings, ...).
`v_safe_pattern` (templates) and its twin `vSafePattern` (setting_controls.js) respell the
literals only. Over every regex shipped in settings.json and the core plugin.json files this
checks, through the real JS in node, that:

- both twins give the same output;
- that output compiles with `new RegExp(p, "v")`, the flag both the browser and the page
  scripts use;
- the browser's verdict is the server's: `re.search` over the value canonicalized by type,
  as `check_variables` does it, non-ASCII values included.
"""

import json
import re
from pathlib import Path
from shutil import which
from subprocess import run

import pytest

from common_utils import trim_scalar_value  # type: ignore
from unit_parser import normalize_unit  # type: ignore

from app.html_pattern import checks_bare_regex, v_safe_pattern

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src" / "ui"
TEMPLATES = UI / "app" / "templates"
SETTING_CONTROLS = UI / "app" / "static" / "js" / "modules" / "setting_controls.js"

requires_node = pytest.mark.skipif(which("node") is None, reason="node is not installed")


def _shipped_settings() -> dict[str, dict]:
    found = {}
    for path in [ROOT / "src" / "common" / "settings.json", *sorted((ROOT / "src" / "common" / "core").glob("*/plugin.json"))]:
        data = json.loads(path.read_text(encoding="utf-8"))
        for name, setting in (data if path.name == "settings.json" else data.get("settings", {})).items():
            if isinstance(setting, dict) and setting.get("regex"):
                found[f"{path.relative_to(ROOT)}:{name}"] = setting
    return found


# Types whose translation depends on the type: the server canonicalizes the value first, or compiles with DOTALL.
TYPED = ("duration", "file", "number", "size")


def _type(setting: dict) -> str:
    return setting.get("type", "") if setting.get("type") in TYPED else ""


def _pattern(regex: str, setting_type: str = "") -> str:
    return v_safe_pattern(regex, setting_type) if setting_type else v_safe_pattern(regex)


def _server_accepts(regex: str, setting_type: str, value: str) -> bool:
    """What `check_variables` and the Configurator answer for this value."""
    if setting_type == "number":
        value = trim_scalar_value(setting_type, value)
    elif setting_type in ("size", "duration"):
        value = trim_scalar_value(setting_type, value)
        if value:
            value = normalize_unit(setting_type, value)
            if value is None:
                return False
    return re.search(regex, value, re.DOTALL if setting_type == "file" else 0) is not None


SHIPPED = _shipped_settings()
SHIPPED_REGEXES = sorted({setting["regex"] for setting in SHIPPED.values()})

# Shipped regexes that get no `pattern`, with the reason. Empty today: every one can be respelled.
WITHOUT_PATTERN: dict[str, str] = {}

# Branches no shipped regex reaches today; both twins must still agree on them.
SYNTHETIC = [
    r"(?P<n>a)\1",
    r"a{,3}",
    r"a{2,}",
    r"a{}",
    r"{a}",
    r"a*+",
    r"(?i)abc",
    r"(?>a)",
    r"(?#c)a",
    r"[\w-a]",
    r"[\w-]",
    r"[]a]",
    r"[^]a]",
    r"[a-c-e]",
    r"[--/]",
    r"[\b-x]",
    r"[\x41-\x5a]",
    r"\é",
    "a\U0001f600",
    r"\Z",
    r"[\B]",
    r"a\/b\-c\"d\#",
    r"[&&!!##]",
    r"[\n\t ]+",
    r"(?<=a)b(?<!c)",
    r"[a",
    "",
]

# Shapes an external or PRO plugin can ship, each with the setting type it is declared with.
PLUGIN_REGEXES = [
    (r"\d+", ""),
    (r"^ab", ""),
    (r"ab$", ""),
    (r"a|^b$", ""),
    (r"^a|b", ""),
    (r"\bfoo\b", ""),
    (r"^\Bx", ""),
    (r"^\w+$", ""),
    (r"^\W+$", ""),
    (r"^[^\w]+$", ""),
    (r"^[^\W\D]+$", ""),
    (r"^[\S\d]+$", ""),
    (r"^\S+\s\S+$", ""),
    (r"^\D+$", ""),
    (r"^a.c$", ""),
    (r"^a.c$", "file"),
    (r"^[a-z]+$", "file"),
    (r"\b(on|off)\b", ""),
    (r"^\d{1,3}$", "number"),
    (r"^(?:\d+)?$", "number"),
    (r"^x\$y$", ""),
]
PLUGIN_SAMPLES = [
    "",
    "1",
    "12",
    " 12 ",
    "a1b",
    "ab",
    "abz",
    "zab",
    "b",
    "zzbzz",
    "a",
    "az",
    "foo",
    "a foo b",
    "afoob",
    "xfoo",
    "ax",
    "x",
    "a b",
    "a\u00a0b",
    "a\x85b",
    "a\x1cb",
    "a\ufeffb",
    "a\u2028b",
    "a\u2028c",
    "a\rc",
    "abc",
    "abc\n",
    "a\nc",
    "\u00e9",
    "caf\u00e9",
    "\u00e9xample",
    "\u0661\u0660",
    "\u00bd",
    "\u00ab",
    "\U0001f600",
    "on",
    "turn off",
    "onoff",
    "x$y",
]

_BASE_SAMPLES = [
    "",
    " ",
    "a",
    "abc",
    "A1",
    "_",
    "-",
    "a-b",
    "a_b.c",
    "0",
    "1",
    "80",
    "443",
    "65535",
    "65536",
    "8080",
    "1.5",
    "yes",
    "no",
    "on",
    "off",
    "true",
    "10s",
    "5m",
    "1h",
    "30d",
    "100k",
    "10M",
    "2G",
    "/",
    "/path",
    "/a/b",
    "no-slash",
    "~ ^/api",
    "= /exact",
    "^~ /img",
    "~*",
    "=",
    "/a b",
    "/a;b",
    "/a{1}",
    "a{b}",
    "http://x",
    "https://example.org/qa",
    "https://h:8443/$x",
    "ftp://x",
    "https://",
    "grpc://h:50051",
    "127.0.0.1",
    "10.0.0.0/8",
    "::1",
    "fe80::1",
    "2001:db8::/32",
    "1.2.3.4 5.6.7.8",
    "1.1.1.1 1.1.1.1",
    "256.1.1.1",
    "www.example.com",
    "app1.example.com app2.example.com",
    ".example.com",
    "-bad.example",
    "X-Header value",
    "X-Header value; Y-Other v2",
    "Host",
    "Host X-Real-IP",
    "$var value",
    "$upstream_addr x",
    "GET|POST|HEAD",
    "|GET",
    "GET||POST",
    "TLSv1.2 TLSv1.3",
    "ECDHE-RSA-AES128-GCM-SHA256:ECDHE",
    "x25519:secp384r1",
    "\u00e9xample.com",
    "www.caf\u00e9.fr app.example.com",
    "/caf\u00e9",
    "X-H\u00e9ader value",
    "user@\u00e9xample.com",
    "\u0661\u0660",
    "a\u00a0b",
    "a\u2028b",
    "a\ufeffb",
    '"q"',
    "'q'",
    "#",
    "a#b",
    "\\",
    "a\\b",
    "|",
    "[",
    "]",
    "()",
    "(",
    "{",
    "}",
    ";",
    "&",
    "!",
    "%",
    "@",
    "`",
    "~",
    "^",
    "$",
    ".",
    "*",
    "+",
    "?",
    "a,b",
    "a:b",
    "a=b",
    "<a>",
    "a  b",
    " a",
    "a ",
    "abc123def",
    "/C=FR/O=Org/",
    "/CN=x/",
    "2026-09-25T10:00:00Z",
    "2026-13-01T00:00:00Z",
    "self",
    '(self "https://a.b")',
    "geolocation=(self)",
    "camera=()",
    " 5 ",
    "1h30m",
    "30m1h",
    "1 h 30 m",
    "1mo",
    "1 Month",
    "1 hours",
    "1.5h",
    "10 MB",
    "10kib",
    "10 xb",
]
_MUTANTS = [" ", "-", "{", "}", ";", "/", "\\", '"', "'", "#", "|", "[", "]", "(", ")", ".", "*", "?", "$", "&", "!", "%", "@", "a", "0", "_"]


def _samples(setting: dict) -> list[str]:
    samples, defaults = set(_BASE_SAMPLES), set()
    for value in (setting.get("default"), *setting.get("select", ())):
        if isinstance(value, str) and "\n" not in value:
            defaults.add(value)
            value = value[:12]
            samples.update((value[1:], value[:-1], f"{value} {value}"))
            middle = len(value) // 2
            for char in _MUTANTS:
                samples.update((value + char, char + value, value[:middle] + char + value[middle:]))
    # Near misses stay short: several shipped regexes backtrack exponentially on a long one
    # (CORS_EXPOSE_HEADERS takes minutes, in both engines, on a 30-character near miss).
    return sorted(defaults | {sample for sample in samples if len(sample) <= 24})


NODE_RUNNER = r"""
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const [modulePath, inputPath] = process.argv.slice(1);
const { vSafePattern } = await import(pathToFileURL(modulePath).href);
const { transform, check, literal } = JSON.parse(readFileSync(inputPath, "utf8"));
const compiles = (pattern, flags) => {
  try { new RegExp(pattern, flags); return true; } catch { return false; }
};
const out = { transformed: {}, invalid: [], matches: [], literal: {} };
for (const [regex, type] of transform) out.transformed[`${type}:${regex}`] = vSafePattern(regex, type);
for (const [pattern, samples] of check) {
  // By position: two regexes can translate to one pattern and still have their own samples.
  if (!compiles(`^(?:${pattern})$`, "v")) { out.invalid.push(pattern); out.matches.push(null); continue; }
  // The browser's own check is a full match, the page scripts search: both must say the same.
  const browser = new RegExp(`^(?:${pattern})$`, "v");
  const script = compiles(pattern, "v") ? new RegExp(pattern, "v") : browser;
  out.matches.push(samples.map((sample) => [browser.test(sample), script.test(sample)]));
}
for (const pattern of literal) out.literal[pattern] = compiles(`^(?:${pattern})$`, "v");
process.stdout.write(JSON.stringify(out));
"""

_TEMPLATE_PATTERN = re.compile(r'pattern="([^"]*)"')


def _template_patterns() -> dict[str, list[str]]:
    """Every `pattern="..."` in the UI templates, by `file:line`."""
    found: dict[str, list[str]] = {}
    for path in sorted(TEMPLATES.rglob("*.html")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for pattern in _TEMPLATE_PATTERN.findall(line):
                found.setdefault(pattern, []).append(f"{path.relative_to(ROOT)}:{number}")
    return found


TRANSFORMED = sorted({(setting["regex"], _type(setting)) for setting in SHIPPED.values()} | {(regex, "") for regex in SYNTHETIC} | set(PLUGIN_REGEXES))


@pytest.fixture(scope="module")
def node_results(tmp_path_factory):
    cases = {}  # (regex, type) -> (pattern, samples, where it comes from)
    for key, setting in SHIPPED.items():
        case = (setting["regex"], _type(setting))
        samples = sorted(set(cases.get(case, ("", [], ""))[1]) | set(_samples(setting)))
        cases[case] = (_pattern(*case), samples, key)
    for case in PLUGIN_REGEXES:
        cases[case] = (_pattern(*case), PLUGIN_SAMPLES, "plugin")
    check = [(pattern, samples) for pattern, samples, _ in cases.values() if pattern]
    literal = [pattern for pattern in _template_patterns() if "{{" not in pattern and "{%" not in pattern]
    payload = tmp_path_factory.mktemp("vflag") / "input.json"
    payload.write_text(json.dumps({"transform": TRANSFORMED, "check": check, "literal": literal}), encoding="utf-8")
    result = run(["node", "--input-type=module", "-e", NODE_RUNNER, str(SETTING_CONTROLS), str(payload)], capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout), cases


@requires_node
def test_the_python_and_js_twins_give_the_same_pattern(node_results):
    results, _ = node_results
    differ = {(regex, kind): (_pattern(regex, kind), results["transformed"][f"{kind}:{regex}"]) for regex, kind in TRANSFORMED}
    assert {case: pair for case, pair in differ.items() if pair[0] != pair[1]} == {}


@requires_node
def test_every_shipped_regex_gets_a_pattern_the_browser_compiles(node_results):
    results, cases = node_results
    assert results["invalid"] == []
    assert {case[0]: WITHOUT_PATTERN.get(case[0], "?") for case, (pattern, _, _) in cases.items() if not pattern} == WITHOUT_PATTERN


@requires_node
def test_the_browser_accepts_exactly_what_the_server_accepts(node_results):
    results, cases = node_results
    disagreements = []
    checked = [(case, value) for case, value in cases.items() if value[0]]
    assert len(checked) == len(results["matches"])
    for ((regex, kind), (_, samples, key)), matches in zip(checked, results["matches"]):
        for sample, (browser, script) in zip(samples, matches or []):
            if kind != "file" and ("\n" in sample or "\r" in sample):
                continue  # a text input drops line breaks
            # A browser does not check `pattern` on an empty value; the page scripts do.
            server = _server_accepts(regex, kind, sample)
            if (sample and browser != server) or script != server:
                disagreements.append((key, regex, sample, {"server": server, "browser": browser, "script": script}))
    assert disagreements[:20] == [], len(disagreements)


@requires_node
def test_every_literal_template_pattern_compiles_with_the_v_flag(node_results):
    results, _ = node_results
    locations = _template_patterns()
    refused = {pattern: locations[pattern] for pattern, ok in results["literal"].items() if not ok}
    assert {pattern: places for pattern, places in refused.items() if places} == {}


_MACRO_PATTERN = re.compile(r"(?<![\w-])pattern=(?![\"'])([^\n]*)")


def test_no_macro_call_passes_a_raw_setting_regex():
    raw = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for argument in _MACRO_PATTERN.findall(line):
                if ("regex" in argument or "_setting" in argument) and "v_safe_pattern" not in argument:
                    raw.append(f"{path.relative_to(ROOT)}:{number}")
    assert raw == []


def test_no_browser_check_where_the_server_accepts_more_than_the_regex(monkeypatch):
    monkeypatch.delenv("IGNORE_REGEX_CHECK", raising=False)
    # `@group` tokens are stripped before the server's check.
    assert [checks_bare_regex(key) for key in ("WHITELIST_IP", "www.example.com_REAL_IP_FROM", "SERVER_NAME")] == [False, False, True]
    monkeypatch.setenv("IGNORE_REGEX_CHECK", "yes")
    assert checks_bare_regex("SERVER_NAME") is False


def test_no_page_script_compiles_a_setting_pattern_without_the_v_flag():
    """A translated pattern means the same only under `v` (`\\p{L}` is the letter p without it)."""
    scripts = UI / "app" / "static" / "js"
    bare = []
    for name in ("pages/setup.js", "components/settings-widgets.js", "pages/template-settings-page.js"):
        for number, line in enumerate((scripts / name).read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"new RegExp\(pattern\b", line) and '"v"' not in line and "}v`" not in line:
                bare.append(f"{name}:{number}")
    assert bare == []


def test_no_template_or_script_emits_a_raw_setting_regex():
    raw = []
    for pattern, places in _template_patterns().items():
        if "regex" in pattern and "v_safe_pattern" not in pattern:
            raw.extend(places)
    for number, line in enumerate(SETTING_CONTROLS.read_text(encoding="utf-8").splitlines(), 1):
        if 'setAttribute("pattern"' in line and "regex" in line:
            raw.append(f"{SETTING_CONTROLS.relative_to(ROOT)}:{number}")
    assert raw == []


@pytest.mark.parametrize(
    "regex,pattern",
    [
        (r"^[A-Za-z0-9_-]+$", r"^[A-Za-z0-9_\-]+$"),
        (r"^$|^[^\"'\;{}#]+$", "^$|^[^\"'" + r"\;\{\}\#]+$"),
        (r"^/[^/]+/$", r"^/[^\/]+/$"),
        (r"a\-b\"c", '[\\s\\S]*a-b"c[\\s\\S]*'),
        (r"^ab|cd$", r"^ab[\s\S]*|[\s\S]*cd$"),
        (r"^a.$", r"^a[^\n]$"),
        (r"^*", ""),
        (r"(?=a)*", ""),
        (r"^(a)\123$", ""),
        (r"^a{,3}$", "^a{0,3}$"),
        (r"^a{}$", r"^a\{\}$"),
        (r"^(?P<n>a)$", "^(?<n>a)$"),
        (r"(?i)a", ""),
        (r"a*+", ""),
        (r"[\w-a]", ""),
        (r"[a", ""),
        (None, ""),
    ],
)
def test_v_safe_pattern_respells_literals_only(regex, pattern):
    assert v_safe_pattern(regex) == pattern
