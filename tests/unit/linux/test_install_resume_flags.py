"""A resumed Linux install never drops the options of the resuming run silently.

The installer saves its settings after each phase and a rerun resumes from that file. Saved install settings
keep winning, but an option this run gave explicitly with another value is listed, and an unattended run stops
before any phase. Run-mode variables (how this run behaves) always keep the current run's value.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest
from _t7_helpers import BASH, ROOT

# BW_TEST_INSTALLER_DIR points the tests at another copy of misc/installer (the red run against an unfixed HEAD).
PARTS = Path(os.environ.get("BW_TEST_INSTALLER_DIR") or ROOT / "misc" / "installer")
SAVED_SECRET = "OldSecretValue-1"
GIVEN_SECRET = "NewSecretValue-2"

# One bash process per run: parse the options (the real parser, at source time), then either write the state
# file (`save`) or run the real resume logic (`load`). The state directory is moved into the test's tmp dir.
HARNESS = r"""
script=$1 state_dir=$2 mode=$3
shift 3
source "$script" "$@"
_BW_STATE_DIR=$state_dir
_BW_STATE_FILE=$state_dir/state
if [ -n "${TEST_WHIPTAIL:-}" ]; then
    WHIPTAIL_AVAILABLE=yes
    whiptail() { echo "WHIPTAIL $*" >&2; }
fi
tui_section() { echo "SECTION"; }
tui_menu() { echo "MENU" >&2; printf '%s' "${TEST_CHOICE:-resume}"; }
if [ "$mode" = save ]; then
    LAST_COMPLETED_PHASE=${TEST_PHASE:-nginx}
    _bw_state_save
    exit 0
fi
if [ -n "${TEST_XTRACE:-}" ]; then
    exec {_fd}>"$TEST_XTRACE"
    BASH_XTRACEFD=$_fd
    set -x
fi
_bw_state_load_and_prompt
case $- in *x*) _after=yes ;; *) _after=no ;; esac
set +x
echo "XTRACE_AFTER=$_after"
echo "RESUMING=$_BW_RESUMING"
echo "START_OVER=$_BW_START_OVER"
for _n in $TEST_PRINT; do echo "$_n=${!_n}"; done
"""


@pytest.fixture(scope="module")
def script(tmp_path_factory):
    path = tmp_path_factory.mktemp("resume-flags") / "installer.sh"
    joined = path.with_name("joined.sh")
    subprocess.run(["sh", str(PARTS / "build.sh"), str(joined)], check=True, timeout=60)
    path.write_text(joined.read_text(encoding="utf-8").removesuffix('main "$@"\n'), encoding="utf-8")
    return path


def _run(script, state_dir, mode, *args, env=None):
    result = subprocess.run(
        [BASH, "-c", HARNESS, "_", str(script), str(state_dir), mode, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        input="\n",  # the plain-mode tui_msgbox waits for Enter
        env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", **(env or {})},
    )
    return result


def _resume(script, tmp_path, first, second, *, print_vars="", choice="resume", env=None):
    """First run saves its state, second run resumes it. Returns (second run, state file)."""
    state_dir = tmp_path / "state.d"
    saved = _run(script, state_dir, "save", *first)
    assert saved.returncode == 0, saved.stderr
    assert (state_dir / "state").is_file()
    got = _run(script, state_dir, "load", *second, env={"TEST_PRINT": print_vars, "TEST_CHOICE": choice, **(env or {})})
    return got, state_dir / "state"


def _words(text, pattern):
    match = re.search(pattern, text, re.M | re.S)
    assert match, f"{pattern} no longer matches -- re-read 05-globals.sh before trusting this test"
    return set(match.group(1).split())


def _fields(result):
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if re.match(r"^[A-Z_]+=", line))


def test_unattended_rerun_with_a_changed_option_stops_before_any_phase(script, tmp_path):
    got, state = _resume(script, tmp_path, ["--yes", "--server-ip", "10.0.0.1"], ["--yes", "--server-ip", "10.0.0.2"])
    assert got.returncode == 1, got.stdout + got.stderr
    assert "--server-ip" in got.stderr and "10.0.0.1" in got.stderr and "10.0.0.2" in got.stderr
    assert "--restart-install" in got.stderr
    assert "RESUMING" not in got.stdout  # never reached the point where the phases would run
    assert state.is_file(), "the saved state must survive"


def test_same_options_resume_as_before_without_any_conflict_output(script, tmp_path):
    got, _ = _resume(
        script, tmp_path, ["--yes", "--server-ip", "10.0.0.1", "--manager-ip", "10.0.0.9"], ["--yes", "--server-ip", "10.0.0.1", "--manager-ip", "10.0.0.9"]
    )
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["RESUMING"] == "yes"
    assert "differ" not in got.stdout + got.stderr
    assert "--server-ip" not in got.stdout + got.stderr


def test_a_rerun_without_the_option_resumes_with_the_saved_value(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--yes", "--db-name", "custom_db"], ["--yes"], print_vars="DB_NAME_INPUT")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["DB_NAME_INPUT"] == "custom_db"


def test_an_explicit_option_equal_to_the_script_default_is_still_detected(script, tmp_path):
    # `bw_db` is the script default of --db-name: only the fact that the flag was given counts.
    got, _ = _resume(script, tmp_path, ["--yes", "--db-name", "custom_db"], ["--yes", "--db-name", "bw_db"])
    assert got.returncode == 1, got.stdout + got.stderr
    assert "--db-name" in got.stderr and "custom_db" in got.stderr and "bw_db" in got.stderr


def test_an_option_the_first_run_never_set_conflicts_with_the_empty_saved_value(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--yes"], ["--yes", "--manager-ip", "10.0.0.2"])
    assert got.returncode == 1, got.stdout + got.stderr
    assert "--manager-ip" in got.stderr and "(empty)" in got.stderr and "10.0.0.2" in got.stderr


@pytest.mark.parametrize("how", ["flag", "env"])
def test_a_differing_secret_is_named_but_never_printed(script, tmp_path, how):
    state_dir = tmp_path / "state.d"
    first = ["--yes"] + (["--db-password", SAVED_SECRET] if how == "flag" else [])
    second = ["--yes"] + (["--db-password", GIVEN_SECRET] if how == "flag" else [])
    env_first = {} if how == "flag" else {"BW_DB_PASSWORD": SAVED_SECRET}
    env_second = {} if how == "flag" else {"BW_DB_PASSWORD": GIVEN_SECRET}
    assert _run(script, state_dir, "save", *first, env=env_first).returncode == 0
    got = _run(script, state_dir, "load", *second, env=env_second)
    name = "--db-password" if how == "flag" else "BW_DB_PASSWORD"
    assert got.returncode == 1, got.stdout + got.stderr
    assert f"{name} (value hidden)" in got.stderr
    for text in (got.stdout, got.stderr):
        assert SAVED_SECRET not in text and GIVEN_SECRET not in text
        assert SAVED_SECRET[:6] not in text and GIVEN_SECRET[:6] not in text


def test_a_secret_unchanged_between_runs_is_no_conflict(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--yes", "--redis-password", SAVED_SECRET], ["--yes", "--redis-password", SAVED_SECRET])
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["RESUMING"] == "yes"


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        # Rerun interactively after an unattended run: this run prompts, so INTERACTIVE_MODE stays yes.
        (["--yes", "--force"], [], {"INTERACTIVE_MODE": "yes", "FORCE_INSTALL": "no", "FORCE_TYPE_CHANGE": "no"}),
        # Rerun unattended after an interactive run: never take the saved "yes" back.
        ([], ["--yes", "--force-type-change"], {"INTERACTIVE_MODE": "no", "FORCE_INSTALL": "no", "FORCE_TYPE_CHANGE": "yes"}),
    ],
)
def test_run_mode_variables_keep_the_current_runs_value(script, tmp_path, first, second, expected):
    got, _ = _resume(script, tmp_path, first, second, print_vars="INTERACTIVE_MODE FORCE_INSTALL FORCE_TYPE_CHANGE")
    assert got.returncode == 0, got.stdout + got.stderr
    fields = _fields(got)
    assert fields["RESUMING"] == "yes"
    assert {key: fields[key] for key in expected} == expected


def test_run_mode_difference_alone_is_no_conflict(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--yes", "--no-auto-backup"], ["--yes", "--backup-dir", "/var/tmp/other"], print_vars="AUTO_BACKUP BACKUP_DIRECTORY")
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["AUTO_BACKUP"] == "yes" and _fields(got)["BACKUP_DIRECTORY"] == "/var/tmp/other"


def test_interactive_resume_lists_the_conflicts_before_the_menu(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--manager-ip", "10.0.0.1", "--db-password", SAVED_SECRET], ["--manager-ip", "10.0.0.2", "--db-password", GIVEN_SECRET])
    out = got.stderr + got.stdout
    assert got.returncode == 0, out
    assert "--manager-ip" in got.stderr and "10.0.0.1" in got.stderr and "10.0.0.2" in got.stderr
    assert "--db-password (value hidden)" in got.stderr
    assert SAVED_SECRET not in out and GIVEN_SECRET not in out
    assert "Resume keeps the saved values" in got.stderr and "Start over uses" in got.stderr
    assert got.stderr.index("--manager-ip") < got.stderr.index("MENU")
    # Resume keeps the saved values, as before.
    assert _fields(got)["RESUMING"] == "yes"


def test_interactive_start_over_uses_the_new_values(script, tmp_path):
    got, state = _resume(script, tmp_path, ["--manager-ip", "10.0.0.1"], ["--manager-ip", "10.0.0.2"], print_vars="MANAGER_IP_INPUT", choice="fresh")
    assert got.returncode == 0, got.stdout + got.stderr
    fields = _fields(got)
    assert fields["START_OVER"] == "yes" and fields["RESUMING"] == "no" and fields["MANAGER_IP_INPUT"] == "10.0.0.2"
    assert not state.exists()


def test_interactive_resume_without_conflict_prints_no_listing(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--manager-ip", "10.0.0.1"], ["--manager-ip", "10.0.0.1"])
    assert got.returncode == 0, got.stdout + got.stderr
    assert "differ" not in got.stdout + got.stderr


def test_restart_install_skips_the_conflict_check(script, tmp_path):
    got, state = _resume(
        script, tmp_path, ["--yes", "--server-ip", "10.0.0.1"], ["--yes", "--restart-install", "--server-ip", "10.0.0.2"], print_vars="SERVER_IP_INPUT"
    )
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["START_OVER"] == "yes" and _fields(got)["SERVER_IP_INPUT"] == "10.0.0.2"
    assert not state.exists()


def test_an_empty_install_type_equals_full(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--yes"], ["--yes", "--full"])
    assert got.returncode == 0, got.stdout + got.stderr
    (tmp_path / "again").mkdir()
    other, _ = _resume(script, tmp_path / "again", ["--yes"], ["--yes", "--ui-only"])
    assert other.returncode == 1 and "--ui-only" in other.stderr


# Every parser option that sets a saved variable must record it, with the name the operator typed.
GIVEN = [
    (["--version", "1.6.0"], "BUNKERWEB_VERSION"),
    (["--no-wizard"], "ENABLE_WIZARD"),
    (["--manager"], "INSTALL_TYPE"),
    (["--no-crowdsec"], "CROWDSEC_INSTALL"),
    (["--redis-host", "r"], "REDIS_HOST_INPUT"),
    (["--redis-no-password"], "REDIS_AUTOPASS"),
    (["--db-no-ssl"], "DB_SSL_INPUT"),
    (["--db-name", "bw_db"], "DB_NAME_INPUT"),
    (["--db-user", "bunkerweb"], "DB_USER_INPUT"),
    (["--no-ui-admin"], "UI_ADMIN_CREATE"),
    (["--ui-direct"], "UI_REVERSE_PROXY_INPUT"),
    (["--api-listen-port", "8888"], "API_LISTEN_PORT_INPUT"),
    (["--manager", "--instances", "10.0.0.1"], "BUNKERWEB_INSTANCES_INPUT"),
    (["--server-ip", "10.0.0.1"], "SERVER_IP_INPUT"),
    (["--dns-resolvers", "1.1.1.1"], "DNS_RESOLVERS_INPUT"),
    (["--api-https"], "API_LISTEN_HTTPS_INPUT"),
    (["--no-api"], "SERVICE_API"),
    (["--no-epel"], "INSTALL_EPEL"),
]


@pytest.mark.parametrize(("args", "var"), GIVEN)
def test_the_parser_records_the_option_it_was_given(script, args, var):
    probe = 'source "$1" --yes "${@:2}"; for _i in "${!_BW_EXPLICIT_VARS[@]}"; do echo "${_BW_EXPLICIT_FLAGS[$_i]}=${_BW_EXPLICIT_VARS[$_i]}"; done'
    got = subprocess.run([BASH, "-c", probe, "_", str(script), *args], capture_output=True, text=True, check=False, timeout=60, env={"PATH": "/usr/bin:/bin"})
    assert got.returncode == 0, got.stdout + got.stderr
    flag = next(arg for arg in args if arg.startswith("--") and not (arg == "--manager" and len(args) > 1))
    assert f"{flag}={var}" in got.stdout.splitlines()


def test_nothing_given_records_nothing(script):
    probe = 'source "$1" --yes; declare -p _BW_EXPLICIT_VARS >/dev/null && echo "n=${#_BW_EXPLICIT_VARS[@]}"'
    got = subprocess.run([BASH, "-c", probe, "_", str(script)], capture_output=True, text=True, check=False, timeout=60, env={"PATH": "/usr/bin:/bin"})
    assert "n=0" in got.stdout, got.stdout + got.stderr


def _records(script, *args):
    probe = 'source "$1" --yes "${@:2}"; for _i in "${!_BW_EXPLICIT_VARS[@]}"; do echo "${_BW_EXPLICIT_FLAGS[$_i]}=${_BW_EXPLICIT_VARS[$_i]}"; done'
    got = subprocess.run([BASH, "-c", probe, "_", str(script), *args], capture_output=True, text=True, check=False, timeout=60, env={"PATH": "/usr/bin:/bin"})
    assert got.returncode == 0, got.stdout + got.stderr
    return got.stdout.splitlines()


# Non-interactive external-database runs need an engine and a password.
EXTERNAL_DB = ["--db-engine", "mariadb", "--db-password", "ExternalDbPass1"]

# An option that always sets another saved setting records it too, and a conflict on it says what the option means.
IMPLIED = [
    (["--yes", "--redis"], ["--yes", "--redis-host", "r.example"], "--redis-host: implies an external Redis, saved install has a local Redis"),
    (["--yes", "--redis"], ["--yes", "--redis-ssl"], "--redis-ssl: implies an external Redis, saved install has a local Redis"),
    (["--yes", "--redis"], ["--yes", "--redis-password", "RedisPass-123"], "--redis-password: implies an external Redis, saved install has a local Redis"),
    (["--yes"], ["--yes", "--crowdsec-appsec"], "--crowdsec-appsec: implies CrowdSec, saved install has no CrowdSec"),
    (
        ["--yes", "--database", "mariadb"],
        ["--yes", "--db-host", "db.example", *EXTERNAL_DB],
        "--db-host: implies an external database, saved install has a local MariaDB",
    ),
    (
        ["--yes", "--no-ui-admin"],
        ["--yes", "--ui-admin-user", "bob"],
        "--ui-admin-user: implies a web UI admin account, saved install has no web UI admin account",
    ),
]


@pytest.mark.parametrize(("first", "second", "line"), IMPLIED)
def test_a_conflict_on_an_implied_setting_names_what_the_option_means(script, tmp_path, first, second, line):
    got, _ = _resume(script, tmp_path, first, second)
    assert got.returncode == 1, got.stdout + got.stderr
    assert line in got.stderr


@pytest.mark.parametrize(
    "args",
    [
        ["--yes", "--redis-host", "r.example"],
        ["--yes", "--crowdsec-appsec"],
        ["--yes", "--db-host", "db.example", *EXTERNAL_DB],
        ["--yes", "--ui-admin-user", "bob"],
    ],
)
def test_the_same_implying_option_twice_is_no_conflict(script, tmp_path, args):
    got, _ = _resume(script, tmp_path, args, args)
    assert got.returncode == 0, got.stdout + got.stderr
    assert "differ" not in got.stdout + got.stderr


def test_the_db_default_is_recorded_only_when_it_fires(script):
    # --db-host fills DB_INSTALL only while it is still empty: it counts as given then, never after --database.
    assert "--db-host=DB_INSTALL" in _records(script, "--db-host", "h", *EXTERNAL_DB)
    lines = _records(script, "--database", "external", "--db-host", "h", *EXTERNAL_DB)
    assert "--db-host=DB_INSTALL" not in lines and "--database=DB_INSTALL" in lines


@pytest.mark.parametrize(("saved", "given"), [("10.0.0.1\n", "10.0.0.1"), ("10.0.0.1", "10.0.0.1\n"), ("10.0.0.1\n\n", "10.0.0.1\n")])
def test_a_trailing_newline_is_a_difference(script, tmp_path, saved, given):
    got, _ = _resume(script, tmp_path, ["--yes", "--manager-ip", saved], ["--yes", "--manager-ip", given])
    assert got.returncode == 1, got.stdout + got.stderr
    assert "--manager-ip" in got.stderr and "%0A" in got.stderr


# A value with a real newline, a literal \n, a literal \e[2K, bare backslashes, a percent sign, ESC and CR.
HOSTILE = "a\nb\\n\\e[2K\\z%41\x1b[2Kq\rr"
HOSTILE_SHOWN = "a%0Ab%5Cn%5Ce[2K%5Cz%2541%1B[2Kq%0Dr"


def _manager_ip_lines(text):
    return [line for line in text.splitlines() if "--manager-ip" in line]


@pytest.mark.parametrize("side", ["given", "saved"])
def test_values_are_shown_escaped_on_one_line(script, tmp_path, side):
    first, second = ("x", HOSTILE) if side == "given" else (HOSTILE, "x")
    got, _ = _resume(script, tmp_path, ["--yes", "--manager-ip", first], ["--yes", "--manager-ip", second])
    assert got.returncode == 1, got.stdout + got.stderr
    lines = _manager_ip_lines(got.stderr)
    assert len(lines) == 1, got.stderr
    assert HOSTILE_SHOWN in lines[0]
    assert "\x1b" not in got.stderr and "\r" not in got.stderr


@pytest.mark.parametrize("side", ["given", "saved"])
def test_non_ascii_values_are_shown_escaped_on_one_line(script, tmp_path, side):
    value = "a\u0085b\u2028cé"
    shown = "a%C2%85b%E2%80%A8c%C3%A9"
    saved, given = ("x", value) if side == "given" else (value, "x")
    saved_shown, given_shown = ("x", shown) if side == "given" else (shown, "x")
    got, _ = _resume(script, tmp_path, ["--yes", "--manager-ip", saved], ["--yes", "--manager-ip", given])
    assert got.returncode == 1, got.stdout + got.stderr
    lines = _manager_ip_lines(got.stderr)
    assert len(lines) == 1, got.stderr
    assert lines[0].endswith(f"--manager-ip: saved '{saved_shown}', given now '{given_shown}'")


def test_interactive_listing_shows_escaped_values_in_plain_and_whiptail_mode(script, tmp_path):
    for mode, env in (("plain", {}), ("whiptail", {"TEST_WHIPTAIL": "1"})):
        (tmp_path / mode).mkdir()
        got, _ = _resume(script, tmp_path / mode, ["--manager-ip", "x"], ["--manager-ip", HOSTILE], env=env)
        assert got.returncode == 0, got.stdout + got.stderr
        lines = _manager_ip_lines(got.stderr)
        assert len(lines) == 1 and HOSTILE_SHOWN in lines[0], (mode, got.stderr)
        assert "\x1b" not in got.stderr and "\r" not in got.stderr


def test_whiptail_mode_shows_the_list_in_a_msgbox_before_the_menu(script, tmp_path):
    got, _ = _resume(script, tmp_path, ["--manager-ip", "10.0.0.1"], ["--manager-ip", "10.0.0.2"], env={"TEST_WHIPTAIL": "1"})
    assert got.returncode == 0, got.stdout + got.stderr
    err = got.stderr
    assert "--msgbox" in err and "--manager-ip: saved '10.0.0.1', given now '10.0.0.2'" in err
    assert "Resume keeps the saved values" in err
    assert err.index("--msgbox") < err.index("MENU")
    assert _fields(got)["RESUMING"] == "yes"


# The saved passwords are in the state file: bash -x must not print them while it loads.
MARK_DB = "SyntheticDbMarker7"
MARK_UI = "SyntheticUiMarker7!"


def _traced(script, tmp_path, first, second):
    state_dir, trace = tmp_path / "state.d", tmp_path / "trace.txt"
    assert _run(script, state_dir, "save", *first).returncode == 0
    got = _run(script, state_dir, "load", *second, env={"TEST_XTRACE": str(trace), "TEST_PRINT": ""})
    text = trace.read_text(encoding="utf-8", errors="replace")
    assert "_bw_state_load_and_prompt" in text, "the trace is empty: xtrace never ran"
    return got, text


def test_xtrace_hides_saved_secrets_on_a_conflicting_rerun(script, tmp_path):
    first = ["--yes", "--db-password", MARK_DB, "--ui-admin-password", MARK_UI, "--server-ip", "10.0.0.1"]
    got, trace = _traced(script, tmp_path, first, ["--yes", "--db-password", MARK_DB + "x", "--server-ip", "10.0.0.2"])
    assert got.returncode == 1, got.stdout + got.stderr
    assert MARK_DB not in trace and MARK_UI not in trace


def test_xtrace_hides_saved_secrets_while_a_resume_loads_the_state(script, tmp_path):
    first = ["--yes", "--db-password", MARK_DB, "--ui-admin-password", MARK_UI]
    got, trace = _traced(script, tmp_path, first, ["--yes"])
    assert got.returncode == 0, got.stdout + got.stderr
    assert _fields(got)["RESUMING"] == "yes"
    assert MARK_DB not in trace and MARK_UI not in trace
    assert _fields(got)["XTRACE_AFTER"] == "yes", "xtrace must be back on after the restore"


# Assignments an option makes to a saved variable without recording it, with the reason.
EXEMPT = {
    "-y|": {"ENABLE_WIZARD": "unattended default that only fills an unset value; the saved choice may have been made interactively"},
    "-q|": {"ENABLE_WIZARD": "same default as --yes"},
}


def test_every_parser_assignment_of_a_saved_variable_is_recorded_exempt_or_run_mode():
    """A new option that sets a saved variable but forgets `_bw_explicit`/`_bw_implied` would resume silently: fail the build instead."""
    globals_text = (PARTS / "05-globals.sh").read_text(encoding="utf-8")
    state_vars = _words(globals_text, r"^_BW_STATE_VARS=\((.*?)^\)")
    run_mode = _words(globals_text, r"^_BW_STATE_RUNMODE_VARS=\((.*?)\)")
    assert run_mode <= state_vars
    parser = (PARTS / "75-arguments.sh").read_text(encoding="utf-8")
    first, last = parser.index("while [[ $# -gt 0 ]]; do"), parser.index("# Secrets may also arrive via environment")
    loop = parser[first:last]
    branches = re.split(r"^        (?=-[^\s]*\)\n)", loop, flags=re.M)[1:]
    assert len(branches) > 40
    missing, stale = [], []
    for branch in branches:
        label = branch.splitlines()[0]
        # A variable assigned on its own line, or after a one-line `case` arm.
        assigned = set(re.findall(r"(?:^\s+|\)\s+)([A-Z][A-Z0-9_]*)=", branch, re.M)) & state_vars
        recorded = {name for names in re.findall(r'_bw_(?:explicit|implied) "\$1" ([A-Z0-9_ ]+)', branch) for name in names.split()}
        exempt = next((names for prefix, names in EXEMPT.items() if label.startswith(prefix)), {})
        stale.extend(f"{label} exempts {name} but never assigns it" for name in exempt if name not in assigned)
        missing.extend(f"{label} sets {name}" for name in sorted(assigned - run_mode - recorded - set(exempt)))
        assert not (recorded & run_mode), f"{label} records a run-mode variable"
        assert recorded <= state_vars, f"{label} records {recorded - state_vars}"
    assert not stale, stale
    assert not missing, missing
