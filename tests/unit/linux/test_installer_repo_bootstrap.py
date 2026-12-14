"""The installer runs the package repository setup script from a private, disposable directory.

The old code downloaded to the fixed path /tmp/bunkerweb-repo.sh and ran it as root, so a local user could
pre-create or swap that path. Network and package managers are stubbed; the installer itself never runs.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("P_RELEASE_ROOT", Path(__file__).resolve().parents[3]))
SCRIPT = ROOT / "misc/install-bunkerweb.sh"


def _function(text, name):
    match = re.search(rf"^{name}\(\) [{{(]\n.*?^[)}}]\n", text, re.M | re.S)
    assert match, name
    return match.group(0)


def _run(tmp_path, kind, failure):
    shared = tmp_path / "tmp"
    shared.mkdir()
    marker = tmp_path / "planted-ran"
    planted = shared / "bunkerweb-repo.sh"
    planted.write_text(f"echo planted >> '{marker}'\n")
    text = SCRIPT.read_text()
    names = ["run_cmd", "_require_versioned_package", f"install_bunkerweb_{kind}"]
    code = "\n".join(_function(text, n) for n in names)
    helper = re.search(r"^install_bunkerweb_repository\(\) \(\n.*?^\)\n", text, re.M | re.S)
    if helper:
        code += "\n" + helper.group(0)
    # Never touch the real /tmp: point every fixed path at the sandbox directory.
    code = code.replace("/tmp/", f"{shared}/")
    called = tmp_path / "calls"
    seen = tmp_path / "seen"
    exit_trap = tmp_path / "parent-exit-trap"
    bootstrap = {
        "bootstrap": "exit 9",
        "interrupt": "kill -TERM $PPID; sleep 1",
    }.get(failure, "exit 0")
    script = f"""
        set -e
        trap 'echo parent > "{exit_trap}"' EXIT
        ENABLE_WIZARD=no
        BUNKERWEB_VERSION='1.7.0'
        DISTRO_ID=fedora
        BLUE=''; NC=''
        print_step() {{ :; }}
        print_status() {{ :; }}
        print_error() {{ echo "$*" >&2; }}
        is_rhel_family() {{ return 1; }}
        apt() {{ echo apt >> '{called}'; }}
        apt-mark() {{ :; }}
        dnf() {{ echo dnf >> '{called}'; }}
        mktemp() {{
            if [ '{failure}' = mktemp ]; then return 1; fi
            command mktemp "$@"
        }}
        curl() {{
            while [ "$1" != -o ]; do shift; done
            echo "$2" > '{seen}'
            [ '{failure}' != download ] || return 22
            printf 'echo bootstrap >> "{called}"\\n{bootstrap}\\n' > "$2"
        }}
        bash() {{
            stat -c '%a' "$(dirname "$1")" > '{tmp_path}/mode'
            command bash "$@"
        }}
        {code}
        install_bunkerweb_{kind}
    """
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return result, shared, planted, marker, called, seen, exit_trap


@pytest.mark.parametrize("kind", ["debian", "rpm"])
@pytest.mark.parametrize("failure", [None, "download", "bootstrap", "mktemp", "interrupt"])
def test_repository_bootstrap_is_private_and_cleaned_on_every_exit(tmp_path, kind, failure):
    result, shared, planted, marker, called, seen, exit_trap = _run(tmp_path, kind, failure)
    out = result.stdout + result.stderr
    assert (result.returncode == 0) is (failure is None), out
    assert not marker.exists(), "a pre-existing /tmp/bunkerweb-repo.sh was executed"
    assert list(shared.iterdir()) == [planted], "bootstrap artifacts survived: " + out
    assert exit_trap.read_text().strip() == "parent", "helper replaced the installer's EXIT trap"
    calls = called.read_text().splitlines() if called.exists() else []
    assert any(c in ("apt", "dnf") for c in calls) is (failure is None)
    if failure in (None, "bootstrap", "interrupt"):
        assert (tmp_path / "mode").read_text().strip() == "700"
        assert "bootstrap" in calls
    if seen.exists():
        assert seen.read_text().strip() != str(planted)
