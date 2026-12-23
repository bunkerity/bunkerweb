"""The reports' status filter and numeric search reach the integer ``status`` column as integers.

The status pane sends text (``status:403``). PostgreSQL refuses ``integer = character varying``, and a search term past 32 bits, where
SQLite and MariaDB convert: the reports page answered 500 on PostgreSQL.
"""

from time import time

from db_methods.metrics import _filter_conditions  # type: ignore
from model import Requests  # type: ignore
from sqlalchemy import select
from sqlalchemy.dialects import postgresql


def _status_binds(**kwargs):
    params = select(Requests.id).where(*_filter_conditions(**kwargs)).compile(dialect=postgresql.dialect()).params
    values = []
    for name, value in params.items():
        if name.startswith("status_"):
            values += value if isinstance(value, list) else [value]
    return values


def test_the_status_pane_binds_integers_only():
    # 400 and 500 are the bounds of the report clause itself.
    assert sorted(_status_binds(filters={"status": ["403", "429", "abc", "99999999999", "\u00b2"]})) == [400, 403, 429, 500]


def test_a_search_term_no_status_can_hold_is_not_compared_to_it():
    assert sorted(_status_binds(search="4294967296")) == [400, 500]
    assert sorted(_status_binds(search="\u00b2")) == [400, 500]
    assert sorted(_status_binds(search=" 403 ")) == [400, 403, 500]


def test_the_status_filter_selects_rows(db):
    record = {
        "id": "r1",
        "date": int(time()),
        "ip": "1.2.3.4",
        "status": 403,
        "reason": "antibot",
        "server_name": "a",
        "security_mode": "block",
        "protocol": "http",
    }
    db.batch_upsert_metrics_requests([record], instance_hostname="bw1")

    for status, expected in ((["403"], 1), (["429"], 0), (["abc"], 0)):
        assert db.get_metrics_requests(filters={"status": status})["filtered"] == expected
    assert db.get_metrics_requests(search="4294967296")["filtered"] == 0
    assert db.get_metrics_facets(filters={"status": ["403"]})["status"]
