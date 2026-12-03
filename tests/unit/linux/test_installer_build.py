"""`misc/installer/build.sh` joins the installer parts into the single release script.

The release asset is this join, so it must be deterministic (a resumed publisher rebuilds it and must hash the
same), end exactly where the test harnesses expect, and refuse a part that would glue two lines together.
"""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from _t7_helpers import BASH, ROOT, installer_text

INSTALLER_DIR = ROOT / "misc" / "installer"


def build(script_dir: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(script_dir / "build.sh"), str(out)], capture_output=True, text=True, check=False, timeout=60)


def leftovers(root: Path) -> list[Path]:
    return list(root.rglob(".install-bunkerweb.*"))


def parts() -> list[Path]:
    return sorted(INSTALLER_DIR.glob("[0-9][0-9]-*.sh"), key=lambda path: path.name.encode())


def test_two_builds_give_identical_bytes(tmp_path):
    first, second = tmp_path / "a" / "install-bunkerweb.sh", tmp_path / "b" / "install-bunkerweb.sh"
    assert build(INSTALLER_DIR, first).returncode == 0
    assert build(INSTALLER_DIR, second).returncode == 0
    assert first.read_bytes() == second.read_bytes()


def test_output_is_the_parts_joined_by_one_empty_line():
    found = parts()
    assert found, "no installer parts found"
    assert installer_text() == "\n".join(part.read_text(encoding="utf-8") for part in found)


def test_output_ends_with_the_main_call():
    assert installer_text().endswith('\nmain "$@"\n')
    assert not installer_text().endswith('main "$@"\n\n')


def test_exactly_one_default_version_assignment():
    assert len(re.findall(r'^DEFAULT_BUNKERWEB_VERSION="', installer_text(), re.M)) == 1


def test_joined_script_is_valid_bash(tmp_path):
    script = tmp_path / "install-bunkerweb.sh"
    script.write_text(installer_text(), encoding="utf-8")
    result = subprocess.run([BASH, "-n", str(script)], capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, result.stderr


def test_part_without_final_newline_fails_the_build_and_writes_nothing(tmp_path):
    copy = tmp_path / "installer"
    copy.mkdir()
    shutil.copy2(INSTALLER_DIR / "build.sh", copy / "build.sh")
    for part in parts():
        shutil.copy2(part, copy / part.name)
    last = copy / parts()[-1].name
    last.write_bytes(last.read_bytes().rstrip(b"\n"))
    out = tmp_path / "out" / "install-bunkerweb.sh"
    result = build(copy, out)
    assert result.returncode != 0
    assert "newline" in result.stderr
    assert not out.exists()
    assert not out.parent.exists()
    assert leftovers(tmp_path) == []


def test_part_ending_in_nul_fails_the_build_and_writes_nothing(tmp_path):
    copy = tmp_path / "installer"
    copy.mkdir()
    shutil.copy2(INSTALLER_DIR / "build.sh", copy / "build.sh")
    for part in parts():
        shutil.copy2(part, copy / part.name)
    last = copy / parts()[-1].name
    last.write_bytes(last.read_bytes().rstrip(b"\n") + b"\0")
    out = tmp_path / "out" / "install-bunkerweb.sh"
    result = build(copy, out)
    assert result.returncode != 0
    assert "newline" in result.stderr
    assert not out.exists()
    assert not out.parent.exists()
    assert leftovers(tmp_path) == []


def test_output_path_that_is_a_directory_fails_the_build_and_leaves_it_untouched(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    result = build(INSTALLER_DIR, out)
    assert result.returncode != 0
    assert "directory" in result.stderr
    assert list(out.iterdir()) == []
    assert list(tmp_path.iterdir()) == [out]
    assert leftovers(tmp_path) == []


def test_output_is_mode_0644_and_leaves_no_temp_file(tmp_path):
    out = tmp_path / "out" / "install-bunkerweb.sh"
    assert build(INSTALLER_DIR, out).returncode == 0
    assert out.stat().st_mode & 0o777 == 0o644
    assert list(out.parent.iterdir()) == [out]
    assert leftovers(tmp_path) == []


def test_output_path_that_would_resolve_to_a_directory_after_mkdir_is_refused_before_mkdir(tmp_path):
    # "new-dir/.." is no directory while new-dir is absent, but mkdir -p of its parent would make it resolve to tmp_path.
    result = build(INSTALLER_DIR, f"{tmp_path}/new-dir/..")
    assert result.returncode != 0
    assert result.stderr
    assert list(tmp_path.iterdir()) == []


def test_output_path_starting_with_a_dash_is_written_not_parsed_as_an_option(tmp_path):
    reference = tmp_path / "reference.sh"
    assert build(INSTALLER_DIR, reference).returncode == 0
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    result = subprocess.run(
        ["sh", str(INSTALLER_DIR / "build.sh"), "-artifacts/installer.sh"], capture_output=True, text=True, check=False, timeout=60, cwd=cwd
    )
    assert result.returncode == 0, result.stderr
    assert (cwd / "-artifacts" / "installer.sh").read_bytes() == reference.read_bytes()
    assert [path.name for path in (cwd / "-artifacts").iterdir()] == ["installer.sh"]
    assert leftovers(cwd) == []


def test_output_path_that_is_a_regular_file_is_replaced_with_mode_0644(tmp_path):
    reference = tmp_path / "reference.sh"
    assert build(INSTALLER_DIR, reference).returncode == 0
    out = tmp_path / "out" / "install-bunkerweb.sh"
    out.parent.mkdir()
    out.write_text("old\n", encoding="utf-8")
    out.chmod(0o600)
    result = build(INSTALLER_DIR, out)
    assert result.returncode == 0, result.stderr
    assert out.read_bytes() == reference.read_bytes()
    assert out.stat().st_mode & 0o777 == 0o644
    assert [path.name for path in out.parent.iterdir()] == [out.name]
    assert leftovers(tmp_path) == []


def test_build_racing_a_build_that_turns_its_output_into_a_directory_fails_and_strands_nothing(tmp_path):
    # Build A (OUT=artifacts) is held right after its temp creation; build B (OUT=artifacts/installer.sh) makes
    # "artifacts" a directory; A must then fail instead of moving its file into that directory.
    gate = tmp_path / "go"
    started = tmp_path / "started"
    shim = tmp_path / "shim"
    shim.mkdir()
    real_mktemp = shutil.which("mktemp")
    out = tmp_path / "artifacts"
    # The shim runs the real mktemp, signals, waits for the gate, then prints the path.
    wrapper = shim / "mktemp"
    wrapper.write_text(
        f'#!/bin/sh\nr=$("{real_mktemp}" "$@") || exit $?\n: >"{started}"\nwhile [ ! -e "{gate}" ]; do sleep 0.05; done\nprintf \'%s\\n\' "$r"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}
    first = subprocess.Popen(["sh", str(INSTALLER_DIR / "build.sh"), str(out)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        deadline = time.monotonic() + 30
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert started.exists(), "build A never reached its temp creation"
        second = build(INSTALLER_DIR, out / "installer.sh")
        assert second.returncode == 0, second.stderr
    finally:
        gate.touch()
    stdout, stderr = first.communicate(timeout=60)
    assert first.returncode != 0, (stdout, stderr)
    assert sorted(path.name for path in out.iterdir()) == ["installer.sh"]
    assert leftovers(tmp_path) == []


def test_output_path_with_trailing_slash_fails_and_keeps_the_existing_file(tmp_path):
    report = tmp_path / "report"
    report.write_bytes(b"keep\n")
    result = build(INSTALLER_DIR, f"{tmp_path}/report/")
    assert result.returncode != 0
    assert result.stderr
    assert report.read_bytes() == b"keep\n"
    assert [path.name for path in tmp_path.iterdir()] == ["report"]
    assert leftovers(tmp_path) == []


def test_output_path_with_trailing_newline_writes_that_exact_name_and_keeps_the_other_file(tmp_path):
    report = tmp_path / "report"
    report.write_bytes(b"keep\n")
    result = build(INSTALLER_DIR, f"{tmp_path}/report\n")
    assert result.returncode == 0, result.stderr
    assert report.read_bytes() == b"keep\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["report", "report\n"]
    assert (tmp_path / "report\n").read_bytes() == installer_text().encode()
    assert leftovers(tmp_path) == []


def test_output_path_ending_in_dot_or_dotdot_fails_and_creates_nothing(tmp_path):
    for suffix in (".", "..", "x/.."):
        result = build(INSTALLER_DIR, f"{tmp_path}/{suffix}")
        assert result.returncode != 0, suffix
        assert result.stderr, suffix
        assert list(tmp_path.iterdir()) == [], suffix


def test_output_path_with_empty_name_fails(tmp_path):
    result = build(INSTALLER_DIR, "")
    assert result.returncode != 0
    assert result.stderr


def test_output_path_without_a_slash_is_written_in_the_current_directory(tmp_path):
    result = subprocess.run(
        ["sh", str(INSTALLER_DIR / "build.sh"), "install-bunkerweb.sh"], capture_output=True, text=True, check=False, timeout=60, cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert [path.name for path in tmp_path.iterdir()] == ["install-bunkerweb.sh"]
    assert (tmp_path / "install-bunkerweb.sh").read_bytes() == installer_text().encode()
