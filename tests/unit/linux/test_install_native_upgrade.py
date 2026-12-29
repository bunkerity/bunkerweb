"""Exercise the native Easy Install upgrade entry point with package and service doubles."""

from tomllib import loads as load_toml

import pytest
from _installer_single import installer_text
from _t7_helpers import bash, retarget

TEXT = installer_text()
HARNESS = r"""
source "$1" --yes --no-tui --version "$2" ${NO_API:+--no-api}
TEST_DISTRO_ID=$3 TEST_DISTRO_VERSION=$4 TEST_DISTRO_CODENAME=$5
check_root() { :; }
tui_init() { :; }
detect_architecture() { :; }
ask_deployment_platform() { :; }
_bw_state_load_and_prompt() { :; }
detect_os() {
    DISTRO_ID=$TEST_DISTRO_ID
    DISTRO_VERSION=$TEST_DISTRO_VERSION
    DISTRO_CODENAME=$TEST_DISTRO_CODENAME
}
perform_upgrade_backup() {
    echo "backup $INSTALL_TYPE"
    if [ "$CHANGE_LOCKS" = 1 ]; then cp "$SERVICE_STATE/changed-locks" "$LOCK_FILE"; fi
}
show_final_info() { echo "finished $INSTALL_TYPE"; }
apt-cache() {
    printf 'Package: bunkerweb\nVersion: %s\n' "$BUNKERWEB_VERSION"
    if [ -n "$PIN" ]; then
        printf 'Depends: bash, nginx (= %s), curl\n' "$PIN"
    fi
}
package_transaction() {
    echo "transaction $*"
    case " $* " in
        *' --download-only '*|*' --downloadonly '*) [ "$FAILURE" != preflight ] ;;
        *)
            echo "package SERVICE_API=$(printenv SERVICE_API)"
            if [ "$FAILURE" = install ]; then echo "$INSTALL_LEAVES" > "$SERVICE_STATE/pkgstate"; return 1; fi
            echo new > "$SERVICE_STATE/pkgstate" ;;
    esac
}
package_state() { cat "$SERVICE_STATE/pkgstate" 2>/dev/null || echo old; }
dpkg-query() {
    local state; state=$(package_state)
    local bw=$BUNKERWEB_VERSION nginx=${PIN:-1.30.7-1~noble} flag=ii
    case "$state" in
        old) bw=1.6.17; nginx=1.30.5-1 ;;
        partial) nginx=1.30.5-1 ;;
        epoch) nginx=1:$nginx ;;
        release) nginx=$nginx+1 ;;
        halfconfigured) flag=iF ;;
        unreadable) return 1 ;;
    esac
    printf 'bunkerweb %s %s \nnginx %s ii \n' "$bw" "$flag" "$nginx"
}
rpm() {
    local state; state=$(package_state)
    local bw="0:$BUNKERWEB_VERSION-1" nginx="${PIN:-1.30.7}-1"
    case "$state" in
        old) bw=0:1.6.17-1; nginx=2:1.30.5-1 ;;
        partial) nginx=2:1.30.5-1 ;;
        epoch) nginx=9:${PIN#*:}-1 ;;
        release) nginx=${PIN:-1.30.7}-2 ;;
        unreadable) echo 'package nginx is not installed'; return 1 ;;
    esac
    printf 'bunkerweb %s\nnginx %s\n' "$bw" "$nginx"
}
apt-get() {
    case " $* " in *' install '*) package_transaction "$@" ;; esac
}
apt() { apt-get "$@"; }
apt-mark() {
    echo "apt-mark $*"
    case "$1" in
        showhold) cat "$HOLD_FILE"; return ;;
        unhold) printf 'other\n' > "$HOLD_FILE" ;;
        hold)
            if [ "$FAILURE" = pin ] && [ "$*" = 'hold bunkerweb nginx' ]; then return 42; fi
            if [ "$INTERRUPT" = pin ] && [ "$*" = 'hold bunkerweb nginx' ]; then kill -TERM $$; fi
            shift; printf '%s\n' other "$@" > "$HOLD_FILE" ;;
    esac
}
dnf() {
    case " $* " in
        ' --version ')
            if [ "$DISTRO_ID" = fedora ]; then echo 'dnf5 version 5.2.0'; else echo '4.14.0'; fi ;;
        *' repoquery '*--queryformat*)
            [ "$RESOLVE" = fail ] && return 1
            printf 'bunkerweb 0:%s-1\nnginx %s-1\n' "$BUNKERWEB_VERSION" "${PIN:-1.30.7}" ;;
        *' repoquery '*) if [ -n "$PIN" ]; then printf 'bash\nnginx = %s\n' "$PIN"; fi ;;
        ' versionlock delete '*) cp "$SERVICE_STATE/unrelated-locks" "$LOCK_FILE" ;;
        ' versionlock add '*)
            cat "$SERVICE_STATE/bunkerweb-pin" >> "$LOCK_FILE"
            if [ "$FAILURE" = pin ]; then return 42; fi
            if [ "$INTERRUPT" = pin ]; then kill -TERM $$; fi
            cat "$SERVICE_STATE/nginx-pin" >> "$LOCK_FILE" ;;
        *' install '*) package_transaction "$@" ;;
    esac
}
systemctl() {
    case "$*" in
        'list-unit-files bunkerweb-scheduler.service') echo 'bunkerweb-scheduler.service enabled enabled' ;;
        'is-active --quiet bunkerweb-ui'|'is-active --quiet bunkerweb-scheduler')
            [ ! -f "$SERVICE_STATE/$3" ] ;;
        'is-active --quiet bunkerweb-api') [ -n "$API_ACTIVE" ] && [ ! -f "$SERVICE_STATE/$3" ] ;;
        'disable --now bunkerweb-api') echo 'disable bunkerweb-api' ;;
        'is-active --quiet '*) return 3 ;;
        'stop '*)
            echo "stop $2"; touch "$SERVICE_STATE/$2"
            if [ "$FAIL_STOP" = "$2" ]; then return 44; fi ;;
        'start '*)
            echo "start $2"
            if [ "$FAIL_START" = 1 ] && [ "$2" = bunkerweb-scheduler ]; then return 43; fi
            rm "$SERVICE_STATE/$2"
            if [ "$INTERRUPT" = "start:$2" ]; then kill -TERM $$; fi ;;
        *) return 1 ;;
    esac
}
if [ "$FAILURE" = concurrent ]; then
    exec 8>>"$SERVICE_STATE/run/bunkerweb-easy-install-upgrade.lock"
    flock -n 8
fi
main
"""


DNF5_HEADER = 'version = "1.0"\n'


def _dnf5_lock(name, version):
    return f'\n[[packages]]\nname = "{name}"\n[[packages.conditions]]\nkey = "evr"\ncomparator = "="\nvalue = "{version}"\n'


DNF5_TARGETS = (
    _dnf5_lock("bunkerweb", "1.6.17-1")
    + _dnf5_lock("nginx", "2:1.30.5-1")
    + '[[packages.conditions]]\nkey = "arch"\ncomparator = "!="\nvalue = "i686"\n'
    + _dnf5_lock("nginx", "2:1.30.6-2")
)
DNF5_UNRELATED = _dnf5_lock("nginx-mod-stream", "2:1.30.5-1") + _dnf5_lock("curl", "1-1")
DNF5_CHANGED = (
    _dnf5_lock("nginx-mod-stream", "2:1.30.6-1")
    + _dnf5_lock("nginx-*", "2:1.30.6-1")
    + _dnf5_lock("bash", "2-1").replace('name = "bash"', '"name" = \'bash\'\ncomment = """Preserve this description.\n[[packages]]\nname = \'nginx\'\n"""')
)
DNF4_TARGETS = "bunkerweb-0:1.6.17-1.*\n!nginx-2:1.30.6-1.i686\nnginx-1.30.5-1.x86_64\n"
DNF4_UNRELATED = "nginx-mod-stream-2:1.30.5-1.*\ncurl-0:1-1.*\n"
DNF4_CHANGED = "nginx-mod-stream-2:1.30.6-1.*\n!nginx-1helper-0:2-1.*\nnginx-*-2:1.30.6-1.*\n2:nginx-1.30.7-1.x86_64\nbash-0:2-1.*\n"


def _lock_entries(distro, contents):
    if distro == "fedora":
        return load_toml(contents).get("packages", [])
    return sorted(line for line in contents.splitlines() if line.strip() and not line.startswith("#"))


def _upgrade(
    tmp_path,
    distro,
    release,
    codename,
    target,
    pin,
    failure="",
    *,
    change_locks=False,
    fail_start=False,
    leaves="old",
    fail_stop="",
    installed_version="1.6.17",
    interrupt="",
    resolve="",
    no_api=False,
    api_active=False,
):
    script = tmp_path / "installer.sh"
    script.write_text(retarget(TEXT.removesuffix('main "$@"\n'), tmp_path, "/etc/dnf", "/usr/share/bunkerweb", "/run"), encoding="utf-8")
    (tmp_path / "run").mkdir()
    installed = tmp_path / "usr/share/bunkerweb"
    installed.mkdir(parents=True)
    (installed / "VERSION").write_text(f"{installed_version}\n", encoding="utf-8")
    (installed / "INSTALL_TYPE").write_text("manager\n", encoding="utf-8")
    dnf_dir = tmp_path / "etc/dnf"
    dnf_plugins = dnf_dir / "plugins"
    dnf_plugins.mkdir(parents=True)
    (dnf_dir / "dnf.conf").write_text(f"[main]\npluginconfpath={dnf_plugins}\n", encoding="utf-8")
    locks = dnf_dir / "versionlock.toml" if distro == "fedora" else dnf_plugins / "custom.list"
    if distro == "fedora":
        original_locks = DNF5_HEADER + DNF5_UNRELATED + DNF5_TARGETS
        config_fixtures = {
            "unrelated-locks": DNF5_HEADER + DNF5_UNRELATED,
            "changed-locks": DNF5_HEADER + DNF5_CHANGED,
            "bunkerweb-pin": _dnf5_lock("bunkerweb", f"{target}-1"),
            "nginx-pin": _dnf5_lock("nginx", f"{pin}-1"),
        }
    else:
        original_locks = DNF4_UNRELATED + DNF4_TARGETS
        config_fixtures = {
            "unrelated-locks": DNF4_UNRELATED,
            "changed-locks": DNF4_CHANGED,
            "bunkerweb-pin": f"bunkerweb-0:{target}-1.*\n",
            "nginx-pin": f"nginx-{pin}-1.*\n",
        }
    for name, contents in config_fixtures.items():
        (tmp_path / name).write_text(contents, encoding="utf-8")
    locks.write_text(original_locks, encoding="utf-8")
    (dnf_plugins / "versionlock.conf").write_text(f"[main]\nenabled=1\nlocklist={locks}\n", encoding="utf-8")
    holds = tmp_path / "holds"
    holds.write_text("other\nnginx\n", encoding="utf-8")
    result = bash(
        HARNESS,
        str(script),
        target,
        distro,
        release,
        codename,
        env={
            "PATH": "/usr/bin:/bin",
            "NO_COLOR": "1",
            "FAILURE": failure,
            "CHANGE_LOCKS": str(int(change_locks)),
            "FAIL_START": str(int(fail_start)),
            "FAIL_STOP": fail_stop,
            "INSTALL_LEAVES": leaves,
            "INTERRUPT": interrupt,
            "RESOLVE": resolve,
            "PIN": pin,
            "NO_API": "1" if no_api else "",
            "API_ACTIVE": "1" if api_active else "",
            "LOCK_FILE": str(locks),
            "HOLD_FILE": str(holds),
            "SERVICE_STATE": str(tmp_path),
        },
    )
    return result, holds.read_text(encoding="utf-8"), locks.read_text(encoding="utf-8"), original_locks


@pytest.mark.parametrize(
    ("distro", "release", "codename", "target", "pin", "expected"),
    [
        ("debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", "bunkerweb=1.6.18 nginx=1.30.8-1~bookworm"),
        ("ubuntu", "24.04", "noble", "1.6.18", "", "bunkerweb=1.6.18 nginx=1.30.7-1~noble"),
        ("fedora", "44", "", "1.6.18~rc2", "2:1.30.4", "bunkerweb-1.6.18~rc2 nginx-2:1.30.4"),
        ("rocky", "9.7", "", "1.6.18", "2:1.30.8", "bunkerweb-1.6.18 nginx-2:1.30.8"),
    ],
)
def test_native_upgrade_resolves_and_installs_the_pair(tmp_path, distro, release, codename, target, pin, expected):
    result, _, _, _ = _upgrade(tmp_path, distro, release, codename, target, pin)
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout.splitlines()
    transactions = [line for line in output if line.startswith("transaction ")]
    assert len(transactions) == 2 and all(line.endswith(expected) for line in transactions), output
    assert "--download" in transactions[0]
    assert output.index(transactions[0]) < output.index("backup manager") < output.index("stop bunkerweb-ui") < output.index(transactions[1])
    assert [line for line in output if line.startswith(("stop ", "start "))] == [
        "stop bunkerweb-ui",
        "stop bunkerweb-scheduler",
        "start bunkerweb-scheduler",
        "start bunkerweb-ui",
    ]


@pytest.mark.parametrize(
    ("distro", "release", "codename", "pin"),
    [("debian", "12", "bookworm", "1.30.8-1~bookworm"), ("fedora", "44", "", "2:1.30.7"), ("rocky", "9.7", "", "2:1.30.8")],
)
@pytest.mark.parametrize("failure", ["preflight", "install"])
def test_native_upgrade_failure_preserves_original_pins(tmp_path, distro, release, codename, pin, failure):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, failure)
    assert result.returncode != 0, result.stdout + result.stderr
    assert any(line.startswith("transaction ") and "--download" in line for line in result.stdout.splitlines()), result.stdout + result.stderr
    assert holds == "other\nnginx\n"
    assert _lock_entries(distro, locks) == _lock_entries(distro, original_locks)
    assert ("stop bunkerweb-ui" in result.stdout) == (failure == "install")


@pytest.mark.parametrize(
    ("distro", "release", "codename", "pin", "command"),
    [
        ("debian", "12", "bookworm", "1.30.8-1~bookworm", "apt-mark hold"),
        ("fedora", "44", "", "2:1.30.7", "dnf versionlock add"),
        ("rocky", "9.7", "", "2:1.30.8", "dnf versionlock add"),
    ],
)
def test_native_upgrade_attempts_all_restarts_when_pinning_fails(tmp_path, distro, release, codename, pin, command):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, "pin", fail_start=True)
    output = result.stdout.splitlines()
    assert [line for line in output if line.startswith("start ")] == ["start bunkerweb-scheduler", "start bunkerweb-ui"], output
    assert result.returncode == 42, result.stdout + result.stderr
    assert f"Command failed: {command} bunkerweb nginx" in result.stdout + result.stderr
    assert "Command failed: systemctl start bunkerweb-scheduler" in result.stdout + result.stderr
    assert "finished manager" not in result.stdout
    assert not (tmp_path / "bunkerweb-ui").exists()
    assert holds == "other\nnginx\n"
    assert _lock_entries(distro, locks) == _lock_entries(distro, original_locks)


@pytest.mark.parametrize(("distro", "release", "pin"), [("rocky", "9.7", "2:1.30.8"), ("fedora", "44", "2:1.30.7")])
@pytest.mark.parametrize("failure", ["install", "pin"])
def test_native_upgrade_dnf_rollback_preserves_concurrent_lock_changes(tmp_path, distro, release, pin, failure):
    result, _, locks, _ = _upgrade(tmp_path, distro, release, "", "1.6.18", pin, failure, change_locks=True)
    assert result.returncode != 0, result.stdout + result.stderr
    expected = DNF5_HEADER + DNF5_CHANGED + DNF5_TARGETS if distro == "fedora" else DNF4_CHANGED + DNF4_TARGETS
    assert _lock_entries(distro, locks) == _lock_entries(distro, expected)


def test_native_upgrade_refuses_a_second_concurrent_upgrade(tmp_path):
    result, holds, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", "concurrent")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "transaction " not in result.stdout
    assert "stop bunkerweb-ui" not in result.stdout
    assert holds == "other\nnginx\n"


DISTROS = [
    ("debian", "12", "bookworm", "1.30.8-1~bookworm"),
    ("fedora", "44", "", "2:1.30.7"),
    ("rocky", "9.7", "", "2:1.30.8"),
]
UNVERIFIED_PAIR = "could not verify which BunkerWeb and NGINX packages are installed (the previous pair, the new pair, or a mix)"
RECOVERY_COMMAND = {"debian": "dpkg --configure -a", "fedora": "dnf check", "rocky": "dnf check"}


def _starts(result):
    return [line for line in result.stdout.splitlines() if line.startswith("start ")]


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
def test_failed_install_with_the_old_packages_still_in_place_restarts_the_stopped_units(tmp_path, distro, release, codename, pin):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, "install", leaves="old")
    assert result.returncode == 1, result.stdout + result.stderr
    assert _starts(result) == ["start bunkerweb-scheduler", "start bunkerweb-ui"], result.stdout
    assert not (tmp_path / "bunkerweb-ui").exists() and not (tmp_path / "bunkerweb-scheduler").exists()
    assert holds == "other\nnginx\n"
    assert _lock_entries(distro, locks) == _lock_entries(distro, original_locks)


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
def test_failed_install_with_the_new_packages_in_place_restarts_the_stopped_units(tmp_path, distro, release, codename, pin):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, "install", leaves="new")
    assert result.returncode == 1, result.stdout + result.stderr
    assert _starts(result) == ["start bunkerweb-scheduler", "start bunkerweb-ui"], result.stdout
    assert holds == "other\nnginx\n"
    assert _lock_entries(distro, locks) == _lock_entries(distro, original_locks)
    assert ("name the previous versions" in result.stdout + result.stderr) == (distro != "debian")


@pytest.mark.parametrize(
    ("distro", "release", "codename", "pin", "leaves"),
    [(*row, leaves) for row in DISTROS for leaves in ("partial", "unreadable")] + [("debian", "12", "bookworm", "1.30.8-1~bookworm", "halfconfigured")],
)
def test_failed_install_with_a_partial_transaction_leaves_the_units_and_prints_recovery_steps(tmp_path, distro, release, codename, pin, leaves):
    result, holds, locks, _ = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, "install", leaves=leaves)
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert _starts(result) == [], output
    assert RECOVERY_COMMAND[distro] in output and "systemctl start bunkerweb-scheduler bunkerweb-ui" in output, output
    assert UNVERIFIED_PAIR in output and "stopped part way" not in output, output
    if distro == "debian":
        assert holds == "other\n" and "apt-mark hold bunkerweb nginx" in output, output
    else:
        # The lifted locks stay lifted: restoring the old ones would block the recovery install.
        expected = DNF5_HEADER + DNF5_UNRELATED if distro == "fedora" else DNF4_UNRELATED
        assert _lock_entries(distro, locks) == _lock_entries(distro, expected)
        assert "dnf versionlock add bunkerweb nginx" in output and "original versionlocks" in output, output


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
def test_failed_stop_restarts_the_units_stopped_so_far(tmp_path, distro, release, codename, pin):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, fail_stop="bunkerweb-scheduler")
    assert result.returncode == 1, result.stdout + result.stderr
    assert len([line for line in result.stdout.splitlines() if line.startswith("transaction ")]) == 1, result.stdout
    assert _starts(result) == ["start bunkerweb-scheduler", "start bunkerweb-ui"], result.stdout
    assert holds == "other\nnginx\n"
    assert _lock_entries(distro, locks) == _lock_entries(distro, original_locks)


def test_failed_start_during_recovery_does_not_hide_the_failed_install(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", "install", fail_start=True, leaves="old")
    assert result.returncode == 1, result.stdout + result.stderr
    assert _starts(result) == ["start bunkerweb-scheduler", "start bunkerweb-ui"], result.stdout


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
@pytest.mark.parametrize(("installed", "target"), [("1.6.18", "1.6.17"), ("1.6.18", "1.6.18~rc3")])
def test_native_install_refuses_a_downgrade_before_any_change(tmp_path, distro, release, codename, pin, installed, target):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, target, pin, installed_version=installed)
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert f"BunkerWeb {installed} is installed, and {target} is older" in output and "database is not rolled back" in output, output
    assert "upgrading#rollback" in output, output
    assert not any(line.startswith(("transaction ", "backup ", "stop ", "start ", "apt-mark ", "finished ")) for line in result.stdout.splitlines()), output
    assert "Upgrade will be attempted" not in output
    assert holds == "other\nnginx\n"
    assert locks == original_locks


@pytest.mark.parametrize(("installed", "target"), [("1.6.18~rc3", "1.6.18"), ("1.6.17", "1.6.18"), ("unknown", "1.6.18")])
def test_native_install_still_upgrades_when_the_target_is_not_older(tmp_path, installed, target):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", target, "1.30.8-1~bookworm", installed_version=installed)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Refusing to downgrade" not in result.stdout + result.stderr
    assert "finished manager" in result.stdout


def test_native_install_with_the_installed_version_requested_is_a_no_op(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", installed_version="1.6.18")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Nothing to do" in result.stdout and "transaction " not in result.stdout


PACKAGE_IDENTITY = {"debian": ("1.6.18", "1.30.8-1~bookworm"), "fedora": ("0:1.6.18-1", "2:1.30.7-1"), "rocky": ("0:1.6.18-1", "2:1.30.8-1")}


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
@pytest.mark.parametrize("leaves", ["epoch", "release"])
def test_failed_install_with_the_target_version_under_another_epoch_or_release_is_not_the_target(tmp_path, distro, release, codename, pin, leaves):
    result, _, _, _ = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, "install", leaves=leaves)
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert _starts(result) == [], output
    assert RECOVERY_COMMAND[distro] in output and "systemctl start bunkerweb-scheduler bunkerweb-ui" in output, output
    assert UNVERIFIED_PAIR in output and "stopped part way" not in output, output
    bunkerweb, nginx = PACKAGE_IDENTITY[distro]
    separator = "=" if distro == "debian" else "-"
    assert f"bunkerweb{separator}{bunkerweb} nginx{separator}{nginx}" in output, output


def test_failed_install_with_an_unresolvable_rpm_target_is_left_to_manual_recovery(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "rocky", "9.7", "", "1.6.18", "2:1.30.8", "install", leaves="new", resolve="fail")
    output = result.stdout + result.stderr
    assert result.returncode == 1 and _starts(result) == [], output
    assert "dnf install -y --allowerasing bunkerweb-1.6.18 nginx-2:1.30.8" in output, output
    assert UNVERIFIED_PAIR in output and "stopped part way" not in output, output


def _interrupted(result, starts):
    output = result.stdout + result.stderr
    assert result.returncode == 143, output
    assert _starts(result) == starts, output
    assert "finished manager" not in result.stdout, output
    return output


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
def test_interrupt_between_the_install_and_the_first_restart_starts_the_stopped_units(tmp_path, distro, release, codename, pin):
    result, holds, locks, original_locks = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, interrupt="pin")
    _interrupted(result, ["start bunkerweb-scheduler", "start bunkerweb-ui"])
    assert not (tmp_path / "bunkerweb-ui").exists() and not (tmp_path / "bunkerweb-scheduler").exists()


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), DISTROS)
def test_interrupt_in_the_middle_of_the_restart_loop_starts_the_remaining_units_once(tmp_path, distro, release, codename, pin):
    result, _, _, _ = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, interrupt="start:bunkerweb-scheduler")
    _interrupted(result, ["start bunkerweb-scheduler", "start bunkerweb-ui"])
    assert not (tmp_path / "bunkerweb-ui").exists() and not (tmp_path / "bunkerweb-scheduler").exists()


def test_a_failing_start_after_an_interrupt_is_reported_and_does_not_stop_the_others(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", interrupt="pin", fail_start=True)
    output = _interrupted(result, ["start bunkerweb-scheduler", "start bunkerweb-ui"])
    assert "Command failed: systemctl start bunkerweb-scheduler" in output
    assert not (tmp_path / "bunkerweb-ui").exists()


@pytest.mark.parametrize(("distro", "release", "codename", "pin"), [("debian", "12", "bookworm", "1.30.8-1~bookworm"), ("rocky", "9.7", "", "2:1.30.8")])
@pytest.mark.parametrize("api_active", [False, True], ids=["inactive", "active"])
def test_native_upgrade_with_no_api_leaves_the_api_stopped_and_disabled(tmp_path, distro, release, codename, pin, api_active):
    result, _, _, _ = _upgrade(tmp_path, distro, release, codename, "1.6.18", pin, no_api=True, api_active=api_active)
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout.splitlines()
    assert "package SERVICE_API=no" in output, output
    assert output.index("package SERVICE_API=no") < output.index("disable bunkerweb-api")
    assert "start bunkerweb-api" not in output and "start bunkerweb-scheduler" in output


def test_native_upgrade_without_the_flag_restarts_an_active_api(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", api_active=True)
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout.splitlines()
    assert "package SERVICE_API=" in output and "disable bunkerweb-api" not in output
    assert "start bunkerweb-api" in output


def test_a_failed_no_api_upgrade_puts_the_api_back(tmp_path):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", "install", no_api=True, api_active=True)
    assert result.returncode != 0, result.stdout + result.stderr
    output = result.stdout.splitlines()
    assert "start bunkerweb-api" in output and "disable bunkerweb-api" not in output


@pytest.mark.parametrize("how", [{"interrupt": "pin"}, {"failure": "install", "leaves": "new"}], ids=["interrupted", "failed-after-the-install"])
def test_an_unfinished_no_api_upgrade_to_the_new_package_leaves_the_api_off(tmp_path, how):
    result, _, _, _ = _upgrade(tmp_path, "debian", "12", "bookworm", "1.6.18", "1.30.8-1~bookworm", no_api=True, api_active=True, **how)
    assert result.returncode != 0, result.stdout + result.stderr
    output = result.stdout.splitlines()
    assert "start bunkerweb-scheduler" in output and "start bunkerweb-api" not in output
    assert "disable bunkerweb-api" in output
