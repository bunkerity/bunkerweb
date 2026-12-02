"""The job-driven round copies, sends and keeps the cache without the internal temporaries of its writers (F6-CACHE, Finding 1).

The recovery copy (`_copy_cache_for_recovery`) walks the whole cache. A staged write (`.<name>.<8>.bw-tmp`) or a withdrawal backup an older build left
(`.<name>.pending-delete`) in it used to be sent to every instance and promoted into the recovery state, and an older recovery state that holds one was put back with
it. The archives are built by the real `ApiCaller.send_files`; a plugin file that only looks like a temporary is kept and published.
"""

import pytest

import instance_state
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import REFUSED, _state, _write
from test_round_capture_pinned_on_send import Round

KEY = "-----BEGIN PRIVATE KEY-----\nwithdrawn\n"
INTERNAL = (".key.pem.pending-delete", ".job.txt.abcdefgh.bw-tmp")
LOOKALIKES = ("report.pending-delete", "x.bw-tmp", ".x.short.bw-tmp")


@pytest.fixture
def rounding(tmp_path, monkeypatch):
    LOGGER.reset_mock()
    ns = Round(tmp_path, monkeypatch)
    _state(ns.push.root, ns.instance, cache="old")
    return ns


def _dirty_cache(directory):
    for name in INTERNAL:
        _write(directory / "svc.example", name, KEY)
    for name in LOOKALIKES:
        _write(directory / "svc.example", name, "plugin data")
    _write(directory / "svc.example", "cert.pem", "certificate")


def _service_names(members):
    return sorted(name.rsplit("/", 1)[-1] for name in members if "svc.example/" in name)


def test_a_round_sends_and_keeps_the_cache_without_the_internal_temporaries(rounding):
    ns = rounding
    _dirty_cache(ns.push.live)

    ns.run()

    assert _service_names(ns.sent["/cache"]) == sorted(("cert.pem", *LOOKALIKES)), "the instances are sent the whole cache but for the internal names"
    kept = ns.push.cache_of(ns.instance)
    assert sorted(name.rsplit("/", 1)[-1] for name in kept if "svc.example/" in name) == sorted(
        ("cert.pem", *LOOKALIKES)
    ), "the recovery copy holds none either"


def test_a_recovery_state_of_an_earlier_build_that_holds_one_is_put_back_without_it(rounding, monkeypatch):
    """The state was captured before this change: its cache holds a withdrawn key beside the files. A refused reload puts that state back."""
    ns = rounding
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *args, **kwargs: False)  # a remote instance: the put-back is made
    state_cache = instance_state.set_path(ns.push.root, ns.instance) / "cache"
    _dirty_cache(state_cache)
    ns.push.responses[ns.instance["hostname"]] = REFUSED

    with pytest.raises(RuntimeError):  # the refused reload still fails the round
        ns.run()

    assert _service_names(ns.sent["/cache"]) == sorted(("cert.pem", *LOOKALIKES)), "what is put back is the state without its internal files"
    assert KEY.encode() not in b"".join(content for content in ns.sent["/cache"].values() if isinstance(content, bytes)), "the withdrawn key was not sent again"


class _RowsDb:
    def __init__(self, files, fail=False):
        self.files, self.fail = files, fail

    def get_jobs_cache_files(self, **kwargs):
        if self.fail:
            raise RuntimeError("connection lost")
        return [
            {"plugin_id": "certificates", "job_name": "deploy-certificates", "service_id": "svc.example", "file_name": name, "checksum": "x"}
            for name in self.files
        ]

    def get_job_cache_file(self, job_name, file_name, *, service_id="", plugin_id="", with_info=False, with_data=True):
        return self.files.get(file_name)


def test_a_round_settles_an_interrupted_set_before_it_copies_the_cache(rounding, monkeypatch):
    """The round is a push path of its own: no job start precedes it. It repairs in the very hold of the lock that copies."""
    ns = rounding
    # The `jobs` module the worker was loaded with is not necessarily the one this file imports: patch the one `repair_interrupted_sets` runs in.
    monkeypatch.setitem(TASKS.repair_interrupted_sets.__globals__, "CACHE_PATH", ns.push.live)
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: _RowsDb({"cert.pem": b"CERT", "key.pem": b"KEY"}))
    _write(ns.push.live / "certificates" / "svc.example", "cert.pem", "CERT")  # key.pem was taken out when the process died

    ns.run()

    files = {name: content for name, content in ns.sent["/cache"].items() if isinstance(content, bytes) and "svc.example" in name}
    assert sorted(files) == ["./certificates/svc.example/cert.pem", "./certificates/svc.example/key.pem"]
    assert ns.sent["/cache"]["./certificates/svc.example/key.pem"] == b"KEY"
    kept = ns.push.cache_of(ns.instance)
    assert kept["certificates/svc.example/key.pem"] == "KEY", "and the recovery copy keeps the whole set"


def test_a_round_that_cannot_settle_the_set_sends_nothing_and_stays_owed(rounding, monkeypatch):
    ns = rounding
    monkeypatch.setitem(TASKS.repair_interrupted_sets.__globals__, "CACHE_PATH", ns.push.live)
    monkeypatch.setattr(TASKS, "get_worker_db", lambda: _RowsDb({}, fail=True))

    with pytest.raises(TASKS.repair_interrupted_sets.__globals__["CachePublicationLockError"]):
        ns.run()

    assert ns.sent == {}, "nothing reached an instance"
    assert not [p for p in ns.push.root.iterdir() if p.name.startswith(".capture-cache-") and any(p.rglob("*.pem"))]
