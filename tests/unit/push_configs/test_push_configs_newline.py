"""Dev ``edaf20e401`` (issue #4263): the worker writes and sends custom configs that end with a newline."""

from errno import EACCES
from pathlib import Path

import pytest

from test_push_configs_manual_files import _config, _db, _put, push_configs  # noqa: F401
from test_push_configs_replaced_configs import _kept, push  # noqa: F401

CONTENTS = [
    (b"# r", b"# r\n"),
    (b"# r\n", b"# r\n"),
    (b"a\r\nb", b"a\r\nb\n"),
    (b"a\r\nb\r\n", b"a\r\nb\r\n"),
    (b"a\rb", b"a\rb\n"),
    (b"a\r", b"a\r\n"),
    (b"# r\n\n", b"# r\n\n"),
    (b"", b""),
]


@pytest.mark.parametrize("data, written", CONTENTS)
def test_the_folder_and_the_copy_that_is_sent_end_with_a_newline(push, data, written):  # noqa: F811
    path = push.CUSTOM_CONFIGS_PATH / "modsec/rules.conf"
    for _ in range(2):
        assert push._materialize_custom_configs(_db([_config("rules", data, _type="modsec")])) is True
        assert path.read_bytes() == written
        assert Path(push._OUTGOING.name, push._OUTGOING_FOLDER, "modsec/rules.conf").read_bytes() == written
        push._OUTGOING.cleanup()
    assert not _kept(push)
    assert not push.LOGGER.warning.call_args_list


@pytest.mark.parametrize("content", [b"# r", b"# r\n"])
def test_an_upgrade_keeps_nothing_aside(push, content):  # noqa: F811
    """With no manifest: a file from before the newline, or one 1.6.21 wrote with it."""
    path = _put(push.CUSTOM_CONFIGS_PATH, "modsec/rules.conf", content)

    assert push._materialize_custom_configs(_db([_config("rules", b"# r", _type="modsec", method="ui")])) is True

    assert path.read_bytes() == b"# r\n"
    assert not _kept(push)
    assert not push.LOGGER.warning.call_args_list


@pytest.mark.parametrize("data, written", CONTENTS)
@pytest.mark.parametrize("method", ["manual", "ui"])
def test_an_unwritable_file_is_reported_unless_it_is_complete(push, monkeypatch, data, written, method):  # noqa: F811
    """A file from before the upgrade that lacks its newline is not written."""
    if not data and method != "manual":
        pytest.skip("an empty config of another method than manual has no file")

    def denied(target, content):
        raise PermissionError(EACCES, "Permission denied", str(target))

    monkeypatch.setattr(push, "_write_atomic", denied)
    for content in (data, written):
        push._UNWRITTEN.clear()
        push.LOGGER.reset_mock()
        _put(push.CUSTOM_CONFIGS_PATH, "modsec/rules.conf", content)

        assert push._materialize_custom_configs(_db([_config("rules", data, _type="modsec", method=method)])) is True

        assert bool(push._UNWRITTEN) is (content != written)
        assert bool(push.LOGGER.error.call_args_list) is (content != written)
        assert Path(push._OUTGOING.name, push._OUTGOING_FOLDER, "modsec/rules.conf").read_bytes() == written
        push._OUTGOING.cleanup()
