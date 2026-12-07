"""1.6.20~rc1 installer fixes (W3-INST): BW-2935, BW-2791 and S17 of BW-2779.

Every test lifts the real function out of the joined installer and runs it in bash with stubbed collaborators:
no daemon, no host mutation, no sudo. BW_TEST_INSTALLER_DIR points the suite at another copy of misc/installer
(the red run against an unfixed tree).
"""

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
from _t7_helpers import BASH, ROOT

PARTS = Path(os.environ.get("BW_TEST_INSTALLER_DIR") or ROOT / "misc" / "installer")


@pytest.fixture(scope="module")
def text(tmp_path_factory):
    joined = tmp_path_factory.mktemp("rc1620") / "joined.sh"
    subprocess.run(["sh", str(PARTS / "build.sh"), str(joined)], check=True, timeout=60)
    return joined.read_text(encoding="utf-8")


def fn(text, name):
    match = re.search(rf"^{re.escape(name)}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
    assert match, f"{name}() not found in the installer"
    return match.group(0)


def _login_helper(text):
    """The login probe the fix adds; absent from an unfixed tree, which is what the red run measures."""
    return fn(text, "_local_db_login_ok") if "_local_db_login_ok() {" in text else ""


def bash(script, env=None):
    return subprocess.run(
        [BASH, "-c", script], capture_output=True, text=True, check=False, timeout=60, env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", **(env or {})}
    )


# --------------------------------------------------------------------------- .env values Compose would cut


@pytest.mark.parametrize(
    "value",
    (
        "Abc #def1!",  # Compose starts a comment at " #": the password would end at "Abc"
        "Abc\t#def1!",
        " Leading1!",  # an unquoted value is trimmed
        "Trailing1! ",
        "has\rcr1A!",
    ),
)
def test_a_value_compose_would_cut_or_trim_is_refused(text, value):
    out = subprocess.run(
        [BASH, "-c", f'{fn(text, "validate_docker_env_value")}\nvalidate_docker_env_value "$1"', "_", value], capture_output=True, text=True, check=False
    )
    assert out.returncode == 1, repr(value)


@pytest.mark.parametrize("value", ("Abc#def1!x", "inner space1A!", "p@ss:w0rd/Aa1", "http://u:p@10.0.0.1:8888"))
def test_a_value_compose_keeps_whole_is_accepted(text, value):
    out = subprocess.run(
        [BASH, "-c", f'{fn(text, "validate_docker_env_value")}\nvalidate_docker_env_value "$1"', "_", value], capture_output=True, text=True, check=False
    )
    assert out.returncode == 0, repr(value)


# --------------------------------------------------------------------------- S17: pre-upgrade backup directory


def _backup_harness(text, root, backup_directory=""):
    code = fn(text, "_docker_upgrade_backup")
    prep = fn(text, "_docker_prepare_backup_dir") if "_docker_prepare_backup_dir() {" in text else ""
    code = code.replace("/var/tmp", f"{root}/var/tmp")
    prep = prep.replace("/var/tmp", f"{root}/var/tmp")
    return f"""
        set -u
        print_status() {{ echo "STATUS $*"; }}; print_warning() {{ echo "WARN $*"; }}; print_error() {{ echo "ERROR $*"; }}; print_step() {{ echo "STEP $*"; }}
        UPGRADE_SCENARIO=yes AUTO_BACKUP=yes INTERACTIVE_MODE=no BACKUP_DIRECTORY={backup_directory!r}
        _skip_backup_for_type() {{ return 1; }}
        date() {{ echo 20261207-120000; }}
        chown() {{ :; }}
        _docker_compose() {{ case "$*" in "ps --services"*) echo bw-scheduler ;; "ps -q"*) echo cid123 ;; esac; return 0; }}
        docker() {{ [ "$1" = cp ] && {{ echo zip > "${{3%.}}x.zip"; return 0; }}; return 0; }}
        {prep}
        {code}
        _docker_upgrade_backup
        echo "BACKUP_DIRECTORY=$BACKUP_DIRECTORY"
    """


def test_the_default_backup_directory_is_unpredictable_and_private(text, tmp_path):
    (tmp_path / "var" / "tmp").mkdir(parents=True)
    # What a local attacker would plant: the predictable name of an earlier installer, pointing at a victim directory.
    victim = tmp_path / "victim"
    victim.mkdir(mode=0o755)
    os.chmod(victim, 0o755)
    (tmp_path / "var" / "tmp" / "bunkerweb-backup-20261207-120000").symlink_to(victim)

    out = bash(_backup_harness(text, tmp_path))

    assert stat.S_IMODE(victim.stat().st_mode) == 0o755, "the installer must never chmod the target of a planted link"
    assert out.returncode == 0, out.stdout + out.stderr
    match = re.search(r"^BACKUP_DIRECTORY=(.*)$", out.stdout, re.M)
    assert match, out.stdout
    chosen = Path(match.group(1))
    assert chosen.name != "bunkerweb-backup-20261207-120000", "the name must not be predictable"
    assert chosen.parent == tmp_path / "var" / "tmp" and chosen.is_dir() and not chosen.is_symlink()
    assert stat.S_IMODE(chosen.stat().st_mode) == 0o700
    assert (chosen / "x.zip").exists()


def test_an_operator_backup_directory_that_is_a_link_is_refused(text, tmp_path):
    (tmp_path / "var" / "tmp").mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.mkdir()
    os.chmod(victim, 0o755)
    link = tmp_path / "chosen"
    link.symlink_to(victim)

    out = bash(_backup_harness(text, tmp_path, backup_directory=str(link)))

    assert out.returncode == 1, out.stdout + out.stderr
    assert "Unable to create backup directory" in out.stdout
    assert stat.S_IMODE(victim.stat().st_mode) == 0o755


def test_an_operator_backup_directory_is_created_private(text, tmp_path):
    (tmp_path / "var" / "tmp").mkdir(parents=True)
    wanted = tmp_path / "nested" / "backups"

    out = bash(_backup_harness(text, tmp_path, backup_directory=str(wanted)))

    assert out.returncode == 0, out.stdout + out.stderr
    assert stat.S_IMODE(wanted.stat().st_mode) == 0o700


# --------------------------------------------------------------------------- BW-2935 part 1: .env.bak


def test_backing_up_the_env_file_says_it_keeps_the_old_secrets(text, tmp_path):
    env = tmp_path / ".env"
    env.write_text("DATABASE_URI=mariadb+pymysql://u:oldpass@bw-db:3306/db\n", encoding="utf-8")
    out = bash(f"""
        print_warning() {{ echo "WARN $*"; }}
        {fn(text, "_docker_backup_file")}
        _docker_backup_file "{env}"
        """)
    assert out.returncode == 0, out.stderr
    assert "DATABASE_URI" in out.stdout and "remove" in out.stdout.lower()
    (bak,) = [p for p in tmp_path.iterdir() if p.name.startswith(".env.bak.")]
    assert stat.S_IMODE(bak.stat().st_mode) == 0o600


def test_backing_up_the_compose_file_stays_quiet_about_secrets(text, tmp_path):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("services: {}\n", encoding="utf-8")
    out = bash(f"""
        print_warning() {{ echo "WARN $*"; }}
        {fn(text, "_docker_backup_file")}
        _docker_backup_file "{compose}"
        """)
    assert out.returncode == 0, out.stderr
    assert "DATABASE_URI" not in out.stdout


# --------------------------------------------------------------------------- BW-2791: local PostgreSQL / MariaDB bootstrap


def _mariadb_harness(text, bootstrap_rc, login_ok=True):
    code = _login_helper(text) + fn(text, "install_mariadb")
    return f"""
        set -u
        BLUE="" GREEN="" RED="" YELLOW="" NC=""
        print_status() {{ :; }}; print_warning() {{ echo "WARN $*"; }}; print_error() {{ echo "ERROR $*"; }}; print_step() {{ :; }}
        run_cmd() {{ echo "CMD $*"; return 0; }}
        sleep() {{ :; }}
        DISTRO_ID=debian DB_USER_INPUT=bunkerweb DB_NAME_INPUT=db DB_PASSWORD_INPUT=Secret-pass-1 DB_PASSWORD_GENERATED=""
        mkdir() {{ :; }}; chmod() {{ :; }}
        cat() {{ command cat >/dev/null; }}
        urlencode_dsn_part() {{ printf '%s' "$1"; }}
        command() {{ [ "$1" = -v ] && {{ [ "$2" = mariadb ]; return; }}; builtin command "$@"; }}
        mariadb() {{ command cat >/dev/null 2>&1; return {bootstrap_rc}; }}
        check_external_db() {{ {'return 0' if login_ok else 'return 1'}; }}
        {code}
        install_mariadb
        echo "RC=$?"
    """


def test_mariadb_bootstrap_does_not_report_success_when_the_sql_fails(text, tmp_path):
    out = bash(_mariadb_harness(text, bootstrap_rc=1).replace('conf_file="$conf_dir/99-bunkerweb.cnf"', f'conf_file="{tmp_path}/99.cnf"'))
    assert "RC=1" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout


def test_mariadb_bootstrap_does_not_report_success_when_the_login_fails(text, tmp_path):
    out = bash(_mariadb_harness(text, bootstrap_rc=0, login_ok=False).replace('conf_file="$conf_dir/99-bunkerweb.cnf"', f'conf_file="{tmp_path}/99.cnf"'))
    assert "RC=1" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout
