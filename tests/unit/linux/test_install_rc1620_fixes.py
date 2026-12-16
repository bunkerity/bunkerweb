"""1.6.21~rc1 installer fixes (W3-INST): BW-2935, BW-2791 and S17 of BW-2779.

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
import yaml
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

PG_HBA_RHEL = """\
# TYPE  DATABASE        USER            ADDRESS                 METHOD
local   all             all                                     peer
# IPv4 local connections:
host    all             all             127.0.0.1/32            ident
host    all             all             ::1/128                 ident
"""


def _first_match(hba: str, user: str, db: str) -> str:
    """The method of the first host rule that covers (user, db) from 127.0.0.1, as PostgreSQL resolves it."""
    for line in hba.splitlines():
        parts = line.split()
        if not parts or parts[0].startswith("#") or parts[0] != "host":
            continue
        _, rdb, ruser, addr, method = parts[:5]
        if addr == "127.0.0.1/32" and ruser in ("all", user) and rdb in ("all", db):
            return method
    return ""


def _postgres_harness(text, tmp_path, hba_text, scram=True, login_ok=True, rewrite=True):
    hba = tmp_path / "pg_hba.conf"
    if rewrite:
        hba.write_text(hba_text, encoding="utf-8")
    atomic = fn(text, "_atomic_replace_file") if "_atomic_replace_file() {" in text else ""
    code = _login_helper(text) + atomic + fn(text, "install_postgresql")
    return (
        hba,
        f"""
        set -u
        BLUE="" GREEN="" RED="" YELLOW="" NC=""
        print_status() {{ :; }}; print_warning() {{ echo "WARN $*"; }}; print_error() {{ echo "ERROR $*"; }}; print_step() {{ :; }}
        run_cmd() {{ echo "CMD $*"; return 0; }}
        sleep() {{ :; }}
        DISTRO_ID=rocky DB_USER_INPUT=bunkerweb DB_NAME_INPUT=db DB_PASSWORD_INPUT=Secret-pass-1 DB_PASSWORD_GENERATED=""
        generate_secret() {{ echo x; }}; secret_generation_failed() {{ exit 9; }}
        urlencode_dsn_part() {{ printf '%s' "$1"; }}
        sudo() {{ shift 2; "$@"; }}
        selinuxenabled() {{ return 1; }}  # SELinux off unless a test says otherwise, whatever the host is
        psql() {{
            case "$*" in
                *"SHOW hba_file"*) echo "{hba}" ;;
                *"SHOW password_encryption"*) echo "{'scram-sha-256' if scram else 'md5'}" ;;
                *"SELECT 1 FROM pg_roles"*|*"SELECT 1 FROM pg_database"*) echo 1 ;;
                *) cat >/dev/null 2>&1 || true ;;
            esac
            return 0
        }}
        check_external_db() {{
            # What PostgreSQL does: the first host line for 127.0.0.1 decides, and only a password method lets the login in.
            [ "{'always' if login_ok else 'never'}" = never ] && return 1
            awk '$1 ~ /^host/ && $4 == "127.0.0.1/32" && ($3 == "all" || $3 == "bunkerweb") {{ print $5; exit }}' "{hba}" | grep -Eq '^(md5|scram-sha-256|password)$'
        }}
        {code}
        install_postgresql
        echo "RC=$?"
        echo "DSN=${{DB_DSN_GENERATED:-}}"
    """,
    )


@pytest.mark.parametrize(("scram", "method"), ((True, "scram-sha-256"), (False, "md5")))
def test_postgresql_rule_goes_before_the_distro_ident_rule(text, tmp_path, scram, method):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL, scram=scram)
    out = bash(script)
    assert out.returncode == 0 and "RC=0" in out.stdout, out.stdout + out.stderr
    assert _first_match(hba.read_text(encoding="utf-8"), "bunkerweb", "db") == method, hba.read_text(encoding="utf-8")
    # The distro rules stay, in their order.
    kept = [line for line in hba.read_text(encoding="utf-8").splitlines() if line.startswith(("local", "host")) and "bunkerweb" not in line]
    assert kept == [line for line in PG_HBA_RHEL.splitlines() if line.startswith(("local", "host"))]
    assert "CMD systemctl reload postgresql" in out.stdout


PG_HBA_DEBIAN = """\
local   all             postgres                                peer
local   all             all                                     peer
host    all             all             127.0.0.1/32            scram-sha-256
host    all             all             ::1/128                 scram-sha-256
"""


def test_postgresql_hba_is_left_alone_when_the_login_already_works(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_DEBIAN)
    out = bash(script)
    assert out.returncode == 0 and "RC=0" in out.stdout, out.stdout + out.stderr
    assert hba.read_text(encoding="utf-8") == PG_HBA_DEBIAN
    assert "systemctl reload postgresql" not in out.stdout


def _leftovers(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir())


def test_postgresql_rewrite_swaps_the_file_and_keeps_its_mode(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    hba.chmod(0o640)
    before = hba.stat()
    out = bash(script)
    assert out.returncode == 0 and "RC=0" in out.stdout, out.stdout + out.stderr
    after = hba.stat()
    assert stat.S_IMODE(after.st_mode) == 0o640
    assert (after.st_uid, after.st_gid) == (before.st_uid, before.st_gid)
    assert after.st_ino != before.st_ino, "the file must be replaced by a rename, not truncated in place"
    assert _first_match(hba.read_text(encoding="utf-8"), "bunkerweb", "db") == "scram-sha-256"
    assert _leftovers(tmp_path) == ["pg_hba.conf"]


@pytest.mark.parametrize(
    "stub",
    (
        # the copy dies half way through
        'cat() { if [ $# -eq 1 ] && [ -f "$1" ]; then head -c 5 "$1"; return 1; fi; command cat "$@"; }',
        # the rename fails
        "mv() { return 1; }",
    ),
    ids=("partial-copy", "rename-fails"),
)
def test_postgresql_rewrite_failure_leaves_the_original_untouched(text, tmp_path, stub):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(script.replace("        install_postgresql\n", f"        {stub}\n        install_postgresql\n", 1))
    assert "RC=1" in out.stdout, out.stdout + out.stderr
    assert hba.read_bytes() == PG_HBA_RHEL.encode()
    assert _leftovers(tmp_path) == ["pg_hba.conf"]
    assert "installed and bootstrapped" not in out.stdout


_GOOD_CONTEXT = "system_u:object_r:postgresql_db_t:s0"


def _selinux_script(script, tmp_path, chcon_rc=0, new_context=_GOOD_CONTEXT, dest_context=_GOOD_CONTEXT, new_rc=0, dest_rc=0):
    """SELinux on, with stubbed tools: each `stat -c %C` prints its context and exits with its own status."""
    stubs = f"""
        selinuxenabled() {{ return 0; }}
        chcon() {{ return {chcon_rc}; }}
        restorecon() {{ echo "restorecon $*" >> "{tmp_path}.calls"; return 0; }}
        stat() {{
            case "$*" in
                *%C*) case "$*" in *bw-new*) echo "{new_context}"; return {new_rc} ;; *) echo "{dest_context}"; return {dest_rc} ;; esac ;;
                *) command stat "$@" ;;
            esac
        }}
"""
    return script.replace("        install_postgresql\n", f"{stubs}        install_postgresql\n", 1)


def test_postgresql_rewrite_is_refused_when_selinux_chcon_fails(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(_selinux_script(script, tmp_path, chcon_rc=1))
    assert "RC=1" in out.stdout, out.stdout + out.stderr
    assert hba.read_bytes() == PG_HBA_RHEL.encode()
    assert _leftovers(tmp_path) == ["pg_hba.conf"]
    assert "SELinux" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout


def test_postgresql_rewrite_is_refused_when_the_selinux_context_differs_after_chcon(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(_selinux_script(script, tmp_path, new_context="system_u:object_r:etc_t:s0"))
    assert "RC=1" in out.stdout, out.stdout + out.stderr
    assert hba.read_bytes() == PG_HBA_RHEL.encode()
    assert _leftovers(tmp_path) == ["pg_hba.conf"]


def _assert_refused(hba, tmp_path, out):
    assert "RC=1" in out.stdout, out.stdout + out.stderr
    assert hba.read_bytes() == PG_HBA_RHEL.encode()
    assert _leftovers(tmp_path) == ["pg_hba.conf"]
    assert "SELinux" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout


def test_postgresql_rewrite_is_refused_when_both_selinux_reads_fail(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(_selinux_script(script, tmp_path, new_context="", dest_context="", new_rc=1, dest_rc=1))
    _assert_refused(hba, tmp_path, out)


@pytest.mark.parametrize("which", ["dest", "new"])
def test_postgresql_rewrite_is_refused_when_one_selinux_read_fails(text, tmp_path, which):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(_selinux_script(script, tmp_path, **{f"{which}_context": _GOOD_CONTEXT, f"{which}_rc": 1}))
    _assert_refused(hba, tmp_path, out)


@pytest.mark.parametrize("label", ["?", "", "system_u:object_r"])
def test_postgresql_rewrite_is_refused_when_a_selinux_label_is_not_valid(text, tmp_path, label):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    ctx = {"dest_context": label, "new_context": label}  # both equal: the old compare would pass
    out = bash(_selinux_script(script, tmp_path, **ctx))
    _assert_refused(hba, tmp_path, out)


def test_postgresql_rewrite_with_selinux_on_keeps_the_context_and_never_calls_restorecon(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    out = bash(_selinux_script(script, tmp_path))
    assert out.returncode == 0 and "RC=0" in out.stdout, out.stdout + out.stderr
    assert _first_match(hba.read_text(encoding="utf-8"), "bunkerweb", "db") == "scram-sha-256"
    assert _leftovers(tmp_path) == ["pg_hba.conf"]
    assert not Path(f"{tmp_path}.calls").exists(), "restorecon would replace a custom label with the policy default"


def test_postgresql_rewrite_with_selinux_off_ignores_chcon(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    script = script.replace("        install_postgresql\n", "        chcon() { return 1; }\n        install_postgresql\n", 1)
    out = bash(script)
    assert out.returncode == 0 and "RC=0" in out.stdout, out.stdout + out.stderr
    assert _first_match(hba.read_text(encoding="utf-8"), "bunkerweb", "db") == "scram-sha-256"
    assert _leftovers(tmp_path) == ["pg_hba.conf"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_postgresql_rewrite_into_an_unwritable_directory_leaves_the_original_untouched(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    tmp_path.chmod(0o555)
    try:
        out = bash(script)
        assert "RC=1" in out.stdout, out.stdout + out.stderr
        assert hba.read_bytes() == PG_HBA_RHEL.encode()
        assert _leftovers(tmp_path) == ["pg_hba.conf"]
    finally:
        tmp_path.chmod(0o755)


def test_postgresql_rule_is_not_added_twice(text, tmp_path):
    hba, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    bash(script)
    _, again = _postgres_harness(text, tmp_path, PG_HBA_RHEL, rewrite=False)  # the second run reads the file the first one wrote
    bash(again)
    assert hba.read_text(encoding="utf-8").count("bunkerweb") == 1


def test_postgresql_bootstrap_does_not_report_success_when_the_login_fails(text, tmp_path):
    _, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL, login_ok=False)
    out = bash(script)
    assert "RC=1" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout
    assert "postgresql+psycopg" not in out.stdout


def test_postgresql_bootstrap_does_not_report_success_when_a_statement_fails(text, tmp_path):
    _, script = _postgres_harness(text, tmp_path, PG_HBA_RHEL)
    script = script.replace("*) cat >/dev/null 2>&1 || true ;;", "*) cat >/dev/null 2>&1 || true; return 3 ;;")
    out = bash(script)
    assert "RC=1" in out.stdout, out.stdout
    assert "installed and bootstrapped" not in out.stdout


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


# --------------------------------------------------------------------------- dev.yml


def test_dev_workflow_serialises_its_runs():
    data = yaml.safe_load((ROOT / ".github" / "workflows" / "dev.yml").read_text(encoding="utf-8"))
    group = data.get("concurrency")
    assert group, "overlapping dev runs would publish each other's images under :dev"
    if isinstance(group, dict):
        assert group.get("cancel-in-progress") is not True, "cancelling a run half-way through its pushes leaves mixed :dev images"
