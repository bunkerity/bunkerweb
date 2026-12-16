"""Console capture of the ui runner: mode switch, allow-list matching, collector and the fail/log verdict."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "tests" / "ui_handlers" / "console.py"


def _load():
    spec = importlib.util.spec_from_file_location("ui_console_under_test", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


console = _load()


class _Msg:
    def __init__(self, level, text):
        self.level = level
        self.text = text


class _FakeScript:
    def __init__(self):
        self.console_handlers = []
        self.error_handlers = []

    def add_console_message_handler(self, handler):
        self.console_handlers.append(handler)

    def add_javascript_error_handler(self, handler):
        self.error_handlers.append(handler)


class _FakeDriver:
    def __init__(self):
        self.script = _FakeScript()


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(("info", msg))

    def warning(self, msg, *a, **k):
        self.lines.append(("warning", msg))

    def error(self, msg, *a, **k):
        self.lines.append(("error", msg))

    def debug(self, msg, *a, **k):
        self.lines.append(("debug", msg))


# --- mode switch ---------------------------------------------------------------------------------


def test_mode_defaults_when_unset(monkeypatch):
    monkeypatch.delenv(console.MODE_ENV, raising=False)
    assert console.console_mode() == console.DEFAULT_MODE


@pytest.mark.parametrize("value", ["fail", "log", "off", " FAIL ", "Log"])
def test_mode_reads_the_environment(monkeypatch, value):
    monkeypatch.setenv(console.MODE_ENV, value)
    assert console.console_mode() == value.strip().lower()


def test_mode_rejects_a_typo(monkeypatch):
    monkeypatch.setenv(console.MODE_ENV, "strict")
    with pytest.raises(ValueError, match=console.MODE_ENV):
        console.console_mode()


def test_empty_mode_is_the_default(monkeypatch):
    monkeypatch.setenv(console.MODE_ENV, "")
    assert console.console_mode() == console.DEFAULT_MODE


# --- allow-list ----------------------------------------------------------------------------------


def _write(tmp_path, text):
    path = tmp_path / "allow.yml"
    path.write_text(text)
    return path


def test_allowlist_loads_entries(tmp_path):
    allow = console.load_allowlist(
        _write(tmp_path, "allow:\n  - pattern: 'foo.*bar'\n    reason: why\n  - pattern: baz\n    page: '/jobs$'\n    reason: only jobs\n")
    )
    assert len(allow) == 2


@pytest.mark.parametrize("text", ["", "allow: []\n", "allow:\n"])
def test_allowlist_may_be_empty(tmp_path, text):
    assert console.load_allowlist(_write(tmp_path, text)) == []


@pytest.mark.parametrize(
    "text",
    [
        "allow:\n  - pattern: foo\n",  # no reason
        "allow:\n  - reason: x\n",  # no pattern
        "allow:\n  - pattern: '('\n    reason: x\n",  # bad regex
        "allow:\n  - pattern: foo\n    reason: x\n    page: '('\n",  # bad page regex
        "allow:\n  - pattern: foo\n    reason: x\n    typo: 1\n",  # unknown key
        "allow: nope\n",
        "- pattern: foo\n",
    ],
)
def test_allowlist_rejects_malformed_files(tmp_path, text):
    with pytest.raises(ValueError):
        console.load_allowlist(_write(tmp_path, text))


def test_shipped_allowlist_is_valid():
    assert isinstance(console.load_allowlist(), list)


def test_is_allowed_matches_by_search_not_fullmatch(tmp_path):
    allow = console.load_allowlist(_write(tmp_path, "allow:\n  - pattern: 'ACE .* deprecated'\n    reason: r\n"))
    assert console.is_allowed(allow, "Warn: ACE worker is deprecated since 1.2", "https://x/jobs")
    assert not console.is_allowed(allow, "something else", "https://x/jobs")


def test_is_allowed_honours_the_page_restriction(tmp_path):
    allow = console.load_allowlist(_write(tmp_path, "allow:\n  - pattern: boom\n    page: '/jobs(\\?|$)'\n    reason: r\n"))
    assert console.is_allowed(allow, "boom", "https://x/jobs")
    assert console.is_allowed(allow, "boom", "https://x/jobs?search=1")
    assert not console.is_allowed(allow, "boom", "https://x/services")


# --- collector -----------------------------------------------------------------------------------


def test_collector_attaches_both_bidi_handlers_and_records():
    driver = _FakeDriver()
    collector = console.ConsoleCollector()
    collector.attach(driver)
    assert len(driver.script.console_handlers) == 1 and len(driver.script.error_handlers) == 1

    driver.script.console_handlers[0](_Msg("error", "from console"))
    driver.script.error_handlers[0](_Msg("error", "Error: uncaught"))
    driver.script.console_handlers[0](_Msg("info", "plain log"))

    events = collector.drain()
    assert [(e.source, e.level, e.text) for e in events] == [
        ("console", "error", "from console"),
        ("jserror", "error", "Error: uncaught"),
        ("console", "info", "plain log"),
    ]
    assert collector.drain() == []


def test_collector_tolerates_a_missing_text():
    collector = console.ConsoleCollector()
    collector.record("error", None, "console")
    assert collector.drain()[0].text == ""


# --- verdict -------------------------------------------------------------------------------------


def _events(*pairs):
    c = console.ConsoleCollector()
    for level, text in pairs:
        c.record(level, text, "console")
    return c


def test_only_errors_can_fail(tmp_path):
    c = _events(("warn", "DataTables warning"), ("info", "hello"), ("debug", "x"))
    assert console.check_console(_Log(), c, [], "fail", "spec", "step", "https://x/") == []


def test_fail_mode_raises_on_an_unallowed_error():
    c = _events(("error", "Uncaught TypeError: x is undefined"))
    with pytest.raises(console.ConsoleErrorsFound) as exc:
        console.check_console(_Log(), c, [], "fail", "jobs/jobs", "open_jobs", "https://x/jobs")
    text = str(exc.value)
    assert "jobs/jobs" in text and "open_jobs" in text and "https://x/jobs" in text and "x is undefined" in text


def test_fail_mode_lets_an_allowed_error_through(tmp_path):
    allow = console.load_allowlist(_write(tmp_path, "allow:\n  - pattern: 'ERR_CERT'\n    reason: self-signed\n"))
    c = _events(("error", "net::ERR_CERT_AUTHORITY_INVALID"))
    assert console.check_console(_Log(), c, allow, "fail", "s", "st", "https://x/") == []


def test_log_mode_reports_but_never_raises():
    log = _Log()
    c = _events(("error", "boom"))
    found = console.check_console(log, c, [], "log", "s", "st", "https://x/")
    assert [e.text for e in found] == ["boom"]
    assert any("boom" in msg for _, msg in log.lines)


def test_off_mode_collects_nothing_and_never_raises():
    c = _events(("error", "boom"))
    assert console.check_console(_Log(), c, [], "off", "s", "st", "https://x/") == []


def test_check_drains_so_an_error_is_reported_once():
    c = _events(("error", "boom"))
    assert len(console.check_console(_Log(), c, [], "log", "s", "st", "https://x/")) == 1
    assert console.check_console(_Log(), c, [], "log", "s", "st2", "https://x/") == []


def test_report_file_gets_one_json_line_per_error(tmp_path, monkeypatch):
    report = tmp_path / "console.jsonl"
    monkeypatch.setenv(console.REPORT_ENV, str(report))
    allow = console.load_allowlist(_write(tmp_path, "allow:\n  - pattern: known\n    reason: r\n"))
    c = _events(("error", "known thing"), ("error", "new thing"), ("warn", "ignored"))
    console.check_console(_Log(), c, allow, "log", "jobs/jobs", "step1", "https://x/jobs")
    rows = [json.loads(line) for line in report.read_text().splitlines()]
    assert [(r["text"], r["allowed"]) for r in rows] == [("known thing", True), ("new thing", False)]
    assert rows[0]["spec"] == "jobs/jobs" and rows[0]["step"] == "step1" and rows[0]["page"] == "https://x/jobs"
