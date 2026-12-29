"""One custom configuration file the worker may not write must not keep every site down.

A folder of ``/etc/bunkerweb/configs`` can belong to another user (a nested bind mount, ``docker cp``, a root container).
``push-configs`` leaves what is on disk there, writes and pushes everything else, and leaves the change unacknowledged.
The permissions here are real (``chmod``), so the tests need a user that they apply to.
"""

import os
import sys
from errno import EIO
from pathlib import Path
from stat import S_IMODE
from unittest.mock import Mock

import pytest

for _path in (Path(__file__).resolve().parents[1] / "scheduler", Path(__file__).resolve().parents[3] / "src" / "scheduler"):
    sys.path.append(str(_path))

import custom_configs_drift  # type: ignore  # noqa: E402

from test_push_configs_manual_files import _config, _db, _put, push_configs  # noqa: E402, F401
from test_scheduler_env_and_config_rescan import _MAIN_PATH, _check_configs_changes_source, scheduler_main  # noqa: E402, F401

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root may write and read everything")


@pytest.fixture()
def push(push_configs, monkeypatch):  # noqa: F811
    from cache_restore import write_atomic  # type: ignore

    monkeypatch.setattr(push_configs, "_write_atomic", write_atomic)
    return push_configs


@pytest.fixture()
def lock(tmp_path):
    """Take permissions away for the test, and give them back for the clean-up."""
    changed = []

    def run(path, mode=0o555):
        if not path.exists():
            path.mkdir(parents=True)
        changed.append((path, S_IMODE(path.stat().st_mode)))
        path.chmod(mode)
        return path

    yield run
    for path, mode in reversed(changed):
        if path.exists():
            path.chmod(mode)
    for folder, _, _ in os.walk(tmp_path):
        os.chmod(folder, 0o700)


def _errors(push):
    return [str(call.args[0]) for call in push.LOGGER.error.call_args_list]


def _drift_warnings(push):
    return [str(call.args[0]) for call in push.LOGGER.warning.call_args_list if "drift" in str(call.args[0])]


def _round(push, rows):
    push._UNWRITTEN.clear()
    push.LOGGER.reset_mock()
    return push._materialize_custom_configs(_db(rows))


API = {"method": "api", "_type": "server_http", "service_id": "s1.test"}


def test_a_folder_it_may_not_write_does_not_stop_the_round(push, lock):
    root = push.CUSTOM_CONFIGS_PATH
    folder = lock(root / "server-http" / "s1.test")

    assert _round(push, [_config("w33api", b"# api", **API), _config("other", b"# other", method="ui")]) is True

    assert (root / "http" / "other.conf").read_bytes() == b"# other\n"
    assert folder.is_dir(), "an empty folder another user made (a mount point elsewhere) was removed"
    assert not (folder / "w33api.conf").exists()
    (unwritten,) = push._UNWRITTEN
    repair = f"chown -R {os.geteuid()}:{os.getegid()} {folder} && chmod -R u+rwX {folder}"
    assert "server-http/s1.test/w33api.conf" in unwritten and f"belongs to uid {os.geteuid()}" in unwritten and repair in unwritten
    assert any("server-http/s1.test/w33api.conf" in line and repair in line for line in _errors(push))


def test_every_file_of_the_folder_is_named_once(push, lock):
    lock(push.CUSTOM_CONFIGS_PATH / "server-http" / "s1.test")

    assert _round(push, [_config(f"c{index}", b"# c", **API) for index in range(7)]) is True

    (unwritten,) = push._UNWRITTEN
    assert "server-http/s1.test/c0.conf" in unwritten and "and 2 more" in unwritten


def test_the_file_on_disk_stays_when_it_may_not_be_replaced(push, lock):
    stale = _put(push.CUSTOM_CONFIGS_PATH, "server-http/s1.test/w33api.conf", b"# previous")
    lock(stale.parent)

    assert _round(push, [_config("w33api", b"# new", **API)]) is True

    assert stale.read_bytes() == b"# previous"
    assert push._UNWRITTEN


def test_a_file_that_already_holds_the_content_is_not_reported(push, lock):
    held = _put(push.CUSTOM_CONFIGS_PATH, "server-http/s1.test/w33api.conf", b"# same\n")
    lock(held.parent)

    assert _round(push, [_config("w33api", b"# same", **API)]) is True

    assert push._UNWRITTEN == []


def test_a_withdrawn_file_that_may_not_be_removed_stays_and_the_others_go(push, lock):
    root = push.CUSTOM_CONFIGS_PATH
    stuck = _put(root, "server-http/s1.test/gone.conf", b"# withdrawn")
    removable = _put(root, "server-http/s2.test/gone.conf", b"# withdrawn too")
    lock(stuck.parent)

    assert _round(push, []) is True

    assert stuck.read_bytes() == b"# withdrawn"
    assert not removable.exists()
    (unwritten,) = push._UNWRITTEN
    assert "server-http/s1.test/gone.conf" in unwritten


def test_a_service_folder_that_cannot_be_created_is_reported(push, lock):
    lock(push.CUSTOM_CONFIGS_PATH / "server-http")

    assert _round(push, [_config("w33api", b"# api", **API), _config("other", b"# other", method="ui")]) is True

    assert (push.CUSTOM_CONFIGS_PATH / "http" / "other.conf").read_bytes() == b"# other\n"
    (unwritten,) = push._UNWRITTEN
    assert f"chmod -R u+rwX {push.CUSTOM_CONFIGS_PATH / 'server-http'}" in unwritten


@pytest.mark.parametrize("mode", [0o000, 0o644, 0o333], ids=["closed", "no-search", "no-list"])
def test_a_type_folder_that_cannot_be_used_does_not_stop_the_round(push, lock, mode):
    root = push.CUSTOM_CONFIGS_PATH
    stale = _put(root, "server-http/s1.test/gone.conf", b"# withdrawn")
    lock(root / "server-http", mode)

    assert _round(push, [_config("w33api", b"# api", **API), _config("other", b"# other", method="ui")]) is True

    assert (root / "http" / "other.conf").read_bytes() == b"# other\n"
    assert push._UNWRITTEN
    (root / "server-http").chmod(0o755)
    if mode != 0o333:
        assert stale.read_bytes() == b"# withdrawn"


def test_a_missing_type_folder_that_cannot_be_created_does_not_stop_the_round(push, lock):
    push.CUSTOM_CONFIGS_PATH.joinpath("http").mkdir(parents=True)
    lock(push.CUSTOM_CONFIGS_PATH)

    assert _round(push, [_config("other", b"# other", method="ui")]) is True

    assert (push.CUSTOM_CONFIGS_PATH / "http" / "other.conf").read_bytes() == b"# other\n"
    assert push._UNWRITTEN == []


def test_an_edit_that_cannot_be_kept_aside_is_not_overwritten_round_after_round(push, lock):
    rows = [_config("mine", b"# stored", method="ui")]
    assert _round(push, rows) is True
    edited = push.CUSTOM_CONFIGS_PATH / "http" / "mine.conf"
    edited.write_bytes(b"# edited by hand")
    replaced = lock(push.CONFIRMED_SET_PATH.parent / "replaced-configs")

    for _ in range(2):
        assert _round(push, rows) is True
        assert edited.read_bytes() == b"# edited by hand"
        (unwritten,) = push._UNWRITTEN
        assert f"chown -R {os.geteuid()}:{os.getegid()} {replaced}" in unwritten


def test_a_round_that_keeps_nothing_leaves_no_folder_that_would_push_out_older_copies(push, lock, monkeypatch):
    def refused(*_args, **_kwargs):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(push, "os_link", refused)
    secret = _put(push.CUSTOM_CONFIGS_PATH, "http/secret.conf", b"# unreadable")
    lock(secret.parent)
    secret.chmod(0)

    for _ in range(3):
        assert _round(push, [_config("secret", b"# stored")]) is True

    replaced = push.CONFIRMED_SET_PATH.parent / "replaced-configs"
    assert not replaced.exists() or list(replaced.iterdir()) == []


def test_another_error_still_refuses_the_round(push, monkeypatch):
    def broken(target, data):
        raise OSError(EIO, "Input/output error")

    monkeypatch.setattr(push, "_write_atomic", broken)

    with pytest.raises(SystemExit) as stop:
        _round(push, [_config("mine", b"# m")])

    assert stop.value.code == 2


@pytest.mark.parametrize("policy", ["overwrite", "refuse"])
def test_the_next_round_blames_no_operator(push, lock, monkeypatch, policy):
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", policy)
    root = push.CUSTOM_CONFIGS_PATH
    stale = _put(root, "server-http/s1.test/w33api.conf", b"# previous")
    _put(root, "server-http/s1.test/gone.conf", b"# withdrawn")
    lock(stale.parent)
    rows = [_config("w33api", b"# new", **API), _config("never", b"# never written", **API)]

    assert _round(push, rows) is True
    assert _round(push, rows) is True

    assert _drift_warnings(push) == []


# --- what the scheduler's scan of a shared folder makes of it ----------------------------------------------------


@pytest.fixture()
def scan(push, scheduler_main, monkeypatch):  # noqa: F811
    """The scheduler's own ``check_configs_changes`` and ``generate_custom_configs`` over the folder ``push`` wrote."""

    def run(rows, *, generate=False):
        rows = [{**row, "data": row["data"], "template": None} for row in rows]
        api = Mock()
        api.get_custom_configs.return_value = rows
        api.get_config.return_value = {}
        api.save_custom_configs.return_value = ""
        namespace = dict(vars(scheduler_main))
        namespace.update(
            {
                "API_CLIENT": api,
                "LOGGER": Mock(),
                "CUSTOM_CONFIGS_PATH": push.CUSTOM_CONFIGS_PATH,
                "scheduler_first_start": False,
                "generate_custom_configs": lambda *a, **k: None,
            }
        )
        if generate:
            monkeypatch.setattr(scheduler_main, "API_CLIENT", api)
            monkeypatch.setattr(scheduler_main, "LOGGER", Mock())
            scheduler_main.generate_custom_configs(rows, original_path=push.CUSTOM_CONFIGS_PATH)
        exec(compile(_check_configs_changes_source(), str(_MAIN_PATH), "exec"), namespace)  # noqa: S102
        namespace["check_configs_changes"](generate=False)
        if not api.save_custom_configs.called:
            return None
        return {config["exploded"][2]: config["value"] for config in api.save_custom_configs.call_args.args[0]}

    push.CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
    push.CUSTOM_CONFIGS_PATH.joinpath(".bw-managed").write_bytes(b"")
    return run


def test_the_scan_does_not_import_a_stale_file_over_the_newer_row(push, lock, scan):
    stale = _put(push.CUSTOM_CONFIGS_PATH, "server-http/s1.test/w33api.conf", b"# previous")
    lock(stale.parent)
    rows = [_config("w33api", b"# new", **API)]

    assert _round(push, rows) is True  # no manifest yet: an upgrade from a version that kept none

    assert scan(rows) is None


@pytest.mark.parametrize("generate", [False, True], ids=["after-the-push", "after-the-scheduler-wrote-too"])
def test_the_scan_does_not_bring_back_a_withdrawn_file_that_could_not_be_removed(push, lock, scan, generate):
    row = _config("gone", b"# from the api", **API)
    assert _round(push, [row]) is True
    stuck = push.CUSTOM_CONFIGS_PATH / "server-http" / "s1.test" / "gone.conf"
    lock(stuck.parent)

    assert _round(push, []) is True
    assert _round(push, []) is True

    assert scan([], generate=generate) is None
    assert stuck.read_bytes() == b"# from the api\n"


def test_an_edit_of_a_stuck_withdrawn_file_is_still_imported(push, lock, scan):
    assert _round(push, [_config("gone", b"# from the api", **API)]) is True
    stuck = push.CUSTOM_CONFIGS_PATH / "server-http" / "s1.test" / "gone.conf"
    lock(stuck.parent)
    assert _round(push, []) is True
    stuck.write_bytes(b"# edited by the operator")

    assert scan([]) == {"gone": "# edited by the operator"}


def test_the_scan_does_not_delete_the_row_of_a_file_that_never_reached_the_disk(push, lock, scan):
    lock(push.CUSTOM_CONFIGS_PATH / "server-http" / "s1.test")
    rows = [_config("never", b"# manual", _type="server_http", service_id="s1.test"), _config("other", b"# manual")]

    assert _round(push, rows) is True

    saved = scan(rows)
    assert saved is None or saved.get("never") == "# manual"


def test_what_could_not_be_listed_keeps_its_record(push, lock, scan):
    """Without it, the stale file comes back over the newer row once the folder is repaired."""
    row = _config("w33api", b"# previous", **API)
    assert _round(push, [row]) is True
    lock(push.CUSTOM_CONFIGS_PATH / "server-http", 0o000)
    assert _round(push, [_config("w33api", b"# new", **API)]) is True
    (push.CUSTOM_CONFIGS_PATH / "server-http").chmod(0o755)

    assert scan([_config("w33api", b"# new", **API)]) is None
    assert custom_configs_drift.read_database_files() == {"server-http/s1.test/w33api.conf"}


# --- what is sent -------------------------------------------------------------------------------------------------


def _capture(push, tmp_path, name="capture"):
    destination = tmp_path / name / "shared" / "custom_configs"
    push._capture_kind(push.CUSTOM_CONFIGS_PATH, destination)
    return destination


def test_the_capture_takes_from_the_database_what_it_cannot_read(push, lock, tmp_path):
    root = push.CUSTOM_CONFIGS_PATH
    secret = _put(root, "http/secret.conf", b"# unreadable")
    _put(root, "server-http/s1.test/w33api.conf", b"# out of reach")
    lock(secret.parent)
    secret.chmod(0)
    lock(root / "server-http", 0o000)
    rows = [_config("secret", b"# stored"), _config("w33api", b"# api", **API), _config("never", b"# never", method="api", _type="modsec")]
    lock(root / "modsec")

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(push, "os_link", Mock(side_effect=PermissionError(1, "Operation not permitted")))
        assert _round(push, rows) is True
    capture = _capture(push, tmp_path)

    assert (capture / "http" / "secret.conf").read_bytes() == b"# stored\n"
    assert (capture / "server-http" / "s1.test" / "w33api.conf").read_bytes() == b"# api\n"
    assert (capture / "modsec" / "never.conf").read_bytes() == b"# never\n"
    assert all(S_IMODE(Path(folder).stat().st_mode) & 0o200 for folder, _, _ in os.walk(capture)), "the capture could not be removed"


@pytest.mark.parametrize("linked", ["server-http/s1.test", "server-http"])
def test_nothing_is_added_to_the_capture_through_a_link(push, tmp_path, monkeypatch, linked):
    """The file is sent all the same: in the copy, a real folder takes the place of the link."""
    wanted = Path("server-http/s1.test/w33api.conf")
    link = push.CUSTOM_CONFIGS_PATH / linked
    outside = tmp_path / "outside"
    theirs = _put(outside, wanted.relative_to(linked).as_posix(), b"# theirs")
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(push, "_OUTGOING", push._completed_copy({wanted: b"# api"}))
    capture = _capture(push, tmp_path)

    assert not (capture / linked).is_symlink()
    assert (capture / wanted).read_bytes() == b"# api\n"
    assert link.is_symlink() and theirs.read_bytes() == b"# theirs"
    assert [path for path in outside.rglob("*") if path.is_file()] == [theirs]


def test_the_copy_is_for_its_owner_only(push):
    push.CUSTOM_CONFIGS_PATH.mkdir(parents=True, exist_ok=True)
    push.CUSTOM_CONFIGS_PATH.chmod(0o755)

    copy = push._completed_copy({})

    assert S_IMODE(Path(copy.name).stat().st_mode) == 0o700


def _on_an_instance_host(push):
    push.BUNKERWEB_PATH.joinpath("lua").mkdir(parents=True)


def test_where_an_instance_reads_the_folder_nothing_is_added_to_what_is_sent(push, tmp_path, monkeypatch):
    """A folder of another user keeps its owner-write bit, which a test cannot make: the write is refused by hand."""
    _on_an_instance_host(push)

    def denied(target, data):
        raise PermissionError(13, "Permission denied", str(target))

    monkeypatch.setattr(push, "_write_atomic", denied)

    assert _round(push, [_config("w33api", b"# api", **API)]) is True
    assert push._UNWRITTEN
    capture = _capture(push, tmp_path)

    assert not (capture / "server-http" / "s1.test" / "w33api.conf").exists()


def test_where_an_instance_reads_the_folder_an_unreadable_file_stops_the_push(push, lock):
    """The push swaps the folder's entries: an archive without the file would delete it."""
    import instance_state  # type: ignore

    _on_an_instance_host(push)
    secret = _put(push.CUSTOM_CONFIGS_PATH, "http/secret.conf", b"# unreadable")
    lock(secret.parent)
    secret.chmod(0)

    with pytest.raises(SystemExit) as stop:
        _round(push, [])

    assert stop.value.code == 2
    row = instance_state.take_refusal()
    assert "http/secret.conf" in row and "chown -R" in row


def test_where_an_instance_reads_the_folder_a_folder_its_owner_may_not_write_stops_the_push(push, lock):
    """Its copy would keep that mode and could not be removed after the run."""
    _on_an_instance_host(push)
    lock(push.CUSTOM_CONFIGS_PATH / "server-http" / "s1.test")

    with pytest.raises(SystemExit) as stop:
        _round(push, [_config("w33api", b"# api", **API)])

    assert stop.value.code == 2


def test_a_drift_refusal_adds_and_leaves_out_nothing(push, lock, tmp_path, monkeypatch):
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", "refuse")
    assert _round(push, [_config("mine", b"# stored")]) is True
    push.CUSTOM_CONFIGS_PATH.joinpath("http", "mine.conf").write_bytes(b"# edited")

    assert _round(push, [_config("mine", b"# stored"), _config("new", b"# new")]) is False

    assert not (_capture(push, tmp_path) / "http" / "new.conf").exists()


def test_the_instance_rescue_trees_stop_nothing(push, lock):
    _on_an_instance_host(push)
    lock(push.CUSTOM_CONFIGS_PATH / ".bw-rescue.1" / "kept")

    assert _round(push, []) is True


# --- the render and what is sent agree -----------------------------------------------------------------------------

_SRC = Path(__file__).resolve().parents[3] / "src" / "common"
_MODSEC_TYPES = ("modsec", "modsec-crs", "crs-plugins-before", "crs-plugins-after")


@pytest.fixture()
def render(push, tmp_path, monkeypatch):
    """The real ``Templator``, run with the environment ``_render_nginx_configs`` hands to ``gen/main.py``."""
    sys.path.append(str(_SRC / "gen"))
    import logging

    import Templator as T  # type: ignore
    from Configurator import Configurator  # type: ignore

    probe_copy = T.Templator.is_custom_conf

    def probe(path):
        # Without a copy to look in, the renderer sees the worker's own folder, which the test keeps in a sandbox.
        if not os.getenv("CUSTOM_CONFIGS_RENDER_PATH"):
            path = path.replace("/etc/bunkerweb/configs", str(push.CUSTOM_CONFIGS_PATH))
        return probe_copy(path)

    monkeypatch.setattr(T.Templator, "is_custom_conf", staticmethod(probe))
    monkeypatch.setattr(T, "sep", str(tmp_path))

    def run():
        handed = {}
        monkeypatch.setattr(push, "subprocess_run", lambda *a, **k: handed.update(k["env"]) or Mock(returncode=0))
        output, plugins = tmp_path / "out", tmp_path / "plugins"
        plugins.mkdir(exist_ok=True)
        assert push._render_nginx_configs(output) is True
        with pytest.MonkeyPatch.context() as environment:
            for key, value in handed.items():
                environment.setenv(key, value)
            variables = {"SERVER_NAME": "s1.test", "MULTISITE": "yes", "USE_MODSECURITY": "yes"}
            config = Configurator(str(_SRC / "settings.json"), str(_SRC / "core"), str(plugins), str(plugins), variables, logging.getLogger("r")).get_config(
                None
            )
            templator = T.Templator(
                str(_SRC / "confs"), str(_SRC / "core"), str(plugins), str(plugins), str(output), "/etc/nginx", config, config.copy(), config.copy()
            )
            templator._render_server("s1.test")
        return "\n".join(path.read_text() for path in output.rglob("modsecurity-rules*.modsec"))

    return run


def test_the_render_includes_what_is_sent_and_could_not_be_written(push, lock, render, tmp_path):
    for kind in _MODSEC_TYPES:
        lock(push.CUSTOM_CONFIGS_PATH / kind)
    rows = [_config("glob", b"# g", method="api", _type=kind.replace("-", "_")) for kind in _MODSEC_TYPES]
    rows += [_config("mine", b"# s", method="api", _type=kind.replace("-", "_"), service_id="s1.test") for kind in _MODSEC_TYPES]

    assert _round(push, rows) is True
    rendered = render()
    capture = _capture(push, tmp_path)

    for kind in _MODSEC_TYPES:
        for folder, name in ((kind, "glob"), (f"{kind}/s1.test", "mine")):
            assert (capture / folder / f"{name}.conf").is_file()
            assert f"include /etc/bunkerweb/configs/{folder}/*.conf" in rendered


def test_the_instances_get_the_stored_version_of_a_stale_file(push, lock, tmp_path):
    stale = _put(push.CUSTOM_CONFIGS_PATH, "server-http/s1.test/w33api.conf", b"# previous")
    lock(stale.parent)

    assert _round(push, [_config("w33api", b"# new", **API)]) is True

    assert (_capture(push, tmp_path) / "server-http" / "s1.test" / "w33api.conf").read_bytes() == b"# new\n"
    assert stale.read_bytes() == b"# previous"


def test_an_io_error_refuses_instead_of_leaving_a_file_out(push, tmp_path, monkeypatch):
    bad = str(_put(push.CUSTOM_CONFIGS_PATH, "http/my.own.conf", b"# the operator's"))
    real_access, real_open = os.access, os.open

    def broken(path, flags, *args):
        if str(path) == bad:
            raise OSError(EIO, "Input/output error", bad)
        return real_open(path, flags, *args)

    monkeypatch.setattr(push, "access", lambda path, mode: str(path) != bad and real_access(path, mode))
    monkeypatch.setattr(push, "os_open", broken, raising=False)

    with pytest.raises(SystemExit) as stop:
        _round(push, [])
        _capture(push, tmp_path)

    assert stop.value.code == 2


# --- a file that could never be read ------------------------------------------------------------------------------


@pytest.mark.parametrize("policy", ["overwrite", "refuse"])
@pytest.mark.parametrize("case", ["unreadable", "held", "unlisted"])
def test_a_file_that_was_denied_never_replaces_the_newer_row(push, lock, scan, monkeypatch, case, policy):
    """No manifest yet (an upgrade): nothing says what this file held."""
    monkeypatch.setenv("CUSTOM_CONFIGS_DRIFT", policy)
    root = push.CUSTOM_CONFIGS_PATH
    stale = _put(root, "server-http/s1.test/w33api.conf", b"# previous")
    rows = [_config("w33api", b"# new", **API)]
    if case == "held":
        locked = [lock(stale.parent), lock(push.CONFIRMED_SET_PATH.parent / "replaced-configs")]
    elif case == "unreadable":
        locked = [lock(stale.parent), lock(stale, 0)]
        monkeypatch.setattr(push, "os_link", Mock(side_effect=PermissionError(1, "Operation not permitted")))
    else:
        locked = [lock(stale.parent, 0)]
    assert _round(push, rows) is True
    assert push._UNWRITTEN

    for path in locked:
        path.chmod(0o755 if path.is_dir() else 0o640)
    _put(root, "http/new.conf", b"# the operator's own")

    assert scan(rows) == {"new": "# the operator's own"}
    assert _round(push, rows) is True
    assert stale.read_bytes() == b"# new\n"


def test_a_manual_row_whose_file_could_not_be_examined_is_not_withdrawn(push, lock, scan):
    lock(push.CUSTOM_CONFIGS_PATH / "server-http", 0o000)
    rows = [_config("never", b"# manual", _type="server_http", service_id="s1.test"), _config("other", b"# manual")]

    assert _round(push, rows) is True
    (push.CUSTOM_CONFIGS_PATH / "server-http").chmod(0o755)

    saved = scan(rows)
    assert saved is None or saved.get("never") == "# manual"
