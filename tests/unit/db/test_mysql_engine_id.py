"""`mysql` is an engine id of its own, beside `postgresql` and `mariadb`.

1.7 supports MySQL and an upgrade from 1.6 runs the `mysql_versions` chain. Reaching a MySQL server
through `--db-engines=mariadb` + `BW_TEST_MARIA_URI=mysql://...` ran the engine-parametrised tests but
picked `mariadb_versions` from the engine id while the URI selected `mysql_versions`, so the baseline
chain tests could not run (`CommandError: Can't locate revision identified by '5412d3de3f3f'`).
"""

import importlib.util
from pathlib import Path

import pytest
from fixtures import db_factory, engines

from alembic_baseline import BASELINE_VERSION, chain, revision_for

# Loaded by path: a bare `import conftest` resolves to whichever directory's conftest.py pytest imported first, so it only
# finds this one when `tests/unit/db` runs alone.
_spec = importlib.util.spec_from_file_location("unit_root_conftest", Path(__file__).resolve().parents[1] / "conftest.py")
conftest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conftest)


def test_mysql_has_its_own_uri_variable_beside_the_two_other_server_engines():
    assert engines.ENGINE_ENV == {"postgresql": "BW_TEST_PG_URI", "mariadb": "BW_TEST_MARIA_URI", "mysql": "BW_TEST_MYSQL_URI"}


def test_the_option_and_the_env_var_accept_mysql(monkeypatch):
    assert "mysql" in conftest.ALL_ENGINES
    config = type("Config", (), {"getoption": staticmethod(lambda _name: "sqlite,mysql")})
    assert conftest._selected_engines(config) == ["sqlite", "mysql"]
    config = type("Config", (), {"getoption": staticmethod(lambda _name: None)})
    monkeypatch.setenv("BW_TEST_DB_ENGINES", "mysql")
    assert conftest._selected_engines(config) == ["mysql"]


def test_an_unconfigured_mysql_is_skipped_like_the_other_server_engines(monkeypatch, tmp_path):
    monkeypatch.delenv("BW_TEST_MYSQL_URI", raising=False)
    with pytest.raises(pytest.skip.Exception, match="BW_TEST_MYSQL_URI"):
        db_factory.resolve_uri("mysql", tmp_path)


def test_an_unreachable_mysql_is_skipped_not_an_error(monkeypatch, tmp_path):
    monkeypatch.setenv("BW_TEST_MYSQL_URI", "mysql://bw:bw@127.0.0.1:1/bw_test")
    with pytest.raises(pytest.skip.Exception, match="mysql not reachable"):
        db_factory.resolve_uri("mysql", tmp_path)


def test_the_mysql_id_takes_the_mysql_chain_and_mariadb_keeps_its_own():
    assert revision_for(BASELINE_VERSION, "mysql") != revision_for(BASELINE_VERSION, "mariadb")
    assert chain("mysql") and set(chain("mysql")) != set(chain("mariadb"))
    assert engines._with_driver("mysql://bw:bw@db/bw_test").drivername == "mysql+pymysql"
