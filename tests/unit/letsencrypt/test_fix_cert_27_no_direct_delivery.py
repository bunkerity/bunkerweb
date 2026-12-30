"""FIX-CERT-27: the certbot jobs deliver nothing themselves; the worker's cache round is the only delivery.

A job that issued or renewed something exits `1` (`3` for a partial renewal), sends no cache, makes no reload request and touches no recovery record. The round
that `execute_job` runs for that exit code arms the instances with its own owner, delivers under the publication lock and promotes the new cache after its
confirmed reload. Why a push owed by a job that finishes inside another round's window is not dropped:
`tests/unit/worker/test_fix_cert_27_debounce.py`.
"""

import ast
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
JOBS = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs"
SCRIPTS = ["certbot-new.py", "certbot-renew.py"]

sys.path.insert(0, str(ROOT / "tests/unit/worker"))

import instance_state  # noqa: E402
from test_job_cache_recovery import Push, _state  # noqa: E402
from test_resume_partial_renewal import BEFORE, rotate, run_renew  # noqa: E402

# Every name the direct delivery needed: a job that mentions one of them can send, reload or arm a record again.
DELIVERY_NAMES = {
    "API",
    "ApiCaller",
    "send_files",
    "send_to_apis",
    "direct_publication",
    "DirectPublication",
    "record_reload_responses",
    "cache_publication_lock",
    "STATE_ROOT",
    "RELOAD_TIMEOUT",
    "get_instances",
}


@pytest.mark.parametrize("script", SCRIPTS)
def test_the_job_names_nothing_it_would_need_to_deliver(script):
    tree = ast.parse((JOBS / script).read_text(), filename=script)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.name for alias in node.names)
            names.add(node.module or "")
    assert names & DELIVERY_NAMES == set()
    assert "le_cache_write_lock" in names, "the job still serializes its own cache-row write"


def test_certbot_new_exits_1_for_an_issued_run():
    """`status` goes 0 -> 1 where a service was issued or renewed, and nothing after the persist block resets it (the old delivery block did, once a reload was confirmed)."""
    source = (JOBS / "certbot-new.py").read_text()
    tree = ast.parse(source)
    set_one = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "status" for t in node.targets)
        and isinstance(node.value, ast.IfExp)
        and ast.unparse(node.value) == "1 if status == 0 else status"
    ]
    assert len(set_one) >= 2, "an issued and a renewed service both raise status to 1"
    zero_after_persist = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "status" for t in node.targets)
        and isinstance(node.value, ast.Constant)
        and node.value.value == 0
        and node.col_offset > 0  # the initial `status = 0` is at module level
    ]
    assert zero_after_persist == [], "no nested assignment sets status back to 0"
    assert source.rstrip().endswith("sys_exit(status)")


class TestRenewSendsNothing:
    def test_an_issued_run_exits_1_and_sends_nothing(self, tmp_path, monkeypatch):
        code, caller, job = run_renew(tmp_path, monkeypatch, before=BEFORE, certbot=rotate("a.example"))
        assert code == 1
        caller.send_files.assert_not_called()
        caller.send_to_apis.assert_not_called()
        job.db.get_instances.assert_not_called()

    def test_a_partial_renewal_exits_3_not_2(self, tmp_path, monkeypatch):
        code, caller, _ = run_renew(tmp_path, monkeypatch, before=BEFORE, certbot=rotate("a.example"), returncode=1)
        assert code == 3
        caller.send_files.assert_not_called()

    def test_a_run_that_changed_nothing_exits_0(self, tmp_path, monkeypatch):
        code, caller, _ = run_renew(tmp_path, monkeypatch, before=BEFORE)
        assert code == 0
        caller.send_files.assert_not_called()


def test_a_job_that_renewed_then_the_workers_round_ends_with_a_plain_record_of_the_new_cache(tmp_path, monkeypatch):
    """The chain in-process: the job (exit 1, no record touched), then the round `execute_job` runs for that exit code."""
    instance = {"hostname": "bw-1", "creation_date": "2026-01-01"}
    push = Push(tmp_path, monkeypatch, [instance])  # its live cache holds job.txt = "new", what the job wrote
    _state(push.root, instance, cache="old")
    before = instance_state.read_record_checked(instance_state.record_path(push.root, instance))[0]
    assert before is not None and before.owner is None

    code, caller, _ = run_renew(tmp_path / "job", monkeypatch, before=BEFORE, certbot=rotate("a.example"))
    assert code == 1
    caller.send_files.assert_not_called()
    after_job = instance_state.read_record_checked(instance_state.record_path(push.root, instance))[0]
    assert after_job == before, "the job arms nothing: the record is as the last confirmed reload left it"
    assert push.cache_of(instance) == {"job.txt": "old"}

    monkeypatch.delitem(sys.modules, "ApiCaller")  # the job's stub: the round runs in the worker, with the real module
    push.run()
    record = instance_state.read_record_checked(instance_state.record_path(push.root, instance))[0]
    assert record is not None and record.owner is None, "the round promoted: the record is plain again"
    assert record.generation != before.generation
    assert push.cache_of(instance) == {"job.txt": "new"}
