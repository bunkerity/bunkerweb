"""Every push-configs cache send must exclude concurrent Job cache writers."""

import ast
import json
import sys
from fcntl import LOCK_EX, LOCK_NB, LOCK_UN, flock
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

import instance_state
import jobs

ROOT = Path(__file__).resolve().parents[3]
JOB_PATH = ROOT / "src/common/core/jobs/jobs/push-configs.py"


def _probe(cache_root):
    with (cache_root / jobs.CACHE_PUBLICATION_LOCK_NAME).open("a") as lock:
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            return True
        flock(lock, LOCK_UN)
        return False


@pytest.fixture
def push(tmp_path, monkeypatch):
    tree = ast.parse(JOB_PATH.read_text(), filename=str(JOB_PATH))
    tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]
    stubs = {name: ModuleType(name) for name in ("redis", "API", "ApiCaller", "Database", "logger")}
    for name in ("API", "ApiCaller", "Database"):
        setattr(stubs[name], name, Mock())
    stubs["logger"].setup_logger = Mock(return_value=Mock())
    stubs["jobs"] = jobs
    module = ModuleType("bw_push_configs_publication")
    module.__file__ = str(JOB_PATH)
    with patch.dict(sys.modules, stubs):
        exec(compile(tree, str(JOB_PATH), "exec"), module.__dict__)
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    for name in ("CACHE_PATH", "CUSTOM_CONFIGS_PATH", "EXTERNAL_PLUGINS_PATH", "PRO_PLUGINS_PATH"):
        setattr(module, name, tmp_path)
    return module


def test_push_captured_locks_only_the_cache_and_captures_it_inside_the_lock(push, tmp_path):
    seen = {}
    caller = Mock(apis=[Mock()])

    def send(src, endpoint, **kwargs):
        seen.setdefault(endpoint, _probe(tmp_path))
        if endpoint == "/cache":
            assert Path(src).joinpath("c.txt").read_text() == "cache", "what is sent is the capture, taken inside the same hold of the lock"
        return True

    caller.send_files.side_effect = send
    (tmp_path / "c.txt").write_text("cache")
    rendered = tmp_path / "render"
    rendered.mkdir()
    (rendered / "variables.env").write_text("API_TOKEN=test\n")
    capture = tmp_path.with_name(tmp_path.name + "-capture")  # outside the (fake) live trees, which are all tmp_path here
    (capture / "nginx").mkdir(parents=True)
    (capture / "shared").mkdir()
    push._build_api_caller = Mock(return_value=caller)
    push._write_atomic = lambda path, data: Path(path).write_bytes(data)

    assert push._push_captured(caller, [{"hostname": "instance"}], rendered, capture) is True
    assert seen["/cache"] is True
    for endpoint in ("/confs", "/custom_configs", "/plugins", "/pro_plugins"):
        assert seen[endpoint] is False
    assert _probe(tmp_path) is False


def test_restore_locks_cache(push, tmp_path):
    snapshot = tmp_path / "snapshot"
    (snapshot / "cache").mkdir(parents=True)
    (snapshot / "nginx").mkdir()
    (snapshot / "nginx" / "variables.env").write_text("X=1\n")
    # A restore sends only what the manifest lists (a state always has one: `confirmed_set` finds no state without it).
    # ... and a generation that the eligibility record beside it names (`<snapshot>.gen`).
    (snapshot / "MANIFEST.json").write_text(json.dumps({"kinds": ["nginx", "cache"], "identity": "instance|None", "generation": "a" * 32}))
    instance_state._write_record(tmp_path / "snapshot.gen", "a" * 32)
    seen = []
    caller = Mock(apis=[Mock()])
    caller.send_files.side_effect = lambda *args, **kwargs: seen.append(_probe(tmp_path)) or True
    push._build_api_caller = Mock(return_value=caller)
    push._push_configs = lambda instances, src: True

    assert push._restore_accepted_files(snapshot, {"hostname": "instance"}) is True
    assert seen == [True]
    assert _probe(tmp_path) is False


def test_unlockable_tree_never_sends(push, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path / "missing")
    caller = Mock(apis=[Mock()])

    assert push._push_one_kind(caller, tmp_path, "/cache") is False
    caller.send_files.assert_not_called()
