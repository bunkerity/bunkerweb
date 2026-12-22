"""Exercise the CLI and the real gettext converter on tiny copies of all UI locales."""

import difflib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from gettext import GNUTranslations
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS = Path("misc/dev/i18n")
LOCALES = Path("src/ui/app/static/locales")
TRANSLATIONS = Path("src/ui/translations")
PIN = Path("tests/unit/ui/test_i18n_catalogs.py")
LOCK = Path(".cache/locale-keys.lock")
ASSERTION = '    assert len(_catalog("en")) == len(english) - len(pairs) == 2'


@pytest.fixture
def root(tmp_path):
    repo = tmp_path / "copy"
    for path in (TOOLS / "json_to_po.py", Path("src/ui/app/lang_config.py"), PIN):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / path, repo / path)
    test = (repo / PIN).read_text()
    (repo / PIN).write_text(re.sub(r"len\(pairs\) == \d+", "len(pairs) == 2", test))
    (repo / LOCALES).mkdir(parents=True)
    for path in (REPO / LOCALES).glob("*.json"):
        data = {"page": {"title": "Title"}, "other": "Other"}
        if path.stem == "fr":
            data = {"other": "Autre", "page": {"title": "Titre"}}
        (repo / LOCALES / path.name).write_text(json.dumps(data, indent=2) + "\n")
    return repo


def command(root, keys, *args):
    source = root.parent / f"{next(iter(keys))}.json"
    source.write_text(json.dumps(keys))
    return [sys.executable, str(REPO / TOOLS / "add_locale_keys.py"), str(source), "--root", str(root), *args]


def run(root, keys, *args):
    return subprocess.run(command(root, keys, *args), capture_output=True, text=True, timeout=30)


def snapshot(root):
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file() and path != root / LOCK}


def test_add_and_skip_preserve_every_existing_line(root):
    before = snapshot(root)
    keys = {"page.title": "Title", "page.notice": "Café {{name}}", "new.card.label": "Label"}
    preview = run(root, keys, "--dry-run")
    assert preview.returncode == 0, preview.stderr
    assert "2 -> 4" in preview.stdout and not (root / LOCK).exists()
    assert snapshot(root) == before

    result = run(root, keys)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["skipped page.title", "added page.notice", "added new.card.label", "pin 2 -> 4"]
    paths = list((root / LOCALES).glob("*.json"))
    assert len(paths) == 19
    for path in paths:
        content = path.read_bytes()
        data = json.loads(content)
        assert data["page"]["notice"] == "Café {{name}}" and data["new"]["card"]["label"] == "Label"
        assert data["page"]["title"] == ("Titre" if path.stem == "fr" else "Title")
        assert b"Caf\xc3\xa9" in content and content.endswith(b"}\n")
        diff = list(difflib.unified_diff(before[path].decode().splitlines(True), content.decode().splitlines(True)))
        assert diff and not any(line.startswith("-") for line in diff[2:]), "".join(diff)

    catalogs = list((root / TRANSLATIONS).glob("*/LC_MESSAGES/messages.po"))
    assert len(catalogs) == len(paths)
    for po in catalogs:
        assert po.read_bytes().endswith(b"\n\n")
        with po.with_suffix(".mo").open("rb") as handle:
            assert GNUTranslations(handle).gettext("page.notice") == "Café %(name)s"
    assert "len(pairs) == 4\n" in (root / PIN).read_text()
    after = snapshot(root)
    again = run(root, keys)
    assert again.returncode == 0 and again.stdout.count("skipped ") == 3 and "4 -> 4" in again.stdout
    assert snapshot(root) == after


def test_conflicts_refuse_whole_batch(root):
    before = snapshot(root)
    result = run(root, {"new.key": "New", "page.title": "Changed", "other": "Changed too"})
    assert result.returncode == 2 and "page.title" in result.stderr and "other" in result.stderr
    assert snapshot(root) == before


@pytest.mark.parametrize(
    "keys", [{"page.title.child": "Bad"}, {"x.y": ""}, {"x.y": "Item(s)"}, {"x.y": "{{n, plural, other {items}}}"}, {"other_plural": "Others"}]
)
def test_invalid_input_writes_nothing(root, keys):
    before = snapshot(root)
    result = run(root, keys)
    assert result.returncode == 2 and next(iter(keys)) in result.stderr
    assert snapshot(root) == before


@pytest.mark.parametrize("replacement", [ASSERTION + " + 0", ASSERTION + " == 2", ASSERTION + "\n" + ASSERTION, '    """\n' + ASSERTION + '\n    """'])
def test_ambiguous_pin_stops_before_writing(root, replacement):
    test = (root / PIN).read_text()
    assert test.count(ASSERTION) == 1
    (root / PIN).write_text(test.replace(ASSERTION, replacement))
    before = snapshot(root)
    result = run(root, {"new.key": "New"})
    assert result.returncode == 1 and "pin" in result.stderr
    assert snapshot(root) == before


def test_late_rename_failure_rolls_back_json_and_both_catalogs(root, monkeypatch):
    assert run(root, {"first.key": "First"}).returncode == 0
    before = snapshot(root)
    monkeypatch.syspath_prepend(str(REPO / TOOLS))
    import add_locale_keys

    replace = os.replace
    published = set()

    def fail_pin(source, target):
        if Path(target) == root / PIN:
            raise OSError("pin rename failed")
        published.add(Path(target).suffix)
        replace(source, target)

    monkeypatch.setattr(os, "replace", fail_pin)
    monkeypatch.setattr(sys, "argv", command(root, {"second.key": "Second"})[1:])
    assert add_locale_keys.main() == 1
    assert published == {".json", ".po", ".mo"}
    assert snapshot(root) == before


def test_lock_timeout(root, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(REPO / TOOLS))
    import add_locale_keys

    (root / LOCK).parent.mkdir()
    with (root / LOCK).open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        monkeypatch.setattr(add_locale_keys, "LOCK_TIMEOUT", 0)
        monkeypatch.setattr(sys, "argv", command(root, {"new.key": "New"})[1:])
        assert add_locale_keys.main() == 3
        assert "locale-keys.lock" in capsys.readouterr().err


def test_concurrent_processes_both_land(root):
    (root / LOCK).parent.mkdir()
    with (root / LOCK).open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        processes = [
            subprocess.Popen(command(root, {f"page.{key}": key}), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for key in ("first", "second")
        ]
        for process in processes:
            with pytest.raises(subprocess.TimeoutExpired):
                process.wait(timeout=0.25)
    for process in processes:
        output, error = process.communicate(timeout=30)
        assert process.returncode == 0, (output, error)
    for path in (root / LOCALES).glob("*.json"):
        page = json.loads(path.read_bytes())["page"]
        assert page["first"] == "first" and page["second"] == "second"
    assert "len(pairs) == 4\n" in (root / PIN).read_text()
    for path in (root / TRANSLATIONS).glob("*/LC_MESSAGES/messages.mo"):
        with path.open("rb") as handle:
            messages = GNUTranslations(handle)
        assert messages.gettext("page.first") == "first" and messages.gettext("page.second") == "second"


def test_remove_previews_then_prunes_empty_parents_and_rebuilds_catalogs(root):
    before = snapshot(root)
    keys = {"page.title": "Title"}
    preview = run(root, keys, "--remove", "--dry-run")
    assert preview.returncode == 0, preview.stderr
    assert preview.stdout.splitlines() == ["would remove page.title", "pin 2 -> 1"]
    assert snapshot(root) == before

    result = run(root, keys, "--remove")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["removed page.title", "pin 2 -> 1"]
    assert "len(pairs) == 1\n" in (root / PIN).read_text()
    for path in (root / LOCALES).glob("*.json"):
        assert json.loads(path.read_bytes()) == {"other": "Autre" if path.stem == "fr" else "Other"}
    catalogs = list((root / TRANSLATIONS).glob("*/LC_MESSAGES/messages.mo"))
    assert len(catalogs) == 19
    for path in catalogs:
        with path.open("rb") as handle:
            assert GNUTranslations(handle).gettext("page.title") == "page.title"
