"""Verify ModSecurity path expansion without building nginx or running a shell per plain path."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
MODSEC = DEPS / "src/modsecurity"

HARNESS = r"""
#include <iostream>
#include <wordexp.h>
#include "src/utils/system.h"

extern "C" int __real_wordexp(const char *, wordexp_t *, int);
extern "C" int __wrap_wordexp(const char *path, wordexp_t *words, int flags) {
    std::cerr << (flags == WRDE_NOCMD ? "wordexp" : "unexpected flags") << '\n';
    return __real_wordexp(path, words, flags);
}

int main(int, char **argv) {
    for (const auto& file : modsecurity::utils::expandEnv(argv[1], 0))
        std::cout << file << '\n';
}
"""


@pytest.mark.skipif(not shutil.which("g++"), reason="requires g++")
def test_expand_env(tmp_path):
    # Only the generated config and unrelated ModSecurity API headers need stubs.
    (tmp_path / "src").mkdir()
    (tmp_path / "src/config.h").touch()
    (tmp_path / "modsecurity").mkdir()
    (tmp_path / "modsecurity/modsecurity.h").write_text("#include <fstream>\n")
    (tmp_path / "main.cc").write_text(HARNESS)
    subprocess.run(
        ["g++", "-std=c++11", "-I.", f"-I{MODSEC}", "main.cc", MODSEC / "src/utils/system.cc", "-Wl,--wrap=wordexp", "-o", "expand"],
        cwd=tmp_path,
        check=True,
    )
    for name in ("b.conf", "a.conf", ".hidden.conf", "[ab].data", "two words"):
        (tmp_path / name).touch()
    for pattern, expected, fallback in (
        ("a.conf", ["a.conf"], False),
        ("*.conf", ["a.conf", "b.conf"], False),
        ("missing/*.conf", [], False),
        ("missing.data", [], False),
        ("[ab].data", ["[ab].data"], False),
        ("$RULE", ["a.conf"], True),
        ('"two words"', ["two words"], True),
        (r"two\ words", ["two words"], True),
        ("a.conf b.conf", ["a.conf", "b.conf"], True),
        ("a~b", [], True),
        ("{a,b}.conf", [], True),
        ("`true`", [], True),
    ):
        result = subprocess.run(["./expand", pattern], cwd=tmp_path, env=dict(os.environ, RULE="a.conf"), capture_output=True, text=True, check=True)
        assert result.stdout.splitlines() == expected, pattern
        assert result.stderr.splitlines() == (["wordexp"] if fallback else []), pattern


def test_modsecurity_post_install_is_idempotent(tmp_path):
    manifest = json.loads((DEPS / "deps.json").read_text())
    hook = next(dep["post_install"] for dep in manifest["git_repository"] if dep["id"] == "modsecurity")
    deps = tmp_path / "src/deps"
    shutil.copytree(DEPS / "misc", deps / "misc")
    modsec = deps / "src/modsecurity"
    expected = {}
    for name in ("configure.ac", "src/transaction.cc", "headers/modsecurity/transaction.h", "src/utils/system.cc"):
        target = modsec / name
        target.parent.mkdir(parents=True, exist_ok=True)
        expected[target] = (MODSEC / name).read_bytes()
        target.write_bytes(expected[target])
    subprocess.run(["patch", "--reverse", "--force", "--fuzz=0", modsec / "src/utils/system.cc", deps / "misc/modsecurity-system-cc.patch"], check=True)
    for _ in range(2):
        subprocess.run(["bash", "-c", hook], cwd=tmp_path, check=True)
        assert {path: path.read_bytes() for path in modsec.rglob("*") if path.is_file()} == expected
