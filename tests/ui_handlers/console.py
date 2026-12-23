#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Browser console capture for the ui runner.

Kept free of selenium imports so the allow-list matching and the verdict are unit-testable without a browser.

Firefox has no ``get_log("browser")`` (that is chromedriver's). The runner enables WebDriver BiDi and subscribes to
``log.entryAdded`` through ``driver.script``: unlike a ``window.onerror`` / ``console.error`` hook injected after the page
loaded, it sees errors raised while the page loads, survives navigations and covers every tab. Only ``error`` entries
(``console.error`` and uncaught exceptions) can fail a spec; warnings are not collected as failures.
"""

from dataclasses import dataclass
from json import dumps
from logging import Logger
from os import getenv
from pathlib import Path
from re import compile as re_compile, error as RegexError
from threading import Lock
from typing import Any, List, Optional

from yaml import safe_load

# fail: an error outside the allow-list fails the spec; log: report only; off: no BiDi session at all
MODE_ENV = "TESTS_UI_CONSOLE"
MODES = ("fail", "log", "off")
DEFAULT_MODE = "log"
# Optional JSON-lines file every console error is appended to (spec, step, page, text, allowed), to build the allow-list
REPORT_ENV = "TESTS_UI_CONSOLE_REPORT"
ALLOWLIST_PATH = Path(__file__).with_name("console_allowlist.yml")


class ConsoleErrorsFound(AssertionError):
    pass


@dataclass(frozen=True)
class ConsoleEvent:
    level: str
    text: str
    source: str  # "console" (console.* call) or "jserror" (uncaught exception)


@dataclass(frozen=True)
class AllowEntry:
    pattern: Any
    page: Any
    reason: str


def console_mode() -> str:
    value = (getenv(MODE_ENV) or DEFAULT_MODE).strip().lower()
    if value not in MODES:
        raise ValueError(f"{MODE_ENV}={value!r} is not one of {', '.join(MODES)}")
    return value


def _compile(value: Any, what: str, index: int):
    try:
        return re_compile(value)
    except (RegexError, TypeError) as e:
        raise ValueError(f"allow-list entry {index}: bad {what} regex {value!r}: {e}") from e


def load_allowlist(path: Path = ALLOWLIST_PATH) -> List[AllowEntry]:
    data = safe_load(Path(path).read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping with an 'allow' list")
    entries = data.get("allow") or []
    if not isinstance(entries, list):
        raise ValueError(f"{path}: 'allow' must be a list")

    allow = []
    for index, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise ValueError(f"allow-list entry {index}: expected a mapping")
        unknown = set(entry) - {"pattern", "page", "reason"}
        if unknown:
            raise ValueError(f"allow-list entry {index}: unknown key(s) {sorted(unknown)}")
        if not entry.get("pattern"):
            raise ValueError(f"allow-list entry {index}: 'pattern' is required")
        if not entry.get("reason"):
            raise ValueError(f"allow-list entry {index}: 'reason' is required, say why the error is expected")
        page = entry.get("page")
        allow.append(AllowEntry(_compile(entry["pattern"], "pattern", index), _compile(page, "page", index) if page else None, entry["reason"]))
    return allow


def is_allowed(allowlist: List[AllowEntry], text: str, page: str) -> bool:
    return any(e.pattern.search(text) and (e.page is None or e.page.search(page)) for e in allowlist)


class RawLogEntry:
    """`log.entryAdded` handed over as the browser sent it.

    Selenium 4.37 reads `stackTrace` unconditionally (common/bidi/log.py) although it is optional: its callback thread
    died with KeyError and the entry, possibly an uncaught error, never reached the collector.
    """

    event_class = "log.entryAdded"

    @staticmethod
    def from_json(params: dict) -> dict:
        return params


class ConsoleCollector:
    """Receives BiDi log entries on selenium's listener thread; the runner drains them from its own."""

    def __init__(self):
        self._lock = Lock()
        self._events: List[ConsoleEvent] = []

    def record(self, level: Optional[str], text: Optional[str], source: str) -> None:
        with self._lock:
            self._events.append(ConsoleEvent((level or "").lower(), text or "", source))

    def attach(self, driver: Any) -> None:
        # Not the public add_*_handler helpers: both parse with selenium's own entry classes, see RawLogEntry
        driver.script._subscribe_to_log_entries()
        driver.script.conn.add_callback(RawLogEntry, self._on_entry)

    def _on_entry(self, entry: dict) -> None:
        self.record(entry.get("level"), entry.get("text"), "console" if entry.get("type") == "console" else "jserror")

    def drain(self) -> List[ConsoleEvent]:
        with self._lock:
            events, self._events = self._events, []
        return events


def check_console(LOGGER: Logger, collector: ConsoleCollector, allowlist: List[AllowEntry], mode: str, spec: str, step: str, page: str) -> List[ConsoleEvent]:
    """Drain the collector and judge what the step produced. Returns the unexpected errors; raises in fail mode."""
    events = collector.drain()
    if mode == "off":
        return []

    unexpected = []
    report = getenv(REPORT_ENV)
    for event in events:
        if event.level != "error":
            continue
        allowed = is_allowed(allowlist, event.text, page)
        if report:
            row = {"spec": spec, "step": step, "page": page, "level": event.level, "source": event.source, "text": event.text, "allowed": allowed}
            with open(report, "a", encoding="utf-8") as f:
                f.write(dumps(row, ensure_ascii=False) + "\n")
        if allowed:
            LOGGER.debug(f"🦊 Console error allowed on {page}: {event.text}")
        else:
            unexpected.append(event)
            LOGGER.warning(f"🦊 CONSOLE ERROR spec={spec} step={step} page={page} source={event.source}: {event.text}")

    if unexpected and mode == "fail":
        lines = "\n".join(f"  - [{e.source}] {e.text}" for e in unexpected)
        raise ConsoleErrorsFound(f"{len(unexpected)} browser console error(s) not in the allow-list ({spec}, step {step}, page {page}):\n{lines}")
    return unexpected
