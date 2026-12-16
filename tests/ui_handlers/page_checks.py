#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""`expect_rows`: a page step fails when a table that should hold rows is empty or not displayed. No selenium import, so it is unit-testable."""

from time import monotonic, sleep
from typing import Any, List

# DataTables 2 marks its "No data available" row `td.dt-empty` (1.x: `td.dataTables_empty`): neither is a row.
# -1 = no such table, -2 (HIDDEN) = not displayed: no layout box (`d-none` or `display:none` on the table or an ancestor)
# or `visibility:hidden`. The server renders the rows while the table is still `d-none`; a count taken then would pass
# even if DataTables never initialises and the user never sees the table, so the wait is for a displayed table.
HIDDEN = -2
COUNT_ROWS_JS = """
const table = document.getElementById(arguments[0]);
if (!table) return -1;
if (table.getClientRects().length === 0 || getComputedStyle(table).visibility !== 'visible') return -2;
return Array.from(table.querySelectorAll('tbody tr')).filter(tr => !tr.querySelector('td.dt-empty, td.dataTables_empty')).length;
"""


class EmptyTableError(AssertionError):
    pass


def wait_for_rows(driver: Any, table_ids: List[str], timeout: float = 20.0, interval: float = 0.5) -> None:
    """Wait until every named table is displayed and holds at least one data row, else raise EmptyTableError naming the culprits."""
    deadline = monotonic() + timeout
    while True:
        counts = {table_id: driver.execute_script(COUNT_ROWS_JS, table_id) for table_id in table_ids}
        if all(count > 0 for count in counts.values()):
            return
        if monotonic() >= deadline:
            bad = ", ".join(f"{t} ({'not found' if c == -1 else 'not displayed' if c == HIDDEN else 'no rows'})" for t, c in counts.items() if c <= 0)
            raise EmptyTableError(f"expect_rows: table(s) not displayed with rows after {timeout:g}s: {bad}")
        sleep(interval)


def assert_expected_rows(LOGGER: Any, driver: Any, step_data: Any) -> None:
    """Runner side of `expect_rows`: no-op when the step names no table. An explicit assertion, whatever the console mode."""
    table_ids = getattr(step_data, "expect_rows", None)
    if not table_ids:
        return
    try:
        wait_for_rows(driver, table_ids)
    except EmptyTableError:
        driver.save_screenshot("error.png")
        raise
    LOGGER.info(f"🦊 Table(s) {', '.join(table_ids)} are displayed with rows ✅")
