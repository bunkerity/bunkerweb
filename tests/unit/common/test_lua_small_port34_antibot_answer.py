"""A wrong captcha answer must not write the expected answer to the error log (dev fd4d7831d).

``antibot:check_challenge`` returns a message that the plugin logs. For the image captcha it used to read
``wrong value, expected <answer>``: anyone who can read the log (or who triggers many attempts and
reads them back) gets the solution. The real method runs under plain ``lua``.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = (ROOT / "src/common/core/antibot/antibot.lua").read_text(encoding="utf-8")

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="Lua interpreter required")


def check(args: str) -> list[str]:
    found = re.search(r"function antibot:check_challenge\(.*?(?=\nfunction antibot:|\Z)", SOURCE, re.S)
    assert found, "antibot:check_challenge() is gone"
    method = found.group()
    helper = SOURCE[SOURCE.index("local function first_value") : SOURCE.index("local LEGACY_POW_DIFFICULTY")]  # noqa: E203
    script = f"""
local antibot = {{}}
local ngx = {{req = {{read_body = function() end, get_post_args = function() return {args} end}}}}
local now = function() return 100 end
{helper}
{method}
local self = setmetatable({{session_data = {{prepared = true, type = "captcha", captcha = "AAAAAA"}},
  set_session_data = function() end, resolve_redirect_target = function() return "/" end}}, {{__index = antibot}})
local ok, msg = self:check_challenge()
print(tostring(ok) .. "\\t" .. tostring(msg))
"""
    done = subprocess.run([str(shutil.which("lua")), "-"], input=script, text=True, capture_output=True, check=True)
    return done.stdout.strip().split("\t")


def test_a_wrong_answer_is_refused_without_the_expected_answer():
    ok, msg = check("{captcha = 'wrong'}")
    assert ok == "false"
    assert msg == "wrong value"
    assert "AAAAAA" not in msg


def test_a_repeated_arg_is_judged_on_its_first_value():
    ok, msg = check("{captcha = {'wrong', 'AAAAAA'}}")
    assert (ok, msg) == ("false", "wrong value")


def test_the_right_answer_still_resolves():
    assert check("{captcha = 'AAAAAA'}") == ["true", "resolved"]
