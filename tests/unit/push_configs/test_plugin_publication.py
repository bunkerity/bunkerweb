"""push-configs deletes or replaces only a plugin directory it wrote, or one the database stores, and loses no other bytes.

It used to remove every directory without a stored archive (on a shared folder, the manual plugins the scheduler had just said it
kept) and to extract over the previous version.
"""

from io import BytesIO
from tarfile import TarInfo, open as tar_open
from unittest.mock import Mock

import pytest

from test_snapshot_all_kinds import _load


def _plugin(plugin_id, files, root=None, **extra):
    buffer = BytesIO()
    with tar_open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = TarInfo(f"{root or plugin_id}/{name}")
            info.size = len(data)
            tar.addfile(info, BytesIO(data))
    return {"id": plugin_id, "data": buffer.getvalue(), "method": "ui", "enabled": True, **extra}


@pytest.fixture
def push(tmp_path):
    return _load(tmp_path)


def _run(push, *plugins):
    push._UNWRITTEN.clear()
    push._materialize_plugins(Mock(get_plugins=Mock(return_value=list(plugins))), push.EXTERNAL_PLUGINS_PATH, pro=False)


def _files(directory):
    return sorted(path.relative_to(directory).as_posix() for path in directory.rglob("*") if path.is_file())


def _hand_copy(push, name, text="mine"):
    directory = push.EXTERNAL_PLUGINS_PATH / name
    directory.mkdir(parents=True)
    (directory / "plugin.json").write_text(text)
    return directory


def _aside(push, name):
    """The newest copy put aside, or a path that does not exist."""
    folder = push.CONFIRMED_SET_PATH.parent / "replaced-plugins" / "external" / name
    return max(folder.iterdir(), default=folder / "none") if folder.is_dir() else folder


def test_a_directory_the_worker_did_not_write_and_the_database_does_not_hold_stays(push):
    mine = _hand_copy(push, "mine", "{ typo")

    _run(push)
    _run(push)

    assert (mine / "plugin.json").read_text() == "{ typo"
    assert any("mine" in str(call) for call in push.LOGGER.warning.call_args_list)


@pytest.mark.parametrize("left", [[], [{"id": "gone", "data": None, "enabled": True}]], ids=["uninstalled", "pending"])
def test_a_plugin_the_worker_wrote_goes_when_the_database_no_longer_ships_it(push, left):
    _run(push, _plugin("gone", {"plugin.json": b"v1"}))
    assert _files(push.EXTERNAL_PLUGINS_PATH / "gone") == ["plugin.json"]

    _run(push, *left)

    assert not (push.EXTERNAL_PLUGINS_PATH / "gone").exists()


def test_an_update_leaves_no_file_of_the_old_version(push):
    _run(push, _plugin("plug", {"plugin.json": b"v1", "confs/http/old.conf": b"old"}))
    _run(push, _plugin("plug", {"plugin.json": b"v2", "jobs/run.py": b"print()"}))

    directory = push.EXTERNAL_PLUGINS_PATH / "plug"
    assert _files(directory) == ["jobs/run.py", "plugin.json"]
    assert (directory / "jobs/run.py").stat().st_mode & 0o777 == 0o750
    assert not _aside(push, "plug").exists(), "the worker wrote what it replaced"
    assert [path.name for path in push.EXTERNAL_PLUGINS_PATH.iterdir()] == ["plug"]


def test_an_unchanged_plugin_keeps_its_directory(push):
    _run(push, _plugin("plug", {"plugin.json": b"v1"}))
    inode = (push.EXTERNAL_PLUGINS_PATH / "plug").stat().st_ino

    _run(push, _plugin("plug", {"plugin.json": b"v1"}))

    assert (push.EXTERNAL_PLUGINS_PATH / "plug").stat().st_ino == inode


def test_an_archive_that_cannot_be_extracted_keeps_the_previous_version(push):
    _run(push, _plugin("plug", {"plugin.json": b"v1"}))

    _run(push, {"id": "plug", "data": b"not an archive", "enabled": True})

    assert (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").read_text() == "v1"
    assert push._UNWRITTEN == ["external plugin plug"]
    _run(push)
    assert not (push.EXTERNAL_PLUGINS_PATH / "plug").exists(), "it is still the worker's, so an uninstall removes it"


@pytest.mark.parametrize("written_first", [False, True], ids=["no-manifest", "edited-after-the-write"])
def test_a_hand_edit_replaced_by_the_stored_archive_is_moved_aside(push, written_first):
    stored = _plugin("plug", {"plugin.json": b"stored"})
    if written_first:
        _run(push, stored)
        (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").write_text("my edit")
    else:
        _hand_copy(push, "plug", "my edit")

    _run(push, stored)

    assert (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").read_text() == "stored"
    assert (_aside(push, "plug") / "plugin.json").read_text() == "my edit"


@pytest.mark.parametrize(
    "left", [[], [{"id": "plug", "data": None, "enabled": True}], [{"id": "plug", "data": b"", "enabled": False}]], ids=["uninstalled", "pending", "disabled"]
)
def test_a_hand_edit_of_a_plugin_that_goes_is_moved_aside(push, left):
    _run(push, _plugin("plug", {"plugin.json": b"stored"}))
    (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").write_text("my edit")

    _run(push, *left)

    assert not (push.EXTERNAL_PLUGINS_PATH / "plug").exists()
    assert (_aside(push, "plug") / "plugin.json").read_text() == "my edit"


def test_every_hand_edit_put_aside_is_kept_up_to_five(push):
    stored = _plugin("plug", {"plugin.json": b"stored"})
    for number in range(7):
        _run(push, stored)
        (push.EXTERNAL_PLUGINS_PATH / "plug" / "plugin.json").write_text(f"edit {number}")
    _run(push, stored)

    kept = sorted(_aside(push, "plug").parent.iterdir())
    assert [(copy / "plugin.json").read_text() for copy in kept] == [f"edit {number}" for number in range(2, 7)]


@pytest.mark.parametrize("enabled", [None, False], ids=["uninstalled", "disabled"])
def test_a_removal_that_fails_is_reported_and_tried_again(push, monkeypatch, enabled):
    plugin = _plugin("plug", {"plugin.json": b"v1"})
    _run(push, plugin)
    rows = [] if enabled is None else [plugin | {"enabled": enabled}]

    def refuse(path, *args, **kwargs):
        raise PermissionError(f"cannot remove {path}")

    with monkeypatch.context() as broken:
        broken.setattr(push, "rmtree", refuse)
        _run(push, *rows)
    assert push._UNWRITTEN == ["external plugin plug (removal)"], "the change would be acknowledged while the plugin is still sent"

    _run(push, *rows)
    assert push._UNWRITTEN == []
    assert not (push.EXTERNAL_PLUGINS_PATH / "plug").exists()


def test_an_archive_named_after_the_folder_and_not_the_id_is_published_under_that_name(push):
    """The scheduler archives a manual plugin under the name of its folder, which may differ from the id."""
    plugin = _plugin("plug", {"plugin.json": b"v1"}, root="my-folder")
    for _ in range(2):
        _run(push, plugin)
        assert push._UNWRITTEN == []
        assert [path.name for path in push.EXTERNAL_PLUGINS_PATH.iterdir()] == ["my-folder"]

    _run(push, {"id": "plug", "data": b"not an archive", "enabled": True})
    assert (push.EXTERNAL_PLUGINS_PATH / "my-folder").is_dir(), "the previous version stays when the archive cannot be read"

    _run(push, plugin | {"enabled": False})
    assert not (push.EXTERNAL_PLUGINS_PATH / "my-folder").exists()


def test_two_plugins_stored_under_one_directory_are_refused_and_leave_it_as_it_is(push):
    alpha = _plugin("alpha", {"plugin.json": b"alpha"}, root="beta")
    beta = _plugin("beta", {"plugin.json": b"beta"})
    _run(push, alpha)

    for plugins in ((alpha, beta), (beta, alpha)):
        _run(push, *plugins)
        assert sorted(push._UNWRITTEN) == ["external plugin alpha", "external plugin beta"]
        assert (push.EXTERNAL_PLUGINS_PATH / "beta" / "plugin.json").read_text() == "alpha"
    assert not _aside(push, "beta").exists()

    _run(push, beta)
    assert push._UNWRITTEN == []
    assert (push.EXTERNAL_PLUGINS_PATH / "beta" / "plugin.json").read_text() == "beta"


def test_an_update_that_claims_the_directory_of_another_plugin_loses_neither(push):
    beta = _plugin("beta", {"plugin.json": b"beta"})
    _run(push, _plugin("alpha", {"plugin.json": b"alpha"}), beta)

    for _ in range(2):
        _run(push, _plugin("alpha", {"plugin.json": b"alpha 2"}, root="beta"), beta)
        assert sorted(push._UNWRITTEN) == ["external plugin alpha", "external plugin beta"]
        assert [(push.EXTERNAL_PLUGINS_PATH / name / "plugin.json").read_text() for name in ("alpha", "beta")] == ["alpha", "beta"]

    _run(push, _plugin("alpha", {"plugin.json": b"alpha 2"}, root="folder"), beta)
    assert push._UNWRITTEN == []
    assert sorted(path.name for path in push.EXTERNAL_PLUGINS_PATH.iterdir()) == ["beta", "folder"]


@pytest.mark.parametrize("other", [[], [{"id": "my-folder", "data": None, "enabled": True}]], ids=["no-row", "row-of-that-name"])
def test_an_unreadable_archive_keeps_its_own_directory_and_no_other(push, other):
    plug = _plugin("plug", {"plugin.json": b"v1"}, root="my-folder")
    _run(push, plug, _plugin("gone", {"plugin.json": b"v1"}))

    for _ in range(2):
        _run(push, plug | {"data": b"not an archive"}, *other)
        assert [path.name for path in push.EXTERNAL_PLUGINS_PATH.iterdir()] == ["my-folder"], "the uninstalled plugin is still shipped"


@pytest.mark.parametrize("root", ["..", "/etc", "."])
def test_an_archive_whose_root_is_not_a_plain_name_writes_nothing(push, root):
    _run(push, _plugin("plug", {"plugin.json": b"v1"}, root=root))

    assert push._UNWRITTEN == ["external plugin plug"]
    assert list(push.EXTERNAL_PLUGINS_PATH.iterdir()) == []
