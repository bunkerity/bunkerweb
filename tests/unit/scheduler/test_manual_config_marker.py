"""A complete scan can withdraw the last manual row only on a managed volume."""

import os
from functools import partial
from json import dumps, loads
from unittest.mock import Mock

import pytest
from sqlalchemy import delete

import cache_restore
import custom_configs_drift
from api_client import SchedulerApiClient
from base_api_client import ApiClientError
from fixtures.seed import add_custom_config_row, add_global_value, add_service_setting, seed_minimal, session
from model import Custom_configs, Global_values, Services_settings  # type: ignore
from test_scheduler_env_and_config_rescan import _MAIN_PATH, _check_configs_changes_source, scheduler_main  # noqa: F401


@pytest.fixture
def scan(scheduler_main, db, tmp_path, monkeypatch):  # noqa: F811
    seed_minimal(db)
    root = tmp_path / "configs"
    root.mkdir()
    monkeypatch.setattr(custom_configs_drift, "PROJECTION_STATE_PATH", tmp_path / "projection.json")
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", "overwrite")

    def put(path, *, json):
        assert path == "/configs/bulk"
        if error := db.save_custom_configs(**json):
            raise ApiClientError(error, status_code=400)
        return {"status": "success"}

    client = SchedulerApiClient.__new__(SchedulerApiClient)
    client.get_custom_configs = partial(db.get_custom_configs, with_drafts=True)
    client.get_templates = partial(db.get_templates)
    client._put = Mock(side_effect=put)
    generate = partial(scheduler_main.generate_custom_configs, original_path=root)
    namespace = vars(scheduler_main).copy()
    namespace.update(API_CLIENT=client, CUSTOM_CONFIGS_PATH=root, generate_custom_configs=generate, LOGGER=Mock(), scheduler_first_start=False)
    exec(compile(_check_configs_changes_source(), str(_MAIN_PATH), "exec"), namespace)  # noqa: S102
    run = namespace["check_configs_changes"]
    run.root = root
    run.marker = root / ".bw-managed"
    run.put = client._put
    return run


def test_fresh_empty_volume_marks_without_a_save(scan):
    assert scan() is False
    assert scan.marker.is_file()
    scan.put.assert_not_called()


def test_marker_lost_during_walk_cannot_authorize_deletion(scan, db, monkeypatch):
    add_custom_config_row(db, name="only")
    scan.marker.touch()
    scandir = os.scandir

    def unmark(path):
        scan.marker.unlink(missing_ok=True)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unmark)
    assert not scan(generate=False)
    scan.put.assert_not_called()
    assert db.get_custom_configs()[0]["name"] == "only"


@pytest.mark.parametrize("linked", [False, True], ids=["linux", "volume"])
def test_last_manual_deletion_survives_regeneration(scan, db, tmp_path, linked, monkeypatch):
    if linked:
        target = tmp_path / "data"
        target.mkdir()
        scan.root.rmdir()
        scan.root.symlink_to(target, target_is_directory=True)
        monkeypatch.setattr(cache_restore, "CONFIG_ROOT", scan.root)
        monkeypatch.setattr(cache_restore, "RESOLVED_CONFIG_ROOT", target)
    file = scan.root / "http/only.conf"
    file.parent.mkdir()
    file.write_bytes(b"")
    assert scan(generate=False) is True
    assert db.get_custom_config("http", "only")["data"] == b""
    assert scan.marker.is_file()
    file.unlink()
    assert scan() is True
    assert db.get_custom_configs() == []
    assert not file.exists()
    assert scan.marker.is_file()
    assert scan() is False


@pytest.mark.parametrize("state", ["empty", "missing", "only-other-files", "env", "symlink-marker"])
def test_unmarked_source_restores_before_marking(scan, db, state, tmp_path):
    add_custom_config_row(db, name="only", type="server_http", service_id="app1.example.com", data=b"# retained")
    if state == "missing":
        scan.root.rmdir()
    elif state == "only-other-files":
        (scan.root / "notes.txt").touch()
    elif state == "env":
        (scan.root / "http").mkdir()
        (scan.root / "http/env.conf").write_text("# CREATED BY ENV")
    elif state == "symlink-marker":
        other = tmp_path / "other"
        other.touch()
        scan.marker.symlink_to(other)
    assert scan(generate=False) is False
    scan.put.assert_not_called()
    assert db.get_custom_configs()[0]["data"] == b"# retained"
    assert (scan.root / "server-http/app1.example.com/only.conf").read_bytes() == b"# retained\n"
    if state != "symlink-marker":
        assert scan.marker.is_file()


def test_marked_empty_scan_deletes_only_manual_rows(scan, db):
    add_custom_config_row(db, name="only")
    add_custom_config_row(db, name="other", method="ui")
    assert db.upsert_custom_config("http", "draft", {"name": "draft", "type": "http", "method": "manual", "data": "# draft", "is_draft": True}) == ""
    file = scan.root / "http/only.conf"
    file.parent.mkdir()
    file.write_bytes(b"# snippet")
    scan.marker.touch()
    custom_configs_drift.write_projection(scan.root)
    file.unlink()
    assert scan(generate=False) is True
    assert [row["name"] for row in db.get_custom_configs()] == ["other"]
    assert {row["name"] for row in db.get_custom_configs(with_drafts=True)} == {"draft", "other"}
    assert scan.put.call_args.kwargs["json"]["allow_empty_manual"] is True


@pytest.mark.parametrize("marked", [False, True])
@pytest.mark.parametrize(
    "failure", ["root", "subfolder", "invalid-utf8", "broken-link", "linked-subfolder", "missing-target", "file-is-directory", "blocked-folder"]
)
def test_incomplete_scan_never_withdraws_or_marks(scan, db, marked, failure, monkeypatch):
    add_custom_config_row(db, name="only")
    file = scan.root / "http/only.conf"
    file.parent.mkdir()
    if marked:
        scan.marker.touch()
    if failure == "invalid-utf8":
        file.write_bytes(b"\xff")
    elif failure == "broken-link":
        file.symlink_to("missing")
    elif failure in {"linked-subfolder", "missing-target"}:
        file.parent.rmdir()
        file.parent.symlink_to(scan.root.parent if failure == "linked-subfolder" else "gone", target_is_directory=True)
    elif failure == "file-is-directory":
        file.mkdir()
    elif failure == "blocked-folder":
        file.parent.rmdir()
        file.parent.touch()
    else:
        denied = scan.root if failure == "root" else file.parent
        scandir = os.scandir

        def deny(path):
            if not isinstance(path, int) and os.fspath(path) == str(denied):
                raise PermissionError("unreadable")
            return scandir(path)

        monkeypatch.setattr(os, "scandir", deny)
    assert scan() is None
    scan.put.assert_not_called()
    assert scan.marker.exists() is marked
    assert db.get_custom_configs()[0]["name"] == "only"


def test_unrelated_volume_link_does_not_hide_a_new_file(scan, db):
    (scan.root / "..data").symlink_to(scan.root.parent, target_is_directory=True)
    file = scan.root / "http/only.conf"
    file.parent.mkdir()
    file.write_bytes(b"# edit")
    assert scan(generate=False) is True
    assert db.get_custom_config("http", "only")["data"] == b"# edit"


def test_drift_refusal_keeps_unmarked_folder_and_rows(scan, db, monkeypatch):
    add_custom_config_row(db, name="missing")
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", "refuse")
    custom_configs_drift.write_projection(scan.root)
    other = scan.root / "http/other.conf"
    other.parent.mkdir()
    other.write_bytes(b"# CREATED BY ENV")
    assert scan() is False
    assert not scan.marker.exists()
    scan.put.assert_not_called()
    assert other.read_bytes() == b"# CREATED BY ENV"
    assert db.get_custom_configs()[0]["name"] == "missing"


@pytest.mark.parametrize("partial_restore", [False, True])
def test_failed_restore_cannot_authorize_deletion_on_retry(scan, db, scheduler_main, monkeypatch, partial_restore):  # noqa: F811
    add_custom_config_row(db, name="missing")
    if partial_restore:
        add_custom_config_row(db, name="present")
    write = scheduler_main._write_atomic

    def fail(path, data):
        if path.name == "missing.conf":
            raise OSError("disk full")
        write(path, data)

    monkeypatch.setattr(scheduler_main, "_write_atomic", fail)
    for _ in range(2):
        scan(generate=False)
        assert not scan.marker.exists()
        assert db.get_custom_config("http", "missing")["data"] == b"# snippet"
    monkeypatch.setattr(scheduler_main, "_write_atomic", write)
    # Once the missing write succeeds, a partial tree must also ingest the files already present.
    scan(generate=False)
    assert (scan.root / "http/missing.conf").read_bytes() == b"# snippet\n"
    assert scan.marker.is_file()


def test_unmarked_partial_restore_keeps_existing_edits(scan, db):
    add_custom_config_row(db, name="present")
    add_custom_config_row(db, name="missing")
    file = scan.root / "http/present.conf"
    file.parent.mkdir()
    file.write_bytes(b"# edit")
    scan(generate=False)
    assert file.read_bytes() == b"# edit"
    assert {row["name"] for row in db.get_custom_configs()} == {"present", "missing"}
    assert (scan.root / "http/missing.conf").is_file()
    assert db.get_custom_config("http", "present")["data"] == b"# edit"


def test_marker_write_failure_keeps_empty_scan_guard(scan, db, monkeypatch):
    def deny(*args, **kwargs):
        raise PermissionError("read-only volume")

    add_custom_config_row(db, name="only")
    monkeypatch.setattr(type(scan.marker), "touch", deny)
    for _ in range(2):
        assert scan(generate=False) is False
        assert not scan.marker.exists()
        (scan.root / "http/only.conf").unlink()
    assert db.get_custom_configs()[0]["name"] == "only"


@pytest.mark.parametrize("generate", [False, True], ids=["reload", "boot"])
def test_database_restored_behind_a_marked_empty_folder_keeps_its_rows(scan, db, generate):
    assert scan() is False  # new host: the empty folder is marked
    add_custom_config_row(db, name="restored", data=b"# restored")
    add_custom_config_row(db, name="scoped", type="server_http", service_id="app1.example.com", data=b"# scoped")
    scan(generate=generate)
    assert {row["name"] for row in db.get_custom_configs()} == {"restored", "scoped"}
    assert (scan.root / "http/restored.conf").read_bytes() == b"# restored\n"
    assert (scan.root / "server-http/app1.example.com/scoped.conf").read_bytes() == b"# scoped\n"


def test_marked_folder_keeps_rows_it_never_held(scan, db):
    (scan.root / "http").mkdir()
    (scan.root / "http/here.conf").write_bytes(b"# here")
    scan()
    add_custom_config_row(db, name="elsewhere", data=b"# elsewhere")
    scan(generate=False)
    assert {row["name"]: row["data"] for row in db.get_custom_configs()} == {"here": b"# here", "elsewhere": b"# elsewhere"}
    assert (scan.root / "http/elsewhere.conf").read_bytes() == b"# elsewhere\n"


@pytest.mark.parametrize("generate", [False, True], ids=["reload", "boot"])
def test_deleting_one_of_several_files_removes_its_row(scan, db, generate):
    (scan.root / "http").mkdir()
    for name in ("kept", "gone"):
        (scan.root / f"http/{name}.conf").write_bytes(b"# " + name.encode())
    scan(generate=False)
    (scan.root / "http/gone.conf").unlink()
    scan(generate=generate)
    assert [row["name"] for row in db.get_custom_configs()] == ["kept"]
    assert not (scan.root / "http/gone.conf").exists()


@pytest.mark.parametrize("damage", ["missing", "unreadable"])
def test_without_a_manifest_no_row_is_withdrawn(scan, db, damage):
    (scan.root / "http").mkdir()
    file = scan.root / "http/only.conf"
    file.write_bytes(b"# only")
    scan()
    state = custom_configs_drift.PROJECTION_STATE_PATH
    state.unlink()
    if damage == "unreadable":
        state.write_text("{")
    file.unlink()
    scan()
    assert db.get_custom_config("http", "only")["data"] == b"# only"
    assert file.read_bytes() == b"# only\n"
    # The rewritten file is recorded again, so the next deletion counts.
    file.unlink()
    scan()
    assert db.get_custom_configs() == []


def test_a_file_the_projection_removed_is_not_evidence(scan, db, scheduler_main):  # noqa: F811
    (scan.root / "http").mkdir()
    (scan.root / "http/only.conf").write_bytes(b"# only")
    scan()
    # The row goes by another road (service removed, older database), and the projection drops the file.
    scheduler_main.generate_custom_configs([], original_path=scan.root)
    (scan.root / "http/only.conf").unlink(missing_ok=True)
    scan()  # the stale row is withdrawn or kept, then the database is restored
    db.save_custom_configs([], "manual", allow_empty_manual=True)
    add_custom_config_row(db, name="only", data=b"# only")
    scheduler_main.generate_custom_configs([], original_path=scan.root)
    scan()
    assert db.get_custom_config("http", "only")["data"] == b"# only"


def test_drift_refusal_elsewhere_still_withdraws_a_deleted_file(scan, db, monkeypatch):
    add_custom_config_row(db, name="managed", method="scheduler", data=b"# from env")
    scan()
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", "refuse")
    (scan.root / "http/managed.conf").write_bytes(b"# hand edit")  # never adopted: the drift stays
    file = scan.root / "http/mine.conf"
    file.write_bytes(b"# mine")
    scan()
    file.unlink()
    scan()
    assert [row["name"] for row in db.get_custom_configs()] == ["managed"]


def test_nonempty_scan_keeps_manual_drafts(scan, db):
    assert db.upsert_custom_config("http", "draft", {"name": "draft", "type": "http", "method": "manual", "data": "# draft", "is_draft": True}) == ""
    (scan.root / "http").mkdir()
    (scan.root / "http/live.conf").write_bytes(b"# live")
    scan()
    assert {row["name"]: row["is_draft"] for row in db.get_custom_configs(with_drafts=True)} == {"draft": True, "live": False}


def test_dotted_file_name_keeps_the_edit(scan, db):
    add_custom_config_row(db, name="my.rule", data=b"# old")
    (scan.root / "http").mkdir()
    (scan.root / "http/my.rule.conf").write_bytes(b"# edit")
    scan(generate=False)
    assert db.get_custom_config("http", "my.rule")["data"] == b"# edit"


def test_a_row_scanned_under_another_name_does_not_come_back_over_the_edit(scan, db):
    """The projection writes `my.rule` to `my.conf`; keeping both rows would let the old one overwrite an edit."""
    (scan.root / "http").mkdir()
    (scan.root / "http/my.rule.conf").write_bytes(b"# old")
    scan()
    (scan.root / "http/my.conf").write_bytes(b"# edit")
    scan()
    assert (scan.root / "http/my.conf").read_bytes() == b"# edit\n"
    assert [row["name"] for row in db.get_custom_configs()] == ["my"]


def test_a_withdrawal_leaves_no_evidence_behind_on_a_reload(scan, db):
    """A reload regenerates nothing: the scan itself must forget the file, or a restored row would be withdrawn again."""
    (scan.root / "http").mkdir()
    (scan.root / "http/only.conf").write_bytes(b"# only")
    scan(generate=False)
    (scan.root / "http/only.conf").unlink()
    scan(generate=False)
    assert db.get_custom_configs() == []
    add_custom_config_row(db, name="only", data=b"# only")  # the database is restored
    scan(generate=False)
    assert db.get_custom_config("http", "only")["data"] == b"# only"


def _change(db, method, data, *, is_draft=False):
    """An edit through the web UI or the API while the folder still holds what was written before it."""
    config = {"name": "only", "type": "http", "method": method, "data": data, "is_draft": is_draft}
    assert db.upsert_custom_config("http", "only", config) == ""


def _stored(db):
    row = db.get_custom_config("http", "only")
    return row["data"], row["method"], row["is_draft"]


@pytest.mark.parametrize("data, is_draft", [("# changed", False), ("", False), ("# as written", True)], ids=["content", "emptied", "drafted"])
@pytest.mark.parametrize("generate", [False, True], ids=["reload", "boot"])
@pytest.mark.parametrize("policy", ["overwrite", "refuse"])
@pytest.mark.parametrize("method", ["ui", "api"])
def test_a_file_as_last_written_never_overwrites_a_row_changed_since(scan, db, monkeypatch, method, policy, generate, data, is_draft):
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", policy)
    add_custom_config_row(db, name="only", method=method, data=b"# as written")
    scan()
    _change(db, method, data, is_draft=is_draft)
    file = scan.root / "http/only.conf"
    written = None if is_draft or not data else data.encode() + b"\n"

    assert scan(generate=generate) is True  # a reload asks the main loop for a projection
    assert _stored(db) == (data.encode(), method, is_draft)
    assert str(file) in str(scan.__globals__["LOGGER"].warning.call_args_list)
    if not generate:
        scan.__globals__["generate_custom_configs"](scan.__globals__["API_CLIENT"].get_custom_configs())
    assert (file.read_bytes() if file.exists() else None) == written

    scan.__globals__["LOGGER"].reset_mock()
    scan(generate=generate)
    assert _stored(db) == (data.encode(), method, is_draft)
    assert (file.read_bytes() if file.exists() else None) == written
    scan.__globals__["LOGGER"].warning.assert_not_called()


@pytest.mark.parametrize("method", ["ui", "api"])
def test_an_edited_file_still_wins_over_a_row_changed_since(scan, db, method):
    add_custom_config_row(db, name="only", method=method, data=b"# as written")
    scan()
    _change(db, method, "# changed")
    (scan.root / "http/only.conf").write_bytes(b"# edited")
    scan()
    assert _stored(db) == (b"# edited", method, False)
    assert (scan.root / "http/only.conf").read_bytes() == b"# edited\n"


def test_the_file_of_a_manual_row_wins_even_unchanged(scan, db):
    """Neither the web UI nor the API edits a manual row: its file is the source, also behind a restored database."""
    (scan.root / "http").mkdir()
    (scan.root / "http/only.conf").write_bytes(b"# newer")
    scan()
    _change(db, "manual", "# restored")
    scan()
    assert _stored(db) == (b"# newer\n", "manual", False)


def test_without_a_manifest_the_file_still_wins(scan, db):
    add_custom_config_row(db, name="only", method="ui", data=b"# as written")
    scan()
    custom_configs_drift.PROJECTION_STATE_PATH.unlink()
    _change(db, "ui", "# changed")
    scan()
    assert _stored(db) == (b"# as written\n", "ui", False)


def test_only_stale_files_and_a_manual_row_without_its_file(scan, db):
    """Nothing is left to submit from the folder: the manual row is still carried and both files are written."""
    add_custom_config_row(db, name="only", method="ui", data=b"# as written")
    scan()
    _change(db, "ui", "# changed")
    add_custom_config_row(db, name="elsewhere", data=b"# manual")
    for _ in range(2):
        scan()
        assert _stored(db) == (b"# changed", "ui", False)
        assert db.get_custom_config("http", "elsewhere")["data"] == b"# manual"
        assert (scan.root / "http/only.conf").read_bytes() == b"# changed\n"
        assert (scan.root / "http/elsewhere.conf").read_bytes() == b"# manual\n"


def _delete(db, name="only"):
    """The row goes while the folder still holds its file: deleted in the web UI or the API, and the scheduler restarts."""
    with session(db) as s:
        s.execute(delete(Custom_configs).filter_by(name=name))


def _rows(db):
    return [(row["name"], row["method"], row["data"]) for row in db.get_custom_configs()]


def _project(scan):
    scan.__globals__["generate_custom_configs"](scan.__globals__["API_CLIENT"].get_custom_configs())


@pytest.mark.parametrize("generate", [False, True], ids=["reload", "boot"])
@pytest.mark.parametrize("method", ["ui", "api", "scheduler", "autoconf"])
def test_a_deleted_row_does_not_come_back_from_its_unchanged_file(scan, db, method, generate):
    add_custom_config_row(db, name="only", method=method, data=b"# mine")
    scan()
    _delete(db)
    file = scan.root / "http/only.conf"
    for _ in range(1 if generate else 2):  # a reload projects nothing itself, and must not forget what it knows
        assert scan(generate=generate) is True  # a reload asks the main loop for the projection that removes the file
        assert _rows(db) == []
    assert str(file) in str(scan.__globals__["LOGGER"].warning.call_args_list)
    if not generate:
        _project(scan)
    assert not file.exists()
    assert scan(generate=generate) is False
    assert _rows(db) == []


def test_a_deleted_row_stays_deleted_when_only_manual_drafts_are_left(scan, db):
    """An empty `manual` save is refused over a draft row, and a refused scan projects nothing."""
    assert db.upsert_custom_config("http", "draft", {"name": "draft", "type": "http", "method": "manual", "data": "# draft", "is_draft": True}) == ""
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    assert scan() is True
    assert not (scan.root / "http/only.conf").exists()
    assert [row["name"] for row in db.get_custom_configs(with_drafts=True)] == ["draft"]
    scan.__globals__["LOGGER"].error.assert_not_called()


def test_a_ui_file_edited_on_disk_then_deleted_stays_deleted(scan, db):
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    (scan.root / "http/only.conf").write_bytes(b"# edited")
    scan(generate=False)
    assert _rows(db) == [("only", "ui", b"# edited")]
    _delete(db)
    scan()
    assert _rows(db) == []


def test_a_file_the_user_adds_edits_or_puts_back_is_still_read(scan, db):
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    scan()
    file = scan.root / "http/only.conf"
    for content in (b"# mine", b"# edited"):  # put back as it was, then edited
        file.write_bytes(content)
        scan()
        assert _rows(db) == [("only", "manual", content)]


def test_a_file_edited_since_it_was_written_outlives_its_deleted_row(scan, db):
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    (scan.root / "http/only.conf").write_bytes(b"# edited")
    scan()
    assert _rows(db) == [("only", "manual", b"# edited")]


def test_a_restored_database_gets_its_manual_files_back(scan, db):
    (scan.root / "http").mkdir()
    (scan.root / "http/only.conf").write_bytes(b"# only")
    scan()
    _project(scan)  # any later push rewrites the folder from the `manual` row
    _delete(db)  # an older database, without the row
    scan()
    assert _rows(db) == [("only", "manual", b"# only\n")]


def test_a_new_database_behind_an_old_volume_imports_the_files(scan, db, monkeypatch):
    """The database was lost, not the configuration: nobody deleted it, and the file is the last copy."""
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    monkeypatch.setitem(scan.__globals__, "scheduler_first_start", True)
    scan()
    assert (scan.root / "http/only.conf").read_bytes() == b"# mine\n"
    assert _rows(db) == [("only", "manual", b"# mine\n")]


def test_a_new_database_keeps_a_file_that_no_scan_imports(scan, db, monkeypatch):
    """`my.rule` was a stored row of the lost database; the name rule refuses it for a new one, so the file is all that is left."""
    add_custom_config_row(db, name="my.rule", method="ui", data=b"# mine")
    scan()
    _project(scan)
    file = scan.root / "http/my.rule.conf"
    assert file.read_bytes() == b"# mine\n"
    _delete(db, "my.rule")
    monkeypatch.setitem(scan.__globals__, "scheduler_first_start", True)
    scan()
    _project(scan)
    assert file.read_bytes() == b"# mine\n"


def test_a_history_that_cannot_be_forgotten_stops_the_scheduler_before_the_first_start_ends(scan, db, monkeypatch):
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    monkeypatch.setitem(scan.__globals__, "scheduler_first_start", True)
    monkeypatch.setitem(scan.__globals__, "forget_projection", Mock(side_effect=PermissionError("read-only")))
    monkeypatch.setitem(scan.__globals__, "stop", Mock(side_effect=SystemExit(1)))  # the real one ends the process
    scan.put.reset_mock()
    with pytest.raises(SystemExit):
        scan()
    scan.put.assert_not_called()
    assert (scan.root / "http/only.conf").read_bytes() == b"# mine\n"


def test_a_refused_first_scan_on_a_new_database_does_not_cost_the_files(scan, db, monkeypatch):
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    _delete(db)
    with monkeypatch.context() as first:
        first.setitem(scan.__globals__, "scheduler_first_start", True)
        first.setattr(scan.put, "side_effect", ApiClientError("not now", status_code=503))
        scan()
    assert _rows(db) == []
    scan()  # `scheduler_first_start` was cleared at the end of the first loop all the same
    assert _rows(db) == [("only", "manual", b"# mine\n")]


def test_a_manifest_without_the_record_behaves_as_before(scan, db):
    """Written by an earlier version: nothing says which row a file came from."""
    add_custom_config_row(db, name="only", method="ui", data=b"# mine")
    scan()
    state = custom_configs_drift.PROJECTION_STATE_PATH
    manifest = loads(state.read_text())
    manifest.pop("from_database", None)
    state.write_text(dumps(manifest))
    _delete(db)
    scan()
    assert _rows(db) == [("only", "manual", b"# mine\n")]
    scan.__globals__["LOGGER"].error.assert_not_called()


@pytest.mark.parametrize("generate", [False, True], ids=["reload", "boot"])
@pytest.mark.parametrize("multisite", [False, True], ids=["single-site", "multisite"])
def test_leaving_a_template_does_not_keep_its_config_as_a_manual_one(scan, db, multisite, generate):
    for template, configs in (("with", [{"type": "modsec", "name": "tpl", "data": "# tpl"}]), ("without", [])):
        assert (
            db.create_template(
                template,
                name=template,
                settings={"USE_REVERSE_PROXY": "yes"},
                steps=[{"title": "S", "settings": ["USE_REVERSE_PROXY"], "configs": [f"{c['type']}/{c['name']}.conf" for c in configs]}],
                configs=configs,
            )
            == ""
        )
    service = "app1.example.com" if multisite else None

    def use(template):
        with session(db) as s:
            s.execute(delete(Services_settings if multisite else Global_values).filter_by(setting_id="USE_TEMPLATE"))
        if not template:
            return
        if multisite:
            add_service_setting(db, service_id=service, setting_id="USE_TEMPLATE", value=template)
        else:
            add_global_value(db, setting_id="USE_TEMPLATE", value=template)

    if multisite:
        add_global_value(db, setting_id="MULTISITE", value="yes")
    file = scan.root.joinpath("modsec", service or "", "tpl.conf")
    for leave_to in ("without", None):
        use("with")
        _project(scan)
        assert file.read_bytes() == b"# tpl\n"
        use(leave_to)
        scan(generate=generate)
        if not generate:
            _project(scan)  # what a reload asks the main loop for
        assert not file.exists()
        assert _rows(db) == []
