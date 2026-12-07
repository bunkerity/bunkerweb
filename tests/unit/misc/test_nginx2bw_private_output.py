"""nginx2bw.sh archives /etc/nginx (keys, basic-auth files): the backup must be owner-only.

The snippets and certs of the generated project are mounted read-only into the containers, so they must stay readable.
"""

import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "misc" / "nginx2bw.sh"


def test_the_backup_is_not_readable_by_other_users(tmp_path):
    source = tmp_path / "nginx"
    source.mkdir()
    (source / "nginx.conf").write_text("server {\n listen 80;\n server_name a.example;\n location / { proxy_pass http://127.0.0.1:8080; }\n}\n")
    output = tmp_path / "out"

    # umask 022 is the common default: without the script's own umask the tarball comes out 644
    run = subprocess.run(
        ["bash", "-c", 'umask 022; exec bash "$0" --source-dir "$1" --output-dir "$2"', str(SCRIPT), str(source), str(output)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert run.returncode == 0, run.stderr
    for path in (output / "backup", output / "backup" / "nginx-config-backup.tar.gz"):
        assert stat.S_IMODE(path.stat().st_mode) & 0o077 == 0, f"{path.relative_to(output)} is accessible to group or others"
    assert stat.S_IMODE((output / "snippets").stat().st_mode) & 0o055 == 0o055, "the mounted snippets stay readable by the containers"
