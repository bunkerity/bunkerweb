"""The Docker easy install must write a TOTP_ENCRYPTION_KEYS value the web UI keeps (BW-2915).

``src/ui/utils/gunicorn.conf.py`` keeps a key only when it is exactly 43 characters long and drops the
rest. The installer wrote ``generate_secret 64``, which ``tr`` trims to 57-64 characters, so the UI threw
the key away at every start, generated random ones, and two-factor broke each time ``bw-ui`` was
recreated. Two things are pinned:

* ``generate_secret N`` returns exactly N characters, all in ``[A-Za-z0-9]`` (the ``.env`` writer refuses
  ``$``, a quote and a backslash), even when ``openssl`` hands back a lot of base64 ``+``, ``/`` and ``=``;
* a re-run replaces a loaded key the UI would drop and says so once, and keeps any value in which the UI
  accepts at least one key.

The shell comes from the joined installer and runs with stubbed ``print_warning``: no Docker, no host
mutation.
"""

import re

import pytest
from _t7_helpers import bash, function, installer_text

KEY_LENGTH = 43  # VALID_TOTP_ENCRYPTION_KEY_LENGTH in src/ui/utils/gunicorn.conf.py
GOOD = "A" * KEY_LENGTH
GOOD_2 = "b1" * 21 + "C"  # 43 characters too

# A base64 stream with 34 of 64 characters outside [A-Za-z0-9]: ``tr`` leaves 30 of them.
_NOISY_OPENSSL = 'openssl() { printf "%s" "+/+/+/+/+/+/+/+/+/+/+/+/+/+/+/+/+/abcdefghijklmnopqrstuvwxyz0123"; }'


def _secrets(script: str):
    text = installer_text()
    return bash(f"""
        set -u
        print_warning() {{ printf 'WARN: %s\\n' "$*"; }}
        {function(text, "generate_secret")}
        {script}
        """)


def _ensure(loaded: str):
    """Run the key step the way ask_docker_preferences does, with `loaded` read from an existing .env."""
    text = installer_text()
    return bash(f"""
        set -u
        print_warning() {{ printf 'WARN: %s\\n' "$*"; }}
        {function(text, "generate_secret")}
        {function(text, "_docker_totp_keys_usable") if "_docker_totp_keys_usable()" in text else ""}
        {function(text, "_docker_ensure_totp_key")}
        DOCKER_TOTP_KEY_GENERATED='{loaded}'
        _docker_ensure_totp_key
        printf 'KEY=%s\\n' "$DOCKER_TOTP_KEY_GENERATED"
        """)


def _result(out):
    assert out.returncode == 0, out.stderr
    key = next(line for line in out.stdout.splitlines() if line.startswith("KEY=")).removeprefix("KEY=")
    warnings = [line for line in out.stdout.splitlines() if line.startswith("WARN: ")]
    return key, warnings


# --------------------------------------------------------------------------- generate_secret


def test_generate_secret_43_is_exactly_43_in_1000_draws():
    out = _secrets("for i in $(seq 1000); do generate_secret 43; echo; done")
    assert out.returncode == 0, out.stderr
    draws = out.stdout.splitlines()
    assert len(draws) == 1000
    assert all(re.fullmatch(r"[A-Za-z0-9]{43}", draw) for draw in draws), {len(d) for d in draws}


@pytest.mark.parametrize("length", (43, 64))
def test_generate_secret_is_never_short_when_openssl_output_is_noisy(length):
    """openssl base64 is not all alnum: the old `tr | head -c` returned whatever survived."""
    out = _secrets(f"{_NOISY_OPENSSL}\ngenerate_secret {length}")
    assert out.returncode == 0, out.stderr
    assert re.fullmatch(rf"[A-Za-z0-9]{{{length}}}", out.stdout), out.stdout


def test_generate_secret_43_is_exactly_43_without_openssl():
    out = _secrets("openssl() { return 1; }\nfor i in $(seq 200); do generate_secret 43; echo; done")
    assert out.returncode == 0, out.stderr
    assert all(re.fullmatch(r"[A-Za-z0-9]{43}", draw) for draw in out.stdout.splitlines())


# --------------------------------------------------------------------------- fresh install


def test_a_fresh_install_writes_a_key_the_ui_accepts():
    key, warnings = _result(_ensure(""))
    assert re.fullmatch(r"[A-Za-z0-9]{43}", key), key
    assert warnings == [], "nothing was replaced, so nothing to announce"


# --------------------------------------------------------------------------- re-run on an existing .env


@pytest.mark.parametrize(
    "loaded",
    (
        GOOD,  # what a fixed install writes
        f"{GOOD} {GOOD_2}",  # several space-separated keys
        f"short {GOOD} {'x' * 64}",  # one usable key among rejects: the UI drops only the others
    ),
)
def test_a_value_the_ui_accepts_is_kept_untouched(loaded):
    key, warnings = _result(_ensure(loaded))
    assert key == loaded
    assert warnings == []


@pytest.mark.parametrize(
    "loaded",
    (
        "x" * 64,  # what 1.6.18 wrote
        "x" * 57,
        "x" * 42,
        "x" * 44,
        "changeme",
        f"{'x' * 42} {'y' * 44}",  # several keys, none usable
        "1" * 43,  # a JSON integer: certain reject
        "-1.5e3",
        f"{'x' * 42}\t{'y' * 44}",  # ASCII whitespace splits in Python and in bash alike
    ),
)
def test_a_value_the_ui_would_drop_is_replaced_and_announced_once(loaded):
    key, warnings = _result(_ensure(loaded))
    assert re.fullmatch(r"[A-Za-z0-9]{43}", key), key
    assert key != loaded
    assert len(warnings) == 1, warnings
    notice = warnings[0].lower()
    assert "not usable" in notice and "web ui" in notice
    assert "two-factor" in notice and "recovery code" in notice and "enrol" in notice


# Uncertain: the UI may keep a key in these, so the installer keeps the value and says nothing.
_UNCERTAIN = (
    "[" + "a" * 42,  # not valid JSON (no closing bracket): the UI splits it on whitespace and keeps a 43-character token
    "{" + "a" * 42,
    "[1,2]",  # valid JSON without a string today, but a value starting with [ or { is never replaced
    "{}",
    GOOD + "\u00a0" + "short",  # Python str.split() splits on U+00A0, bash read does not
    "x" * 20 + "\u00a0" + GOOD,
    "x" * 64 + "\u00e9",  # any non-ASCII byte
    "x" * 10 + "\x1f" + "y" * 5,  # a control character Python splits on
)


@pytest.mark.parametrize("loaded", _UNCERTAIN)
def test_a_value_the_ui_may_keep_is_kept_without_a_notice(loaded):
    key, warnings = _result(_ensure(loaded))
    assert key == loaded
    assert warnings == []


@pytest.mark.parametrize("loaded", _UNCERTAIN)
def test_a_same_version_rerun_keeps_a_value_the_ui_may_keep(loaded):
    result = _rerun(loaded)
    assert not result["returned"] and result["rc"] == "0" and result["reconf"] == "no"
    assert result["key"] == loaded and result["warnings"] == []


def test_the_notice_comes_once_per_run():
    text = installer_text()
    out = bash(f"""
        set -u
        print_warning() {{ printf 'WARN: %s\\n' "$*"; }}
        {function(text, "generate_secret")}
        {function(text, "_docker_totp_keys_usable") if "_docker_totp_keys_usable()" in text else ""}
        {function(text, "_docker_ensure_totp_key")}
        DOCKER_TOTP_KEY_GENERATED='{"x" * 64}'
        _docker_ensure_totp_key
        _docker_ensure_totp_key
        printf 'KEY=%s\\n' "$DOCKER_TOTP_KEY_GENERATED"
        """)
    key, warnings = _result(out)
    assert len(key) == KEY_LENGTH
    assert len(warnings) == 1, warnings


def test_the_key_step_runs_for_the_types_that_have_a_web_ui():
    """The step is only worth anything if ask_docker_preferences still calls it for full, manager and ui."""
    text = function(installer_text(), "ask_docker_preferences")
    assert re.search(r"^\s*full\|manager\|ui\)\n\s*_docker_ensure_totp_key\n", text, re.M)


# --------------------------------------------------------------------------- what the UI does with a loaded value (finding 2)


def _maybe(text: str, name: str) -> str:
    """The function if the installer has it, else nothing, so a missing helper fails the assertion and not the lookup."""
    return function(text, name) if f"{name}()" in text else ""


def _usable(value: str) -> bool:
    text = installer_text()
    out = bash(f"""
        set -u
        {_maybe(text, "_docker_totp_keys_usable")}
        _docker_totp_keys_usable '{value}' && echo YES || echo NO
        """)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip() == "YES"


@pytest.mark.parametrize(
    "loaded",
    (
        "1" * 43,  # a JSON integer: json.loads gives an int, the UI extracts no key
        "-" + "1" * 42,  # a negative JSON integer
        "1." + "2" * 41,  # a JSON float
        "-1." + "2" * 40,
        "1e" + "5" * 41,  # a JSON float in exponent form
        " " + "1" * 43 + " ",  # the UI strips the value first
    ),
)
def test_a_43_character_value_the_ui_reads_as_json_is_not_usable(loaded):
    assert not _usable(loaded)


@pytest.mark.parametrize(
    "loaded",
    (
        "0" + "1" * 42,  # a leading zero is not valid JSON: the UI splits it on spaces and keeps it
        "1" * 42 + "a",
        "e" + "1" * 42,
        "-" + "a" * 42,
        GOOD,
        f"{'1' * 43} {GOOD}",  # a usable key beside a JSON-looking token: the value is not JSON, the UI splits it
        "[" + "1" * 41 + "]",  # starts with [ : uncertain, kept
        "{" + "1" * 41 + "}",
    ),
)
def test_a_43_character_value_the_ui_splits_is_usable(loaded):
    assert _usable(loaded)


def test_a_generated_key_the_ui_would_read_as_json_is_drawn_again():
    """generate_secret 43 can in theory return 43 digits (an int) or digits with an e (a float): never write that."""
    text = installer_text()
    out = bash(f"""
        set -u
        print_warning() {{ :; }}
        T=$(mktemp -d)
        generate_secret() {{
            if [ -e "$T/n" ]; then printf '%s' '{GOOD}'; else : > "$T/n"; printf '%s' '{"1" * 43}'; fi
        }}
        {_maybe(text, "_docker_totp_keys_usable")}
        {function(text, "_docker_ensure_totp_key")}
        DOCKER_TOTP_KEY_GENERATED=''
        _docker_ensure_totp_key
        printf 'KEY=%s\\n' "$DOCKER_TOTP_KEY_GENERATED"
        """)
    key, _ = _result(out)
    assert key == GOOD


# --------------------------------------------------------------------------- a re-run pinned to the installed version (finding 1)


def _rerun(loaded: str, install_type: str = "full", syslog_changed: str = "no"):
    text = installer_text()
    out = bash(f"""
        set -u
        print_status() {{ printf 'STATUS: %s\\n' "$*"; }}
        print_warning() {{ printf 'WARN: %s\\n' "$*"; }}
        print_error() {{ printf 'ERROR: %s\\n' "$*"; }}
        derive_docker_image_tag() {{ printf '%s' "$1"; }}
        _docker_installed_version() {{ DOCKER_INSTALLED_VERSION=1.6.19; }}
        _docker_is_downgrade() {{ return 1; }}
        _docker_tag_is_floating() {{ return 1; }}
        _docker_compose() {{ printf 'COMPOSE %s\\n' "$*"; }}
        {function(text, "generate_secret")}
        {_maybe(text, "secret_generation_failed")}
        {_maybe(text, "_docker_totp_keys_usable")}
        {_maybe(text, "_docker_totp_key_needs_repair")}
        {function(text, "_docker_ensure_totp_key")}
        {function(text, "_docker_resolve_upgrade_scenario")}
        {_maybe(text, "_docker_db_replacement_given")}
        {_maybe(text, "_docker_db_replacement_requested")}
        DOCKER_DATABASE_URI='' DOCKER_DATABASE_URI_EXPLICIT=no DOCKER_DATABASE_URI_STORED='' DOCKER_DB_REPLACED=no
        INSTALL_TYPE='{install_type}'
        DOCKER_TOTP_KEY_GENERATED='{loaded}'
        DOCKER_IMAGE_TAG=1.6.19 DOCKER_INSTALLED_TAG=1.6.19 DOCKER_PROJECT_DIR=/p
        DOCKER_STACK_DETECTED=yes DOCKER_SYSLOG_CHANGED='{syslog_changed}' DOCKER_IMAGE_TAG_EXPLICIT=no BUNKERWEB_VERSION_EXPLICIT=no
        INTERACTIVE_MODE=no UPGRADE_SCENARIO=no DOCKER_RECONFIGURATION=no DOCKER_PULL=yes
        trap 'echo "STATE rc=$? reconf=$DOCKER_RECONFIGURATION pull=$DOCKER_PULL upgrade=$UPGRADE_SCENARIO key=$DOCKER_TOTP_KEY_GENERATED"' EXIT
        _docker_resolve_upgrade_scenario
        echo RETURNED
        """)
    lines = out.stdout.splitlines()
    head, key = next(line for line in lines if line.startswith("STATE ")).removeprefix("STATE ").split(" key=", 1)
    state = {**dict(part.split("=", 1) for part in head.split(" ")), "key": key}
    return {
        "returned": "RETURNED" in lines,
        "warnings": [line for line in lines if line.startswith("WARN: ")],
        "errors": [line for line in lines if line.startswith("ERROR: ")],
        **state,
    }


@pytest.mark.parametrize("install_type", ("full", "manager", "ui"))
def test_a_same_version_rerun_repairs_an_unusable_key(install_type):
    """Before: this run exited 0 as a no-op, so the 1.6.18 key (64 characters) stayed in the .env for good."""
    result = _rerun("x" * 64, install_type)
    assert result["returned"], "the run must go on to write the .env and bring the stack up, not exit"
    assert result["reconf"] == "yes" and result["pull"] == "no"
    assert re.fullmatch(r"[A-Za-z0-9]{43}", result["key"]), result["key"]
    assert len(result["warnings"]) == 1 and "not usable" in result["warnings"][0]


@pytest.mark.parametrize("install_type", ("full", "manager", "ui"))
@pytest.mark.parametrize("loaded", (GOOD, f"short {GOOD}"))
def test_a_same_version_rerun_with_a_usable_key_stays_a_no_op(install_type, loaded):
    result = _rerun(loaded, install_type)
    assert not result["returned"], "same version and usable key: exit 0 as before"
    assert result["rc"] == "0" and result["reconf"] == "no" and result["pull"] == "yes"
    assert result["key"] == loaded
    assert result["warnings"] == []


@pytest.mark.parametrize("install_type", ("worker", "scheduler", "api"))
def test_a_same_version_rerun_of_a_type_without_a_web_ui_key_stays_a_no_op(install_type):
    result = _rerun("x" * 64, install_type)
    assert not result["returned"] and result["rc"] == "0"
    assert result["key"] == "x" * 64 and result["warnings"] == []


def test_a_same_version_rerun_without_a_loaded_key_stays_a_no_op():
    result = _rerun("")
    assert not result["returned"] and result["rc"] == "0" and result["reconf"] == "no"


# --------------------------------------------------------------------------- no secret from the clock (finding 3)

_NO_ENTROPY = "openssl() { return 1; }\ntr() { return 1; }"


def test_generate_secret_fails_when_openssl_and_urandom_give_nothing():
    out = _secrets(f'{_NO_ENTROPY}\nv=$(generate_secret 43); rc=$?\nprintf \'RC=%s\\nOUT=[%s]\\n\' "$rc" "$v"')
    assert out.returncode == 0, out.stderr
    assert "RC=1" in out.stdout and "OUT=[]" in out.stdout, out.stdout


def test_generate_secret_fails_when_the_sources_return_too_little():
    stub = 'openssl() { printf "%s" "+/+/+/"; }\ntr() { printf "ab"; }'
    out = _secrets(f'{stub}\nv=$(generate_secret 43); rc=$?\nprintf \'RC=%s\\nOUT=[%s]\\n\' "$rc" "$v"')
    assert "RC=1" in out.stdout and "OUT=[]" in out.stdout, out.stdout


def _flow(step: str, extra: str = ""):
    """Run one preference step the way the installer does (set -e), then 'write the .env'. Returns the result and whether it was written."""
    text = installer_text()
    out = bash(f"""
        set -eu
        print_status() {{ :; }}
        print_warning() {{ printf 'WARN: %s\\n' "$*"; }}
        print_error() {{ printf 'ERROR: %s\\n' "$*"; }}
        {_NO_ENTROPY}
        {function(text, "generate_secret")}
        {_maybe(text, "secret_generation_failed")}
        {function(text, "generate_ui_admin_password")}
        {_maybe(text, "_docker_totp_keys_usable")}
        {function(text, "_docker_ensure_totp_key")}
        {function(text, "_docker_db_engine")}
        {function(text, "_docker_db_label")}
        {function(text, "_docker_ask_db_password")}
        {function(text, "_docker_ask_admin")}
        {function(text, "_docker_ask_api_creds")}
        INTERACTIVE_MODE=no INSTALL_TYPE=full
        UI_ADMIN_USERNAME_INPUT=admin UI_ADMIN_PASSWORD_INPUT='' API_USERNAME_INPUT=admin API_PASSWORD_INPUT=''
        DB_PASSWORD_INPUT='' DOCKER_DB_PASSWORD_GENERATED='' DOCKER_TOTP_KEY_GENERATED='' DOCKER_ENV_FILE="$(mktemp -d)/.env"
        {extra}
        {step}
        echo WRITTEN > "$DOCKER_ENV_FILE"
        """)
    return out


@pytest.mark.parametrize("step", ("_docker_ask_admin", "_docker_ask_db_password", "_docker_ensure_totp_key", "_docker_ask_api_creds"))
def test_a_failed_secret_stops_the_docker_install_before_the_env_is_written(step):
    out = _flow(step)
    assert out.returncode != 0, out.stdout
    assert "WRITTEN" not in out.stdout
    assert any(line.startswith("ERROR: ") and "random" in line for line in out.stdout.splitlines()), out.stdout


def test_every_secret_caller_checks_the_status():
    """`VAR=$(generate_secret N)` hides the status from `[ -z .. ] &&` chains and `$(...)` swallows set -e."""
    unchecked = []
    for number, line in enumerate(installer_text().splitlines(), 1):
        code = line.split("#", 1)[0]
        if re.search(r"\$\((generate_secret|generate_ui_admin_password)\b", code) and "||" not in code:
            unchecked.append((number, line.strip()))
    assert not unchecked, unchecked


def test_the_failure_message_does_not_claim_that_nothing_was_written():
    """The Linux path sets MariaDB up (config file, service) before it asks for the DB password."""
    text = function(installer_text(), "secret_generation_failed")
    assert "written" not in text.lower()
    assert "random secret" in text
