"""The worker must not lose an operator's manual custom config files.

On Linux and in the all-in-one image the worker's custom configs folder is also the scheduler's source
folder, and the next scan reads it as the whole truth. So ``_materialize_custom_configs`` may not remove
a manual file before its replacement is in place, may not skip an empty manual file, and may not publish
after a write that failed (the scheduler side is ``generate_custom_configs``: same rules).
"""

import ast
import sys
from contextlib import nullcontext
from json import loads
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

ROOT = Path(__file__).resolve().parents[3]
JOB_PATH = ROOT / "src" / "common" / "core" / "jobs" / "jobs" / "push-configs.py"


def _write_bytes(target, data):
    Path(target).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def _load_definitions():
    """Definitions only: the module is a script that pushes configs and exits."""
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"), filename=str(JOB_PATH))
    tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]

    stubs = {name: ModuleType(name) for name in ("redis", "API", "ApiCaller", "Database", "logger", "jobs", "letsencrypt_consistency")}
    stubs["redis"].Redis = Mock()
    stubs["API"].API = Mock()
    stubs["ApiCaller"].ApiCaller = Mock()
    stubs["Database"].Database = Mock()
    stubs["logger"].setup_logger = Mock(return_value=Mock())
    stubs["jobs"]._write_atomic = _write_bytes
    stubs["jobs"].note_deferral = Mock()
    stubs["jobs"].cache_publication_lock = lambda *a, **k: nullcontext(True)
    stubs["jobs"].CachePublicationLockError = type("CachePublicationLockError", (RuntimeError,), {})
    stubs["letsencrypt_consistency"].le_cache_write_lock = Mock()

    module = ModuleType("bw_push_configs_manual_files")
    module.__dict__["__file__"] = str(JOB_PATH)
    with patch.dict(sys.modules, stubs):
        exec(compile(tree, str(JOB_PATH), "exec"), module.__dict__)  # noqa: S102
    module.LOGGER = Mock()
    return module


@pytest.fixture
def push_configs(tmp_path, monkeypatch):
    import custom_configs_drift  # type: ignore
    import instance_state  # type: ignore

    module = _load_definitions()
    module.CUSTOM_CONFIGS_PATH = tmp_path.joinpath("configs")
    module.BUNKERWEB_PATH = tmp_path.joinpath("bunkerweb")  # no instance on this host, whatever it has installed
    monkeypatch.setattr(custom_configs_drift, "PROJECTION_STATE_PATH", tmp_path.joinpath("projection.json"))
    monkeypatch.setattr(module, "CONFIRMED_SET_PATH", tmp_path.joinpath("state", "accepted"))  # `replaced-configs` goes beside it
    instance_state.take_refusal()  # nothing left over from another test
    yield module
    instance_state.take_refusal()


def _config(name, data, *, method="manual", service_id=None, _type="http", is_draft=False):
    return {"service_id": service_id, "type": _type, "name": name, "data": data, "method": method, "is_draft": is_draft, "checksum": "unused"}


def _db(configs):
    db = Mock()
    db.get_custom_configs.return_value = list(configs)
    db.get_config.return_value = {}
    return db


def _put(root, relative, content):
    target = Path(root).joinpath(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def _failing_write(fail_for):
    def write(target, data):
        if Path(target).name == fail_for:
            raise OSError(28, "No space left on device")
        _write_bytes(target, data)

    return write


def test_manual_file_is_kept_when_its_replacement_cannot_be_written(push_configs, tmp_path, monkeypatch):
    monkeypatch.setattr(push_configs, "_write_atomic", _failing_write("mine.conf"))
    manual = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/mine.conf", b"# the operator's file")

    with pytest.raises(SystemExit) as stop:
        push_configs._materialize_custom_configs(_db([_config("mine", b"# the operator's file")]))

    assert stop.value.code == 2
    assert manual.read_bytes() == b"# the operator's file"


def test_a_write_error_stops_the_publication_and_leaves_the_tree_as_it_was(push_configs, monkeypatch):
    import instance_state  # type: ignore

    monkeypatch.setattr(push_configs, "_write_atomic", _failing_write("new.conf"))
    stale = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# the database no longer has this one")
    manual = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/mine.conf", b"# manual")

    with pytest.raises(SystemExit) as stop:
        push_configs._materialize_custom_configs(_db([_config("new", b"# from the scheduler", method="scheduler"), _config("mine", b"# manual")]))

    assert stop.value.code == 2
    # Nothing is removed from a tree that is not going to be published whole.
    assert stale.read_bytes() == b"# the database no longer has this one"
    assert manual.read_bytes() == b"# manual"
    row = instance_state.take_refusal()
    assert row
    assert "No space left" not in row, "a row text never carries the message of an exception"


def test_an_empty_manual_file_stays_an_empty_file(push_configs):
    empty = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/blank.conf", b"")

    assert push_configs._materialize_custom_configs(_db([_config("blank", b"")])) is True

    assert empty.is_file()
    assert empty.read_bytes() == b""


def test_an_empty_manual_row_without_a_file_is_written_as_an_empty_file(push_configs):
    assert push_configs._materialize_custom_configs(_db([_config("blank", b"", service_id="app.example")])) is True

    written = push_configs.CUSTOM_CONFIGS_PATH.joinpath("http", "app.example", "blank.conf")
    assert written.is_file()
    assert written.read_bytes() == b""


def test_an_empty_scheduler_row_is_still_not_written(push_configs):
    stale = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/blank.conf", b"# old")

    assert push_configs._materialize_custom_configs(_db([_config("blank", b"", method="scheduler")])) is True

    assert not stale.exists()


def test_files_the_database_no_longer_has_are_still_removed(push_configs):
    root = push_configs.CUSTOM_CONFIGS_PATH
    stale = _put(root, "http/gone.conf", b"# gone")
    stale_nested = _put(root, "server-http/app.example/gone.conf", b"# gone")
    draft = _put(root, "http/draft.conf", b"# draft")
    kept = _put(root, "http/keep.conf", b"# old bytes")

    assert push_configs._materialize_custom_configs(_db([_config("keep", b"# new bytes", method="scheduler"), _config("draft", b"# d", is_draft=True)])) is True

    assert not stale.exists()
    assert not stale_nested.exists()
    assert not stale_nested.parent.exists()
    assert not draft.exists()
    assert kept.read_bytes() == b"# new bytes\n"


def test_a_manual_row_overwrites_its_own_file_and_the_modes_are_unchanged(push_configs):
    mine = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/mine.conf", b"# old")

    assert push_configs._materialize_custom_configs(_db([_config("mine", b"# new")])) is True

    assert mine.read_bytes() == b"# new\n"
    assert mine.stat().st_mode & 0o777 == 0o640


def test_a_symlink_in_the_tree_is_unlinked_and_never_followed(push_configs, tmp_path):
    outside = tmp_path.joinpath("outside")
    outside.mkdir()
    victim = outside.joinpath("victim.conf")
    victim.write_bytes(b"# not ours")
    root = push_configs.CUSTOM_CONFIGS_PATH
    root.joinpath("http").mkdir(parents=True)
    root.joinpath("server-http").mkdir()
    root.joinpath("server-http", "app.example").symlink_to(outside, target_is_directory=True)

    assert push_configs._materialize_custom_configs(_db([])) is True

    assert victim.read_bytes() == b"# not ours"
    assert not root.joinpath("server-http", "app.example").exists()


def _refusal_row():
    import instance_state  # type: ignore

    return instance_state.take_refusal()


def test_a_folder_that_is_the_parent_of_a_wanted_file_refuses_the_round_and_keeps_its_content(push_configs):
    """Global config `old` (-> http/old.conf) against service `old.conf` + config `policy` (-> http/old.conf/policy.conf)."""
    child = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/old.conf/policy.conf", b"# the operator's file")
    other = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# stale")
    configs = [_config("old", b"# global", method="scheduler"), _config("policy", b"# the operator's file", service_id="old.conf")]

    with pytest.raises(SystemExit) as stop:
        push_configs._materialize_custom_configs(_db(configs))

    assert stop.value.code == 2
    assert child.read_bytes() == b"# the operator's file"
    assert child.parent.is_dir()
    assert other.read_bytes() == b"# stale", "a refused round removes nothing"
    row = _refusal_row()
    assert row and "old" in row and "policy" in row and "old.conf" in row
    assert not push_configs.CUSTOM_CONFIGS_PATH.parent.joinpath("projection.json").exists()


def test_the_collision_is_refused_before_anything_is_written(push_configs):
    configs = [
        _config("aaa", b"# first", method="scheduler"),
        _config("old", b"# global", method="scheduler"),
        _config("policy", b"# child", service_id="old.conf"),
    ]

    with pytest.raises(SystemExit):
        push_configs._materialize_custom_configs(_db(configs))

    assert not push_configs.CUSTOM_CONFIGS_PATH.joinpath("http", "aaa.conf").exists()
    assert not push_configs.CUSTOM_CONFIGS_PATH.joinpath("http", "old.conf").exists()


def test_a_stray_folder_that_holds_nothing_wanted_is_replaced_by_the_file(push_configs):
    stray = _put(push_configs.CUSTOM_CONFIGS_PATH, "http/mine.conf/leftover.txt", b"nobody's")

    assert push_configs._materialize_custom_configs(_db([_config("mine", b"# new")])) is True

    assert stray.parent.is_file()
    assert stray.parent.read_bytes() == b"# new\n"


def _failing_unlink(monkeypatch, error):
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "stale.conf":
            raise error
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)


def test_a_stale_file_that_cannot_be_removed_refuses_the_round(push_configs, monkeypatch):
    _put(push_configs.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# withdrawn")
    _failing_unlink(monkeypatch, OSError(16, "Device or resource busy"))

    with pytest.raises(SystemExit) as stop:
        push_configs._materialize_custom_configs(_db([_config("keep", b"# k", method="scheduler")]))

    assert stop.value.code == 2
    row = _refusal_row()
    assert row and "resource busy" not in row
    assert not push_configs.CUSTOM_CONFIGS_PATH.parent.joinpath("projection.json").exists(), "the projection is not recorded"


def test_a_stale_file_already_gone_is_not_an_error(push_configs, monkeypatch):
    _put(push_configs.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# withdrawn")
    _failing_unlink(monkeypatch, FileNotFoundError(2, "No such file"))

    assert push_configs._materialize_custom_configs(_db([_config("keep", b"# k", method="scheduler")])) is True


def test_a_folder_that_cannot_be_listed_refuses_the_round(push_configs, monkeypatch):
    _put(push_configs.CUSTOM_CONFIGS_PATH, "server-http/app.example/stale.conf", b"# withdrawn")
    real = Path.iterdir

    def iterdir(self):
        if self.name == "app.example":
            raise OSError(5, "Input/output error")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", iterdir)

    with pytest.raises(SystemExit) as stop:
        push_configs._materialize_custom_configs(_db([]))

    assert stop.value.code == 2
    assert _refusal_row()


def test_the_projection_records_which_files_come_from_the_database(push_configs):
    """The scheduler shares this manifest on all-in-one and Linux: it must not import back a file whose row was deleted."""
    import custom_configs_drift  # type: ignore

    configs = [_config("mine", b"# m"), _config("theirs", b"# u", method="ui"), _config("templated", b"# t", method="default")]
    assert push_configs._materialize_custom_configs(_db(configs)) is True

    assert loads(custom_configs_drift.PROJECTION_STATE_PATH.read_text())["from_database"] == ["http/templated.conf", "http/theirs.conf"]


@pytest.mark.parametrize("policy", ["overwrite", "refuse"])
def test_operator_dotted_file_is_neither_removed_nor_recorded(push_configs, monkeypatch, policy):
    import custom_configs_drift  # type: ignore

    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", policy)
    root = push_configs.CUSTOM_CONFIGS_PATH
    root.mkdir()
    custom_configs_drift.write_projection(root)
    parked = _put(root, "http/my.rule.conf", b"# operator")
    db = _db([_config("my", b"# mine")])
    for _ in range(2):
        assert push_configs._materialize_custom_configs(db) is True
        assert parked.read_bytes() == b"# operator"
        assert root.joinpath("http/my.conf").read_bytes() == b"# mine\n"
    assert "http/my.rule.conf" not in custom_configs_drift.read_projection()


@pytest.mark.parametrize("names", [["my", "my.rule"], ["my.rule"]])
def test_every_row_is_pushed_once_under_its_own_name(push_configs, names):
    root = push_configs.CUSTOM_CONFIGS_PATH
    _put(root, "http/my.conf", b"# my.rule")  # what an earlier version wrote for the dotted row
    db = _db([_config(name, f"# {name}".encode()) for name in names])

    assert push_configs._materialize_custom_configs(db) is True

    assert {file.name: file.read_bytes() for file in root.joinpath("http").iterdir()} == {f"{name}.conf": f"# {name}\n".encode() for name in names}
