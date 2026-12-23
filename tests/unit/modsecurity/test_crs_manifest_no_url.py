"""Run the CRS downloader against real files and cache helpers, with fake downloads and DB rows."""

from io import BytesIO
from json import dumps, loads
from tarfile import open as tar_open
from time import time
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

import jobs
from crs_plugins_job_source import JOB_PATH, load_job_helpers

CUSTOM_URL = "https://plugins.invalid/custom.zip"
EXPECTED = {"www.example.com": ["custom-1", "sample-1"]}
# What the job used to store for the same configuration: the download URLs next to the ids.
STORED_WITH_URLS = dumps(
    {"www.example.com": ["custom-1", CUSTOM_URL, "https://github.com/example/sample/archive/refs/tags/v1.tar.gz", "sample-1"]}, indent=2
).encode()


def _config(name):
    return f"# Plugin name: {name}\n# Plugin version: 1\n"


def _archive(name, extra):
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr(f"p/{name}-config.conf", _config(name))
        for filename, data in extra.items():
            archive.writestr(f"p/{filename}", data)
    return content.getvalue()


@pytest.fixture
def job(tmp_path, monkeypatch):
    """Returns a runner: successive runs see the same cache and separate job environments."""
    monkeypatch.setattr(jobs, "CACHE_PATH", tmp_path)
    cache = jobs.Job.__new__(jobs.Job)
    cache.job_path = tmp_path / "modsecurity"
    cache.job_name = JOB_PATH.stem
    cache.logger = Mock()
    db = Mock()
    cache.db = db
    plugins_dir = cache.job_path / "crs" / "plugins"
    rows = {}
    seen = SimpleNamespace(rows=rows, plugins_dir=plugins_dir, archive_name=f"folder:{plugins_dir}.tgz")

    def get_row(_job, name, **_kwargs):
        if name == "plugin_registry.json":
            registry = {"sample": {"repository": "https://github.com/example/sample", "status": "tested"}}
            return {"last_update": time(), "data": dumps(registry)}
        return rows.get(name)

    def save(_service, name, data, **_kwargs):
        rows[name] = data
        return ""

    def save_pair(entries):
        rows.update({entry["file_name"]: entry["data"] for entry in entries})
        return ""

    db.get_job_cache_file.side_effect = get_row
    db.upsert_job_cache.side_effect = save
    db.upsert_job_caches.side_effect = save_pair

    def run(stored=None, *, extra=None, failed=False, restore_ok=True, db_error=False, registry_down=False, unreadable=None, **env):
        seen.flagged, seen.downloads, seen.logger = [], [], Mock(name="logger")
        db.checked_changes.side_effect = lambda *a, **k: seen.flagged.append((a, k))
        cache.restore_ok = restore_ok
        if db_error:
            db.upsert_job_caches.side_effect = lambda entries: "write failed"
            db.upsert_job_cache.side_effect = lambda *a, **k: "write failed"
        if registry_down:
            db.get_job_cache_file.side_effect = lambda _job, name, **k: rows.get(name)
        if stored is not None:
            cache.cache_file("crs-plugins.json", stored)
            for plugin_id in ("custom-1", "sample-1"):
                (plugins_dir / plugin_id).mkdir(parents=True)
                name = plugin_id[:-2]
                (plugins_dir / plugin_id / f"{name}-config.conf").write_text(_config(name))
            cache.cache_dir(plugins_dir)
            seen.previous_archive = rows[seen.archive_name]
        if unreadable:
            # The manifest read fails: no local copy to answer for the database.
            (cache.job_path / "crs-plugins.json").unlink()

            def broken(_job, name, *, with_data=True, **_kwargs):
                if name != "crs-plugins.json":
                    return get_row(_job, name)
                if unreadable == "database-error":
                    raise OSError("database is gone")
                # A row whose chunks cannot be reassembled: no data, but the row is there.
                return None if with_data else {"checksum": "x"}

            db.get_job_cache_file.side_effect = broken

        def get(url, **_kwargs):
            seen.downloads.append(url)
            content = _archive("custom" if url == CUSTOM_URL else "sample", extra or {})
            return SimpleNamespace(
                status_code=404 if registry_down or (failed and url == CUSTOM_URL) else 200,
                headers={},
                raise_for_status=lambda: None,
                json=lambda: [{"prerelease": False, "tag_name": "v1"}],
                iter_content=lambda chunk_size: [content],
            )

        settings = {"SERVER_NAME": "www.example.com", "MULTISITE": "no", "MODSECURITY_CRS_PLUGINS": f"sample {CUSTOM_URL}", **env}
        ns = load_job_helpers()
        ns.update(
            Job=lambda *_args: cache,
            LOGGER=seen.logger,
            getenv=settings.get,
            get=get,
            head=Mock(side_effect=AssertionError("unexpected HEAD")),
            Magic=Mock(return_value=Mock(from_buffer=Mock(return_value="application/zip"))),
            run=Mock(),
            PATCH_SCRIPT=JOB_PATH.parent.parent / "misc" / "patch.sh",
            CRS_PLUGINS_DIR=plugins_dir,
            NEW_PLUGINS_DIR=tmp_path / "staging",
            TMP_DIR=tmp_path / "downloads",
        )
        source = JOB_PATH.read_text()
        with pytest.raises(SystemExit) as exit_info:
            exec(compile(source[source.index("\ntry:\n") :], str(JOB_PATH), "exec"), ns)  # noqa: S102
        seen.status = exit_info.value.code
        seen.manifest = rows.get("crs-plugins.json", b"")
        seen.installed = sorted(p.name for p in plugins_dir.iterdir()) if plugins_dir.is_dir() else []
        return seen

    return run


def test_the_manifest_holds_no_url(job):
    seen = job()
    assert seen.status == 1
    assert b"://" not in seen.manifest
    assert loads(seen.manifest) == EXPECTED


def test_a_stored_manifest_with_urls_is_replaced_without_a_re_render(job):
    seen = job(stored=STORED_WITH_URLS)
    assert seen.status == 0
    assert b"://" not in seen.manifest
    assert loads(seen.manifest) == EXPECTED
    assert seen.flagged == [], "the plugin ids did not change: no re-render and reload"
    assert seen.installed == ["custom-1", "sample-1"]
    assert seen.rows[seen.archive_name] == seen.previous_archive
    for plugin in ("custom", "sample"):
        config = seen.plugins_dir / f"{plugin}-1" / f"{plugin}-config.conf"
        assert config.read_text() == _config(plugin)
    # The release lookup and one archive per plugin, as on any other run.
    assert len(seen.downloads) == 3


@pytest.mark.parametrize(
    "env",
    [{"USE_MODSECURITY_CRS_PLUGINS": "no"}, {"MODSECURITY_CRS_PLUGINS": ""}, {"MODSECURITY_CRS_VERSION": "3"}, {"SERVER_NAME": ""}],
    ids=["disabled", "none-configured", "crs-3", "no-service"],
)
def test_empty_selection_removes_urls_ids_and_files_once(job, env):
    seen = job(stored=STORED_WITH_URLS, **env)
    assert b"://" not in seen.manifest
    assert not any(loads(seen.manifest).values())
    assert seen.downloads == []
    assert seen.installed == []
    assert seen.status == 1
    assert seen.flagged == [((["config"],), {"plugins_changes": ["modsecurity"], "value": True})]
    with tar_open(fileobj=BytesIO(seen.rows[seen.archive_name])) as archive:
        assert archive.getnames() == ["."]
    assert job(**env).status == 0
    assert seen.flagged == []


def test_unchanged_daily_run_does_not_reload(job):
    assert job().status == 1
    assert job().status == 0


def test_changed_files_with_the_same_id(job):
    settings = {"MODSECURITY_CRS_PLUGINS": CUSTOM_URL}
    assert job(**settings).status == 1
    seen = job(extra={"custom-before.conf": "old"}, **settings)
    assert seen.flagged and seen.status == 1
    seen = job(extra={"custom-before.conf": "new"}, **settings)
    assert seen.status == 1
    assert (seen.plugins_dir / "custom-1/custom-before.conf").read_text() == "new"
    assert job(extra={"custom-before.conf": "new"}, **settings).status == 0
    assert job(**settings).status == 1
    assert seen.flagged and not (seen.plugins_dir / "custom-1/custom-before.conf").exists()


@pytest.mark.parametrize("change", [{"a_MODSECURITY_CRS_PLUGINS": ""}, {"a_USE_MODSECURITY_CRS_PLUGINS": "no"}, {"a_MODSECURITY_CRS_VERSION": "3"}])
def test_one_service_leaves_the_other_alone(job, change):
    env = {"MULTISITE": "yes", "SERVER_NAME": "a b", "a_MODSECURITY_CRS_PLUGINS": CUSTOM_URL, "b_MODSECURITY_CRS_PLUGINS": "sample"}
    assert job(**env).status == 1
    seen = job(**{**env, **change})
    assert seen.status == 1
    assert not loads(seen.manifest).get("a")
    assert loads(seen.manifest)["b"] == ["sample-1"]
    assert seen.installed == ["sample-1"]
    assert CUSTOM_URL not in seen.downloads


@pytest.mark.parametrize("failure", [{"failed": True}, {"registry_down": True}, {"restore_ok": False}, {"MODSECURITY_CRS_PLUGINS": f"missing {CUSTOM_URL}"}])
def test_an_outage_never_publishes_a_partial_set(job, failure):
    seen = job(stored=STORED_WITH_URLS, **failure)
    assert seen.status == 2
    assert seen.installed == ["custom-1", "sample-1"]
    assert seen.rows[seen.archive_name] == seen.previous_archive
    assert seen.flagged == []
    if failure.get("restore_ok", True):
        assert loads(seen.manifest) == EXPECTED


INVALID = [b"{", b"\xff", b"", b"[]", b'{"www.example.com": "custom-1"}', b'{"www.example.com": [1]}']


@pytest.mark.parametrize("content", INVALID, ids=["not-json", "not-text", "empty", "list", "string-value", "number-entry"])
def test_an_invalid_manifest_is_replaced_by_a_successful_run(job, content):
    seen = job(stored=content)
    assert seen.status == 1
    assert loads(seen.manifest) == EXPECTED
    assert seen.installed == ["custom-1", "sample-1"]
    # The old mapping is unknown, so the render cannot be assumed up to date.
    assert seen.flagged == [((["config"],), {"plugins_changes": ["modsecurity"], "value": True})]
    assert seen.logger.warning.call_count == 1
    assert job().status == 0


@pytest.mark.parametrize("failure", [{"failed": True}, {"registry_down": True}, {"MODSECURITY_CRS_PLUGINS": f"missing {CUSTOM_URL}"}])
def test_an_invalid_manifest_does_not_let_a_failed_run_publish(job, failure):
    seen = job(stored=b"{", **failure)
    assert seen.status == 2
    assert seen.manifest == b"{"
    assert seen.installed == ["custom-1", "sample-1"]
    assert seen.rows[seen.archive_name] == seen.previous_archive
    assert seen.flagged == []


def test_an_invalid_manifest_and_an_emptied_selection(job):
    seen = job(stored=b"{", MODSECURITY_CRS_PLUGINS="")
    assert seen.status == 1
    assert loads(seen.manifest) == {}
    assert seen.installed == []
    assert seen.flagged
    assert job(MODSECURITY_CRS_PLUGINS="").status == 0


@pytest.mark.parametrize("unreadable", ["database-error", "row-without-data"])
@pytest.mark.parametrize("selection", [CUSTOM_URL, ""], ids=["selected", "emptied"])
def test_a_failed_manifest_read_changes_nothing(job, unreadable, selection):
    seen = job(stored=STORED_WITH_URLS, unreadable=unreadable, MODSECURITY_CRS_PLUGINS=selection)
    assert seen.status == 2
    assert seen.manifest == STORED_WITH_URLS
    assert seen.installed == ["custom-1", "sample-1"]
    assert seen.rows[seen.archive_name] == seen.previous_archive
    assert seen.downloads == []
    assert seen.flagged == []


def test_a_refused_manifest_path_changes_nothing(job):
    """get_cache answers None for a linked entry: the publication itself has to refuse it."""
    seen = job()
    previous = seen.rows.copy()
    manifest = seen.plugins_dir.parents[1] / "crs-plugins.json"
    target = manifest.with_name("elsewhere.json")
    manifest.rename(target)
    manifest.symlink_to(target)
    assert job(MODSECURITY_CRS_PLUGINS="").status == 2
    assert seen.rows == previous
    assert seen.installed == ["custom-1", "sample-1"]


def test_cache_write_failure_keeps_the_live_pair(job):
    seen = job()
    previous = seen.rows.copy()
    assert job(MODSECURITY_CRS_PLUGINS=CUSTOM_URL, db_error=True).status == 2
    assert seen.rows == previous
    assert seen.installed == ["custom-1", "sample-1"]
    assert (seen.plugins_dir.parents[1] / "crs-plugins.json").read_bytes() == previous["crs-plugins.json"]


def test_reusing_an_archive_does_not_inherit_other_plugins(job):
    env = {
        "MULTISITE": "yes",
        "SERVER_NAME": "a b c",
        "a_MODSECURITY_CRS_PLUGINS": f"sample {CUSTOM_URL}",
        "b_MODSECURITY_CRS_PLUGINS": "sample",
        "c_MODSECURITY_CRS_PLUGINS": CUSTOM_URL,
    }
    seen = job(**env)
    assert loads(seen.manifest) == {"a": ["custom-1", "sample-1"], "b": ["sample-1"], "c": ["custom-1"]}
    assert job(**{**env, "a_MODSECURITY_CRS_PLUGINS": ""}).status == 1
    assert seen.flagged
    assert seen.installed == ["custom-1", "sample-1"]


def test_content_change_without_an_id_or_filename_change(job):
    settings = {"MODSECURITY_CRS_PLUGINS": CUSTOM_URL}
    assert job(extra={"custom-before.conf": "old"}, **settings).status == 1
    seen = job(extra={"custom-before.conf": "new"}, **settings)
    assert (seen.plugins_dir / "custom-1/custom-before.conf").read_text() == "new"
    assert seen.status == 1
    assert not seen.flagged
