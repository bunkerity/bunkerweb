"""A job-driven reload is decided the way a full push decides one, and an instance that did not take it gets its accepted cache back.

`push-configs` asks the instances which generation became ready when a reload only failed to confirm in time, and puts the last
accepted files back on an instance that refused. The worker's cache push used to do neither: an instance that confirmed late kept
the OLD cache recorded as its state (a later refused save restored something older than what it ran), and an instance that
refused kept the NEW, refused cache on its disk (a restart loaded it). These pin the sequences (m) a reload confirmed late,
(n) a reload refused, and the cases between them (never confirmed, never attempted, nothing to put back, an instance that shares the
worker's cache directory).
"""

import errno
import shutil
import socket
import subprocess
from pathlib import Path
from socket import AF_INET, SOCK_STREAM

import pytest


from test_delivery_guarantees import TASKS
from test_job_cache_recovery import REFUSED, Push, _instance, _state, _write

ROOT = Path(__file__).resolve().parents[3]
LUA_DIR = ROOT / "src" / "bw" / "lua"
needs_lua = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua binary is not installed")
# The swap an instance does with an archive pushed to `/cache`: the shipped `pushswap.swap`, run by the Lua interpreter.
SWAP = """
package.path = "{lua_dir}/?.lua;" .. package.path
local pushswap = require("bunkerweb.pushswap")
local ok, err = pushswap.swap("{destination}", "{staging}")
print("swap:", tostring(ok), tostring(err))
"""

# The namespace of the module the worker really calls: another test file can have evicted and re-imported the module by name.
_CONFIRMATION = TASKS.hosts_confirmed_late.__globals__

SLOW = {"status": "error", "msg": "reload failed: timed out waiting for new workers after 20s", "generation": "7:1:1000.5"}
NOT_ATTEMPTED = {"status": "error", "msg": "reload not attempted: nginx -t did not finish inside the 25s budget"}


def _tree(path: Path) -> dict:
    return {p.relative_to(path).as_posix(): p.read_text() for p in Path(path).rglob("*") if p.is_file()}


def _host(api) -> str:
    return api.endpoint.split("//")[1].split(":")[0]


def _shipped_swap(destination: Path, sent: Path) -> None:
    """What an instance does when a push lands in the directory it shares with the worker: the shipped `pushswap.swap`, not a double."""
    staging = destination / ".bw-staging"
    shutil.copytree(sent, staging)
    result = subprocess.run(
        ["lua", "-e", SWAP.format(lua_dir=LUA_DIR.as_posix(), destination=destination.as_posix(), staging=staging.as_posix())],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0 and "swap:\ttrue" in result.stdout, result.stdout + result.stderr


class LocalAddressesOnly:
    """The socket layer of `_shares_cache_directory`, injected so that no test needs the host to allow `socket` or `bind`.

    An address of 127.0.0.0/8 binds; every other address answers what a real host answers for an address it does not own, EADDRNOTAVAIL.
    """

    def __init__(self, family, kind):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def bind(self, sockaddr):
        if not str(sockaddr[0]).startswith("127."):
            raise OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")


class Round(Push):
    """A job-driven round over fake instances that also keeps what is on each instance's disk, and what is put back there."""

    def __init__(self, tmp_path, monkeypatch, instances, *, ready=(), colocated=()):
        super().__init__(tmp_path, monkeypatch, instances)
        self.disk = {i["hostname"]: {"job.txt": "old"} for i in instances}
        self.put_back = []
        self.restore_ok = True
        self.colocated = set(colocated)
        round_ = self

        class Caller:
            def __init__(self, api):
                self.host = _host(api)

            def send_files(self, path, endpoint, timeout=None, **kwargs):
                if kwargs.get("before_send") is not None:  # `ApiCaller.send_files`: after the archive, before the first request
                    kwargs["before_send"]()
                tree = _tree(Path(path))
                round_.put_back.append((self.host, endpoint, tree))
                if self.host in round_.colocated:
                    # an instance that reads this worker's own cache directory: its shipped swap replaces the live one
                    _shipped_swap(round_.live, Path(path))
                else:
                    round_.disk[self.host] = tree
                return round_.restore_ok

        monkeypatch.setattr(TASKS, "_caller_for", lambda api: Caller(api))

        def resolve(host, port, **_kwargs):
            """The names of the fake fleet: an instance on this host is a local address, the others are TEST-NET-1 addresses no host owns."""
            if host in round_.colocated:
                address = "127.0.0.2"
            elif host.startswith(("127.", "192.0.2.")):
                address = host
            else:
                address = f"192.0.2.{sum(host.encode()) % 250 + 1}"
            return [(AF_INET, SOCK_STREAM, 6, "", (address, 0))]

        monkeypatch.setattr(TASKS, "getaddrinfo", resolve, raising=False)
        monkeypatch.setattr(TASKS, "new_socket", LocalAddressesOnly, raising=False)
        # A clock of its own: the wait lasts at least the declared read timeout (30 s), which no test sits through.
        now = [0.0]
        monkeypatch.setitem(_CONFIRMATION, "monotonic", lambda: now[0])
        monkeypatch.setitem(_CONFIRMATION, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
        monkeypatch.setitem(_CONFIRMATION, "generation_ready", lambda api, generation, budget=None: _host(api) in ready)

    def _send_files(self, path, endpoint, **kwargs):
        sent = super()._send_files(path, endpoint, **kwargs)
        for host in self.disk:  # a push reaches every instance
            self.disk[host] = dict(self.sent)
        return sent

    def run(self):
        try:
            super().run()
        finally:
            self.live_after = _tree(self.live)


# ── (m) a reload confirmed after the confirmation window ─────────────────────────────────────────────────────────────


def test_a_reload_that_becomes_ready_after_the_window_is_kept_like_a_confirmed_one(tmp_path, monkeypatch):
    """The reviewer's sequence: the instance runs the new cache, so its state must hold it, not the older one."""
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance], ready={"bw-1"})
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = SLOW
    push.run()  # no RuntimeError: the reload counts
    assert push.cache_of(instance) == {"job.txt": "new"}, "a later refused save would restore an older cache than the one it serves"
    assert push.disk["bw-1"] == {"job.txt": "new"}, "and the cache it was sent stays on its disk"
    assert push.put_back == [], "nothing is put back on an instance that took the reload"
    assert push.leftovers() == []


def test_the_late_confirmation_asks_for_the_generation_the_reload_named_and_only_for_that(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Round(tmp_path, monkeypatch, [one, two], ready={"bw-1"})
    asked = []
    monkeypatch.setitem(_CONFIRMATION, "generation_ready", lambda api, generation, budget=None: asked.append((api.endpoint, generation)) or True)
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-1"] = SLOW
    # init did not confirm readiness: the answer comes after the HUP (api.lua:315/:348, a marker that cannot be read counts as a changed marker), so the candidate may be starting: not proof (FIX-R50-28)
    push.responses["bw-2"] = {"status": "error", "msg": "reload failed: initialization did not confirm readiness", "generation": "8:1:1000.9"}
    with pytest.raises(RuntimeError):
        push.run()
    assert asked == [("http://bw-1:5000", "7:1:1000.5")], "only the confirmation timeout asks about a generation"
    assert push.cache_of(one) == {"job.txt": "new"}
    assert push.cache_of(two) is None, "the readiness reply proves nothing about what bw-2 runs: its record stays pending, no recovery copy is claimed"


def test_the_late_confirmation_lasts_as_long_as_the_read_timeout_declared_to_the_instance(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = SLOW
    now = [0.0]
    monkeypatch.setenv("RELOAD_MIN_TIMEOUT", "90")
    monkeypatch.setitem(_CONFIRMATION, "monotonic", lambda: now[0])
    monkeypatch.setitem(_CONFIRMATION, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    monkeypatch.setitem(_CONFIRMATION, "generation_ready", lambda api, generation, budget=None: now[0] >= 60)
    push.run()  # no RuntimeError: ready at 60 s, inside the 90 s
    assert now[0] == 60
    assert push.cache_of(instance) == {"job.txt": "new"}
    assert push.put_back == []


def test_a_refused_reload_is_not_waited_on(monkeypatch):
    api = type("Api", (), {"endpoint": "http://bw-1:5000"})()

    def never(*args, **kwargs):
        raise AssertionError("a refusal is final: nothing to ask, nothing to wait for")

    monkeypatch.setitem(_CONFIRMATION, "sleep", never)
    refused = {"status": "error", "msg": "config check failed: nginx: [emerg] bogus", "generation": "7:1:1000.5"}
    assert _CONFIRMATION["hosts_confirmed_late"]([api], {"bw-1": refused}, probe=never) == []


# ── (n) a reload that was refused, or never confirmed ────────────────────────────────────────────────────────────────


def test_a_refused_reload_puts_the_accepted_cache_back_on_the_instance_so_a_restart_loads_it(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    with pytest.raises(RuntimeError, match="Failed to request BunkerWeb reload"):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}, "the disk of the instance holds the last accepted cache again"
    assert push.put_back == [("bw-1", "/cache", {"job.txt": "old"})]
    assert push.cache_of(instance) == {"job.txt": "old"}, "its state is untouched: it still describes the generation that runs"
    assert push.live_after == {"job.txt": "new"}, "the worker's own cache is untouched: the owed retry sends the new one again"
    assert push.leftovers() == []


def test_an_instance_that_never_confirmed_is_treated_as_not_having_taken_the_reload(tmp_path, monkeypatch):
    """Neither confirmed nor refused inside the budget: the disk only ever holds a confirmed cache, the retry decides it."""
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance], ready=())
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = SLOW
    with pytest.raises(RuntimeError):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}
    # Rule A: the confirmation timeout is not evidence of what the host runs (it may already serve the new generation), so the put-back is disk only and the record stays pending.
    assert push.cache_of(instance) is None


def test_an_instance_that_never_attempted_the_reload_has_the_accepted_cache_put_back(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = NOT_ATTEMPTED
    with pytest.raises(RuntimeError):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}


def test_an_instance_that_answered_nothing_has_the_accepted_cache_put_back_too(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.apis.send_to_apis = lambda *a, **k: (False, {})  # the request failed: no answer at all
    with pytest.raises(RuntimeError):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}


def test_one_instance_that_took_the_reload_and_one_that_did_not_are_each_settled_on_their_own_answer(tmp_path, monkeypatch):
    one, two = _instance("bw-1"), _instance("bw-2")
    push = Round(tmp_path, monkeypatch, [one, two])
    for instance in (one, two):
        _state(push.root, instance, cache="old")
    push.responses["bw-2"] = REFUSED
    with pytest.raises(RuntimeError):
        push.run()
    assert push.disk == {"bw-1": {"job.txt": "new"}, "bw-2": {"job.txt": "old"}}
    assert push.cache_of(one) == {"job.txt": "new"} and push.cache_of(two) == {"job.txt": "old"}
    assert [host for host, _, _ in push.put_back] == ["bw-2"]


def test_a_failed_send_puts_the_accepted_cache_back_on_the_instances_that_may_hold_the_new_one(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.apis.send_files = lambda path, endpoint, **kwargs: (push._send_files(path, endpoint, **kwargs), False)[1]
    with pytest.raises(RuntimeError, match="Failed to send"):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}, "an instance that received the new cache and will not be reloaded has nothing to keep it"


# ── what cannot be put back is said, by name ─────────────────────────────────────────────────────────────────────────


def test_a_put_back_that_fails_names_the_instance_in_the_failure_of_the_round(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    push.restore_ok = False
    with pytest.raises(RuntimeError) as failure:
        push.run()
    assert "bw-1" in str(failure.value) and "could not be put back" in str(failure.value)


def test_an_instance_with_a_state_that_holds_no_cache_is_reported_not_silently_left(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache=None, not_held=("cache",))
    push.responses["bw-1"] = REFUSED
    with pytest.raises(RuntimeError) as failure:
        push.run()
    assert "bw-1" in str(failure.value)
    assert push.disk["bw-1"] == {"job.txt": "new"}, "there is nothing to put back: the cache it was sent stays, and the run says so"


def test_an_instance_on_this_host_keeps_the_refused_cache_and_the_workers_live_cache_is_not_replaced(tmp_path, monkeypatch):
    """An all-in-one or Linux instance reads the very directory the jobs write: a put-back there is the worker's own cache."""
    instance = _instance("127.0.0.1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["127.0.0.1"] = REFUSED
    with pytest.raises(RuntimeError) as failure:
        push.run()
    assert push.put_back == [], "no request is made: it would replace the live cache"
    assert push.live_after == {"job.txt": "new"}
    assert "127.0.0.1" in str(failure.value)


@needs_lua
def test_an_instance_sharing_the_cache_directory_under_another_name_is_known_before_anything_is_sent_to_it(tmp_path, monkeypatch):
    """The reviewer's sequence. The instance is reached by a name that is not loopback but is on this host, and its swap is the
    shipped `pushswap.swap`: it keeps every `.bw-` entry of the directory, so a probe file named like one survives it and the
    worker concluded 'not shared' after it had already replaced its own live cache with the accepted one. Sharing is now
    established from the address, before the put-back is sent: no request is made, the live cache is what it was."""
    instance = _instance("bw-local")
    push = Round(tmp_path, monkeypatch, [instance], colocated={"bw-local"})
    _state(push.root, instance, cache="old")
    push.responses["bw-local"] = REFUSED
    with pytest.raises(RuntimeError) as failure:
        push.run()
    assert push.put_back == [], "no request is made to an instance that reads the worker's own cache"
    assert push.live_after == {"job.txt": "new"}, "the live cache is untouched: the owed retry sends the new one again"
    assert "bw-local" in str(failure.value)
    assert [p.name for p in push.live.iterdir()] == ["job.txt"], "nothing was written into the live directory, not even a probe"
    assert push.leftovers() == []


@needs_lua
def test_the_shipped_swap_keeps_what_a_reserved_name_probe_would_have_been(tmp_path):
    """Pins the fact the old probe rested on, against the shipped code: `pushswap.swap` keeps `.bw-*` entries, replaces the rest."""
    live, sent = tmp_path / "live", tmp_path / "sent"
    _write(live, ".bw-restore-probe-1", "")
    _write(live, ".probe-1", "")
    _write(live, "job.txt", "live")
    _write(sent, "job.txt", "sent")
    _shipped_swap(live, sent)
    assert sorted(p.name for p in live.iterdir()) == [
        ".bw-restore-probe-1",
        "job.txt",
    ], "a reserved name survives, any other entry the push does not carry goes"
    assert (live / "job.txt").read_text() == "sent"


@pytest.mark.parametrize(
    ("host", "shared"),
    [("127.0.0.1", True), ("127.0.0.2", True), ("192.0.2.9", False), ("203.0.113.5", False)],
)
def test_an_address_is_this_hosts_exactly_when_it_cannot_be_proven_to_be_elsewhere(host, shared, monkeypatch):
    """The socket layer is injected (the real `bind` is in `test_unknown_is_not_safe.py`, the only test that needs the host's sockets)."""
    monkeypatch.setattr(TASKS, "new_socket", LocalAddressesOnly)
    assert TASKS._shares_cache_directory(host) is shared


def test_a_name_that_does_not_resolve_is_treated_as_sharing_the_directory(monkeypatch):
    def unresolvable(*args, **kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr(TASKS, "getaddrinfo", unresolvable)
    assert TASKS._shares_cache_directory("no-such-host.invalid") is True


def test_a_put_back_to_a_remote_instance_never_reads_or_writes_the_live_directory(tmp_path, monkeypatch):
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    seen = []
    real_listdir = TASKS.copytree

    def watch(source, *a, **k):
        seen.append(str(source))
        return real_listdir(source, *a, **k)

    monkeypatch.setattr(TASKS, "copytree", watch)
    with pytest.raises(RuntimeError):
        push.run()
    assert seen == [str(push.live)], "the live directory is read once, to make the capture the round sends from, and for nothing else"
    assert [p.name for p in push.live.iterdir()] == ["job.txt"]


def test_with_no_copy_of_the_live_cache_a_remote_instance_still_gets_its_accepted_cache_back(tmp_path, monkeypatch):
    """The put-back is sent from the state: it needs no copy of the live directory to protect, because it does not touch it."""
    instance = _instance("bw-1")
    push = Round(tmp_path, monkeypatch, [instance])
    _state(push.root, instance, cache="old")
    push.responses["bw-1"] = REFUSED
    monkeypatch.setattr(TASKS, "_open_recovery_capture", lambda targets, logger: None)
    with pytest.raises(RuntimeError):
        push.run()
    assert push.disk["bw-1"] == {"job.txt": "old"}
    assert push.live_after == {"job.txt": "new"}
