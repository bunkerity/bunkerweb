"""The native upgrade must not go on without the backup the operator asked for.

`perform_upgrade_backup` handled a failing `bwcli plugin backup save` by stopping the temporary scheduler and
aborting (or asking, interactively). Two earlier failures skipped that path: a missing `bwcli` and a backup
directory that could not be created both returned success, so the upgrade replaced `/etc/bunkerweb` and the
schema with nothing to restore from -- and the directory failure also left the temporary scheduler running.

The real functions are lifted from the installer and run against stubbed `systemctl` and `bwcli`.
"""

import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "misc" / "install-bunkerweb.sh"


def _extract(*names):
    text = SCRIPT.read_text(encoding="utf-8")
    out = []
    for name in names:
        match = re.search(rf"^{re.escape(name)}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
        assert match, f"{name}() not found in {SCRIPT.name}"
        out.append(match.group(0))
    return "\n".join(out)


def _run(tmp_path, *, bwcli, mkdir_fails=False, interactive="no", answer_yes=False, scheduler_active=False):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("mkdir", "sed", "tail", "tr", "env"):
        (bin_dir / tool).symlink_to(Path("/usr/bin") / tool)
    calls = tmp_path / "calls"
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(f'#!/bin/bash\necho "systemctl $*" >> "{calls}"\n[ "$1" != is-active ] || {"exit 0" if scheduler_active else "exit 3"}\nexit 0\n')
    systemctl.chmod(0o755)
    if bwcli:
        stub = bin_dir / "bwcli"
        stub.write_text(f'#!/bin/bash\necho "bwcli $*" >> "{calls}"\nexit 0\n')
        stub.chmod(0o755)
    backup_dir = tmp_path / "backups" / "new"
    if mkdir_fails:
        (tmp_path / "backups").write_text("a file where the parent directory should be\n")
    script = f"""
        set -u
        export PATH="{bin_dir}"
        print_status() {{ echo "STATUS: $*"; }}
        print_warning() {{ echo "WARN: $*"; }}
        print_error() {{ echo "ERROR: $*"; }}
        print_step() {{ :; }}
        tui_yesno() {{ echo "ASKED: $2"; [ "{'yes' if answer_yes else 'no'}" = yes ]; }}
        UPGRADE_SCENARIO=yes AUTO_BACKUP=yes INTERACTIVE_MODE={interactive}
        BACKUP_DIRECTORY="{backup_dir}"
        should_skip_upgrade_backup() {{ return 1; }}
        {_extract("_upgrade_backup_database_uri", "_upgrade_backup_failed", "perform_upgrade_backup")}
        perform_upgrade_backup
        echo "RETURNED rc=$?"
        """
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env={"NO_COLOR": "1", "HOME": str(tmp_path)}, timeout=30)
    return result, (calls.read_text() if calls.exists() else "")


def test_a_missing_bwcli_aborts_the_upgrade_instead_of_skipping_the_backup(tmp_path):
    result, calls = _run(tmp_path, bwcli=False)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "RETURNED" not in result.stdout, "the upgrade must not go on"
    assert "bwcli not found" in result.stdout
    assert "--no-auto-backup" in result.stdout, "the operator is told how to upgrade without a backup"


def test_a_missing_bwcli_goes_on_only_when_the_operator_says_so(tmp_path):
    result, _ = _run(tmp_path, bwcli=False, interactive="yes", answer_yes=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ASKED:" in result.stdout
    assert "RETURNED rc=0" in result.stdout


def test_a_backup_directory_that_cannot_be_created_aborts_and_stops_the_temporary_scheduler(tmp_path):
    result, calls = _run(tmp_path, bwcli=True, mkdir_fails=True)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "RETURNED" not in result.stdout
    assert "Unable to create backup directory" in result.stdout
    assert "systemctl start bunkerweb-scheduler" in calls
    assert "systemctl stop bunkerweb-scheduler" in calls, "the scheduler started for the backup must be stopped again"
    assert "bwcli" not in calls, "no backup may be attempted into a directory that does not exist"


def test_a_directory_failure_keeps_a_scheduler_that_was_already_running(tmp_path):
    result, calls = _run(tmp_path, bwcli=True, mkdir_fails=True, scheduler_active=True)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "systemctl start" not in calls and "systemctl stop" not in calls


def test_a_directory_failure_continues_after_cleanup_when_the_operator_accepts(tmp_path):
    result, calls = _run(tmp_path, bwcli=True, mkdir_fails=True, interactive="yes", answer_yes=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "RETURNED rc=0" in result.stdout
    assert "systemctl stop bunkerweb-scheduler" in calls


def test_a_working_backup_still_succeeds(tmp_path):
    result, calls = _run(tmp_path, bwcli=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Backup completed" in result.stdout
    assert "bwcli plugin backup save" in calls
    assert "systemctl stop bunkerweb-scheduler" in calls
