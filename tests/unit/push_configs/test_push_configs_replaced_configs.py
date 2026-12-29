"""A push never destroys the only copy of a custom configuration file.

On Linux and all-in-one the scheduler and ``push-configs`` share the folder. A file the scheduler could not scan or save is
not in the database, so ``_materialize_custom_configs`` keeps it under ``replaced-configs`` before it replaces or removes it.
"""

from pathlib import Path
from stat import S_IMODE

import pytest

from test_push_configs_manual_files import _config, _db, _failing_write, _put, push_configs  # noqa: F401


def _refused(*_args, **_kwargs):
    raise PermissionError(1, "Operation not permitted")


def _full(*_args, **_kwargs):
    raise OSError(28, "No space left on device")


@pytest.fixture()
def push(push_configs, tmp_path, monkeypatch):  # noqa: F811
    from cache_restore import write_atomic  # type: ignore

    # The real writer: it replaces the file, where the harness one writes into it.
    monkeypatch.setattr(push_configs, "_write_atomic", write_atomic)
    monkeypatch.setattr(push_configs, "CONFIRMED_SET_PATH", tmp_path / "state" / "accepted")
    return push_configs


def _kept(push):
    """What is kept, as ``{run: {relative path: bytes, or "-> target" for a link}}``."""
    folder = push.CONFIRMED_SET_PATH.parent / "replaced-configs"
    runs = {}
    for run in sorted(folder.iterdir()) if folder.is_dir() else []:
        runs[run.name] = {
            path.relative_to(run).as_posix(): f"-> {path.readlink()}" if path.is_symlink() else path.read_bytes()
            for path in run.rglob("*")
            if path.is_symlink() or path.is_file()
        }
    return runs


def _only_run(push):
    (files,) = _kept(push).values()
    return files


def _warnings(push):
    return [str(call.args[0]) for call in push.LOGGER.warning.call_args_list if "are kept in" in str(call.args[0])]


def test_a_new_file_the_database_does_not_hold_is_kept(push):
    new = _put(push.CUSTOM_CONFIGS_PATH, "modsec/block-admin.conf", b"# the operator's new rule")
    new.chmod(0o600)

    assert push._materialize_custom_configs(_db([])) is True

    assert not new.exists()
    assert _only_run(push) == {"modsec/block-admin.conf": b"# the operator's new rule"}
    folder = push.CONFIRMED_SET_PATH.parent / "replaced-configs"
    assert S_IMODE(folder.stat().st_mode) == 0o750
    (copy,) = folder.glob("*/modsec/block-admin.conf")
    assert S_IMODE(copy.stat().st_mode) == 0o600
    (warning,) = _warnings(push)
    assert str(copy.parents[1]) in warning and "modsec/block-admin.conf" in warning


def test_an_edited_file_is_kept_before_it_is_overwritten(push):
    assert push._materialize_custom_configs(_db([_config("mine", b"# stored")])) is True
    edited = push.CUSTOM_CONFIGS_PATH / "http" / "mine.conf"
    edited.write_bytes(b"# edited by hand")

    assert push._materialize_custom_configs(_db([_config("mine", b"# stored")])) is True

    assert edited.read_bytes() == b"# stored\n"
    assert _only_run(push) == {"http/mine.conf": b"# edited by hand"}


def test_an_undecodable_file_is_kept(push):
    _put(push.CUSTOM_CONFIGS_PATH, "modsec/latin1.conf", b"# r\xe8gle")

    assert push._materialize_custom_configs(_db([])) is True

    assert _only_run(push) == {"modsec/latin1.conf": b"# r\xe8gle"}


def _unreadable(push, path="http/secret.conf"):
    file = _put(push.CUSTOM_CONFIGS_PATH, path, b"# unreadable")
    file.chmod(0)
    try:
        file.read_bytes()
        pytest.skip("this user reads every file")
    except PermissionError:
        return file


def _assert_kept_unreadable(push):
    (copy,) = (push.CONFIRMED_SET_PATH.parent / "replaced-configs").glob("*/http/secret.conf")
    assert S_IMODE(copy.stat().st_mode) == 0
    copy.chmod(0o600)
    assert copy.read_bytes() == b"# unreadable"


def test_an_unreadable_file_is_kept(push):
    unreadable = _unreadable(push)

    assert push._materialize_custom_configs(_db([_config("secret", b"# stored")])) is True

    assert unreadable.read_bytes() == b"# stored\n"
    _assert_kept_unreadable(push)


def test_an_unreadable_file_of_another_user_is_moved_where_it_would_be_removed(push, monkeypatch):
    unreadable = _unreadable(push)
    monkeypatch.setattr(push, "os_link", _refused)  # what protected_hardlinks answers for a file of another user

    with monkeypatch.context() as broken:
        broken.setattr(push, "_write_atomic", _full)
        with pytest.raises(SystemExit):
            push._materialize_custom_configs(_db([_config("other", b"# stored")]))
    assert unreadable.exists(), "the refused round took it out of the folder: the next scan reads it as deleted"

    assert push._materialize_custom_configs(_db([_config("other", b"# stored")])) is True
    assert not unreadable.exists()
    _assert_kept_unreadable(push)


@pytest.mark.parametrize("path, name", [("http/secret.conf", "secret"), ("http/app.conf/secret.conf", "app")], ids=["the-file", "its-folder"])
def test_an_unreadable_file_of_another_user_is_never_overwritten(push, monkeypatch, path, name):
    unreadable = _unreadable(push, path)
    monkeypatch.setattr(push, "os_link", _refused)

    assert push._materialize_custom_configs(_db([_config(name, b"# stored")])) is True

    unreadable.chmod(0o600)
    assert unreadable.read_bytes() == b"# unreadable"
    (unwritten,) = push._UNWRITTEN
    assert path in unwritten


def test_a_copy_is_made_when_a_hard_link_is_not_possible(push, monkeypatch):
    monkeypatch.setattr(push, "os_link", _refused)
    _put(push.CUSTOM_CONFIGS_PATH, "http/new.conf", b"# new")

    assert push._materialize_custom_configs(_db([])) is True

    assert _only_run(push) == {"http/new.conf": b"# new"}


def test_a_link_is_kept_as_a_link_and_its_target_is_left_alone(push, tmp_path):
    outside = _put(tmp_path, "outside/rules.conf", b"# elsewhere")
    link = push.CUSTOM_CONFIGS_PATH / "http" / "linked.conf"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)

    assert push._materialize_custom_configs(_db([])) is True

    assert not link.is_symlink()
    assert _only_run(push) == {"http/linked.conf": f"-> {outside}"}
    assert outside.read_bytes() == b"# elsewhere"


def test_a_database_change_and_a_withdrawal_keep_nothing(push):
    assert push._materialize_custom_configs(_db([_config("changes", b"# one"), _config("goes", b"# goes", service_id="app.example")])) is True

    assert push._materialize_custom_configs(_db([_config("changes", b"# two")])) is True

    assert push.CUSTOM_CONFIGS_PATH.joinpath("http", "changes.conf").read_bytes() == b"# two\n"
    assert not push.CUSTOM_CONFIGS_PATH.joinpath("http", "app.example", "goes.conf").exists()
    assert _kept(push) == {}
    assert _warnings(push) == []


def test_without_a_manifest_a_different_file_is_kept_once(push):
    _put(push.CUSTOM_CONFIGS_PATH, "http/same.conf", b"# same")
    _put(push.CUSTOM_CONFIGS_PATH, "http/differs.conf", b"# on disk")
    rows = [_config("same", b"# same"), _config("differs", b"# stored")]

    assert push._materialize_custom_configs(_db(rows)) is True
    assert push._materialize_custom_configs(_db(rows)) is True

    assert _only_run(push) == {"http/differs.conf": b"# on disk"}
    assert len(_warnings(push)) == 1


def test_the_files_left_alone_are_not_copied(push):
    marker = _put(push.CUSTOM_CONFIGS_PATH, ".bw-managed", b"")
    parked = _put(push.CUSTOM_CONFIGS_PATH, "http/my.old.conf", b"# parked")

    assert push._materialize_custom_configs(_db([])) is True

    assert marker.is_file() and parked.read_bytes() == b"# parked"
    assert _kept(push) == {}


def test_a_file_that_cannot_be_kept_stops_the_round_before_anything_changes(push, monkeypatch):
    import instance_state  # type: ignore

    stale = _put(push.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# not in the database")
    edited = _put(push.CUSTOM_CONFIGS_PATH, "http/mine.conf", b"# edited")
    monkeypatch.setattr(push, "os_link", _refused)
    monkeypatch.setattr(push, "copy2", _full)
    monkeypatch.setattr(Path, "rename", _full)

    with pytest.raises(SystemExit) as stop:
        push._materialize_custom_configs(_db([_config("mine", b"# stored"), _config("new", b"# new")]))

    assert stop.value.code == 2
    assert stale.read_bytes() == b"# not in the database"
    assert edited.read_bytes() == b"# edited"
    assert not push.CUSTOM_CONFIGS_PATH.joinpath("http", "new.conf").exists()
    assert instance_state.take_refusal()


def test_the_last_five_runs_are_kept(push):
    for run in range(7):
        _put(push.CUSTOM_CONFIGS_PATH, "http/new.conf", f"# {run}".encode())
        assert push._materialize_custom_configs(_db([])) is True

    assert [files["http/new.conf"] for files in _kept(push).values()] == [f"# {run}".encode() for run in range(2, 7)]


def test_refused_rounds_do_not_push_older_copies_out(push, monkeypatch):
    _put(push.CUSTOM_CONFIGS_PATH, "http/old.conf", b"# the first copy")
    assert push._materialize_custom_configs(_db([])) is True
    monkeypatch.setattr(push, "_write_atomic", _failing_write("new.conf"))
    _put(push.CUSTOM_CONFIGS_PATH, "http/stale.conf", b"# stale")

    for _ in range(6):
        with pytest.raises(SystemExit):
            push._materialize_custom_configs(_db([_config("new", b"# new")]))

    assert {"http/old.conf": b"# the first copy"} in _kept(push).values()


def test_the_warning_names_ten_files_and_the_count(push):
    for number in range(12):
        _put(push.CUSTOM_CONFIGS_PATH, f"http/file{number:02}.conf", b"# new")

    assert push._materialize_custom_configs(_db([])) is True

    (warning,) = _warnings(push)
    assert "http/file09.conf and 2 more (12 files)" in warning
    assert "http/file10.conf" not in warning
