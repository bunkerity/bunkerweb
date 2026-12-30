"""``BUNKERWEB_INSTANCE_HOST_<n>`` and its siblings (docs/api.md) reach the database the way the scheduler runs the saver.

They are no settings: the scheduler hands them over in the environment (``build_cmd_env``), a Linux install has them in
``variables.env`` only. The script runs for real in a child process.
"""

import os
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
FINGERPRINT = "ab" * 32
DECLARED = {
    "BUNKERWEB_INSTANCE_HOST_1": "bw1",
    "BUNKERWEB_INSTANCE_LISTEN_HTTPS_1": "yes",
    "BUNKERWEB_INSTANCE_HTTPS_PORT_1": "6443",
    "BUNKERWEB_INSTANCE_TLS_MODE_1": "pinned",
    "BUNKERWEB_INSTANCE_TLS_FINGERPRINT_1": FINGERPRINT,
}
RUNNER = textwrap.dedent("""
    import runpy, sys
    repo = sys.argv[1]
    for sub in ("db", "api", "utils", "gen"):
        sys.path.insert(0, f"{repo}/src/common/{sub}")
    import common_utils
    common_utils.get_version = lambda: "9.9.9"
    script = f"{repo}/src/common/gen/save_config.py"
    sys.argv = [script, "--settings", f"{repo}/src/common/settings.json", "--core", f"{repo}/src/common/core", *sys.argv[2:]]
    runpy.run_path(script, run_name="__main__")
    """)


@pytest.mark.parametrize("where", ["environment", "variables file"])
def test_grouped_instances_are_registered_with_their_own_tls_settings(tmp_path, where):
    runner = tmp_path / "runner.py"
    runner.write_text(RUNNER)
    for folder in ("plugins", "pro"):
        (tmp_path / folder).mkdir()
    db = tmp_path / "db.sqlite3"
    child_env = {"PATH": os.environ["PATH"], "DATABASE_URI": f"sqlite:///{db}", "LOG_LEVEL": "info", "HOME": str(tmp_path)}
    # bw1 is in the flat list too: its own group wins.
    variables = {"SERVER_NAME": "www.example.com", "BUNKERWEB_INSTANCES": "bw1 bw2"}
    if where == "environment":
        child_env |= DECLARED
    else:
        variables |= DECLARED
    file = tmp_path / "variables.env"
    file.write_text("".join(f"{key}={value}\n" for key, value in variables.items()))

    for args in (["--init"], ["--first-run", "--variables", str(file)]):
        done = subprocess.run(
            [sys.executable, "-I", str(runner), str(REPO), "--plugins", str(tmp_path / "plugins"), "--pro-plugins", str(tmp_path / "pro"), *args],
            env=child_env,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert done.returncode == 0, done.stdout + done.stderr

    with sqlite3.connect(db) as conn:
        rows = conn.execute("SELECT hostname, listen_https, https_port, tls_mode, tls_fingerprint FROM bw_instances ORDER BY hostname").fetchall()
    assert rows == [("bw1", 1, 6443, "pinned", FINGERPRINT), ("bw2", 0, 5443, "off", None)], done.stdout + done.stderr
