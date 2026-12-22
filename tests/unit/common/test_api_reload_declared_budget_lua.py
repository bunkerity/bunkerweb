"""POST /reload sizes its answer budget from the read timeout the caller declares (`?read_timeout=<s>`).

At 200 services with ModSecurity and the CRS, `nginx -t` takes 31 to 35 s: the fixed 25 s budget refused every reload
("reload not attempted: nginx -t did not finish inside the 25s budget") while the worker was willing to wait up to
120 s. The instance now answers inside `read_timeout - 5`; no argument, or an invalid one, is exactly the old 25 s.
"""

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("bw_deadline_harness", HERE / "test_api_reload_deadline_lua.py")
deadline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deadline)


def run_reload(answer_budget, **kwargs):
    original = deadline.HARNESS
    deadline.HARNESS = original.replace('reload_locked("__TEST__", started)', f'reload_locked("__TEST__", started, {answer_budget})')
    try:
        return deadline.run_reload(**kwargs)
    finally:
        deadline.HARNESS = original


def declared(raw_lua: str):
    """Run the shipped declared_answer_budget() on a Lua literal and return (budget, declared)."""
    constants = "\n".join(
        f"local {n} = {deadline._constant(n)}" for n in ("RELOAD_ANSWER_BUDGET", "RELOAD_RESPONSE_MARGIN", "RELOAD_READ_TIMEOUT_MIN", "RELOAD_READ_TIMEOUT_MAX")
    )
    script = f"{constants}\n{deadline._fn('declared_answer_budget')}\nlocal b, d = declared_answer_budget({raw_lua})\nprint(b, tostring(d))"
    out = subprocess.run(["lua", "-e", script], capture_output=True, text=True, check=True).stdout.split()
    return int(out[0]), out[1]


def test_a_35_second_nginx_t_is_refused_by_the_default_budget_and_accepted_by_a_declared_one():
    status, _, _, generation, message = run_reload(deadline.BUDGET, nginx_t=35, ready_after=3)
    assert status == 503 and "25s budget" in message and generation == "nil"
    budget, _ = declared('"60"')
    status, level, elapsed, generation, message = run_reload(budget, nginx_t=35, ready_after=3)
    assert (status, level) == (200, "success"), message
    assert elapsed <= budget


def test_a_declared_budget_still_bounds_the_preflight_and_the_whole_answer():
    budget, _ = declared('"60"')
    status, _, elapsed, generation, message = run_reload(budget, nginx_t=200)
    assert status == 503 and f"inside the {budget}s budget" in message and generation == "nil"
    assert elapsed <= budget - deadline._constant("RELOAD_CONFIRM_RESERVE") + 1
    status, _, elapsed, _, _ = run_reload(budget, nginx_t=1, ready_after=-1)
    assert status == 500 and elapsed <= budget


@pytest.mark.parametrize("raw", ["nil", '"abc"', '""', '"29"', '"121"', '"30.5"', '"-60"', '" 60"', '"60 "', '"0x40"', '"1e2"', "{ '60', '70' }", "true"])
def test_anything_but_a_plain_integer_in_range_is_the_default_budget(raw):
    assert declared(raw) == (deadline._constant("RELOAD_ANSWER_BUDGET"), "nil")


@pytest.mark.parametrize("value,expected", [("30", 25), ("60", 55), ("120", 115)])
def test_the_range_edges_leave_the_response_margin(value, expected):
    assert declared(f'"{value}"') == (expected, value)


def test_the_range_matches_the_workers_floor_and_cap():
    source = (deadline.ROOT / "src" / "common" / "utils" / "job_env.py").read_text(encoding="utf-8")
    assert int(re.search(r"^MAX_RELOAD_READ_TIMEOUT = (\d+)", source, re.M).group(1)) == deadline._constant("RELOAD_READ_TIMEOUT_MAX")
    assert deadline._constant("RELOAD_READ_TIMEOUT_MIN") == deadline._constant("RELOAD_ANSWER_BUDGET") + deadline._constant("RELOAD_RESPONSE_MARGIN")
