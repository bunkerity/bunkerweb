"""Dev ``edaf20e401`` (issue #4263): every projected custom config ends with a newline, and no scan reads it as an edit.

ModSecurity reads the included files one after the other: a last line without terminator breaks the next file. The
database keeps the bytes it was given; only the file differs.
"""

import pytest

import custom_configs_drift

from test_manual_config_scan_safety import _put, _row, rescan  # noqa: F401
from test_scheduler_env_and_config_rescan import scheduler_main  # noqa: F401

CONTENTS = [
    (b"# r", b"# r\n"),
    (b"# r\n", b"# r\n"),
    (b"# r\n\n", b"# r\n\n"),
    (b"a\r\nb", b"a\r\nb\n"),
    (b"a\r\nb\r\n", b"a\r\nb\r\n"),
    (b"a\rb", b"a\rb\n"),
    (b"a\r", b"a\r\n"),
    (b"", b""),
]


def _saved(run):
    return [] if run.api.saved is None else [(c["exploded"], c["value"]) for c in run.api.saved[0]]


@pytest.mark.parametrize("data, written", CONTENTS)
@pytest.mark.parametrize("method", ["manual", "ui", "api", "scheduler", "autoconf"])
def test_a_written_config_is_scanned_back_as_the_stored_one(rescan, scheduler_main, monkeypatch, data, written, method):  # noqa: F811
    from unittest.mock import Mock

    logger = Mock()
    monkeypatch.setattr(scheduler_main, "LOGGER", logger)
    rows = [_row("rules", type="modsec", data=data, method=method)]
    # An empty config of another method than `manual` has no file.
    path = rescan.root / "modsec/rules.conf"
    for _ in range(2):
        scheduler_main.generate_custom_configs(rows, original_path=rescan.root)
        if data or method == "manual":
            assert path.read_bytes() == written
        run = rescan(rows)
        assert all(value == data.decode() for _, value in _saved(run))
        assert not run.logger.warning.call_args_list
    assert not logger.warning.call_args_list, "the projection reports no drift"


@pytest.mark.parametrize("method", ["manual", "ui"])
def test_an_upgrade_from_files_without_a_newline_reports_nothing(rescan, scheduler_main, monkeypatch, method):  # noqa: F811
    from unittest.mock import Mock

    logger = Mock()
    monkeypatch.setattr(scheduler_main, "LOGGER", logger)
    path = _put(rescan.root, "modsec/rules.conf", "# r")
    custom_configs_drift.write_projection(rescan.root)
    rows = [_row("rules", type="modsec", data=b"# r", method=method)]

    run = rescan(rows)
    assert all(value == "# r" for _, value in _saved(run))
    scheduler_main.generate_custom_configs(rows, original_path=rescan.root)

    assert path.read_bytes() == b"# r\n"
    assert not logger.warning.call_args_list
    assert not run.logger.warning.call_args_list


@pytest.mark.parametrize("method", ["manual", "ui"])
def test_a_folder_with_newlines_and_no_record_is_not_an_edit(rescan, method):  # noqa: F811
    """A folder written by 1.6.21, or a lost manifest."""
    _put(rescan.root, "modsec/rules.conf", "# r\n")

    run = rescan([_row("rules", type="modsec", data=b"# r", method=method)])

    assert _saved(run) == [((None, "modsec", "rules"), "# r")]


@pytest.mark.parametrize("data, content", [(b"# r", "# edited\n"), (b"# r\n", "# r"), (b"# r", "# r\n\n")])
def test_a_real_edit_of_a_manual_file_is_still_saved(rescan, data, content):  # noqa: F811
    _put(rescan.root, "modsec/rules.conf", content)

    run = rescan([_row("rules", type="modsec", data=data)])

    assert _saved(run) == [((None, "modsec", "rules"), content)]


@pytest.mark.parametrize("data, written", CONTENTS)
@pytest.mark.parametrize("method, template", [("manual", None), ("ui", None), ("api", None), ("ui", "low")])
@pytest.mark.parametrize("draft", [False, True])
def test_a_file_from_either_side_of_the_upgrade_keeps_the_stored_bytes(rescan, data, written, method, template, draft):  # noqa: F811
    """No record: before the upgrade the file is the stored bytes, after it the projected ones."""
    row = _row("rules", type="modsec", data=data, method=method, template=template) | {"is_draft": draft}
    path = rescan.root / "modsec/rules.conf"
    path.parent.mkdir(parents=True)
    for content in (data, written):
        custom_configs_drift.forget_projection()
        path.write_bytes(content)
        saved = _saved(rescan([row]))
        assert saved == ([] if template else [((None, "modsec", "rules"), data.decode())])


@pytest.mark.parametrize("data, content", [(b"a\r\nb", b"a\nb\n"), (b"a\r\nb\r\n", b"a\nb\n"), (b"a\rb", b"a\nb\n"), (b"# r\n", b"# r"), (b"", b"\n")])
def test_an_edit_of_the_line_ends_of_a_manual_file_is_saved(rescan, data, content):  # noqa: F811
    path = rescan.root / "modsec/rules.conf"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)

    run = rescan([_row("rules", type="modsec", data=data)])

    assert _saved(run) == [((None, "modsec", "rules"), content.decode())]


@pytest.mark.parametrize("data, written", CONTENTS)
def test_an_unwritable_manual_file_is_named_unless_it_is_complete(rescan, scheduler_main, monkeypatch, data, written):  # noqa: F811
    from unittest.mock import Mock

    def denied(target, content):
        raise PermissionError(13, "Permission denied", str(target))

    logger = Mock()
    monkeypatch.setattr(scheduler_main, "LOGGER", logger)
    monkeypatch.setattr(scheduler_main, "_write_atomic", denied)
    path = rescan.root / "modsec/rules.conf"
    path.parent.mkdir(parents=True)
    for content in (data, written):
        logger.reset_mock()
        path.write_bytes(content)
        scheduler_main.generate_custom_configs([_row("rules", type="modsec", data=data)], original_path=rescan.root)
        assert bool(logger.error.call_args_list) is (content != written)
