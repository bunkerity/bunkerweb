"""A reload (SIGHUP) applies what is in /etc/bunkerweb/configs, wherever the main loop is when the signal lands.

``main()`` is driven by the harness of test_main_loop with the real ``check_configs_changes`` and
``generate_custom_configs`` over a real folder. The config saver is faked by what it does to the metadata: it
marks the configuration, the custom configs and the instances changed.
"""

from functools import partial
from types import SimpleNamespace

import pytest

from model import Custom_configs, Services

from fixtures.seed import add_custom_config_row, seed_minimal, session
from test_main_loop import drive  # noqa: F401  (drive is a pytest fixture)

FOLDER = "modsec-crs"


class Store:
    """The custom configs table, with the ``manual`` save semantics of ``Database.save_custom_configs``."""

    def __init__(self, db):
        self.db = db
        self.refuse = False
        self.acknowledge = db.checked_changes
        db.get_custom_configs = lambda with_drafts=False: [dict(row) for row in db.configs]
        db.save_custom_configs = self.save
        db.checked_changes = self.checked_changes

    def add(self, name, data, method="manual"):
        self.db.configs.append({"type": "modsec_crs", "service_id": None, "name": name, "data": data, "method": method, "is_draft": False, "template": None})

    def data(self):
        return {row["name"]: row["data"] for row in self.db.configs}

    def save(self, configs, method, allow_empty_manual=False):
        if self.refuse:
            return "database is locked"
        saved = {}
        for config in configs:
            service_id, config_type, name = config["exploded"]
            value = config["value"]
            saved[name] = {
                "type": config_type.replace("-", "_"),
                "service_id": service_id,
                "name": name,
                "data": value.encode() if isinstance(value, str) else value,
                "method": method,
                "is_draft": False,
                "template": None,
            }
        # A UI or API row in the payload keeps its method.
        for row in self.db.configs:
            if row["method"] != method and row["name"] in saved:
                saved[row["name"]]["method"] = row["method"]
        self.db.configs = [row for row in self.db.configs if row["method"] != method and row["name"] not in saved] + list(saved.values())
        self.db.metadata["custom_configs_changed"] = True
        return ""

    def checked_changes(self, changes=None, plugins_changes=None):
        for change in changes or ["custom_configs", "instances"]:
            if f"{change}_changed" in self.db.metadata:
                self.db.metadata[f"{change}_changed"] = False
        return self.acknowledge(changes, plugins_changes=plugins_changes)


@pytest.fixture
def reload_env(drive, monkeypatch):  # noqa: F811
    main = drive.main
    root = drive.sandbox.CUSTOM_CONFIGS_PATH
    monkeypatch.setattr(main, "generate_custom_configs", partial(main.generate_custom_configs, original_path=root))
    store = Store(drive.db)
    folder = root / FOLDER
    folder.mkdir(parents=True)

    def saver(cmd, **kwargs):
        if "--first-run" not in cmd:
            drive.db.metadata.update(custom_configs_changed=True, instances_changed=True)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(main, "subprocess_run", saver)

    def run(at_tick, ticks=8):
        """Call ``at_tick[n]`` in the middle of the n-th pass of the job loop, then stop."""
        seen = []

        def tick():
            seen.append(1)
            if len(seen) in at_tick:
                at_tick[len(seen)]()
            if len(seen) >= ticks:
                main.RUN = False
                drive.iterations = main.HEALTHY_PATH.count + 1

        drive.sched.run_pending = tick
        drive.iterations = 100
        drive.run()
        assert drive.stops == []

    def put(name, content):
        (folder / f"{name}.conf").write_text(content)

    def disk():
        return {path.stem: path.read_text() for path in folder.glob("*.conf")}

    def hup():
        main.handle_reload(1, None)

    return SimpleNamespace(drive=drive, store=store, run=run, put=put, disk=disk, hup=hup, folder=folder)


def create(env):
    env.put("new", "# new\n")
    return {"old": "# old\n", "new": "# new\n"}


def modify(env):
    env.put("old", "# edited\n")
    return {"old": "# edited\n"}


def delete(env):
    (env.folder / "old.conf").unlink()
    return {}


EDITS = [create, modify, delete]


def in_sync(env, expected):
    assert env.disk() == expected
    assert env.store.data() == {name: content.encode() for name, content in expected.items()}
    assert env.drive.main.RELOAD_SCAN_CONFIGS is False


def during_the_apply_decision(env, action):
    """Publish a UI change and run ``action`` once the loop has claimed it, before the folder is regenerated."""
    db = env.drive.db
    claim = db.checked_changes

    def claim_then_act(changes=None, plugins_changes=None):
        result = claim(changes, plugins_changes=plugins_changes)
        if changes and "custom_configs" in changes:
            db.checked_changes = claim
            action()
        return result

    def ui_change():
        db.checked_changes = claim_then_act
        db.metadata["custom_configs_changed"] = True

    return ui_change


@pytest.mark.parametrize("tick", [1, 2], ids=["first_tick", "later_tick"])
@pytest.mark.parametrize("edit", EDITS)
def test_a_reload_in_the_middle_of_a_tick_applies_the_folder(reload_env, edit, tick):
    reload_env.store.add("old", b"# old\n")
    expected = {}

    def reload():
        expected.update(edit(reload_env))
        reload_env.hup()

    reload_env.run({tick: reload})
    in_sync(reload_env, expected)


@pytest.mark.parametrize("edit", EDITS)
def test_a_reload_between_the_decision_to_apply_and_the_regeneration(reload_env, edit):
    reload_env.store.add("old", b"# old\n")
    expected = {}

    def reload():
        expected.update(edit(reload_env))
        reload_env.hup()

    reload_env.run({2: during_the_apply_decision(reload_env, reload)})
    in_sync(reload_env, expected)


def test_a_second_reload_during_the_apply_phase_scan_is_scanned_too(reload_env):
    reload_env.store.add("old", b"# old\n")
    save = reload_env.store.save

    def save_then_reload(configs, method, allow_empty_manual=False):
        reload_env.drive.db.save_custom_configs = save
        result = save(configs, method, allow_empty_manual)
        reload_env.put("second", "# second\n")
        reload_env.hup()
        return result

    def first_reload():
        reload_env.put("first", "# first\n")
        reload_env.drive.db.save_custom_configs = save_then_reload
        reload_env.hup()

    reload_env.run({2: during_the_apply_decision(reload_env, first_reload)})
    in_sync(reload_env, {"old": "# old\n", "first": "# first\n", "second": "# second\n"})


def ui_edit(store, name):
    for row in store.db.configs:
        if row["name"] == name:
            row["data"] = b"# ui\n"
    store.db.metadata["custom_configs_changed"] = True
    return {name: "# ui\n"}


def ui_delete(store, name):
    store.db.configs = [row for row in store.db.configs if row["name"] != name]
    store.db.metadata["custom_configs_changed"] = True
    return {}


UI_CHANGES = [ui_edit, ui_delete]


@pytest.mark.parametrize("method", ["ui", "manual"])
@pytest.mark.parametrize("window", ["mid_tick", "before_the_regeneration"])
@pytest.mark.parametrize("change", UI_CHANGES)
def test_a_reload_does_not_undo_a_ui_change_not_yet_written_to_the_folder(reload_env, change, window, method):
    reload_env.store.add("old", b"# old\n", method)
    reload_env.store.add("kept", b"# kept\n")
    expected = {"kept": "# kept\n", "mine": "# mine\n"}

    def manual_edit():
        reload_env.put("mine", "# mine\n")
        reload_env.hup()

    def both():
        expected.update(change(reload_env.store, "old"))
        if window == "mid_tick":
            manual_edit()
        else:
            during_the_apply_decision(reload_env, manual_edit)()

    reload_env.run({2: both})
    in_sync(reload_env, expected)


@pytest.mark.parametrize("change", UI_CHANGES)
def test_a_reload_does_not_undo_a_ui_change_to_a_file_just_imported(reload_env, change):
    reload_env.store.add("old", b"# old\n")
    expected = {"old": "# old\n"}
    save = reload_env.store.save

    def save_then_change(configs, method, allow_empty_manual=False):
        reload_env.drive.db.save_custom_configs = save
        result = save(configs, method, allow_empty_manual)
        expected.update(change(reload_env.store, "mine"))
        reload_env.hup()
        return result

    def reload():
        reload_env.put("mine", "# mine\n")
        reload_env.drive.db.save_custom_configs = save_then_change
        reload_env.hup()

    reload_env.run({2: reload})
    in_sync(reload_env, expected)


def test_a_file_the_user_changed_wins_over_a_ui_change(reload_env):
    reload_env.store.add("old", b"# old\n", "ui")

    def both():
        ui_edit(reload_env.store, "old")
        reload_env.put("old", "# edited\n")
        reload_env.hup()

    reload_env.run({2: both})
    in_sync(reload_env, {"old": "# edited\n"})


def reload_during_every_save(env, times):
    """Each of the first ``times`` saves is interrupted by one more file and reload."""
    save = env.store.save
    saves = []

    def save_then_reload(configs, method, allow_empty_manual=False):
        result = save(configs, method, allow_empty_manual)
        saves.append(1)
        if len(saves) <= times:
            env.put(f"new{len(saves)}", f"# new{len(saves)}\n")
            env.hup()
        return result

    env.drive.db.save_custom_configs = save_then_reload
    return saves


@pytest.mark.parametrize("times", [1, 6], ids=["once", "six_times"])
def test_reloads_during_the_startup_scan_are_rescanned(reload_env, times):
    reload_env.store.add("old", b"# old\n")
    reload_env.put("old", "# edited\n")
    reload_during_every_save(reload_env, times)
    reload_env.run({}, ticks=12)
    expected = {"old": "# edited\n"} | {f"new{i}": f"# new{i}\n" for i in range(1, times + 1)}
    in_sync(reload_env, expected)


@pytest.mark.parametrize("refused", [False, True], ids=["until_the_signals_stop", "until_refused"])
def test_the_rescan_runs_once_per_reload(sched_main, monkeypatch, refused):
    scans = []

    def scan(generate=True):
        scans.append(generate)
        if len(scans) < 7:
            sched_main.RELOAD_REQUESTED.set()
        return None if refused else True

    monkeypatch.setattr(sched_main, "SCHEDULER", SimpleNamespace(db=SimpleNamespace(readonly=False)))
    monkeypatch.setattr(sched_main, "RELOAD_SCAN_CONFIGS", True)
    monkeypatch.setattr(sched_main, "check_configs_changes", scan)
    sched_main.RELOAD_REQUESTED.set()
    sched_main.scan_new_reloads()
    assert scans == [False] * (1 if refused else 7)
    assert sched_main.RELOAD_SCAN_CONFIGS is refused


def test_a_new_reload_does_not_wait_for_the_backoff_of_a_refused_one(reload_env):
    reload_env.store.add("old", b"# old\n")

    def refused_reload():
        reload_env.put("first", "# first\n")
        reload_env.store.refuse = True
        reload_env.hup()

    def accepted_reload():
        reload_env.store.refuse = False
        reload_env.put("new", "# new\n")
        reload_env.hup()

    reload_env.run({2: refused_reload, 5: accepted_reload})
    in_sync(reload_env, {"old": "# old\n", "new": "# new\n"})


@pytest.fixture
def real_db_root(sched_main, sandbox, db, monkeypatch, sched_logger):
    """The scan and the generation over a real database and folder, without the main loop."""
    seed_minimal(db)
    root = sandbox.CUSTOM_CONFIGS_PATH
    monkeypatch.setattr(sched_main, "SCHEDULER", SimpleNamespace(db=db, apis=[]))
    monkeypatch.setattr(sched_main, "LOGGER", sched_logger)
    monkeypatch.setattr(sched_main, "generate_custom_configs", partial(sched_main.generate_custom_configs, original_path=root, send=False))
    return root


def test_an_edit_that_lands_right_after_the_read_is_imported_by_the_next_scan(sched_main, db, monkeypatch, real_db_root):
    add_custom_config_row(db, type="modsec_crs", name="old", data=b"# old\n")
    sched_main.generate_custom_configs(db.get_custom_configs())
    file = real_db_root / FOLDER / "old.conf"
    file.write_text("# first\n")
    edits = ["# second\n"]

    def edit_after(method):
        read = getattr(type(file), method)

        def read_then_edit(path, *args, **kwargs):
            result = read(path, *args, **kwargs)
            if path == file and edits:
                file.write_text(edits.pop())
            return result

        monkeypatch.setattr(type(file), method, read_then_edit)

    edit_after("read_text")
    edit_after("read_bytes")
    sched_main.check_configs_changes(generate=False)
    assert [row["data"] for row in db.get_custom_configs()] == [b"# first\n"]

    sched_main.check_configs_changes(generate=False)
    assert [row["data"] for row in db.get_custom_configs()] == [b"# second\n"]


@pytest.mark.parametrize("drafted", ["config", "service"])
def test_a_reload_does_not_drop_a_config_hidden_as_draft_since(sched_main, db, real_db_root, drafted):
    service_id = "app1.example.com" if drafted == "service" else None
    add_custom_config_row(db, type="modsec_crs", name="hidden", data=b"# hidden\n", service_id=service_id)
    add_custom_config_row(db, type="modsec_crs", name="other", data=b"# other\n")
    sched_main.generate_custom_configs(db.get_custom_configs())

    with session(db) as s:
        if service_id:
            s.query(Services).filter_by(id=service_id).update({"is_draft": True})
        else:
            s.query(Custom_configs).filter_by(name="hidden").update({"is_draft": True})
    sched_main.check_configs_changes(generate=False)

    with session(db) as s:
        rows = sorted((r.name, r.data, r.method, bool(r.is_draft)) for r in s.query(Custom_configs))
    assert rows == [("hidden", b"# hidden\n", "manual", drafted == "config"), ("other", b"# other\n", "manual", False)]


# Failure paths: these hold before and after the fix, they pin what it must not change.


def test_unreadable_folder_behaves_as_before(reload_env, monkeypatch):
    reload_env.store.add("old", b"# old\n")
    read = type(reload_env.folder).read_bytes

    def deny(file, *args, **kwargs):
        if file.name == "secret.conf":
            raise PermissionError(13, "read denied", str(file))
        return read(file, *args, **kwargs)

    def reload():
        (reload_env.folder / "secret.conf").write_bytes(b"# secret\n")
        monkeypatch.setattr(type(reload_env.folder), "read_bytes", deny)
        reload_env.hup()

    reload_env.run({2: reload})
    assert reload_env.store.data() == {"old": b"# old\n"}
    assert sorted(path.name for path in reload_env.folder.iterdir()) == ["old.conf"]
    (reload_env.folder / "secret.conf").write_bytes(b"# secret\n")
    assert reload_env.drive.main.check_configs_changes(generate=False) is False


def test_refused_write_behaves_as_before(reload_env):
    reload_env.store.add("old", b"# old\n")

    def reload():
        reload_env.put("new", "# new\n")
        reload_env.store.refuse = True
        reload_env.hup()

    reload_env.run({2: reload})
    assert reload_env.disk() == {"old": "# old\n"}
    assert reload_env.store.data() == {"old": b"# old\n"}


def test_read_only_database_behaves_as_before(reload_env):
    reload_env.store.add("old", b"# old\n")

    def reload():
        reload_env.drive.db.readonly = True
        reload_env.put("new", "# new\n")
        reload_env.hup()
        reload_env.drive.db.metadata["custom_configs_changed"] = True

    reload_env.run({2: reload})
    assert reload_env.disk() == {"old": "# old\n"}
    assert reload_env.store.data() == {"old": b"# old\n"}
    assert reload_env.drive.main.RELOAD_SCAN_CONFIGS is False


def test_failover_behaves_as_before(reload_env, monkeypatch):
    drive = reload_env.drive  # noqa: F811
    main = drive.main
    drive.db.instances[0]["status"] = "up"
    pushed = []
    monkeypatch.setattr(main, "send_file_to_bunkerweb", lambda path, endpoint, *a, **k: pushed.append((path, endpoint)))
    drive.job.restore_cache = lambda **k: True
    for name in ("config", "custom_configs", "cache"):
        (drive.sandbox.FAILOVER_PATH / name).mkdir(parents=True, exist_ok=True)

    def refuse_next_reload():
        # A change to publish, whose reload fails; the signal lands while it is being rendered.
        drive.sched.reload_answer = (False, {"bw1": {"status": "error", "msg": "config check failed"}})
        drive.db.metadata["custom_configs_changed"] = True
        render = main.generate_configs

        def render_with_reload(logger=None):
            monkeypatch.setattr(main, "generate_configs", render)
            reload_env.put("new", "# new\n")
            reload_env.hup()
            return render(logger)

        monkeypatch.setattr(main, "generate_configs", render_with_reload)

    reload_env.run({2: refuse_next_reload}, ticks=3)
    failover = [endpoint for path, endpoint in pushed if path.parent == drive.sandbox.FAILOVER_PATH]
    assert failover[:3] == ["/confs", "/cache", "/custom_configs"]
