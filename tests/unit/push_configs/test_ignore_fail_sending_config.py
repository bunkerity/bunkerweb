"""IGNORE_FAIL_SENDING_CONFIG: one instance that does not take a push must not keep the others from it, and must never be called up to date.

The setting is documented ("Proceed even if some instances fail to receive a config") and the Linux scheduler script exports it, but the
1.7 job that does the sending (`push-configs`, run by the worker) never read it: a single instance that missed a push put every
instance back on its accepted files, reloaded none, and failed the run, for as long as that instance stayed in the registry as `up`.

What is pinned here, on the shipped control flow of the job (its helpers and its main block are the real ones, only the wire, the
reload and the acknowledgement are replaced by recorders):

- with the setting on, the instance that missed the push is named, the others receive it and are reloaded, and their recovery state
  is promoted;
- the change flags are NOT acknowledged, the run says why (a deferral naming the instance), and the instance that missed the push
  keeps the generation it had: it is sent the configuration again by the next dispatch, which is the one that acknowledges;
- with the setting off, or when no instance is left, or when nothing explains the failure, the failure is whole, as it always was.
"""

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_snapshot_all_kinds import JOB_PATH, OK, Fleet, _host, _instance, _live, _load, _push_and_confirm, _rendered


class HostFleet(Fleet):
    """`Fleet`, with a failure that belongs to ONE instance: it is down (nothing lands, nothing is answered), refuses an endpoint, or fails without anyone to blame."""

    def __init__(self, push, hosts):
        super().__init__(push, hosts)
        self.down = set()
        self.refuses = {}  # host -> endpoints it answers with an error, once, after the earlier ones landed
        self.unexplained = set()  # endpoints that report a failure while every instance answered success

    def _caller(self, instances, hostnames=None):
        fleet = self
        apis = [Mock(endpoint=f"http://{i['hostname']}:5000") for i in instances]

        class Caller:
            def __init__(self):
                self.apis = apis

            def send_files(self, path, endpoint, response=False, **kwargs):
                tree = {p.relative_to(path).as_posix(): p.read_text() for p in Path(path).rglob("*") if p.is_file()}
                answers, sent = {}, True
                for instance in instances:
                    host = instance["hostname"]
                    if host in fleet.down:
                        sent = False
                        continue
                    if endpoint in fleet.refuses.get(host, ()):
                        fleet.refuses[host].discard(endpoint)  # once: the put-back of the same kind is taken
                        sent = False
                        continue
                    fleet.received[host][endpoint] = tree
                    answers[host] = OK
                if endpoint in fleet.unexplained:
                    sent = False
                return (sent, answers) if response else sent

        return Caller()


def _main_body_from_publication():
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"))
    main = next(
        node for node in tree.body if isinstance(node, ast.Try) and any(isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "db" for s in node.body)
    )
    begin = next(i for i, stmt in enumerate(main.body) if ast.unparse(stmt).startswith("_PUBLICATION_OWNER = instance_state.Owner()"))
    return ast.Module(body=main.body[begin:], type_ignores=[])


class Run:
    """The part of the main block that publishes, reloads and decides, executed as the job has it; the answers of the instances come from the fleet."""

    def __init__(self, push, tmp_path, fleet, instances, label, *, ignore, reload_answers=None):
        push.IGNORE_FAIL_SENDING_CONFIG = ignore
        _live(push, label)
        self.push, self.fleet, self.instances = push, fleet, instances
        self.reloaded = []
        self.acknowledge, self.defer, self.mark_failover, self.record_failover = Mock(), Mock(), Mock(), Mock()

        def reload(caller):
            hosts = [_host(api) for api in caller.apis]
            self.reloaded.append(hosts)
            answers = (reload_answers or {}) | {host: OK for host in hosts if host not in (reload_answers or {})}
            return all(a is OK for h, a in answers.items() if h in hosts), {h: answers[h] for h in hosts}

        push._trigger_reload = reload
        push._record_failover = self.record_failover
        push.acknowledge_changes = self.acknowledge
        push.note_deferral = self.defer
        push._mark_failover = self.mark_failover
        push._note_failed_reload = Mock()
        push._forget_failed_reloads = Mock()
        states = push._recovery_states(instances)
        capture = push._new_capture()
        self.capture = capture
        push.__dict__.update(
            api_caller=fleet._caller(instances),
            capture_dir=capture,
            rendered_path=_rendered(tmp_path, label),
            instances=instances,
            states=states,
            db="db",
            client=object(),
            change_fingerprint="abc",
            caches_materialized=True,
            custom_configs_materialized=True,
            metadata_snapshot={},
            target_hostnames=None,
            status=0,
            unrestored=False,
            unreached_instances=[],  # a fresh process per run, in the job
            unusable_instances=[],
            _UNWRITTEN=[],
        )
        with pytest.raises(SystemExit) as raised:
            exec(compile(_main_body_from_publication(), str(JOB_PATH), "exec"), push.__dict__)  # noqa: S102
        self.code = raised.value.code
        push._close_capture(capture)
        push.rmtree(capture, ignore_errors=True)

    def state_of(self, instance, path):
        return (self.push._confirmed_set(instance) / path).read_text()


@pytest.fixture
def two_instances(tmp_path):
    """Two instances that both run the accepted generation `old`, with a recovery copy each."""
    push = _load(tmp_path)
    fleet = HostFleet(push, ["bw-1", "bw-2"])
    instances = [_instance("bw-1"), _instance("bw-2")]
    push.IGNORE_FAIL_SENDING_CONFIG = False
    _push_and_confirm(push, tmp_path, fleet, instances, "old")
    return push, fleet, instances, tmp_path


def test_an_unreachable_instance_does_not_keep_the_other_from_the_push(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert run.code == 0
    assert run.reloaded == [["bw-1"]], "only the instance that took the push is reloaded"
    assert fleet.received["bw-1"]["/cache"] == {"cache.txt": "cache-new"}
    assert fleet.received["bw-1"]["/confs"]["variables.env"].startswith("nginx-new")
    assert run.state_of(instances[0], "cache/cache.txt") == "cache-new", "what it took is what a later restore puts back"
    assert fleet.received["bw-2"]["/cache"] == {"cache.txt": "cache-old"}, "the instance that missed it still runs the generation it had"


def test_the_instance_that_missed_the_push_is_named_and_the_change_stays_pending(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    run.acknowledge.assert_not_called()
    run.defer.assert_called_once()
    assert "bw-2" in run.defer.call_args.args[0] and "bw-1" not in run.defer.call_args.args[0]
    assert any("bw-2" in str(call) and "IGNORE_FAIL_SENDING_CONFIG" in str(call) for call in push.LOGGER.warning.call_args_list)
    assert (
        push._confirmed_set(instances[1]) is None
    ), "unreachable, so nothing could be put back there: its recovery copy stays out of service rather than claim a generation"
    assert run.record_failover.call_args.kwargs["fleet"] is False, "a reload that left an instance out is not a verdict on the whole fleet"


def test_an_unreachable_instance_that_cannot_be_put_back_is_marked_like_any_failed_push(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    run.mark_failover.assert_called_once_with("db", [instances[1]])


def test_an_instance_that_refuses_the_push_is_put_back_and_left_out(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.refuses["bw-2"] = {"/confs"}
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert run.code == 0
    assert run.reloaded == [["bw-1"]]
    assert fleet.received["bw-2"]["/cache"] == {"cache.txt": "cache-old"}, "the cache it did take was put back with the rest of its accepted files"
    run.mark_failover.assert_not_called()
    run.acknowledge.assert_not_called()
    assert push._confirmed_set(instances[1]) is None, "it may have received part of the push: its copy is out of service until a full push confirms"
    assert (push._set_path(instances[1]) / "cache/cache.txt").read_text() == "cache-old", "its recovery copy was not moved to a generation it never received"


def test_the_next_dispatch_sends_it_the_configuration_and_only_then_acknowledges(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    first = Run(push, tmp_path, fleet, instances, "new", ignore=True)
    first.acknowledge.assert_not_called()

    fleet.down.clear()
    second = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert second.code == 0
    assert second.reloaded == [["bw-1", "bw-2"]]
    second.acknowledge.assert_called_once()
    assert fleet.received["bw-2"]["/cache"] == {"cache.txt": "cache-new"}
    assert second.state_of(instances[1], "cache/cache.txt") == "cache-new"


def test_with_the_setting_off_one_missed_instance_still_fails_the_whole_run(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=False)

    assert run.code == 2
    assert run.reloaded == []
    run.acknowledge.assert_not_called()
    assert fleet.received["bw-1"]["/cache"] == {"cache.txt": "cache-old"}, "the instance that took the push is put back too"


def test_with_the_setting_on_and_no_failure_nothing_changes(two_instances):
    push, fleet, instances, tmp_path = two_instances
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert run.code == 0
    assert run.reloaded == [["bw-1", "bw-2"]]
    run.acknowledge.assert_called_once()
    run.defer.assert_not_called()
    assert run.record_failover.call_args.kwargs["fleet"] is True


def test_with_every_instance_missing_the_push_there_is_nobody_to_go_on_with(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.update({"bw-1", "bw-2"})
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert run.code == 2
    assert run.reloaded == []
    run.acknowledge.assert_not_called()


def test_a_failure_that_no_instance_explains_is_not_tolerated(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.unexplained.add("/cache")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True)

    assert run.code == 2
    assert run.reloaded == []
    run.acknowledge.assert_not_called()


def test_a_refused_reload_on_the_instance_that_took_the_push_still_fails_the_run(two_instances):
    push, fleet, instances, tmp_path = two_instances
    fleet.down.add("bw-2")
    run = Run(push, tmp_path, fleet, instances, "new", ignore=True, reload_answers={"bw-1": {"status": "error", "msg": "config check failed"}})

    assert run.code == 2, "the setting covers a push that did not arrive, not a configuration an instance refused"
    run.acknowledge.assert_not_called()


@pytest.mark.parametrize(
    "value,expected",
    [("yes", True), (" YES ", True), ("no", False), ("true", False), ("1", False), ("", False)],
)
def test_the_setting_is_read_from_the_environment_of_the_job(tmp_path, monkeypatch, value, expected):
    monkeypatch.setenv("IGNORE_FAIL_SENDING_CONFIG", value)
    assert _load(tmp_path).IGNORE_FAIL_SENDING_CONFIG is expected


def test_the_setting_defaults_to_off(tmp_path, monkeypatch):
    monkeypatch.delenv("IGNORE_FAIL_SENDING_CONFIG", raising=False)
    assert _load(tmp_path).IGNORE_FAIL_SENDING_CONFIG is False
