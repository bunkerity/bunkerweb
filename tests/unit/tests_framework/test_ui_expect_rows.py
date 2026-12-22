"""`expect_rows` on a ui page step: parsing, the model field and the empty-table wait."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


step_base = _load("ui_step_base_under_test", "tests/models/ui/step_base.py")
page_checks = _load("ui_page_checks_under_test", "tests/ui_handlers/page_checks.py")


@pytest.mark.parametrize(
    "value,expected",
    [(None, None), ("", None), ([], None), ("jobs", ["jobs"]), (["jobs", "plugins"], ["jobs", "plugins"]), ("table-x_1", ["table-x_1"])],
)
def test_parse_expect_rows(value, expected):
    assert step_base.parse_expect_rows(value) == expected


@pytest.mark.parametrize("value", ["1jobs", "a b", "a]b", "#jobs", "jobs'", 3, ["ok", 4], {"a": 1}, ["ok", "bad id"]])
def test_parse_expect_rows_rejects_bad_ids(value):
    with pytest.raises(ValueError):
        step_base.parse_expect_rows(value)


def test_page_step_models_carry_the_field():
    code = """
import sys
from types import SimpleNamespace
sys.path.insert(0, "tests")
sys.modules["models.xpath"] = SimpleNamespace(Xpath=object)
from models.ui.access import Access
from models.ui.custom.access_page import Access_Page
a = Access(page="jobs", expect_rows="jobs")
assert a.expect_rows == ["jobs"], a.expect_rows
assert Access(page="jobs").expect_rows is None
p = Access_Page(selector="//a", page="plugins", expect_rows=["plugins"])
assert p.expect_rows == ["plugins"]
for bad in ("bad id", 3):
    try:
        Access(page="jobs", expect_rows=bad)
    except ValueError:
        pass
    else:
        raise SystemExit(f"accepted {bad!r}")
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_expect_rows_in_the_specs_is_valid():
    seen = 0
    for path in sorted((ROOT / "tests" / "ui").glob("*.yml")):
        data = yaml.safe_load(path.read_text())
        # tests/ui also holds the stack's compose files, which are not specs
        for action in data.get("actions", {}).values():
            blocks = [action] + [v for k, v in action.items() if isinstance(v, dict) and "steps" in v]
            for block in blocks:
                for step in (block.get("steps") or {}).values():
                    if isinstance(step, dict) and "expect_rows" in step:
                        assert step["type"] in ("access", "access_page"), (path.name, step)
                        assert step_base.parse_expect_rows(step["expect_rows"]), (path.name, step)
                        seen += 1
    assert seen >= 1


class _Driver:
    """execute_script answers from a queue of {table id: state}; the last state repeats.

    A state is the script's answer: a row count, -1 (no such table) or -2 (rows present but the table is not displayed).
    """

    def __init__(self, *states):
        self.states = list(states)

    def execute_script(self, script, table_id):
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return state.get(table_id, -1)


def test_rows_present_passes_at_once():
    page_checks.wait_for_rows(_Driver({"jobs": 3, "plugins": 1}), ["jobs", "plugins"], timeout=1, interval=0.01)


def test_rows_arriving_late_still_pass():
    page_checks.wait_for_rows(_Driver({"jobs": 0}, {"jobs": 0}, {"jobs": 2}), ["jobs"], timeout=2, interval=0.01)


def test_an_empty_table_fails_with_its_name():
    with pytest.raises(page_checks.EmptyTableError, match="jobs"):
        page_checks.wait_for_rows(_Driver({"jobs": 0}), ["jobs"], timeout=0.05, interval=0.01)


def test_a_missing_table_fails_and_says_so():
    with pytest.raises(page_checks.EmptyTableError, match="not found"):
        page_checks.wait_for_rows(_Driver({}), ["nope"], timeout=0.05, interval=0.01)


def test_a_hidden_table_with_rows_fails_and_says_so():
    with pytest.raises(page_checks.EmptyTableError, match=r"jobs \(not displayed\)"):
        page_checks.wait_for_rows(_Driver({"jobs": page_checks.HIDDEN}), ["jobs"], timeout=0.05, interval=0.01)


def test_a_table_shown_after_a_delay_passes():
    page_checks.wait_for_rows(_Driver({"jobs": page_checks.HIDDEN}, {"jobs": page_checks.HIDDEN}, {"jobs": 2}), ["jobs"], timeout=2, interval=0.01)


def test_one_hidden_table_fails_the_whole_step():
    with pytest.raises(page_checks.EmptyTableError, match="plugins"):
        page_checks.wait_for_rows(_Driver({"jobs": 3, "plugins": page_checks.HIDDEN}), ["jobs", "plugins"], timeout=0.05, interval=0.01)


def test_the_row_counting_script_ignores_the_datatables_empty_row():
    # Both the DataTables 2 (dt-empty) and 1.x (dataTables_empty) placeholders must not count as a row.
    assert "dt-empty" in page_checks.COUNT_ROWS_JS and "dataTables_empty" in page_checks.COUNT_ROWS_JS


def test_the_row_counting_script_checks_the_table_is_displayed():
    # No layout box (display:none on the table or an ancestor such as `d-none`) or visibility:hidden means not displayed.
    assert "getClientRects" in page_checks.COUNT_ROWS_JS and "visibility" in page_checks.COUNT_ROWS_JS
