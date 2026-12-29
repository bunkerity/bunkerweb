"""zerossl-bot.sh parses ZeroSSL's answers with Python, on native packages that may have no `python3`."""

import pytest

from _t7_helpers import bash, function, source

SCRIPT = source("src/common/core/letsencrypt/lib/zerossl-bot.sh")


@pytest.mark.parametrize("first_line, expected", [("#!/usr/sbin/python3.12", "/usr/sbin/python3.12"), ("#!/usr/bin/env python3", ""), ("#!/bin/sh", "")])
def test_certbot_names_the_interpreter_when_there_is_no_python3(tmp_path, first_line, expected):
    certbot = tmp_path / "certbot"
    certbot.write_text(f"{first_line}\n", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/sed").symlink_to("/usr/bin/sed")
    result = bash(f'{function(SCRIPT, "find_python")}\nCERTBOT_EXEC="$1" PATH="$2" find_python', str(certbot), str(tmp_path / "bin"))
    assert result.stdout.strip() == expected


def test_no_parser_looks_python_up_by_itself():
    assert SCRIPT.count("python=$(find_python)") == 2
    assert SCRIPT.count("command -v python3") == 1
