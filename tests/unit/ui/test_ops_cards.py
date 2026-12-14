"""Operate pages: the jobs run summary and failures data, the slowest-plugins ranking on Timings,
and the cache file-age data. Each is computed from data the page already had, so a wrong count
or a dropped row would only show as a misleading chart."""

import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = ROOT / "src" / "ui" / "app" / "templates"


def _env():
    env = Environment(
        loader=ChoiceLoader(
            [
                DictLoader({"dashboard.html": "{% block page_head %}{% endblock %}{% block content %}{% endblock %}"}),
                FileSystemLoader(TEMPLATES),
            ]
        ),
        autoescape=True,
    )
    env.globals.update(
        csrf_token=lambda: "t",
        url_for=lambda endpoint, **_kwargs: f"/{endpoint}",
        rtl_sheet=lambda path: path,
        # Echo the key and its variables: the new keys are not in the catalog yet.
        _=lambda key, **variables: key + ("|" + "|".join(f"{k}={v}" for k, v in sorted(variables.items())) if variables else ""),
    )
    env.filters["to_iso"] = lambda value: str(value)
    return env


def _run(success=True, error=None, start="2026-11-17T10:00:00+00:00"):
    return {"start_date": start, "end_date": start, "success": success, "error": error}


def _render_jobs(jobs):
    return (
        _env()
        .get_template("jobs.html")
        .render(
            jobs=jobs,
            columns_preferences_defaults={"jobs": {}},
            columns_preferences={},
            is_readonly=False,
            script_nonce="n",
            style_nonce="n",
        )
    )


def _job(plugin, history, reload=False, is_async=False):
    return {"plugin_id": plugin, "every": "day", "reload": reload, "async": is_async, "history": history, "cache": []}


def test_jobs_run_summary_counts_every_stored_run_by_outcome():
    html = _render_jobs(
        {
            "a": _job("p1", [_run(), _run(), _run(success=False, error="boom")]),
            "b": _job("p2", [_run(error="deferred: instance down"), _run()]),
        }
    )
    # 3 successes out of 5 runs, across 2 plugins.
    assert "jobs.tile.success_caption|pct=60.0|runs=5" in html
    assert "jobs.tile.total_caption|count=2" in html
    legend = re.findall(r"<span>(status\.\w+)</span><b>(\d+)</b>", html)
    assert legend == [("status.success", "3"), ("status.deferred", "1"), ("status.failed", "1")]


def test_jobs_failures_card_carries_only_the_failed_runs():
    html = _render_jobs({"a": _job("p1", [_run(), _run(success=False, error="boom <b>")])})
    raw = re.search(r'<script type="application/json" id="jobs-failed-runs-data">(.*?)</script>', html, re.S).group(1)
    runs = json.loads(raw)
    assert [(r["job"], r["plugin"], r["error"]) for r in runs] == [("a", "p1", "boom <b>")]
    # `tojson` escapes `<` in the island: the error text can neither be live markup nor close the script.
    assert "boom <b>" not in raw and "\\u003c" in raw


def test_jobs_without_history_show_no_summary_and_no_details_button():
    html = _render_jobs({"a": _job("p1", [])})
    assert 'id="jobs-runs-empty"' in html
    assert re.search(r'id="jobs-failures-details"[^>]*\bhidden\b', html)


def test_jobs_no_badge_is_neutral_and_the_filter_matches_it():
    html = _render_jobs({"a": _job("p1", [_run()], reload=False, is_async=False)})
    no_badges = re.findall(r'<span class="badge rounded-pill bg-label-(\w+)[^"]*"[^>]*>\s*<i class="bx (bx-[\w-]+)', html)
    assert ("secondary", "bx-minus") in no_badges
    assert ("danger", "bx-x") not in no_badges
    js = (ROOT / "src" / "ui" / "app" / "static" / "js" / "pages" / "jobs.js").read_text()
    for column in (5, 6):
        assert f'rowData[{column}].includes("bx-minus")' in js
        assert f'rowData[{column}].includes("bx-x")' not in js


def test_jobs_row_buttons_have_accessible_names_and_run_asks_first():
    html = _render_jobs({"a": _job("p1", [_run()])})
    assert re.search(r'class="icon-btn run-job"[^>]*aria-label="tooltip.button.run_job\|job=a"', html)
    assert 'aria-label="button.history · a"' in html
    assert 'id="modal-run-jobs"' in html
    js = (ROOT / "src" / "ui" / "app" / "static" / "js" / "pages" / "jobs.js").read_text()
    run_handler = js[js.index('$(document).on("click", ".run-job"') :]
    assert "confirmRun([job])" in run_handler and "executeForm(" not in run_handler


@pytest.fixture(scope="module")
def timings_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    app_utils = ModuleType("app.utils")
    app_utils.flash = Mock()
    name = "app.routes._timings_ops_test"
    spec = importlib.util.spec_from_file_location(name, ROOT / "src" / "ui" / "app" / "routes" / "timings.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "app.utils": app_utils, name: module}):
        spec.loader.exec_module(module)
        yield module


def test_slowest_plugins_sum_per_request_phases_over_requests_measured(timings_module):
    rows, total = timings_module._rows(
        {
            "metrics": {"request": {"count": 100, "sum": 5.0}},
            "antibot": {"access": {"count": 100, "sum": 0.2}, "header": {"count": 100, "sum": 0.1}},
            "blacklist": {"access": {"count": 100, "sum": 0.5}},
            # Not per request: left out of the ranking.
            "jobs": {"init_worker": {"count": 4, "sum": 9.0}},
        }
    )
    ranking = timings_module._slowest_plugins(rows, total)
    assert [plugin for plugin, _ in ranking] == ["blacklist", "antibot"]
    assert ranking[0][1] == pytest.approx(0.005)
    assert ranking[1][1] == pytest.approx(0.003)


def test_slowest_plugins_is_empty_without_a_measured_request(timings_module):
    rows, total = timings_module._rows({"antibot": {"access": {"count": 1, "sum": 0.2}}})
    assert timings_module._slowest_plugins(rows, total) == []


def test_cache_file_age_data_skips_files_never_refreshed():
    html = (
        _env()
        .get_template("cache.html")
        .render(
            caches=[
                {"service": "global", "plugin": "p", "job_name": "j", "file_name": "a", "last_update": "2026-11-17T10:00:00+00:00", "checksum": "x"},
                {"service": "global", "plugin": "p", "job_name": "j", "file_name": "b", "last_update": "Never", "checksum": "x"},
            ],
            services="",
            cache_service="",
            cache_plugin="",
            cache_job_name="",
            columns_preferences_defaults={"cache": {}},
            columns_preferences={},
            is_readonly=False,
            script_nonce="n",
            style_nonce="n",
        )
    )
    raw = re.search(r'<script type="application/json" id="cache-age-data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(raw) == ["2026-11-17T10:00:00+00:00"]
