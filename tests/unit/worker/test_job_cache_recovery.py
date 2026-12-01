"""A job-driven cache push keeps the recovery state of each instance in step with what that instance was sent.

A job that exits with a "changed" code ships `/var/cache/bunkerweb` to the instances and reloads them, outside
`push-configs`. After that reload the instance runs the new cache; its recovery state (the copy a refused `push-configs` save
restores) used to keep the older one, so a later refused save silently put an older cache over a newer accepted one. These pin
that the state follows: per instance, only after ITS reload is confirmed, from a copy taken in the same hold of the publication
lock that sends it, never creating a state for an instance that has none, and never left behind.
"""

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

import instance_state
from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_reload_broadcast import _LockRedis, _with_redis

OK = {"status": "success", "msg": "reload successful"}
REFUSED = {"status": "error", "msg": "config check failed"}


def _instance(name, created="2026-01-01"):
    return {"hostname": name, "creation_date": created}


def _write(root: Path, name: str, text: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)


def _state(root: Path, instance, *, cache="old", not_held=()):
    """A confirmed state of `instance` as push-configs leaves it: nginx tree, cache and a small kind, manifest last."""
    instance_state.ensure_state_root(root)
    final = instance_state.set_path(root, instance)
    staging = final.with_name(final.name + ".new")
    _write(staging / "nginx", "variables.env", "nginx-accepted\n")
    kinds = ["nginx", "custom_configs"]
    _write(staging / "custom_configs", "http.conf", "custom-accepted")
    if cache is not None:
        _write(staging / "cache", "job.txt", cache)
        kinds.append("cache")
    instance_state.install_set(staging, final, instance, kinds, "confirmed reload", tuple(not_held))
    return final


class Push:
    """One job-driven round over fake instances: what `send_files` receives is read at the moment it is sent."""

    def __init__(self, tmp_path, monkeypatch, instances):
        self.root = tmp_path / "accepted"
        self.live = tmp_path / "live-cache"
        _write(self.live, "job.txt", "new")
        monkeypatch.setattr(TASKS, "STATE_ROOT", self.root)
        monkeypatch.setattr(TASKS, "CACHE_DIR", str(self.live))
        self.events = []
        self.sent_from = []
        self.sent = {}
        self.during_send = None
        self.instances = instances
        self.apis = Mock()
        self.apis.apis = [Mock(endpoint=f"http://{i['hostname']}:5000") for i in instances]
        self.apis.bw_instances = instances
        self.apis.send_files = self._send_files
        self.responses = {i["hostname"]: OK for i in instances}
        self.apis.send_to_apis = lambda *a, **k: (all(r is OK for r in self.responses.values()), self.responses)

        @contextmanager
        def lock(_logger):
            self.events.append("lock")
            yield
            self.events.append("unlock")

        monkeypatch.setattr(TASKS, "cache_publication_lock", lock)
        real_copytree = TASKS.copytree
        monkeypatch.setattr(TASKS, "copytree", lambda *a, **k: (self.events.append("copy"), real_copytree(*a, **k))[1])
        monkeypatch.setattr(TASKS, "get_worker_db", lambda: None)

    def _send_files(self, path, endpoint, **kwargs):
        # What `ApiCaller.send_files` does once the archive is built: the caller's check runs, and only then does anything leave.
        if kwargs.get("before_send") is not None:
            kwargs["before_send"]()
        self.events.append("send")
        self.sent_from.append(str(path))
        self.sent = {p.relative_to(path).as_posix(): p.read_text() for p in Path(path).rglob("*") if p.is_file()}
        # the copy's own mode follows its source after the copy; what keeps it private is the capture directory above it
        self.mode_during_send = [q.stat().st_mode & 0o777 for q in (Path(path).parent, self.root) if q.exists() and q != self.live.parent]
        if self.during_send:
            self.during_send()
        return True

    def run(self):
        with _with_redis(_LockRedis()):
            TASKS._request_reload_debounced(self.apis, BROKER, LOGGER)

    def state(self, instance):
        return instance_state.confirmed_set(self.root, instance)

    def cache_of(self, instance):
        state = self.state(instance)
        return (
            None
            if state is None or not (state / "cache").is_dir()
            else {p.relative_to(state / "cache").as_posix(): p.read_text() for p in (state / "cache").rglob("*") if p.is_file()}
        )

    def cache_on_disk(self, instance):
        """What the state directory holds as its cache, eligible or not: the proof that nothing was promoted over it."""
        cache = instance_state.set_path(self.root, instance) / "cache"
        return {p.relative_to(cache).as_posix(): p.read_text() for p in cache.rglob("*") if p.is_file()} if cache.is_dir() else None

    def record_pending(self, instance):
        """Whether the eligibility record of `instance` is pending (a publication owns it and nobody put its generation back)."""
        record = instance_state.read_record_checked(instance_state.record_path(self.root, instance))[0]
        return record is not None and record.owner is not None

    def leftovers(self):
        return sorted(p.name for p in self.root.iterdir() if p.name.startswith(".capture")) if self.root.is_dir() else []


def test_a_confirmed_reload_makes_the_cache_that_was_sent_the_cache_of_the_state(tmp_path, monkeypatch):
    """The reviewer's sequence: an ordinary job pushes a new cache, then a save is refused and restores the state."""
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.run()
    assert push.cache_of(instance) == {"job.txt": "new"}, "a later refused save would restore an older cache"
    assert push.sent == {"job.txt": "new"}
    manifest = json.loads((push.state(instance) / "MANIFEST.json").read_text())
    assert manifest["kinds"] == ["nginx", "custom_configs", "cache"] and manifest["not_held"] == []
    assert (push.state(instance) / "nginx" / "variables.env").read_text() == "nginx-accepted\n", "the other kinds are carried over untouched"
    assert (push.state(instance) / "custom_configs" / "http.conf").read_text() == "custom-accepted"


def test_a_refused_reload_promotes_nothing_for_that_instance(tmp_path, monkeypatch):
    """The instance keeps the generation its older cache belongs to: that is the cache a restore must put back."""
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Push(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-2"] = REFUSED
    with pytest.raises(RuntimeError):
        push.run()
    assert push.cache_of(one) == {"job.txt": "new"}, "the instance that reloaded runs the new cache"
    assert push.cache_on_disk(two) == {"job.txt": "old"}, "the instance that refused is not promoted: its state is the old one"
    assert (
        push.record_pending(two) and push.cache_of(two) is None
    ), "no put-back was made on it (the instance is unreachable here): the old copy is not eligible for any run"
    assert not push.record_pending(one)


def test_an_instance_without_a_state_gets_none_from_a_cache_only_push(tmp_path, monkeypatch):
    """A cache alone is not a state: there is no configuration to restore it with."""
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    push.run()
    assert push.state(instance) is None
    assert not instance_state.set_path(push.root, instance).exists()
    assert push.sent_from == [str(push.live)], "with no state to keep, nothing is copied: the live tree is sent as before"


def test_the_copy_is_taken_and_sent_inside_one_hold_of_the_publication_lock(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance)
    push.run()
    assert push.events == ["lock", "copy", "send", "unlock"]
    assert push.sent_from[0] != str(push.live), "the instance is sent the copy, not the live tree"


def test_a_job_publishing_during_the_send_changes_neither_what_was_sent_nor_what_is_kept(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance)
    push.during_send = lambda: _write(push.live, "job.txt", "published-later")
    push.run()
    assert push.sent == {"job.txt": "new"}
    assert push.cache_of(instance) == {"job.txt": "new"}, "the state is what the instance received, not what the live tree says afterwards"


def test_the_copy_is_owner_only_and_never_left_behind(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance)
    push.run()
    assert push.mode_during_send and all(mode & 0o077 == 0 for mode in push.mode_during_send), [oct(m) for m in push.mode_during_send]
    assert push.leftovers() == []


def test_the_copy_is_removed_when_the_send_fails_too(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance)
    push.apis.send_files = Mock(side_effect=RuntimeError("instance unreachable"))
    with pytest.raises(RuntimeError):
        push.run()
    assert push.leftovers() == []
    assert push.cache_on_disk(instance) == {"job.txt": "old"}, "nothing was sent, nothing is promoted"
    assert (
        push.record_pending(instance) and push.cache_of(instance) is None
    ), "the send was attempted and nothing put the old copy back: no run reads it as eligible"


def test_a_copy_that_cannot_be_taken_does_not_keep_an_older_cache_as_if_it_were_current(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")

    def boom(*args, **kwargs):
        raise OSError("no space left on device")

    monkeypatch.setattr(TASKS, "copytree", boom)
    push.run()
    assert push.sent_from == [str(push.live)], "the cache is still pushed"
    state = push.state(instance)
    assert state is not None, "the rest of the state is intact"
    manifest = json.loads((state / "MANIFEST.json").read_text())
    assert "cache" not in manifest["kinds"] and manifest["not_held"] == ["cache"], "a restore from it must report itself incomplete"
    assert not (state / "cache").exists(), "the older cache is not kept"
    assert push.leftovers() == []


def test_a_state_that_holds_no_cache_holds_the_one_that_was_sent(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache=None, not_held=("cache",))
    push.run()
    assert push.cache_of(instance) == {"job.txt": "new"}
    assert json.loads((push.state(instance) / "MANIFEST.json").read_text())["not_held"] == []


def test_a_state_of_another_instance_is_left_alone(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Push(tmp_path, monkeypatch, [one])
    _state(push.root, one)
    _state(push.root, two, cache="old")
    push.run()
    assert push.cache_of(two) == {"job.txt": "old"}


def test_a_caller_without_instance_rows_keeps_the_old_behaviour(tmp_path, monkeypatch):
    """BUNKERWEB_INSTANCES (the diagnostic fallback) carries no database row, so no state is promoted or put back. Its destinations are armed all the same (Rule B, FIX-GEN-21): a host
    that already has a record is pending after the round, so the older copy is no longer eligible and the disk is untouched."""
    instance = _instance("bw-1")
    push = Push(tmp_path, monkeypatch, [instance])
    _state(push.root, instance)
    push.apis.bw_instances = Mock()
    push.run()
    assert push.sent_from == [str(push.live)]
    assert push.cache_on_disk(instance) == {"job.txt": "old"}, "nothing was promoted over the state"
    assert push.record_pending(instance) and push.cache_of(instance) is None


def test_the_caller_built_from_the_database_carries_its_instance_rows():
    """`_get_apis` is where the rows and the callers are paired; a caller built elsewhere carries none."""
    rows = [{"hostname": "bw-1", "status": "up", "credential": None}, {"hostname": "bw-2", "status": "down"}]
    db = Mock()
    db.get_instances.return_value = rows
    api_module, caller_module = Mock(), Mock()
    caller_module.ApiCaller = lambda apis: Mock(apis=apis)
    api_module.API.from_instance = lambda row, token=None: Mock(endpoint=f"http://{row['hostname']}:5000")
    with patch.object(TASKS, "get_worker_db", return_value=db), patch.object(TASKS, "_api_token", return_value=None), patch.dict(
        "sys.modules", {"API": api_module, "ApiCaller": caller_module}
    ):
        caller = TASKS._get_apis(LOGGER)
    assert caller.bw_instances == [rows[0]], "parallel to the callers: the instance marked down is in neither"
    assert len(caller.apis) == 1
