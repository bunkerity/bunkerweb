"""`certbot-new` gives the only slot of the heavy lane back instead of waiting in it.

A configuration push waits for that slot. The job slept 30 to 300 s between the tries of a failing order, and went through the whole list of services, while it
held it. It now ends, is queued again, and the next run orders only what is left.

`certbot-new.py` is a script (importing it runs it): its definitions are executed, everything that leaves the process is replaced (certbot, the database, the
clock), and then its real main flow runs. A chain of runs is what the worker does: the state one run hands over is given to the next one.
"""

import ast
import json
import sys
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest

import jobs

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"
TREE = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"))
DEFINITIONS = compile(
    ast.Module(body=[n for n in TREE.body if isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))], type_ignores=[]),
    str(CERTBOT_NEW),
    "exec",
)
MAIN = compile(ast.Module(body=TREE.body[-2:], type_ignores=[]), str(CERTBOT_NEW), "exec")


class Chain:
    """The runs of one dispatch of the job, on a fake clock."""

    def __init__(self, tmp_path, monkeypatch, services, *, fails=(), seconds=1.0, concurrent=False, dispatcher=True):
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.services = {name: {"retries": 0, "force_renew": False, "server_names": f"{name}.example"} | dict(extra) for name, extra in services.items()}
        self.fails = set(fails)
        self.seconds = seconds
        self.now = 1000.0
        self.orders = []
        self.sleeps = []
        self.state = None
        self.statuses = []
        self.delays = []
        self.reasons = []
        self.purge = Mock()
        # What `certbot certificates` answers, and the services whose certificate the database refuses.
        self.listing_code, self.listing = 0, ""
        self.unsaved = set()
        monkeypatch.setenv("SERVER_NAME", " ".join(self.services))
        monkeypatch.setenv("LETS_ENCRYPT_CONCURRENT_REQUESTS", "yes" if concurrent else "no")
        if dispatcher:
            monkeypatch.setenv(jobs.JOB_REQUEUE_COUNT_ENV, "0")
        else:
            monkeypatch.delenv(jobs.JOB_REQUEUE_COUNT_ENV, raising=False)

    def _config(self, name):
        return {
            "activated": True,
            "acme_server": "letsencrypt",
            "staging": False,
            "email": "",
            "challenge": "http",
            "profile": "classic",
            "wildcard": False,
            "block_public_suffixes": False,
            "exists": False,
            "expand_names": False,
        } | self.services[name]

    def _sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def _order(self, service, config, env, paths):
        self.orders.append(service)
        self.now += self.seconds
        if service in self.fails:
            return 1
        self.lineage(service, f"certificate {len(self.orders)}")
        return 0

    def lineage(self, service, content):
        """The certificate of `service` in the tree this run works on; None removes it (a restore that does not hold it)."""
        certificate = self.tmp_path / "data" / "live" / service / "fullchain.pem"
        certificate.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            certificate.unlink()
        else:
            certificate.write_text(content)

    def run(self):
        """One run of the job; True when it asked to be queued again."""
        stubs = {name: MagicMock() for name in ("API", "ApiCaller", "certbot_concurrency", "letsencrypt_utils", "requests", "logger")}
        module = {"__file__": str(CERTBOT_NEW), "__name__": "bw_certbot_new_chain"}
        with patch.dict(sys.modules, stubs):
            exec(DEFINITIONS, module)  # noqa: S102
        converged = {"plugins_config_changed": {}}
        module.update(
            {
                "LOGGER": Mock(),
                "Job": Mock(return_value=SimpleNamespace(restore_ok=True, db=Mock(get_metadata=Mock(return_value=converged)))),
                "load_services": lambda names, rejected=None: {name: self._config(name) for name in names.split()},
                "warn_strict_sni_for_ips": Mock(),
                "prepare_logs_dir": Mock(),
                "build_certbot_env": lambda *_: {},
                "ensure_accounts_for_orphans": Mock(),
                "sanitize_and_persist": lambda *_: [],
                # Nothing is listed unless a test says so: only what the chain remembers stops a second order.
                "run": lambda *a, **k: CompletedProcess(a, self.listing_code, stdout=self.listing),
                "load_zerossl_api_key_hashes": dict,
                "ensure_accounts": lambda *a, **k: True,
                "certbot_new": self._order,
                "prepare_certbot_paths": lambda *a, **k: (None, None),
                "finalize_certbot_run": lambda *a, **k: True,
                "persist_issued_certificate": lambda service: service not in self.unsaved,
                "start_progress_monitor": Mock(),
                "stop_progress_monitor": Mock(),
                "effective_cpu_count": lambda: 2,
                "certbot_log_backup_flags": lambda *_: [],
                "purge_stale_account": self.purge,
                "CACHE_PATH": self.tmp_path / "no-cache",
                "DATA_PATH": self.tmp_path / "data",
                "time": lambda: self.now,
                "monotonic": lambda: self.now,
                "sleep": self._sleep,
            }
        )
        jobs.drain_requeue_request()
        jobs.drain_deferral_reason()
        getattr(jobs, "set_requeue_state", lambda state: None)(self.state)
        try:
            exec(MAIN, module)  # noqa: S102
        except SystemExit as exc:
            self.statuses.append(exc.code)
        request = jobs.drain_requeue_request()
        self.reasons.append(jobs.drain_deferral_reason())
        if not request:
            return False
        assert request.get("progress") is True, "a continuation must not spend the deferral budget"
        # As it travels: in a JSON broker message.
        self.state = json.loads(json.dumps(request["state"]))
        self.delays.append(request["delay"])
        self.now += request["delay"]
        return True

    def run_all(self, limit=1000):
        for _ in range(limit):
            if not self.run():
                return self
        raise AssertionError(f"the chain did not end after {limit} runs")


@pytest.fixture(autouse=True)
def _clean_handoff():
    yield
    jobs.drain_requeue_request()
    jobs.drain_deferral_reason()
    getattr(jobs, "set_requeue_state", lambda state: None)(None)


@pytest.fixture
def chain(tmp_path, monkeypatch):
    return lambda services, **options: Chain(tmp_path, monkeypatch, services, **options)


@pytest.mark.parametrize("concurrent", [False, True], ids=["sequential", "concurrent"])
class TestAFailingOrder:
    def test_the_job_never_sleeps_and_each_service_keeps_its_number_of_tries(self, chain, concurrent):
        run = chain({"good": {"retries": 2}, "bad": {"retries": 2}}, fails={"bad"}, concurrent=concurrent).run_all()

        assert run.sleeps == []
        assert sorted(run.orders) == ["bad", "bad", "bad", "good"]
        assert run.delays == [30, 60]

    def test_the_issued_certificate_is_published_first_and_the_failure_reported_once(self, chain, concurrent):
        run = chain({"good": {"retries": 2}, "bad": {"retries": 2}}, fails={"bad"}, concurrent=concurrent).run_all()

        assert run.statuses == [1, 0, 2]
        assert run.reasons[0] and run.reasons[1] and run.reasons[2] is None

    def test_a_service_without_a_try_left_is_not_a_failure_until_the_chain_ends(self, chain, concurrent):
        run = chain({"once": {}, "twice": {"retries": 1}}, fails={"once", "twice"}, concurrent=concurrent).run_all()

        assert sorted(run.orders) == ["once", "twice", "twice"]
        assert run.statuses == [0, 2]
        assert "once" in run.reasons[0]


def test_one_failing_service_without_a_retry_ends_at_once(chain):
    run = chain({"bad": {}}, fails={"bad"}).run_all()

    assert (run.statuses, run.delays, run.orders) == ([2], [], ["bad"])


def test_the_last_run_reports_a_change_and_a_failure_when_it_issued_after_one(chain):
    """40 s per order: the first run ends before the third service, which is issued by the run that also ends the chain."""
    run = chain({"bad": {}, "a": {}, "b": {}}, fails={"bad"}, seconds=40).run_all()

    assert run.statuses == [1, 3]


@pytest.mark.parametrize("concurrent", [False, True], ids=["sequential", "concurrent"])
def test_hundreds_of_services_are_all_ordered_once_over_more_runs_than_the_deferral_budget(chain, concurrent):
    names = {f"s{i:03}": {} for i in range(300)}
    run = chain(names, seconds=25, concurrent=concurrent).run_all()

    assert sorted(run.orders) == sorted(names)
    assert len(run.statuses) > jobs.MAX_JOB_REQUEUES
    assert set(run.statuses) == {1}
    assert set(run.delays) == {1}


def test_no_order_starts_once_the_slot_was_held_for_the_budget(chain):
    run = chain({name: {} for name in "abcdefgh"}, seconds=25)

    assert run.run() is True
    assert run.orders == ["a", "b", "c"]


def test_a_service_never_ordered_goes_before_a_retry(chain):
    run = chain({"bad": {"retries": 1}, "a": {}, "b": {}}, fails={"bad"}, seconds=40).run_all()

    assert run.orders == ["bad", "a", "b", "bad"]


def test_what_the_chain_issued_is_not_ordered_again_even_when_the_comparison_forces_it(chain):
    run = chain({"good": {"force_renew": True, "retries": 1}, "bad": {"retries": 1}}, fails={"bad"}).run_all()

    assert run.orders.count("good") == 1


def test_the_next_run_follows_the_settings_of_that_moment(chain):
    run = chain({"renamed": {}, "removed": {"retries": 1}, "off": {"retries": 1}, "bad": {"retries": 1}}, fails={"removed", "off", "bad"})
    assert run.run() is True
    run.services["renamed"]["server_names"] = "renamed.example,www.renamed.example"
    del run.services["removed"]
    run.services["off"]["activated"] = False
    run.monkeypatch.setenv("SERVER_NAME", " ".join(run.services))
    run.orders.clear()
    run.run_all()

    assert sorted(run.orders) == ["bad", "renamed"]


def test_an_old_failure_does_not_get_new_tries_from_a_changed_setting(chain):
    """A newer dispatch gives the new settings their own tries; this chain must not add to them."""
    run = chain({"bad": {"retries": 1}}, fails={"bad"})
    assert run.run() is True
    run.services["bad"]["server_names"] = "other.example"
    run.run_all()

    assert run.orders == ["bad", "bad"]


def test_a_run_that_arrives_early_waits_again_without_ordering(chain):
    run = chain({"bad": {"retries": 1}}, fails={"bad"})
    assert run.run() is True
    run.now -= 20
    assert run.run() is True
    assert (run.orders, run.delays[-1]) == (["bad"], 20)


def test_a_run_with_no_dispatcher_behind_it_waits_and_retries_in_place(chain):
    run = chain({"bad": {"retries": 2}, "good": {}}, fails={"bad"}, dispatcher=False).run_all()

    assert run.orders == ["bad", "bad", "bad", "good"]
    assert run.sleeps == [30, 60]
    assert (run.statuses, run.delays) == ([3], [])


def test_accounts_retired_by_a_run_are_retired_again_after_the_next_restore(chain):
    """The next run restores the database copy, which can still hold the account: a tree without a live certificate is not written back."""
    run = chain({"bad": {"retries": 1}}, fails={"bad"})
    run.state = {"purged": ["dead-account"]}

    assert run.run() is True
    assert [call.args[1] for call in run.purge.call_args_list] == ["dead-account"]
    assert run.state["purged"] == ["dead-account"]


class TestWhatCannotBeChecked:
    """The listing failed, or the database refused the certificate: nothing the chain still owes may read as done."""

    def test_a_pending_forced_renewal_survives_a_listing_that_fails(self, tmp_path, monkeypatch):
        chain = Chain(tmp_path, monkeypatch, {"a": {"retries": 1}}, fails={"a"})
        chain.lineage("a", "old certificate")
        # Listed with other names than configured: a forced renewal.
        chain.listing = "Certificate Name: a\n  Domains: other.example\n"
        assert chain.run() is True
        chain.listing_code, chain.listing = 1, "certbot is broken"

        chain.run_all()

        assert chain.orders == ["a", "a"]
        assert chain.statuses[-1] == 2

    def test_a_certificate_the_database_refused_is_not_a_success(self, tmp_path, monkeypatch):
        chain = Chain(tmp_path, monkeypatch, {"a": {}})
        chain.unsaved = {"a"}

        chain.run_all()

        assert chain.orders == ["a"]
        # Changed material, run failed: what is on disk is still sent.
        assert chain.statuses == [3]

    def test_a_certificate_that_is_never_saved_is_ordered_no_more_than_its_tries(self, tmp_path, monkeypatch):
        chain = Chain(tmp_path, monkeypatch, {"a": {"retries": 2}})
        chain.unsaved = {"a"}
        for _ in range(10):
            # Every run restores a tree without it.
            if (chain.tmp_path / "data" / "live" / "a" / "fullchain.pem").is_file():
                chain.lineage("a", None)
            if not chain.run():
                break

        assert chain.orders == ["a", "a", "a"]
        assert chain.statuses[-1] == 3

    @pytest.mark.parametrize("restored", [None, "older certificate"])
    def test_an_issued_certificate_the_restored_tree_does_not_hold_is_ordered_again(self, tmp_path, monkeypatch, restored):
        chain = Chain(tmp_path, monkeypatch, {"a": {"retries": 1}, "b": {"retries": 1}}, fails={"b"})
        assert chain.run() is True
        chain.lineage("a", restored)
        if restored:
            chain.listing_code, chain.listing = 1, "certbot is broken"

        chain.run_all()

        assert chain.orders.count("a") == 2

    def test_a_lost_certificate_with_no_try_left_fails_the_chain(self, tmp_path, monkeypatch):
        chain = Chain(tmp_path, monkeypatch, {"a": {}, "b": {"retries": 1}}, fails={"b"})
        assert chain.run() is True
        chain.lineage("a", None)
        chain.fails = set()

        chain.run_all()

        assert chain.orders == ["a", "b", "b"]
        assert chain.statuses[-1] == 3
