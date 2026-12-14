"""Antibot's shared regex wrapper must expose both fresh and cached errors."""

import pytest
from test_regex_match_memoize import LUA, run

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")


def test_compile_error_return_survives_memoization():
    run("""
local matched, err = utils.regex_match('x', BAD)
assert(matched == nil and err and err:find('pcre_compile', 1, true), 'missing compile error')
local again, cached = utils.regex_match('y', BAD)
assert(again == nil and cached == err)
assert(match_calls == 2 and #log_calls == 1)
local good, good_err = utils.regex_match('x', 'GOOD')
assert(good and good_err == nil)
""")


def test_runtime_error_return_is_not_memoized():
    run("""
local matched, err = utils.regex_match('x', FLAKY)
assert(matched == nil and err and err:find('pcre_exec', 1, true), 'missing runtime error')
utils.regex_match('y', FLAKY)
assert(match_calls == 4)
""")
