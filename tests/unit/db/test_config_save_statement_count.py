"""Integration tier — save_config reads settings, their options and the stored global values a fixed number of times.

A save used to run one or more SELECT statements for each posted key, also when nothing changed.
"""

import pytest
from sqlalchemy import event

from fixtures.seed import make_core_plugin, make_general_settings

pytestmark = pytest.mark.slow

N = 20


def _setting(index):
    setting = {"id": f"alpha-{index}", "context": "multisite", "default": "no", "help": "h", "label": "L", "regex": "^(yes|no)$", "type": "check"}
    if index % 2:
        setting |= {"type": "select", "select": ["no", "yes"]}
    return setting


@pytest.fixture
def seeded(db):
    _, error = db.init_tables([make_general_settings(), make_core_plugin("alpha", settings={f"ALPHA_{i}_OPT": _setting(i) for i in range(2 * N)})])
    assert not error, error
    db.initialize_db("1.7.0", "Docker")
    return db


def _selects(db, config, method):
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(db.sql_engine, "before_cursor_execute", record)
    try:
        result = db.save_config(dict(config), method, changed=False)
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", record)
    assert isinstance(result, set), result
    return len(statements)


def _config(multisite, keys):
    config = {"MULTISITE": multisite, "SERVER_NAME": "a.example.com"}
    for i in range(keys):
        config[f"ALPHA_{i}_OPT"] = "yes"
        if multisite == "yes":
            config[f"a.example.com_ALPHA_{i}_OPT"] = "no"
    return config


@pytest.mark.parametrize("multisite", ["yes", "no"])
def test_save_select_count_does_not_grow_with_the_number_of_keys(seeded, multisite):
    first = _selects(seeded, _config(multisite, N), "scheduler")
    same = _selects(seeded, _config(multisite, N), "scheduler")
    double = _selects(seeded, _config(multisite, 2 * N), "scheduler")
    double_same = _selects(seeded, _config(multisite, 2 * N), "scheduler")
    removed = _selects(seeded, _config(multisite, N), "scheduler")
    removed_all = _selects(seeded, _config(multisite, 0) | {"ALPHA_0_OPT": "yes"}, "scheduler")

    assert double - first <= 3, (first, double)
    assert double_same - same <= 3, (same, double_same)
    # N rows against N - 1 removed rows: the cleanup reads must not follow them either.
    assert removed_all - removed <= 3, (removed, removed_all)
