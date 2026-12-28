"""A worker must not reach `max_requests` while a configuration task still runs on it.

A recycling gthread worker leaves its event loop, so it stops its heartbeat, and the arbiter kills it `timeout` seconds
later together with whatever `CONFIG_TASKS_EXECUTOR` still runs: a reload can take 369 s, the timeout is 120 s. Waiting
for the task must not turn into never recycling. The real hooks run here over the real executor; `serve` is gunicorn's own
order: `pre_request`, its count, the view, `post_request` (`workers/gthread.py`).
"""

import os
import runpy
import sys
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "src" / "ui"))

from app.i18n import LocaleThreadPoolExecutor  # noqa: E402

CONF = REPO / "src/ui/utils/gunicorn.conf.py"
MAX_REQUESTS = 3


@pytest.fixture
def served(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    executor = LocaleThreadPoolExecutor(max_workers=1)
    deps = ModuleType("app.dependencies")  # the real one would build the API client at import time
    deps.reload_plugins = Mock()
    deps.CONFIG_TASKS_EXECUTOR = executor
    monkeypatch.setitem(sys.modules, "app.dependencies", deps)
    passlib, passlib_totp = ModuleType("passlib"), ModuleType("passlib.totp")  # not in the unit venv
    passlib.__path__ = []
    passlib_totp.generate_secret = lambda: os.urandom(32).hex()
    monkeypatch.setitem(sys.modules, "passlib", passlib)
    monkeypatch.setitem(sys.modules, "passlib.totp", passlib_totp)

    # A hook the configuration does not define does nothing, as in gunicorn.
    conf = runpy.run_path(str(CONF))
    worker = SimpleNamespace(nr=0, max_requests=MAX_REQUESTS, alive=True, log=Mock())
    conf.get("post_worker_init", lambda worker: None)(worker)

    def serve(method="GET", view=lambda: None):
        req = SimpleNamespace(method=method)
        conf.get("pre_request", lambda worker, req: None)(worker, req)
        worker.nr += 1
        if worker.nr >= worker.max_requests:
            worker.alive = False
        view()
        conf.get("post_request", lambda worker, req, environ, resp: None)(worker, req, {}, None)
        return worker.alive

    serve.worker = worker
    yield serve, executor
    executor.shutdown(wait=True)


def _queue(executor):
    """A task that runs until released; `end()` returns once its done callbacks have run."""
    release, ended = Event(), Event()
    task = executor.submit(release.wait, 10)
    task.add_done_callback(lambda _: ended.set())

    def end():
        release.set()
        assert ended.wait(10)

    return end


def test_an_idle_worker_recycles_at_max_requests(served):
    serve, _executor = served

    assert [serve() for _ in range(MAX_REQUESTS)] == [True, True, False]


def test_the_loading_page_polls_do_not_recycle_a_worker_with_a_task_and_it_recycles_afterwards(served):
    serve, executor = served
    end = _queue(executor)

    assert all(serve() for _ in range(500)), "the worker stopped under a running task"

    end()
    assert not serve(), "the worker no longer recycles at all"


def test_the_post_that_queues_a_task_is_never_the_last_request(served):
    """gunicorn counts before the view runs, so the task does not exist yet when the count is taken."""
    serve, executor = served
    for _ in range(MAX_REQUESTS - 1):
        serve()
    ends = []

    assert serve("POST", lambda: ends.append(_queue(executor))), "the worker stopped on the request that queues the task"
    ends[0]()


def test_a_steady_flow_of_posts_without_a_task_recycles_at_max_requests(served):
    """The report, ban and cache tables are read with POST."""
    serve, _executor = served

    assert [serve("POST") for _ in range(MAX_REQUESTS)] == [True, True, False]


def test_short_tasks_one_after_another_recycle_when_the_due_one_ends(served):
    """Nothing but POSTs that each queue a task: no request ever finds the executor idle."""
    serve, executor = served
    ends = []
    for _ in range(MAX_REQUESTS):
        assert serve("POST", lambda: ends.append(_queue(executor))), "the worker stopped under a running task"
        if serve.worker.nr < MAX_REQUESTS:
            ends[-1]()

    ends[-1]()
    assert not serve.worker.alive, "the worker was not recycled when its last task ended"


def test_a_write_still_in_its_view_holds_the_recycle_off(served):
    """Another request ends while a save has not queued its task yet."""
    serve, executor = served
    for _ in range(MAX_REQUESTS - 1):
        serve()
    ends = []

    def save():
        assert all(serve() for _ in range(MAX_REQUESTS)), "recycled before the save queued its task"
        ends.append(_queue(executor))

    assert serve("POST", save)
    ends[0]()


def test_a_task_that_ends_inside_a_write_does_not_recycle_under_it(served):
    serve, executor = served
    end = _queue(executor)
    for _ in range(MAX_REQUESTS):
        serve()
    ends = []

    def save():
        end()
        assert serve.worker.alive, "recycled before the save queued its task"
        ends.append(_queue(executor))

    assert serve("POST", save)
    ends[0]()


def test_writes_that_always_overlap_do_not_put_the_recycle_off_for_ever(served):
    serve, _executor = served

    def long_write():
        for _ in range(MAX_REQUESTS + 200):
            serve()

    serve("POST", long_write)

    assert not serve.worker.alive and serve.worker.nr >= MAX_REQUESTS
