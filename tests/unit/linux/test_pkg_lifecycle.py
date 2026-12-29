"""Package lifecycle: run the packaged maintainer scripts against a disposable root, old callbacks included.

Ported from dev `aeddb274e` (tests/unit/linux/test_lxp_package_lifecycle.py), extended for what 1.7 adds: the
Celery `bunkerweb-worker` / `bunkerweb-worker-heavy` units, `worker.env`, and postinstall's BW_* path overrides.

Stubs stand in for systemctl, id, chown and install; sqlite3, tar, find, cp and mktemp are the real tools.
"""

import os
import shutil
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import pytest
from _t7_helpers import ROOT, retarget

SCRIPTS = Path(os.environ.get("PKG_SCRIPT_ROOT", ROOT / "src/linux/scripts"))
DEFINITIONS = Path(os.environ.get("PKG_DEFINITION_ROOT", ROOT / "src/linux"))
UNITS = ("bunkerweb", "bunkerweb-scheduler", "bunkerweb-worker", "bunkerweb-worker-heavy", "bunkerweb-ui", "bunkerweb-api")
# Revisions whose postrm/%postun can still run during the first upgrade to this package: the 1.6 release candidate
# (flat backups in /var/tmp), dev's first backup fix, and 1.7 before this change.
OLD_REVISIONS = ["v1.6.18-rc3", "3a9c1381f84f248cbb6c5210d22bafebdf0ab941", "a840a794723907784affed3bf5b7674a32750005"]
BACKUP_FILES = ("variables.env", "scheduler.env", "worker.env", "ui.env", "api.env", "api.yml", "db.sqlite3")


class Host:
    def __init__(self, root):
        self.root = root
        self.bin = root / "bin"
        self.bin.mkdir()
        self.calls = root / "calls"
        self.env = {
            "PATH": f"{self.bin}:{os.defpath}",
            "ROOT": str(root),
            "CALLS": str(self.calls),
            # postinstall.sh reads its state paths from these; a `${VAR:-/var/...}` default is not retargeted.
            "BW_UPGRADE_FLAG": str(root / "var/backups/bunkerweb/upgrade-flow"),
            "BW_ENABLE_SCHEDULER_FLAG": str(root / "var/backups/bunkerweb/transaction/enable_scheduler"),
            "INSTALL_TYPE_MARKER": str(root / "usr/share/bunkerweb/INSTALL_TYPE"),
        }
        for path in (
            "etc/bunkerweb",
            "var/lib/bunkerweb",
            "var/backups/bunkerweb",
            "var/cache/bunkerweb",
            "var/tmp/bunkerweb",
            "var/run/bunkerweb",
            "var/log/bunkerweb",
            "etc/systemd/system",
            "usr/bin",
        ):
            (root / path).mkdir(parents=True, exist_ok=True)
        for path in ("api", "scheduler", "worker", "ui", "cli", "lua", "core", "db/alembic", "gen", "utils", "helpers", "scripts", "deps/python/bin"):
            (root / "usr/share/bunkerweb" / path).mkdir(parents=True, exist_ok=True)
        (root / "usr/share/bunkerweb/VERSION").write_text("1.7.0\n")
        (root / "usr/share/bunkerweb/db/alembic/env.py").write_text("# trusted package code\n")
        # postinstall.sh sources it from the installed tree, which the package unpacks before the script runs.
        if (SCRIPTS / "safe-fs.sh").exists():
            shutil.copy(SCRIPTS / "safe-fs.sh", root / "usr/share/bunkerweb/scripts/safe-fs.sh")
        (root / "etc/os-release").write_text("ID=debian\n")
        self.stub("id", "echo 0")
        self.stub("chown", 'echo "chown $*" >> "$CALLS"\n[ "$1" != -R ] || shift\n[ "$#" -ge 2 ]')
        # setpriv runs its command as the test user and marks it, so a chmod can be told apart: "nginx" ran under setpriv,
        # "root" did not.
        self.stub("setpriv", 'while [ "$1" != -- ]; do shift; done\nshift\nBW_TEST_AS_NGINX=nginx exec "$@"')
        self.stub("chmod", f'echo "${{BW_TEST_AS_NGINX:-root}} $*" >> "$ROOT/chmods"\nexec {shutil.which("chmod")} "$@"')
        self.stub("install", f'exec {shutil.which("install")} -m 0600 "${{@: -2:1}}" "${{@: -1}}"')
        self.stub(
            "systemctl",
            """echo "systemctl $*" >> "$CALLS"
unit="${@: -1}"
case "$1" in
    show) case " ${NOT_LOADED:-} " in *" $unit "*) echo not-found ;; *) echo loaded ;; esac ;;
    is-active) test -f "$ROOT/active-$unit" ;;
    is-enabled) test -f "$ROOT/enabled-$unit" ;;
    stop)
        case " ${NOT_LOADED:-} " in *" $unit "*) exit 5 ;; esac
        [ "${FAIL_STOP:-}" != "$unit" ] || exit 1; rm -f "$ROOT/active-$unit" ;;
    disable) rm -f "$ROOT/enabled-$unit"; if [ "$2" = --now ]; then rm -f "$ROOT/active-$unit"; fi ;;
    restart|start) [ "${FAIL_RESTART:-}" != "$unit" ] || exit 1; touch "$ROOT/active-$unit" ;;
    enable) touch "$ROOT/enabled-$unit"; if [ "$2" = --now ]; then touch "$ROOT/active-$unit"; fi ;;
esac
exit $?""",
        )

    def stub(self, name, body):
        path = self.bin / name
        path.write_text(f"#!/bin/bash\n{body}\n")
        path.chmod(0o755)

    def run(self, name, *args, original=None, **env):
        if original:
            text = subprocess.run(["git", "-C", str(ROOT), "show", f"{original}:src/linux/scripts/{name}"], capture_output=True, text=True, check=True).stdout
        else:
            text = (SCRIPTS / name).read_text()
        script = retarget(text, self.root, "/etc/", "/var/", "/usr/", "/lib/")
        return subprocess.run(["bash", "-c", script, "_", *args], env=self.env | env, capture_output=True, text=True, timeout=30, check=False)

    def ok(self, name, *args, **kwargs):
        result = self.run(name, *args, **kwargs)
        assert result.returncode == 0, result.stdout + result.stderr
        return result

    def active(self, unit, enabled=True):
        (self.root / f"active-{unit}").touch()
        if enabled:
            (self.root / f"enabled-{unit}").touch()

    def wal(self):
        db = sqlite3.connect(self.root / "var/lib/bunkerweb/db.sqlite3")
        db.execute("CREATE TABLE settings (value TEXT)")
        db.commit()
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("INSERT INTO settings VALUES ('committed in WAL')")
        db.commit()
        return db

    def calls_text(self):
        return self.calls.read_text() if self.calls.exists() else ""

    def chmods(self):
        path = self.root / "chmods"
        return path.read_text().splitlines() if path.exists() else []


def _restored_env(host):
    """variables.env as the snapshot left it: 1.7's postinstall appends the shared API_TOKEN to a file that lacks one."""
    text = (host.root / "etc/bunkerweb/variables.env").read_text()
    lines = [line for line in text.splitlines() if not line.startswith("API_TOKEN=")]
    assert len(lines) == len(text.splitlines()) - text.count("API_TOKEN="), text
    return "".join(f"{line}\n" for line in lines)


def rows(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        return db.execute("SELECT value FROM settings").fetchall()


@pytest.fixture
def host(tmp_path):
    instance = Host(tmp_path)
    yield instance
    # Real permission repairs deliberately remove directory write bits.
    for directory, _, _ in os.walk(tmp_path):
        Path(directory).chmod(0o700)


@pytest.mark.parametrize("rpm", [False, True])
def test_preinstall_snapshots_committed_wal_and_stops_database_users(host, rpm):
    for unit in UNITS:
        host.active(unit)
    db = host.wal()
    try:
        raw = host.root / "raw.sqlite3"
        shutil.copyfile(host.root / "var/lib/bunkerweb/db.sqlite3", raw)
        assert rows(raw) == [], "fixture must keep committed row only in WAL"
        host.ok("beforeInstall.sh", *(("2",) if rpm else ("upgrade", "1.6.18~rc3")))
        snapshot = host.root / "var/backups/bunkerweb/transaction/db.sqlite3"
        assert rows(snapshot) == [("committed in WAL",)]
        assert snapshot.stat().st_mode & 0o777 == 0o600
        assert snapshot.parent.stat().st_mode & 0o777 == 0o700
        for unit in UNITS:
            assert f"systemctl stop {unit}\n" in host.calls_text()
            assert not (host.root / f"active-{unit}").exists()
            assert (host.root / f"enabled-{unit}").exists()
    finally:
        db.close()


def test_upgrade_from_1_6_tolerates_worker_units_that_do_not_exist_yet(host):
    # A 1.6 package ships neither worker unit: systemctl stop answers 5 (not loaded) and that is not a failure.
    host.active("bunkerweb-scheduler")
    result = host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3", NOT_LOADED="bunkerweb-worker bunkerweb-worker-heavy")
    assert (host.root / "var/backups/bunkerweb/transaction/upgrade").read_text() == "yes\n", result.stdout
    assert (host.root / "var/backups/bunkerweb/transaction/active").read_text() == "bunkerweb-scheduler\n"


def test_upgrade_aborts_when_a_loaded_unit_will_not_stop(host):
    host.active("bunkerweb-worker")
    result = host.run("beforeInstall.sh", "upgrade", "1.7.0", FAIL_STOP="bunkerweb-worker")
    assert result.returncode != 0
    assert not (host.root / "var/backups/bunkerweb/transaction").exists()


def test_preinstall_snapshots_every_env_file_including_worker_env(host):
    for name in BACKUP_FILES[:-2]:
        (host.root / "etc/bunkerweb" / name).write_text(f"live {name}\n")
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")
    transaction = host.root / "var/backups/bunkerweb/transaction"
    for name in BACKUP_FILES[:-2]:
        assert (transaction / name).read_text() == f"live {name}\n"
        assert (transaction / name).stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("rpm", [False, True])
@pytest.mark.parametrize("old_revision", OLD_REVISIONS)
def test_first_fixed_upgrade_uses_current_transaction_after_old_postrm(host, rpm, old_revision):
    (host.root / "etc/os-release").write_text("ID=rhel\n" if rpm else "ID=debian\n")
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    (host.root / "var/backups/bunkerweb/variables.env").write_text("STALE=yes\n")
    (host.root / "var/tmp/variables.env").write_text("OLDER=yes\n")
    (host.root / "var/tmp/bunkerweb_upgrade").touch()
    host.active("bunkerweb-api")
    db = host.wal()
    try:
        # Released DEB had no prerm. New preinst/%pre is the first mutation.
        host.ok("beforeInstall.sh", *(("2",) if rpm else ("upgrade", "1.6.18~rc3")))
        db.close()
        if rpm:
            # New %posttrans does no service work before old %postun, which still writes flat backups.
            host.ok("afterRemoveRPM.sh", "1", original=old_revision)
        else:
            host.ok("afterRemoveDEB.sh", "upgrade", "1.7.0", original=old_revision)
        (host.root / "etc/bunkerweb/variables.env").write_text("PAYLOAD=yes\n")
        host.ok("postinstall.sh", *(("1",) if rpm else ("configure", "1.6.18~rc3")))
        assert _restored_env(host) == "CURRENT=yes\n"
        assert rows(host.root / "var/lib/bunkerweb/db.sqlite3") == [("committed in WAL",)]
        assert (host.root / "active-bunkerweb-api").exists()
        assert (host.root / "enabled-bunkerweb-api").exists()
        assert "systemctl disable --now bunkerweb-api\n" not in host.calls_text()
        assert not (host.root / "var/tmp/bunkerweb_upgrade").exists()
        assert not (host.root / "var/backups/bunkerweb/transaction").exists()
        backups = host.root / "var/backups/bunkerweb"
        assert any(p.read_text() == "OLDER=yes\n" for p in backups.rglob("legacy-variables.env"))
        assert any(p.read_text() == "STALE=yes\n" for p in backups.rglob("variables.env"))
        # Second upgrade must snapshot subsequent operator changes, never the preceding transaction.
        (host.root / "etc/bunkerweb/variables.env").write_text("NEWER=yes\n")
        if not rpm:
            host.ok("beforeRemove.sh", "upgrade", "1.7.1")
        host.ok("beforeInstall.sh", *(("2",) if rpm else ("upgrade", "1.7.0")))
        if rpm:
            host.ok("beforeRemove.sh", "1")
        host.ok("afterRemoveRPM.sh" if rpm else "afterRemoveDEB.sh", "1" if rpm else "upgrade")
        host.ok("postinstall.sh", *(("1",) if rpm else ("configure", "1.7.0")))
        assert _restored_env(host) == "NEWER=yes\n"
    finally:
        db.close()


def test_upgrade_restarts_every_unit_that_was_running_including_workers(host):
    # Pre-install stops everything; the units that were up must come back, the broker-fed workers included.
    for unit in ("bunkerweb", "bunkerweb-scheduler", "bunkerweb-worker", "bunkerweb-worker-heavy", "bunkerweb-ui", "bunkerweb-api"):
        host.active(unit)
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    assert not any((host.root / f"active-{unit}").exists() for unit in UNITS)
    host.ok("postinstall.sh", "configure", "1.7.0")
    for unit in UNITS:
        assert (host.root / f"active-{unit}").exists(), unit
        assert (host.root / f"enabled-{unit}").exists(), unit


def test_upgrade_keeps_a_stopped_worker_stopped(host):
    host.active("bunkerweb-scheduler")
    (host.root / "enabled-bunkerweb-worker").touch()
    (host.root / "enabled-bunkerweb-worker-heavy").touch()
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert (host.root / "active-bunkerweb-scheduler").exists()
    assert not (host.root / "active-bunkerweb-worker").exists()
    assert not (host.root / "active-bunkerweb-worker-heavy").exists()


def test_postinstall_never_restores_retained_backup_without_transaction(host):
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    (host.root / "var/backups/bunkerweb/variables.env").write_text("STALE=yes\n")
    (host.root / "var/tmp/bunkerweb_upgrade").touch()
    host.active("bunkerweb-api")
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert _restored_env(host) == "CURRENT=yes\n"
    assert (host.root / "active-bunkerweb-api").exists()


def test_postinstall_repairs_packaged_code_modes(host):
    code = host.root / "usr/share/bunkerweb/db/alembic/env.py"
    code.chmod(0o770)
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert code.stat().st_mode & 0o022 == 0
    assert f"chown -R root:nginx {host.root}/usr/share/bunkerweb\n" in host.calls_text()


def test_postinstall_repairs_log_modes_without_replacing_inodes(host):
    logs = []
    for name, mode in (("access.log", 0o644), ("modsec_audit.log.1.gz", 0o666), ("private.log", 0o600), ("hidden.log", 0o400)):
        log = host.root / "var/log/bunkerweb" / name
        log.write_text("sensitive\n")
        log.chmod(mode)
        logs.append((log, log.stat().st_ino, mode & 0o640))
    host.ok("postinstall.sh", "configure", "1.7.0")
    for log, inode, expected in logs:
        assert log.stat().st_ino == inode
        assert log.stat().st_mode & 0o777 == expected
        assert log.read_text() == "sensitive\n"


@pytest.mark.parametrize("rpm", [False, True])
def test_remove_stops_before_payload_and_preserves_admin_units(host, rpm):
    (host.root / "etc/os-release").write_text("ID=rhel\n" if rpm else "ID=debian\n")
    for name in ("bunkerweb.service", "bunkerweb-monitor.service"):
        (host.root / "etc/systemd/system" / name).write_text("admin unit\n")
    for unit in UNITS:
        host.active(unit)
    host.ok("beforeRemove.sh", "0" if rpm else "remove")
    for unit in UNITS:
        assert not (host.root / f"active-{unit}").exists(), unit
        assert not (host.root / f"enabled-{unit}").exists(), unit
    assert (host.root / "usr/share/bunkerweb/scripts").exists(), "stop must precede payload removal"
    shutil.rmtree(host.root / "usr/share/bunkerweb")
    host.ok("afterRemoveRPM.sh" if rpm else "afterRemoveDEB.sh", "0" if rpm else "remove")
    for name in ("bunkerweb.service", "bunkerweb-monitor.service"):
        assert (host.root / "etc/systemd/system" / name).read_text() == "admin unit\n"
    assert "systemctl daemon-reload\n" in host.calls_text()


@pytest.mark.parametrize("argument", ["upgrade", "1", "failed-upgrade", "deconfigure"])
def test_preremove_upgrade_does_not_stop_or_disable(host, argument):
    host.active("bunkerweb-api")
    host.ok("beforeRemove.sh", argument)
    assert host.calls_text() == ""
    assert (host.root / "active-bunkerweb-api").exists()


def test_removal_stop_failure_aborts_before_payload_removal(host):
    host.active("bunkerweb-api")
    result = host.run("beforeRemove.sh", "remove", FAIL_STOP="bunkerweb-api")
    assert result.returncode != 0
    assert (host.root / "usr/share/bunkerweb/scripts").exists()


@pytest.mark.parametrize("unit", ["bunkerweb-worker", "bunkerweb-worker-heavy"])
def test_removal_stop_failure_of_a_worker_unit_aborts(host, unit):
    host.active(unit)
    assert host.run("beforeRemove.sh", "remove", FAIL_STOP=unit).returncode != 0


@pytest.mark.parametrize("rpm", [False, True])
def test_postremove_preserves_admin_units_and_archived_snapshots(host, rpm):
    (host.root / "etc/os-release").write_text("ID=rhel\n" if rpm else "ID=debian\n")
    unit = host.root / "etc/systemd/system/bunkerweb-monitor.service"
    unit.write_text("admin unit\n")
    archive = host.root / "var/backups/bunkerweb/completed.previous"
    archive.mkdir(mode=0o700)
    (archive / "db.sqlite3").write_bytes(b"recovery snapshot")
    host.ok("afterRemoveRPM.sh" if rpm else "afterRemoveDEB.sh", "0" if rpm else "remove")
    assert unit.read_text() == "admin unit\n"
    assert archive.stat().st_mode & 0o777 == 0o700
    assert (archive / "db.sqlite3").read_bytes() == b"recovery snapshot"


@pytest.mark.parametrize("argument", ["abort-install", "abort-upgrade", "disappear"])
def test_deb_rollback_callbacks_keep_the_good_backup(host, argument):
    # A failed upgrade rolls back through the old package's postrm: it must not replace the snapshot with the failed state.
    (host.root / "etc/bunkerweb/variables.env").write_text("FAILED=yes\n")
    (host.root / "var/lib/bunkerweb/db.sqlite3").write_text("failed db")
    (host.root / "var/backups/bunkerweb/variables.env").write_text("GOOD=yes\n")
    (host.root / "var/backups/bunkerweb/db.sqlite3").write_text("good db")
    host.ok("afterRemoveDEB.sh", argument)
    assert (host.root / "var/backups/bunkerweb/variables.env").read_text() == "GOOD=yes\n"
    assert (host.root / "var/backups/bunkerweb/db.sqlite3").read_text() == "good db"
    assert not (host.root / "var/tmp/bunkerweb_upgrade").exists()


@pytest.mark.parametrize("argument", ["upgrade", "failed-upgrade"])
def test_deb_upgrade_callbacks_leave_snapshotting_to_the_new_preinstall(host, argument):
    (host.root / "var/lib/bunkerweb/db.sqlite3").write_text("live db")
    (host.root / "var/backups/bunkerweb/db.sqlite3").write_text("old db")
    host.ok("afterRemoveDEB.sh", argument)
    assert (host.root / "var/lib/bunkerweb/db.sqlite3").read_text() == "live db"
    assert (host.root / "var/backups/bunkerweb/db.sqlite3").read_text() == "old db"
    assert not (host.root / "var/tmp/bunkerweb_upgrade").exists()


@pytest.mark.parametrize("argument", ["", "bogus"])
def test_deb_unknown_postrm_argument_fails_without_touching_backups(host, argument):
    (host.root / "var/backups/bunkerweb/db.sqlite3").write_text("old db")
    result = host.run("afterRemoveDEB.sh", *([argument] if argument else []))
    assert result.returncode != 0
    assert (host.root / "var/backups/bunkerweb/db.sqlite3").read_text() == "old db"


def test_failed_extraction_keeps_archive_and_previous_dependencies(host):
    share = host.root / "usr/share/bunkerweb"
    (share / "deps/usable").write_text("working\n")
    (share / "deps.tar.gz").write_bytes(b"broken archive")
    result = host.run("postinstall.sh", "configure", "1.7.0")
    assert result.returncode != 0
    assert (share / "deps/usable").read_text() == "working\n"
    assert (share / "deps.tar.gz").exists()
    assert "Decompression completed successfully" not in result.stdout


def test_successful_extraction_publishes_dependencies(host):
    share = host.root / "usr/share/bunkerweb"
    fixture = host.root / "archive/deps"
    fixture.mkdir(parents=True)
    (fixture / "new").write_text("new deps\n")
    with tarfile.open(share / "deps.tar.gz", "w:gz") as archive:
        archive.add(fixture, arcname="deps")
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert (share / "deps/new").read_text() == "new deps\n"
    assert not (share / "deps.tar.gz").exists()


def test_failed_restore_preserves_transaction_and_never_uses_stale_fallback(host):
    config = host.root / "etc/bunkerweb/variables.env"
    config.write_text("CURRENT=yes\n")
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    (host.root / "var/tmp/variables.env").write_text("STALE=yes\n")
    host.stub("cp", "exit 13")
    result = host.run("postinstall.sh", "configure", "1.7.0")
    assert result.returncode != 0
    assert config.read_text() == "CURRENT=yes\n"
    assert (host.root / "var/backups/bunkerweb/transaction/variables.env").read_text() == "CURRENT=yes\n"
    assert (host.root / "var/tmp/variables.env").read_text() == "STALE=yes\n"
    assert "successfully upgraded" not in result.stdout


def test_failed_snapshot_keeps_previous_snapshot_and_fails_preinstall(host):
    transaction = host.root / "var/backups/bunkerweb/transaction"
    transaction.mkdir()
    (transaction / "db.sqlite3").write_bytes(b"previous recovery snapshot")
    (host.root / "var/lib/bunkerweb/db.sqlite3").write_bytes(b"corrupt database")
    result = host.run("beforeInstall.sh", "upgrade", "1.7.0")
    assert result.returncode != 0
    assert (transaction / "db.sqlite3").read_bytes() == b"previous recovery snapshot"


@pytest.mark.parametrize("state", ["running", "enabled-stopped", "disabled"])
def test_bare_upgrade_preserves_api_enablement_and_activity(host, state):
    if state == "running":
        host.active("bunkerweb-api")
    elif state == "enabled-stopped":
        (host.root / "enabled-bunkerweb-api").touch()
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert (host.root / "enabled-bunkerweb-api").exists() == (state != "disabled")
    assert (host.root / "active-bunkerweb-api").exists() == (state == "running")


def test_a_1_6_upgrade_writes_the_token_before_any_unit_starts(host):
    conf = host.root / "etc/bunkerweb"
    (conf / "variables.env").write_text("SERVER_NAME=www.example.com\n")
    (conf / "api.env").write_text("API_TOKEN=token-of-1.6\nLISTEN_PORT=9999\n")
    units = [unit for unit in UNITS if unit != "bunkerweb"]
    for unit in units:
        host.active(unit)
    stub = host.bin / "systemctl"
    shebang, body = stub.read_text().split("\n", 1)
    check = (
        'grep -qx "API_TOKEN=token-of-1.6" "$ROOT/etc/bunkerweb/variables.env" && grep -qx "API_URL=http://127.0.0.1:9999" "$ROOT/etc/bunkerweb/variables.env"'
    )
    stub.write_text(f'{shebang}\ncase "$1" in restart|start|enable) {check} || echo "$*" >> "$ROOT/too-early" ;; esac\n{body}')
    host.ok("beforeInstall.sh", "upgrade", "1.6.14")
    host.ok("postinstall.sh", "configure", "1.6.14")
    for unit in units:
        assert f"systemctl restart {unit}\n" in host.calls_text()
    assert not (host.root / "too-early").exists(), (host.root / "too-early").read_text()


def test_explicit_api_disable_survives_upgrade(host):
    host.active("bunkerweb-api")
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    host.ok("postinstall.sh", "configure", "1.7.0", SERVICE_API="no")
    assert not (host.root / "active-bunkerweb-api").exists()
    assert not (host.root / "enabled-bunkerweb-api").exists()


@pytest.mark.parametrize("rpm", [False, True])
@pytest.mark.parametrize("active", [False, True], ids=["inactive", "active"])
@pytest.mark.parametrize(
    "unit,setting",
    [("bunkerweb", "SERVICE_BUNKERWEB"), ("bunkerweb-ui", "SERVICE_UI")],
)
def test_explicit_service_disable_uses_preupgrade_activity(host, rpm, active, unit, setting):
    (host.root / "etc/os-release").write_text("ID=rhel\n" if rpm else "ID=debian\n")
    if active:
        host.active(unit)
    else:
        (host.root / f"enabled-{unit}").touch()
    host.ok("beforeInstall.sh", *(("2",) if rpm else ("upgrade", "1.7.0")))
    assert not (host.root / f"active-{unit}").exists()
    host.ok("postinstall.sh", *(("1",) if rpm else ("configure", "1.7.0")), **{setting: "no"})
    assert not (host.root / f"active-{unit}").exists()
    assert (host.root / f"enabled-{unit}").exists() == (not active)
    assert (f"systemctl disable --now {unit}\n" in host.calls_text()) == active
    assert not (host.root / "usr/share/bunkerweb/INSTALL_TYPE").exists()


@pytest.mark.parametrize("active", [False, True], ids=["inactive", "active"])
def test_explicit_scheduler_disable_takes_the_workers_down_with_it(host, active):
    units = ("bunkerweb-scheduler", "bunkerweb-worker", "bunkerweb-worker-heavy")
    for unit in units:
        if active:
            host.active(unit)
        else:
            (host.root / f"enabled-{unit}").touch()
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    host.ok("postinstall.sh", "configure", "1.7.0", SERVICE_SCHEDULER="no")
    for unit in units:
        assert not (host.root / f"active-{unit}").exists()
        assert (host.root / f"enabled-{unit}").exists() == (not active)
        assert (f"systemctl disable --now {unit}\n" in host.calls_text()) == active


def test_postinstall_retry_after_service_failure_never_replays_snapshot(host):
    for unit in UNITS:
        host.active(unit)
    db = host.wal()
    db.close()
    host.ok("beforeInstall.sh", "upgrade", "1.7.0")
    result = host.run("postinstall.sh", "configure", "1.7.0", FAIL_RESTART="bunkerweb-ui")
    assert result.returncode != 0
    live = host.root / "var/lib/bunkerweb/db.sqlite3"
    with sqlite3.connect(live) as connection:
        connection.execute("INSERT INTO settings VALUES ('new service write')")
    host.ok("postinstall.sh", "configure", "1.7.0")
    assert rows(live) == [("committed in WAL",), ("new service write",)]


def test_all_package_definitions_wire_removal_and_rpm_posttrans():
    paths = sorted(DEFINITIONS.glob("fpm-*"))
    assert len(paths) == 9
    for path in paths:
        text = path.read_text()
        assert "--before-remove /usr/share/bunkerweb/scripts/beforeRemove.sh" in text, path
        if "rhel" in path.name or "fedora" in path.name:
            assert "--rpm-posttrans /usr/share/bunkerweb/scripts/postinstall.sh" in text, path
            assert "--after-install " not in text, path
            assert "--depends logrotate" in text, path
        else:
            assert "--after-install /usr/share/bunkerweb/scripts/postinstall.sh" in text, path


@pytest.mark.parametrize("distro", ["rhel-8", "rhel-9", "rhel-10", "fedora-44"])
def test_rpm_packages_require_logrotate(distro):
    assert "--depends logrotate" in (DEFINITIONS / f"fpm-{distro}").read_text()


# --- Symlink hardening (dev 99c0221bc, 7f2c12efe, f2703f5ad): root-side maintainer scripts never follow a link ---
# planted by nginx or by a local user in a directory it can write.


def _victim(host, name="victim", mode=0o644, content="root only\n"):
    path = host.root / name
    path.write_text(content)
    path.chmod(mode)
    return path


NGINX_PATHS = ("/var/log/bunkerweb", "/var/cache/bunkerweb", "/var/tmp/bunkerweb", "/var/run/bunkerweb")


def _nginx_chmods(host):
    return [line for line in host.chmods() if any(f"{host.root}{path}" in line for path in NGINX_PATHS)]


def test_postinstall_sets_modes_inside_nginx_directories_as_nginx(host):
    """root never chmods a path nginx can swap for a link: the mode change runs with nginx's own credentials."""
    (host.root / "var/log/bunkerweb/access.log").write_text("x\n")
    (host.root / "var/log/bunkerweb/access.log").chmod(0o666)

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    lines = _nginx_chmods(host)
    assert lines, "anti-vacuity: the postinstall changed no mode in the nginx directories"
    assert not [line for line in lines if line.startswith("root ")], f"root chmod'ed through a path nginx controls: {lines}"
    for expected in ("755", "770", "2770"):
        assert any(f" {expected} " in line for line in lines), f"mode {expected} was not set: {lines}"
    assert any("u-x,g-wx,o-rwx" in line for line in host.chmods()), "the log files are no longer tightened"
    assert (host.root / "var/log/bunkerweb/access.log").stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("name", ["log/bunkerweb", "run/bunkerweb", "tmp/bunkerweb", "cache/bunkerweb"])
def test_postinstall_chmods_a_replaced_runtime_directory_only_as_nginx(host, name):
    victim = host.root / "victim-dir"
    victim.mkdir()
    link = host.root / "var" / name
    for child in link.iterdir():
        child.unlink()
    link.rmdir()
    link.symlink_to(victim)

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    lines = [line for line in host.chmods() if str(link) in line]
    assert lines, "anti-vacuity: the directory mode is no longer repaired"
    assert all(line.startswith("nginx ") for line in lines), f"root chmod'ed through the link: {lines}"


RUNTIME_DIRS = ("var/cache/bunkerweb", "var/lib/bunkerweb", "etc/bunkerweb", "var/tmp/bunkerweb", "var/run/bunkerweb", "var/log/bunkerweb")


def _record_owners(host):
    """The runtime directories are re-owned by bw_chown_tree, which runs chown through find -execdir: each call names its entries
    relative to the directory it ran in, so the stub records that directory as well."""
    host.stub("chown", 'echo "chown $* @ $PWD" >> "$CALLS"\n[ "$1" != -R ] || shift\n[ "$#" -ge 2 ]')


def _reowned(host):
    """Absolute paths handed to nginx by the runtime-directory step (see _record_owners)."""
    owned = set()
    for line in host.calls_text().splitlines():
        if line.startswith("chown -h nginx:nginx -- ") and " @ " in line:
            names, cwd = line.removeprefix("chown -h nginx:nginx -- ").split(" @ ")
            owned.update(Path(cwd, name) for name in names.split())
    return owned


@pytest.mark.parametrize("name", RUNTIME_DIRS)
def test_postinstall_leaves_a_runtime_link_and_its_target_alone(host, name):
    """An administrator's link (root-owned) must come out of an upgrade still root-owned.

    `chown -R nginx:nginx <link>` re-owns the link itself, and the wrappers trust a link only while root owns it: the
    upgrade made a valid link refuse to start. The target is the administrator's layout and is not re-owned either."""
    _record_owners(host)
    target = host.root / "admin-target"
    target.mkdir()
    link = host.root / name
    shutil.rmtree(link)
    link.symlink_to(target)

    result = host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    owned = _reowned(host)
    assert not {path for path in owned if link in (path, *path.parents) or target in (path, *path.parents)}, f"the link or its target was re-owned: {owned}"
    assert link.is_symlink() and link.resolve() == target.resolve()
    assert "is a symbolic link, leaving it" in result.stdout + result.stderr
    for other in RUNTIME_DIRS:
        if other != name:
            assert host.root / other in owned, f"anti-vacuity: {other} is no longer re-owned: {owned}"


def test_postinstall_succeeds_when_all_runtime_paths_are_links(host):
    _record_owners(host)
    protected = set()
    for name in RUNTIME_DIRS:
        link = host.root / name
        target = link.with_name("admin-target")
        link.rename(target)
        link.symlink_to(target)
        protected.update((str(link), str(target)))

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert protected.isdisjoint(str(path) for path in _reowned(host))


@pytest.mark.skipif(os.geteuid() == 0, reason="needs a runner that does not own /usr/share")
def test_a_link_to_a_path_nginx_does_not_own_only_warns(host):
    """The unprivileged test user stands for nginx: it cannot chmod what it does not own, and the postinstall goes on."""
    link = host.root / "var/log/bunkerweb"
    for child in link.iterdir():
        child.unlink()
    link.rmdir()
    link.symlink_to("/usr/share")
    before = Path("/usr/share").stat().st_mode

    result = host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert Path("/usr/share").stat().st_mode == before
    assert "could not set mode" in result.stderr + result.stdout


def test_a_fresh_install_does_not_create_or_chmod_through_planted_env_links(host):
    created = host.root / "etc/created-as-root"
    secret = _victim(host, "secret", 0o600, "ROOT_ONLY_SECRET\n")
    (host.root / "etc/bunkerweb/ui.env").symlink_to(created)
    (host.root / "etc/bunkerweb/variables.env").symlink_to(secret)

    host.ok("postinstall.sh", "configure")

    assert not created.exists(), "root created the file behind the dangling link"
    assert secret.read_text() == "ROOT_ONLY_SECRET\n" and secret.stat().st_mode & 0o777 == 0o600, "root wrote or chmod'ed through the link"
    ui_env = host.root / "etc/bunkerweb/ui.env"
    assert ui_env.is_file() and not ui_env.is_symlink() and ui_env.stat().st_mode & 0o777 == 0o660


def test_a_fresh_install_still_writes_the_default_variables_env(host):
    host.ok("postinstall.sh", "configure")

    config = host.root / "etc/bunkerweb/variables.env"
    assert config.is_file() and "UI_HOST=http://127.0.0.1:7000" in config.read_text()
    assert config.stat().st_mode & 0o777 == 0o660
    assert (host.root / "etc/bunkerweb/ui.env").is_file()


def test_preinstall_does_not_snapshot_through_a_symlink(host):
    secret = _victim(host, "secret", 0o600, "ROOT_ONLY_SECRET\n")
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    (host.root / "etc/bunkerweb/ui.env").symlink_to(secret)
    other = host.root / "other.sqlite3"
    with sqlite3.connect(other) as db:
        db.execute("CREATE TABLE settings (value TEXT)")
        db.execute("INSERT INTO settings VALUES ('another database')")
    (host.root / "var/lib/bunkerweb/db.sqlite3").symlink_to(other)

    result = host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")

    transaction = host.root / "var/backups/bunkerweb/transaction"
    assert (transaction / "variables.env").read_text() == "CURRENT=yes\n", "anti-vacuity: a regular file is still snapshotted"
    assert (transaction / "variables.env").stat().st_mode & 0o777 == 0o600
    assert not (transaction / "ui.env").exists(), "the file behind the link was copied into the snapshot"
    assert not (transaction / "db.sqlite3").exists(), "the database behind the link was copied into the snapshot"
    assert not any("ROOT_ONLY_SECRET" in p.read_text() for p in transaction.rglob("*") if p.is_file() and p.suffix != ".sqlite3")
    assert "symbolic link" in result.stderr


def test_a_linked_env_file_is_never_handed_to_nginx_by_the_restore(host):
    secret = _victim(host, "secret", 0o600, "ROOT_ONLY_SECRET\n")
    (host.root / "etc/bunkerweb/api.env").symlink_to(secret)
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")
    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert secret.read_text() == "ROOT_ONLY_SECRET\n" and secret.stat().st_mode & 0o777 == 0o600
    assert (host.root / "etc/bunkerweb/api.env").is_symlink(), "the administrator's link must stay"
    assert "ROOT_ONLY_SECRET" not in "".join(p.read_text() for p in (host.root / "var/backups/bunkerweb").rglob("*") if p.is_file())


def test_preinstall_does_not_chmod_a_link_left_in_var_tmp(host):
    victim = _victim(host, "victim", 0o644)
    (host.root / "var/tmp/variables.env").symlink_to(victim)
    (host.root / "var/tmp/ui.env").write_text("OLD=1\n")
    (host.root / "var/tmp/ui.env").chmod(0o644)

    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")

    assert victim.stat().st_mode & 0o777 == 0o644, "root chmod'ed the file behind the link"
    assert (host.root / "var/tmp/variables.env").is_symlink()
    moved = list((host.root / "var/backups/bunkerweb").rglob("legacy-ui.env"))
    assert len(moved) == 1 and moved[0].stat().st_mode & 0o777 == 0o600, "anti-vacuity: a regular legacy backup is still quarantined and tightened"


def test_restore_stages_the_copy_outside_the_nginx_directory(host):
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    (host.root / "var/lib/bunkerweb/db.sqlite3").write_bytes(b"")
    with sqlite3.connect(host.root / "var/lib/bunkerweb/db.sqlite3") as db:
        db.execute("CREATE TABLE settings (value TEXT)")
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")
    real_cp = shutil.which("cp")
    host.stub("cp", f'echo "${{@: -1}}" >> "$ROOT/cp-destinations"\nexec {real_cp} "$@"')
    (host.root / "etc/bunkerweb/variables.env").write_text("PAYLOAD=yes\n")

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    destinations = (host.root / "cp-destinations").read_text().splitlines()
    assert destinations, "the restore no longer goes through cp"
    for destination in destinations:
        assert "/etc/bunkerweb/" not in destination and "/var/lib/bunkerweb/" not in destination, f"root opened a path nginx controls: {destination}"
    assert _restored_env(host) == "CURRENT=yes\n"
    assert "chown root:nginx" in host.calls_text()
    assert not list((host.root / "etc").glob(".bw-stage.*")) and not list((host.root / "var/lib").glob(".bw-stage.*"))


def test_restore_replaces_a_link_planted_at_the_target(host):
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")
    victim = _victim(host, "victim", 0o600)
    config = host.root / "etc/bunkerweb/variables.env"
    config.unlink()
    config.symlink_to(victim)

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert victim.read_text() == "root only\n" and victim.stat().st_mode & 0o777 == 0o600
    assert config.is_file() and not config.is_symlink() and _restored_env(host) == "CURRENT=yes\n"


def test_postinstall_never_chmods_a_legacy_backup_where_it_was_left(host):
    """A /var/tmp backup is moved into the root-only backup directory first: a link planted under its name is never followed."""
    victim = _victim(host, "victim", 0o644)
    (host.root / "var/tmp/ui.env").symlink_to(victim)
    (host.root / "var/tmp/variables.env").write_text("OLD=1\n")
    (host.root / "var/tmp/variables.env").chmod(0o644)
    (host.root / "var/tmp/api.env").symlink_to(host.root / "does-not-exist")

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert victim.stat().st_mode & 0o777 == 0o644, "root chmod'ed the file behind the link"
    assert not [line for line in host.chmods() if f"{host.root}/var/tmp/" in line and "bunkerweb" not in line], host.chmods()
    for name in ("ui.env", "api.env"):
        assert not (host.root / "var/tmp" / name).is_symlink(), "the planted link should be gone"
    assert not list((host.root / "var/backups/bunkerweb").rglob("legacy-ui.env")), "a link must not be archived as a backup"
    kept = list((host.root / "var/backups/bunkerweb").rglob("legacy-variables.env"))
    assert (
        len(kept) == 1 and kept[0].read_text() == "OLD=1\n" and kept[0].stat().st_mode & 0o777 == 0o600
    ), "anti-vacuity: a real backup is still archived and tightened"


def test_postinstall_never_chmods_a_directory_left_in_place_of_a_legacy_backup(host):
    (host.root / "var/tmp/db.sqlite3").mkdir()
    (host.root / "var/tmp/db.sqlite3/inner").write_text("x\n")

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert not list((host.root / "var/backups/bunkerweb").rglob("legacy-db.sqlite3")), "a directory must not be archived as a backup"


def test_a_planted_upgrade_marker_does_not_turn_a_fresh_install_into_an_upgrade(host):
    (host.root / "var/tmp/bunkerweb_upgrade").touch()

    host.ok("postinstall.sh", "configure")

    assert (host.root / "enabled-bunkerweb-scheduler").exists(), "a fresh install must enable the scheduler whatever sits in /var/tmp"
    assert not (host.root / "var/tmp/bunkerweb_upgrade").exists(), "the stale marker should be cleaned"


def test_postinstall_never_creates_the_file_behind_a_planted_upgrade_marker(host):
    target = host.root / "etc/created-as-root"
    (host.root / "var/tmp/bunkerweb_upgrade").symlink_to(target)

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert not target.exists(), "root created the file behind the marker link"
    assert not (host.root / "var/tmp/bunkerweb_upgrade").is_symlink(), "the planted link should be removed"


def test_a_marker_planted_in_var_tmp_cannot_force_the_scheduler_on_at_upgrade(host):
    (host.root / "var/tmp/bunkerweb_enable_scheduler").touch()
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")

    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert not (host.root / "enabled-bunkerweb-scheduler").exists()
    assert not (host.root / "active-bunkerweb-scheduler").exists()
    assert not (host.root / "var/tmp/bunkerweb_enable_scheduler").exists(), "the stale marker should be cleaned"


def test_an_upgrade_from_1512_or_older_still_enables_the_scheduler_through_the_root_only_transaction(host):
    host.stub("dpkg", '[ "$1" = --compare-versions ] && exit 0\nexit 1')
    (host.root / "usr/share/bunkerweb/VERSION").write_text("1.5.11\n")

    host.ok("beforeInstall.sh", "upgrade", "1.5.11")

    assert not (host.root / "var/tmp/bunkerweb_enable_scheduler").exists(), "the flag must not be written where any user can plant it"
    transaction = host.root / "var/backups/bunkerweb/transaction"
    assert (transaction / "enable_scheduler").exists()
    assert transaction.stat().st_mode & 0o777 == 0o700

    host.ok("postinstall.sh", "configure", "1.5.11")

    assert (host.root / "enabled-bunkerweb-scheduler").exists() and (host.root / "active-bunkerweb-scheduler").exists()
    assert "systemctl enable --now bunkerweb-scheduler\n" in host.calls_text()


def test_a_current_upgrade_does_not_enable_a_scheduler_that_was_not_running(host):
    """Anti-vacuity: the legacy flag is the only way an upgrade turns the scheduler on."""
    host.stub("dpkg", "exit 1")
    host.ok("beforeInstall.sh", "upgrade", "1.6.18~rc3")
    host.ok("postinstall.sh", "configure", "1.6.18~rc3")

    assert not (host.root / "enabled-bunkerweb-scheduler").exists()


def test_a_failed_api_token_write_stops_postinstall_before_any_unit_starts(host):
    """The token write sits in a pipeline: the helper's `exit` only left that subshell, so services started without a token."""
    (host.root / "etc/bunkerweb/variables.env").write_text("CURRENT=yes\n")
    # An upgrade only provisions a token on a host that runs a scheduler.
    (host.root / "enabled-bunkerweb-scheduler").touch()
    # Only the staged copy of variables.env fails to take its owner; every other chown keeps working.
    host.stub("chown", 'echo "chown $*" >> "$CALLS"\n[ "$1" != -R ] || shift\ncase "$2" in */.bw-stage.*/file) exit 1 ;; esac\n[ "$#" -ge 2 ]')

    result = host.run("postinstall.sh", "configure", "1.7.0")

    assert result.returncode != 0, result.stdout + result.stderr
    assert "Error from command : bw_write_file" in result.stdout
    assert "systemctl daemon-reload\n" not in host.calls_text()
    assert " --now " not in host.calls_text(), "no unit may be enabled or started once the token write failed"
    assert (host.root / "etc/bunkerweb/variables.env").read_text() == "CURRENT=yes\n"
