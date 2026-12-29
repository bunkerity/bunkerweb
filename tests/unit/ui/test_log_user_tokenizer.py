"""Collect the Logs page tokenizer Node test in the normal UI pytest suite (default access line, user slot)."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_log_user_tokenizer():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    root = Path(__file__).resolve().parents[3]
    result = subprocess.run([node, "--test", str(root / "tests/ui/log_user_tokenizer.test.js")], cwd=root, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
