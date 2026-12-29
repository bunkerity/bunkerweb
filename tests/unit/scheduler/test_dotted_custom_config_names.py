"""Custom config names with a dot.

A row is written to `<name>.conf`, so `my.rule` and `my` never share a file. Versions before wrote `my.rule` to
`my.conf`: that copy moves to the row's name. A `.conf` with a dot that is no row's file is not imported.
"""

import pytest

import custom_configs_drift
from fixtures.seed import add_custom_config_row
from test_manual_config_marker import scan  # noqa: F401
from test_scheduler_env_and_config_rescan import scheduler_main  # noqa: F401


def _put(scan, relative, content=b"# rule"):  # noqa: F811
    file = scan.root / relative
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    return file


def _rows(db):
    return {row["name"]: row["data"] for row in db.get_custom_configs(with_drafts=True)}


def _files(scan):  # noqa: F811
    """What NGINX includes, and what an all-in-one or Linux push sends."""
    return {file.name: file.read_bytes() for file in (scan.root / "http").glob("*.conf")}


def _warnings(scan):  # noqa: F811
    return "\n".join(str(call.args[0]) for call in scan.__globals__["LOGGER"].warning.call_args_list)


def _written_before(scan, relative, content):  # noqa: F811
    """A file the projection of an earlier version wrote: it is in the history."""
    file = _put(scan, relative, content)
    custom_configs_drift.write_projection(scan.root)
    scan.marker.touch()
    return file


@pytest.mark.parametrize("policy", ["overwrite", "refuse"])
@pytest.mark.parametrize("relative", ["http/my.rule.conf", "server-http/app1.example.com/my.rule.conf"])
def test_a_dotted_file_of_no_row_is_refused_and_stays(scan, db, monkeypatch, policy, relative):  # noqa: F811
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", policy)
    custom_configs_drift.write_projection(scan.root)  # a known history: an unknown file is drift
    add_custom_config_row(db, name="other", method="ui", data=b"# other")
    file = _put(scan, relative)
    for _ in range(2):
        scan()
        assert file.read_bytes() == b"# rule"
        assert (scan.root / "http/other.conf").read_bytes() == b"# other\n"
    assert set(_rows(db)) == {"other"}
    assert str(file) in _warnings(scan)
    assert "letters, digits, underscore and hyphen" in _warnings(scan)
    assert relative not in custom_configs_drift.read_projection()


def test_dotted_file_survives_an_unknown_history(scan, db):  # noqa: F811
    add_custom_config_row(db, name="other", method="ui", data=b"# other")
    file = _put(scan, "http/my.rule.conf")
    custom_configs_drift.record_held_files(scan.root, [])
    scan()
    assert file.is_file()


def test_edit_of_a_dotted_file_an_earlier_scan_recorded_stays(scan, db):  # noqa: F811
    add_custom_config_row(db, name="other", method="ui", data=b"# other")
    file = _put(scan, "http/my.rule.conf", b"# old")
    custom_configs_drift.write_projection(scan.root)  # an earlier version recorded the file it had read
    file.write_bytes(b"# edited")
    scan()
    assert file.read_bytes() == b"# edited"


def test_a_stored_dotted_row_is_written_under_its_name_and_follows_it(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    scan()
    assert _files(scan) == {"my.rule.conf": b"# stored\n"}
    (scan.root / "http/my.rule.conf").write_bytes(b"# edited")
    scan()
    assert _rows(db) == {"my.rule": b"# edited"}
    assert _files(scan) == {"my.rule.conf": b"# edited\n"}
    (scan.root / "http/my.rule.conf").unlink()
    scan()
    assert _rows(db) == {}
    assert _files(scan) == {}


@pytest.mark.parametrize("history", [False, True], ids=["no-history", "history"])
def test_the_old_copy_of_a_dotted_row_moves_to_its_name(scan, db, history):  # noqa: F811
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    (_written_before if history else _put)(scan, "http/my.conf", b"# stored")
    for _ in range(2):
        scan()
        assert _rows(db) == {"my.rule": b"# stored"}
        assert _files(scan) == {"my.rule.conf": b"# stored\n"}


def test_an_edit_of_the_old_copy_moves_with_it(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    _written_before(scan, "http/my.conf", b"# stored").write_bytes(b"# edited")
    scan()
    assert _rows(db) == {"my.rule": b"# edited"}
    assert _files(scan) == {"my.rule.conf": b"# edited\n"}


def test_the_old_copy_of_a_row_of_another_method_is_not_imported(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my.rule", method="ui", data=b"# ui")
    _written_before(scan, "http/my.conf", b"# ui")
    scan()
    assert _rows(db) == {"my.rule": b"# ui"}
    assert _files(scan) == {"my.rule.conf": b"# ui\n"}


@pytest.mark.parametrize("gone, left", [("my.conf", "my.rule"), ("my.rule.conf", "my")])
def test_two_rows_that_shared_a_file_have_one_each(scan, db, gone, left):  # noqa: F811
    add_custom_config_row(db, name="my", data=b"# mine")
    add_custom_config_row(db, name="my.rule", data=b"# dotted")
    _written_before(scan, "http/my.conf", b"# mine")
    for _ in range(2):
        scan()
        assert _rows(db) == {"my": b"# mine", "my.rule": b"# dotted"}
        assert _files(scan) == {"my.conf": b"# mine\n", "my.rule.conf": b"# dotted\n"}
    (scan.root / "http" / gone).unlink()
    scan()
    assert set(_rows(db)) == {left}
    assert set(_files(scan)) == {f"{left}.conf"}


@pytest.mark.parametrize("state", ["old-copy", "written"])
def test_a_folder_synced_again_from_the_source_keeps_the_row(scan, db, state):  # noqa: F811
    """A tool that mirrors a source folder holding `my.rule.conf` removes every other file."""
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    if state == "old-copy":
        _written_before(scan, "http/my.conf", b"# stored").unlink()
    else:
        scan()
    _put(scan, "http/my.rule.conf", b"# from the source")
    for _ in range(2):
        scan()
        assert _rows(db) == {"my.rule": b"# from the source"}
        assert _files(scan) == {"my.rule.conf": b"# from the source\n"}


def test_an_old_copy_beside_the_source_file_is_not_applied_twice(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    _put(scan, "http/my.conf", b"# stored")
    _put(scan, "http/my.rule.conf", b"# newer")
    scan()
    assert _rows(db) == {"my.rule": b"# newer"}
    assert _files(scan) == {"my.rule.conf": b"# newer\n"}


@pytest.mark.parametrize("method", ["ui", "scheduler", "autoconf"])
def test_the_untouched_old_copy_of_a_row_changed_since_is_not_imported(scan, db, method):  # noqa: F811
    add_custom_config_row(db, name="my.rule", method=method, data=b"# changed")
    _written_before(scan, "http/my.conf", b"# as written")
    for _ in range(2):
        scan()
        assert _rows(db) == {"my.rule": b"# changed"}
        assert _files(scan) == {"my.rule.conf": b"# changed\n"}
    assert "my.conf" in _warnings(scan)


def test_the_old_copy_that_differs_from_a_manual_row_is_kept(scan, db):  # noqa: F811
    """A database restored from before the last projection: the folder holds the only copy of the newer content."""
    add_custom_config_row(db, name="my.rule", data=b"# restored")
    _written_before(scan, "http/my.conf", b"# newer")
    scan()
    assert _rows(db) == {"my": b"# newer", "my.rule": b"# restored"}
    assert _files(scan) == {"my.conf": b"# newer\n", "my.rule.conf": b"# restored\n"}


@pytest.mark.parametrize("method", ["manual", "ui"])
@pytest.mark.parametrize("history", [False, True], ids=["no-history", "history"])
def test_the_shared_file_won_by_the_dotted_row_does_not_overwrite_the_other(scan, db, history, method):  # noqa: F811
    add_custom_config_row(db, name="my", method=method, data=b"# mine")
    add_custom_config_row(db, name="my.rule", method=method, data=b"# dotted")
    (_written_before if history else _put)(scan, "http/my.conf", b"# dotted")
    for _ in range(2):
        scan()
        assert _rows(db) == {"my": b"# mine", "my.rule": b"# dotted"}
        assert _files(scan) == {"my.conf": b"# mine\n", "my.rule.conf": b"# dotted\n"}


def test_an_edit_of_the_shared_file_to_the_other_content_is_saved_with_a_warning(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my", data=b"# mine")
    add_custom_config_row(db, name="my.rule", data=b"# dotted")
    _written_before(scan, "http/my.conf", b"# mine").write_bytes(b"# dotted")
    scan()
    assert _rows(db) == {"my": b"# dotted", "my.rule": b"# dotted"}
    assert "content of my.rule" in _warnings(scan)


def test_two_rows_with_the_same_content_are_no_conflict(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my", data=b"# same")
    add_custom_config_row(db, name="my.rule", data=b"# same")
    _written_before(scan, "http/my.conf", b"# same")
    scan()
    assert _rows(db) == {"my": b"# same", "my.rule": b"# same"}
    assert "my.conf" not in _warnings(scan)


def test_another_content_under_the_old_name_is_kept_with_a_warning(scan, db):  # noqa: F811
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    _put(scan, "http/my.conf", b"# somebody's")  # no history says the row wrote it
    scan()
    assert _rows(db) == {"my": b"# somebody's", "my.rule": b"# stored"}
    assert _files(scan) == {"my.conf": b"# somebody's\n", "my.rule.conf": b"# stored\n"}
    assert "my.rule.conf" in _warnings(scan)


def test_a_copy_made_after_the_move_is_a_new_configuration(scan, db):  # noqa: F811
    """Renaming `my.rule.conf` to `my.conf` renames the row: it is not moved back."""
    add_custom_config_row(db, name="my.rule", data=b"# stored")
    scan()
    (scan.root / "http/my.rule.conf").rename(scan.root / "http/my.conf")
    scan()
    assert _rows(db) == {"my": b"# stored\n"}
    assert _files(scan) == {"my.conf": b"# stored\n"}


def test_withdrawn_multi_dot_projection_is_removed(scan, db):  # noqa: F811
    add_custom_config_row(db, name="a.b.c", method="ui", data=b"# ui")
    scan()
    assert (scan.root / "http/a.b.c.conf").is_file()
    assert db.delete_custom_configs({(None, "http", "a.b.c")})[0] == ""
    scan()
    assert _files(scan) == {}
    assert _rows(db) == {}
