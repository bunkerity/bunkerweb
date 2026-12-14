"""Sorting the Reports table must not raise on a mixed-type column (dev 1dd947ca3).

``_sort_reports`` sorted on ``x.get(column, "")``: a ``data`` column holding dicts, or a ``status`` that is an int on one row and
``"N/A"`` on another, made ``sorted`` raise ``TypeError`` and the whole Reports page fail.
"""

import pytest


@pytest.fixture()
def utils():
    from app.models import instance as instance_module

    return object.__new__(instance_module.InstancesUtils)


ROWS = [
    {"ip": "a", "data": {"x": 1}, "status": 403},
    {"ip": "b", "data": {}, "status": 200},
    {"ip": "c", "status": "N/A"},
    {"ip": "d", "data": {"x": 0}},
]


@pytest.mark.parametrize("direction", ["asc", "desc"])
@pytest.mark.parametrize("column", ["data", "status", "missing"])
def test_a_mixed_type_column_sorts_without_raising(utils, column, direction):
    assert len(utils._sort_reports(ROWS, column, direction)) == len(ROWS)


def test_numbers_sort_numerically_before_text(utils):
    assert [r["ip"] for r in utils._sort_reports(ROWS[:2], "status", "asc")] == ["b", "a"]
    assert [r["ip"] for r in utils._sort_reports(ROWS[:3], "status", "asc")] == ["b", "a", "c"]


def test_a_plain_text_column_still_sorts_alphabetically(utils):
    assert [r["ip"] for r in utils._sort_reports(ROWS, "ip", "desc")] == ["d", "c", "b", "a"]
