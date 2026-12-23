"""An instance row whose API port is unusable is sent nothing, so it is never recorded as delivered (BW-2923).

`_build_api_caller` leaves such a row out of the caller. The row stayed in `instances`, so the run promoted a recovery state for
it, acknowledged the change, and paired every later row with the answer of the next instance (`zip(instances, api_caller.apis)`).
These run the shipped main flow with the real `_build_api_caller` over a fake wire; the bad row is FIRST, where the pairing shifts.
"""

import ast
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import Mock

import pytest
from API import API  # type: ignore

from test_snapshot_all_kinds import JOB_PATH, NOT_ATTEMPTED, OK, _load, _live, _main_body


def _row(hostname, port=5000):
    return {
        "hostname": hostname,
        "port": port,
        "https_port": 5443,
        "listen_https": False,
        "server_name": "bwapi",
        "status": "up",
        "creation_date": "2026-01-01",
        "credential": f"token-{hostname}",
    }


class Run:
    def __init__(self, tmp_path, rows, answers=None, *, db=None, plugins=None):
        self.push = push = _load(tmp_path)
        self.received, self.reloaded = {}, []
        run = self

        class Caller:
            def __init__(self, apis):
                self.apis = apis

            def send_files(self, path, endpoint, response=False, **kwargs):
                tree = {p.relative_to(path).as_posix(): p.read_text() for p in Path(path).rglob("*") if p.is_file()}
                for api in self.apis:
                    run.received.setdefault(urlsplit(api.endpoint).hostname, {})[endpoint] = tree
                answered = {urlsplit(api.endpoint).hostname: OK for api in self.apis}
                return (True, answered) if response else True

        def reload(caller):
            hosts = [urlsplit(api.endpoint).hostname for api in caller.apis]
            self.reloaded.append(hosts)
            replies = {host: (answers or {}).get(host, OK) for host in hosts}
            return all(reply is OK for reply in replies.values()), replies

        def render(path):
            (path / "variables.env").write_text("nginx-new\n")
            return True

        _live(push, "new")
        push.API, push.ApiCaller = API, Caller
        # A real database keeps its own rows and change flags: the run reads and acknowledges them there.
        push.db = db or Mock(get_instances=Mock(return_value=rows))
        push._materialize_custom_configs = lambda db: True
        push._materialize_caches = lambda db: True
        if plugins is None:
            push._materialize_plugins = lambda *a, **k: None
        else:  # the real writer, over these rows
            push.db.get_plugins.return_value = plugins
        push._purge_retired_caches = lambda db: None
        push._forget_legacy_state = lambda: None
        push._render_nginx_configs = render
        push._trigger_reload = reload
        push._reload_left_applied = lambda *a: False
        push._restore_from_snapshots = Mock(return_value=[])
        self.acknowledge, self.defer, self.record_failover = Mock(), Mock(), Mock()
        push.note_deferral, push._record_failover = self.defer, self.record_failover
        if db is None:
            push.acknowledge_changes = self.acknowledge
        push._mark_failover = Mock()

        main = _main_body()
        begin = next(i for i, stmt in enumerate(main.body) if ast.unparse(stmt).startswith("registered_instances ="))
        block = ast.Try(body=main.body[begin:], handlers=main.handlers, orelse=[], finalbody=[])
        push.__dict__.update(
            client=None,
            change_fingerprint=None,
            target_hostnames=None,
            metadata_snapshot=db.get_metadata() if db else {},
            status=0,
            unrestored=False,
            publication=push.ExitStack(),
            sys_exit=lambda code: (_ for _ in ()).throw(SystemExit(code)),
        )
        with pytest.raises(SystemExit) as exited:
            exec(compile(ast.fix_missing_locations(ast.Module(body=[block], type_ignores=[])), str(JOB_PATH), "exec"), push.__dict__)  # noqa: S102
        push.publication.close()
        self.code = exited.value.code

    def state(self, hostname):
        return self.push._confirmed_set(_row(hostname))


BAD_ROW = _row("bw-bad", "5000x")


def test_the_healthy_instances_are_served_and_the_bad_row_is_never_recorded_as_delivered(tmp_path):
    run = Run(tmp_path, [BAD_ROW, _row("bw-1"), _row("bw-2")])

    assert run.code == 0
    assert run.reloaded == [["bw-1", "bw-2"]]
    assert sorted(run.received) == ["bw-1", "bw-2"]
    assert run.state("bw-1") is not None and run.state("bw-2") is not None
    assert run.state("bw-bad") is None, "it was sent nothing, so there is nothing it was confirmed to run"
    run.acknowledge.assert_not_called()
    run.defer.assert_called_once()
    assert "bw-bad" in run.defer.call_args.args[0] and "bw-1" not in run.defer.call_args.args[0]
    assert run.record_failover.call_args.kwargs["fleet"] is False, "a reload that left an instance out is no verdict on the fleet"


def test_each_healthy_instance_is_judged_on_its_own_answer(tmp_path):
    run = Run(tmp_path, [BAD_ROW, _row("bw-1"), _row("bw-2")], answers={"bw-1": NOT_ATTEMPTED})

    assert run.state("bw-2") is not None, "it reloaded: what it was sent is what it runs"
    assert run.state("bw-1") is None, "it never attempted its reload"
    assert run.state("bw-bad") is None
    run.acknowledge.assert_not_called()


def test_when_no_row_is_usable_nothing_is_sent_and_nothing_is_acknowledged(tmp_path):
    run = Run(tmp_path, [BAD_ROW])

    assert run.code == 0
    assert run.reloaded == [] and run.received == {}
    assert run.state("bw-bad") is None
    run.acknowledge.assert_not_called()
    run.defer.assert_called_once()
    assert "bw-bad" in run.defer.call_args.args[0]


def test_a_plugin_that_cannot_be_written_is_named_and_the_change_stays_owed(tmp_path):
    run = Run(tmp_path, [_row("bw-1")], plugins=[{"id": "broken", "data": b"not an archive", "method": "ui"}])

    assert run.code == 0 and run.reloaded == [["bw-1"]], "one broken plugin does not hold the others back"
    run.acknowledge.assert_not_called()
    run.defer.assert_called_once()
    assert "plugin broken" in run.defer.call_args.args[0]


def test_a_cache_row_that_cannot_be_written_is_named(tmp_path):
    push = _load(tmp_path)
    push._materialize_cache_row({"plugin_id": "plug", "service_id": None, "file_name": "tree.tgz", "data": b"not an archive"})

    assert push._UNWRITTEN == ["cache file plug/tree.tgz"]
