"""The put-back of an accepted cache sends the cache of a state only when the manifest lists it and it is a real, non-linked directory.

`_put_back_accepted_cache` used to ask `state/cache` `is_dir()`, which follows a link and does not ask whether the manifest lists the kind; the
archive is built by `ApiCaller.send_files`, which resolves its target first, so a directory (or a link to one) planted in a state was sent,
authenticated, to an instance. Here the archive is built by the real `send_files` and the test reads what it holds. A kind that is missing or
recorded as not held keeps reporting itself as an incomplete restore.
"""

import json
import tarfile
from contextlib import nullcontext
from io import BytesIO
from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import _instance, _state

import instance_state
from ApiCaller import ApiCaller

VICTIM = "VICTIM-CONTENT-THAT-MUST-NOT-LEAVE-THE-WORKER"


class Archives(ApiCaller):
    """The real `ApiCaller.send_files`; only the wire is replaced by a recorder of what each archive holds."""

    def __init__(self, sent):
        super().__init__()
        self.sent = sent
        self.apis = [Mock(endpoint="http://bw-1:5000")]

    def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
        with tarfile.open(fileobj=BytesIO(files["archive.tar.gz"].read()), mode="r:gz") as archive:
            self.sent[url] = {m.name: (archive.extractfile(m).read() if m.isfile() else None) for m in archive.getmembers()}
        return True, {}


def _blob(sent) -> bytes:
    return b"\n".join(name.encode() + b"\n" + (content or b"") for members in sent.values() for name, content in members.items())


@pytest.fixture
def put_back(tmp_path, monkeypatch):
    root = tmp_path / "accepted"
    sent = {}
    monkeypatch.setattr(TASKS, "STATE_ROOT", root)
    monkeypatch.setattr(TASKS, "_caller_for", lambda api: Archives(sent))
    monkeypatch.setattr(TASKS, "_shares_cache_directory", lambda *a, **k: False)
    monkeypatch.setattr(TASKS, "_push_service_count", lambda logger: 1)
    monkeypatch.setattr(TASKS, "cache_publication_lock", lambda logger: nullcontext())
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "secret.txt").write_text(VICTIM)
    LOGGER.reset_mock()
    instance = _instance("bw-1")
    api = Mock(endpoint="http://bw-1:5000")

    def run():
        return TASKS._put_back_accepted_cache(instance, api, LOGGER)

    return root, instance, sent, victim, run


def _errors():
    return [str(call.args[0]) for call in LOGGER.error.call_args_list]


def _unlist_cache(state):
    path = state / "MANIFEST.json"
    manifest = json.loads(path.read_text())
    manifest["kinds"] = [kind for kind in manifest["kinds"] if kind != "cache"]
    path.write_text(json.dumps(manifest))


def _replace_with_link(path, target):
    for entry in sorted(path.rglob("*"), reverse=True):
        entry.unlink() if not entry.is_dir() else entry.rmdir()
    path.rmdir()
    path.symlink_to(target)


def test_the_cache_of_a_normal_state_is_put_back_as_before(put_back):
    root, instance, sent, _victim, run = put_back
    _state(root, instance, cache="accepted-cache")
    assert run() is True
    assert sent["/cache"] == {".": None, "job.txt": b"accepted-cache"} or sent["/cache"].get("./job.txt") == b"accepted-cache"
    assert not _errors()


def test_a_real_cache_directory_the_manifest_does_not_list_is_not_sent(put_back):
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="planted")
    _unlist_cache(state)
    assert instance_state.confirmed_set(root, instance) == state
    assert run() is False
    assert sent == {}
    assert any("holds no cache" in e for e in _errors())


def test_a_linked_cache_directory_the_manifest_does_not_list_is_never_sent(put_back):
    root, instance, sent, victim, run = put_back
    state = _state(root, instance, cache="planted")
    _unlist_cache(state)
    _replace_with_link(state / "cache", victim)
    assert instance_state.confirmed_set(root, instance) == state
    assert run() is False
    assert sent == {}
    assert VICTIM.encode() not in _blob(sent)
    assert any("holds no cache" in e for e in _errors())


def test_a_listed_cache_replaced_by_a_link_after_the_state_was_found_is_never_sent(put_back, monkeypatch):
    root, instance, sent, victim, run = put_back
    state = _state(root, instance, cache="accepted")
    _replace_with_link(state / "cache", victim)
    # The swap this guards against happens between `confirmed_set` and the send; the state is handed over as it was found.
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert sent == {}
    assert any("holds no cache" in e for e in _errors())


def test_a_listed_cache_that_is_missing_still_reports_an_incomplete_restore(put_back, monkeypatch):
    root, instance, sent, _victim, run = put_back
    state = _state(root, instance, cache="accepted")
    (state / "cache" / "job.txt").unlink()
    (state / "cache").rmdir()
    monkeypatch.setattr(TASKS, "confirmed_set", lambda root_, instance_, **_kw: state)
    assert run() is False
    assert "The recovery copy of bw-1 holds no cache: the cache it was sent stays on its disk, the restore is incomplete" in _errors()
    assert sent == {}


def test_a_cache_recorded_as_not_held_still_reports_an_incomplete_restore(put_back):
    root, instance, sent, _victim, run = put_back
    _state(root, instance, cache=None, not_held=("cache",))
    assert run() is False
    assert any("holds no cache" in e for e in _errors())
    assert sent == {}


def test_an_instance_without_a_state_still_reports_it(put_back):
    _root, _instance_, sent, _victim, run = put_back
    assert run() is False
    assert any("holds no recovery copy of it" in e for e in _errors())
    assert sent == {}
