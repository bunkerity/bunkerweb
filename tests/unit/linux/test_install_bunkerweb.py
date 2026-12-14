"""Easy-install dry-run selects the NGINX ABI matching BunkerWeb."""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("P_RELEASE_ROOT", Path(__file__).resolve().parents[3]))
SCRIPT = ROOT / "misc" / "install-bunkerweb.sh"


@pytest.mark.parametrize(
    ("version", "nginx"),
    [
        ("1.6.11", "1.30.2"),
        ("v1.6.10~rc5", "1.30.1"),
        ("1.6.12", "1.30.3"),
        # Releases that were on the previous default stay pinned to it once the default moves on.
        ("1.6.13", "1.30.4"),
        ("1.6.14", "1.30.4"),
        ("1.6.15", "1.30.5"),
        ("1.6.16", "1.30.5"),
        ("1.6.17", "1.30.6"),
        ("1.6.19", "1.30.8"),
        # Unknown/future version falls back to DEFAULT_NGINX_VERSION (bumped to 1.30.9).
        ("9.9.9", "1.30.9"),
        ("1.7.0~alpha", "1.30.9"),
    ],
)
def test_dry_run_resolves_nginx_version(version, nginx):
    result = subprocess.run(
        [
            "bash",
            str(SCRIPT),
            "--dry-run",
            "--yes",
            "--no-tui",
            "--version",
            version,
            "--full",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=os.environ | {"NO_COLOR": "1"},
    )
    assert f"NGINX version: {nginx}" in result.stdout


@pytest.mark.parametrize(
    ("distro", "version", "nginx"),
    [
        # Fedora 44 stable updates ship 1.30.8, so its 1.7 package is built against the nginx-1.30.8 tree.
        ("fedora", "1.7.0~alpha", "1.30.8"),
        ("fedora", "1.6.20", "1.30.8"),
        ("fedora", "1.6.19", "1.30.7"),
        ("debian", "1.7.0~alpha", "1.30.9"),
        ("rhel", "1.7.0", "1.30.9"),
        ("debian", "1.6.17", "1.30.6"),
    ],
)
def test_distro_exception_resolves_nginx_version(distro, version, nginx):
    text = SCRIPT.read_text()
    tables = re.search(r"^DEFAULT_NGINX_VERSION=.*?(?=^ENABLE_WIZARD=)", text, re.M | re.S).group(0)
    function = re.search(r"^resolve_nginx_version\(\) \{\n.*?^\}\n", text, re.M | re.S).group(0)
    script = f"set -e\nDISTRO_ID={distro}\nBUNKERWEB_VERSION='{version}'\n{tables}\n{function}\nresolve_nginx_version"
    result = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    assert result.stdout == nginx
