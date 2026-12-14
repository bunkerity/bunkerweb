"""The installer's DNS prompt: several providers at once, a custom list, and no Google in any default."""

import json
import re
import subprocess

import pytest
from _installer_single import installer_text
from _t7_helpers import BASH, function, source

DEFAULT_RESOLVERS = "86.54.11.100 86.54.11.200 1.1.1.1 1.0.0.1"
# The validation the setting really gets, read from the file (rejects repeated entries and a leading space).
SETTINGS_REGEX = re.compile(json.loads(source("src/common/settings.json"))["DNS_RESOLVERS"]["regex"])
CHECKLIST_ITEMS = ("a", "Alpha", "b", "Beta", "c", "Gamma", "d", "Delta")


def _script(*functions: str, constants: bool = False, extra: str = "") -> str:
    """The real functions lifted from the joined installer, with the colour and print helpers they use stubbed."""
    text = installer_text()
    parts = ["YELLOW='' NC='' BLUE='' GREEN='' BOLD=''", 'print_error() { echo "ERROR: $*" >&2; }', "GUM_AVAILABLE=no WHIPTAIL_AVAILABLE=no"]
    if constants:
        parts += re.findall(r"^DNS_(?:\w+_IPS|DEFAULT_RESOLVERS)=.*$", text, re.M)
    parts += [function(text, name) for name in ("_tui_expand_newlines", "_tui_log_choice", "_tui_normalize_rc", *functions)]
    return "\n".join([*parts, extra])


def _run(script: str, stdin: str = "") -> subprocess.CompletedProcess:
    result = subprocess.run([BASH, "-c", script], input=stdin, capture_output=True, text=True, check=False, timeout=30, env={"PATH": "/usr/bin:/bin"})
    assert result.returncode == 0, result.stderr
    return result


def _checklist(stdin: str, defaults: str = "a c") -> subprocess.CompletedProcess:
    items = " ".join(f"'{item}'" for item in CHECKLIST_ITEMS)
    return _run(_script("tui_checklist", extra=f"tui_checklist Title Prompt '{defaults}' {items}"), stdin)


@pytest.mark.parametrize(
    ("answer", "chosen"),
    [
        ("\n", ["a", "c"]),  # empty answer keeps the preselected items
        ("2\n", ["b"]),
        ("1 4\n", ["a", "d"]),
        ("1,4\n", ["a", "d"]),
        ("4, 1 ,\n", ["a", "d"]),  # list order, whatever the order typed
        ("3 3 3\n", ["c"]),
    ],
)
def test_checklist_plain_read_answers(answer, chosen):
    result = _checklist(answer)
    assert result.stdout.splitlines() == chosen, result.stderr


def test_checklist_plain_read_shows_preselected_items():
    result = _checklist("\n")
    assert "1) [x] Alpha" in result.stderr
    assert "2) [ ] Beta" in result.stderr
    assert "3) [x] Gamma" in result.stderr


def test_checklist_plain_read_reasks_on_an_invalid_answer():
    result = _checklist("0\n9\nabc\n1 x\n2\n")
    assert result.stdout.splitlines() == ["b"]
    assert result.stderr.count("Invalid answer") == 4


def test_checklist_without_defaults_and_an_empty_answer_selects_nothing():
    assert _checklist("\n", defaults="").stdout == ""


def test_checklist_rejects_a_tag_without_description():
    script = _script("tui_checklist", extra="tui_checklist Title Prompt '' a Alpha b; echo \"rc=$?\"")
    assert "rc=2" in _run(script).stdout


def _dns(stdin: str = "", checklist_stub: str = "") -> subprocess.CompletedProcess:
    names = ("tui_checklist", "tui_input", "_ask_dns_resolvers")
    stubs = checklist_stub or 'tui_msgbox() { echo "msgbox: $2" >&2; }'
    script = _script(*names, constants=True, extra=f'{stubs}\nDNS_RESOLVERS_INPUT=""\n_ask_dns_resolvers\nprintf "RESULT=%s\\n" "$DNS_RESOLVERS_INPUT"')
    return _run(script, stdin)


def _result(process: subprocess.CompletedProcess) -> str:
    value = next(line for line in process.stdout.splitlines() if line.startswith("RESULT=")).removeprefix("RESULT=")
    assert SETTINGS_REGEX.fullmatch(value), f"{value!r} would be rejected by the DNS_RESOLVERS setting"
    return value


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ("\n", DEFAULT_RESOLVERS),  # DNS4EU + Cloudflare
        ("2\n", "9.9.9.9 149.112.112.112"),  # Quad9 only
        ("1 2 3 4\n", "86.54.11.100 86.54.11.200 9.9.9.9 149.112.112.112 1.1.1.1 1.0.0.1 8.8.8.8 8.8.4.4"),
        ("5,3\n10.0.0.1 10.0.0.2\n", "1.1.1.1 1.0.0.1 10.0.0.1 10.0.0.2"),  # Cloudflare, then the custom IPs
        ("5\n\n10.9.9.9\n", "10.9.9.9"),  # an empty custom answer asks again
        ("5\n   \n10.9.9.9\n", "10.9.9.9"),  # so does a whitespace-only one
        ("5\n  10.0.0.1   10.0.0.2  \n", "10.0.0.1 10.0.0.2"),  # leading, trailing and repeated blanks
        ("3,5\n1.1.1.1 9.9.9.9\n", "1.1.1.1 1.0.0.1 9.9.9.9"),  # a custom IP already in a provider keeps its first place
        ("1,5\n86.54.11.100\n", "86.54.11.100 86.54.11.200"),
        ("5\n10.0.0.1 10.0.0.1\n", "10.0.0.1"),  # a repeat inside the custom answer
        ("5\n*\n", "*"),  # never expanded as a glob
    ],
)
def test_dns_selection_builds_the_resolver_list(answers, expected):
    assert _result(_dns(answers)) == expected


def test_dns_default_has_no_google():
    result = _dns("\n")
    assert _result(result) == DEFAULT_RESOLVERS
    assert "8.8." not in _result(result)


def test_dns_quad9_item_says_it_does_not_serve_france():
    assert "does not serve users in France" in _dns("\n").stderr


def test_dns_nothing_ticked_asks_again(tmp_path):
    stub = f"CALLS={tmp_path}/calls\n" + """tui_msgbox() { echo "msgbox: $2" >&2; }
tui_checklist() {
    # Runs in a $(...) subshell, so the call count lives in a file.
    if [ ! -e "$CALLS" ]; then : > "$CALLS"; return 0; fi
    printf 'quad9\\ngoogle\\n'
}
"""
    result = _dns(checklist_stub=stub)
    assert "msgbox: Select at least one DNS provider." in result.stderr
    assert _result(result) == "9.9.9.9 149.112.112.112 8.8.8.8 8.8.4.4"


def test_dns_cancel_keeps_the_default_selection():
    result = _dns(checklist_stub="tui_checklist() { return 1; }\ntui_msgbox() { :; }")
    assert _result(result) == DEFAULT_RESOLVERS


def _cancelling_custom(tmp_path, first: str, then: str = "") -> subprocess.CompletedProcess:
    """A checklist that answers `first`, then `then`, and a custom input the operator cancels."""
    stub = f"""CALLS={tmp_path}/calls
tui_msgbox() {{ echo "msgbox: $2" >&2; }}
tui_input() {{ echo "input asked" >&2; return 1; }}
tui_checklist() {{
    echo call >> "$CALLS"
    if [ "$(wc -l < "$CALLS")" -eq 1 ]; then printf '{first}'; else printf '{then}'; fi
}}
"""
    return _dns(checklist_stub=stub)


def test_dns_custom_cancel_with_another_provider_drops_custom(tmp_path):
    result = _cancelling_custom(tmp_path, r"cloudflare\ncustom\n")
    assert _result(result) == "1.1.1.1 1.0.0.1"
    assert result.stderr.count("input asked") == 1
    assert "cannot be empty" not in result.stderr
    assert len((tmp_path / "calls").read_text().splitlines()) == 1


def test_dns_custom_cancel_as_the_only_tick_shows_the_checklist_again(tmp_path):
    result = _cancelling_custom(tmp_path, r"custom\n", r"quad9\n")
    assert _result(result) == "9.9.9.9 149.112.112.112"
    assert len((tmp_path / "calls").read_text().splitlines()) == 2
    assert "cannot be empty" not in result.stderr


@pytest.mark.parametrize(
    ("setup", "hint", "absent"),
    [
        ("GUM_AVAILABLE=yes\ngum() { printf '%s\\n' \"$@\" >&2; echo Alpha; }", "(x toggles, enter confirms)", "space toggles"),
        ("WHIPTAIL_AVAILABLE=yes\nwhiptail() { printf '%s\\n' \"$@\"; echo a >&2; }", "(space toggles, enter confirms)", "x toggles"),
    ],
    ids=["gum", "whiptail"],
)
def test_checklist_hint_names_the_toggle_key_of_the_tier(setup, hint, absent):
    items = " ".join(f"'{item}'" for item in CHECKLIST_ITEMS)
    result = _run(_script("tui_checklist", extra=f"{setup}\ntui_checklist Title Prompt 'a' {items}"))
    assert hint in result.stderr + result.stdout
    assert absent not in result.stderr + result.stdout


def test_dns_prompt_text_carries_no_key_hint():
    assert "toggles" not in function(installer_text(), "_ask_dns_resolvers")


def test_every_shipped_default_is_the_same_dns_list():
    # Literal values only: start.sh also holds `DNS_RESOLVERS=${DNS_RESOLVERS}`.
    pattern = re.compile(r'DNS_RESOLVERS\]?=\\?"?([0-9][0-9. ]*[0-9])')
    expected_counts = {
        "src/linux/scripts/postinstall.sh": 1,
        "src/linux/scripts/bunkerweb-scheduler.sh": 1,
        "src/linux/scripts/start.sh": 2,
        "misc/install-bunkerweb.sh": 1,
    }
    for path, count in expected_counts.items():
        assert pattern.findall(source(path)) == [DEFAULT_RESOLVERS] * count, path
