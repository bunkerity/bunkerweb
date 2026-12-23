#!/usr/bin/python3
# -*- coding: utf-8 -*-

from datetime import datetime, timezone
from logging import Logger
from re import compile as re_compile
from time import sleep, time
from typing import Any, List, Optional

from utils import get_logs, run_command

# Rules that only report the verdict of the others (inbound/outbound anomaly threshold, blocking evaluation).
# Whatever blocks a request logs one of them next to the rule that raised the score, so a tracked false
# positive lists the rule that raised the score, not these.
VERDICT_RULE_IDS = {"949110", "949111", "959100", "980130"}

ID_RX = re_compile(r'\[id "(\d+)"\]')
MSG_RX = re_compile(r'\[msg "([^"]*)"\]')
URI_RX = re_compile(r'\[uri "([^"]*)"\]')
SCORE_RX = re_compile(r"Total Score: (\d+)")
# `docker logs --timestamps` prefixes every line with an RFC 3339 instant, nanoseconds included
STAMP_RX = re_compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?Z\s")
# `bwcli bans` colours its output and lists each ban as `🔒 <address> [<service>]`
ANSI_RX = re_compile(r"\x1b\[[0-9;]*m")
BAN_RX = re_compile(r"(?m)^\s*\S+\s+((?:\d{1,3}\.){3}\d{1,3}|[0-9a-fA-F:]*:[0-9a-fA-F:]+)\s+\[")
# The nginx error log line of a match. ModSecurity also prints each match bare on stdout; counting those
# too would double every match
NGINX_LINE_RX = re_compile(r"\[(?:warn|error|crit|alert|emerg)\] \d+#\d+: .*ModSecurity: ")
# A line reaches `docker logs` about a second after the request that wrote it, so a check reads late
SETTLE_SECONDS = 3.0
POLL_SECONDS = 20.0


def _line_time(line: str) -> Optional[datetime]:
    match = STAMP_RX.match(line)
    if not match:
        return None
    return datetime.fromisoformat(f"{match[1]}.{(match[2] or '0')[:6].ljust(6, '0')}+00:00")


def _matches(LOGGER: Logger, integration: str, start: datetime, host: str) -> List[str]:
    """The ModSecurity lines of `host` written since `start`, one per matched rule or verdict."""
    lines = []
    # The container clock and the runner's are one clock; `since` has a one second grain, so the exact
    # filter is the line's own instant below
    for line in get_logs(LOGGER, integration, start):  # type: ignore[arg-type]
        if not NGINX_LINE_RX.search(line):
            continue
        # nginx cuts an error line at 2048 bytes, which can drop the `hostname` and `server` fields of a long
        # match. A line that names no host at all is kept: nothing else but the service under test gets traffic
        if host not in line and ("server: " in line or '[hostname "' in line):
            continue
        instant = _line_time(line)
        if instant is not None and instant < start:
            continue
        lines.append(line)
    return lines


def _missing(lines: List[str], expect: List[str]) -> List[str]:
    """The ids of `expect` that no line names."""
    seen = {rule_id for line in lines for rule_id in ID_RX.findall(line)}
    return [rule_id for rule_id in expect if rule_id not in seen]


def _unban(LOGGER: Logger, integration: str) -> None:
    status, output = run_command(LOGGER, integration, "bwcli bans")  # type: ignore[arg-type]
    LOGGER.debug(f"🦊 bwcli bans: {output}")
    if status != 0:
        LOGGER.error(f"🦊 bwcli bans failed with exit code {status}: {output}")
        exit(1)

    addresses = sorted(set(BAN_RX.findall(ANSI_RX.sub("", output))))
    for address in addresses:
        status, output = run_command(LOGGER, integration, f"bwcli unban {address}")  # type: ignore[arg-type]
        if status != 0:
            LOGGER.error(f"🦊 bwcli unban {address} failed with exit code {status}: {output}")
            exit(1)
        LOGGER.info(f"🦊 Lifted the ban of {address} ✅")
    if not addresses:
        LOGGER.info("🦊 No ban to lift ✅")


def _send(LOGGER: Logger, integration: str, ctx, host: str, probes: List[Any]) -> None:
    from requests import request  # imported here: only the probe requests need it
    from urllib3 import disable_warnings

    disable_warnings()
    for probe in probes:
        start = datetime.now(timezone.utc)
        sleep(1.1)  # the log line grain is one second
        kwargs: dict = {}
        if probe.form is not None:
            kwargs["data"] = probe.form
        elif probe.json_body is not None:
            kwargs["json"] = probe.json_body
        elif probe.multipart is not None:
            kwargs["files"] = {name: (None, value) for name, value in probe.multipart.items()}
        if probe.headers:
            kwargs["headers"] = probe.headers
        url = f"{ctx.base_url}{probe.path}"
        response = request(probe.method, url, verify=False, allow_redirects=False, timeout=30, **kwargs)
        LOGGER.info(
            f"🦊 {probe.method} {probe.path} ({'form' if probe.form is not None else 'json' if probe.json_body is not None else 'multipart' if probe.multipart is not None else 'no body'}) answered {response.status_code}"
        )
        sleep(SETTLE_SECONDS)
        lines = _matches(LOGGER, integration, start, host)
        if probe.outcome == "blocked":
            deadline = time() + POLL_SECONDS
            while (response.status_code == 403 and _missing(lines, probe.expect)) and time() < deadline:
                sleep(2)
                lines = _matches(LOGGER, integration, start, host)
            missing = _missing(lines, probe.expect)
            if response.status_code != 403 or missing:
                LOGGER.error(
                    f"🦊 {probe.method} {probe.path}: expected 403 with rule(s) {probe.expect}, got {response.status_code}, missing {missing}, logged {sorted({i for line in lines for i in ID_RX.findall(line)})}"
                )
                exit(1)
            LOGGER.info(f"🦊 {probe.method} {probe.path} blocked by {sorted({i for line in lines for i in ID_RX.findall(line)})}, as expected ✅")
            _unban(LOGGER, integration)
        else:
            if response.status_code == 403 or lines:
                LOGGER.error(
                    f"🦊 {probe.method} {probe.path}: expected to pass, got {response.status_code} with {len(lines)} ModSecurity match(es): {lines[:2]}"
                )
                if response.status_code == 403:
                    _unban(LOGGER, integration)
                exit(1)
            LOGGER.info(f"🦊 {probe.method} {probe.path} passed ModSecurity ({response.status_code}), as expected ✅")


def handle_modsec(LOGGER: Logger, integration: str, ctx, step_data: Any) -> None:
    if step_data.send:
        _send(LOGGER, integration, ctx, step_data.host, step_data.send)
        return

    if step_data.mark:
        ctx.saved_data[step_data.mark] = datetime.now(timezone.utc)
        LOGGER.info(f"🦊 Marked {step_data.mark} at {ctx.saved_data[step_data.mark].isoformat()} ✅")
        return

    if step_data.unban:
        _unban(LOGGER, integration)
        return

    start = ctx.saved_data[step_data.since]
    sleep(SETTLE_SECONDS)
    lines = _matches(LOGGER, integration, start, step_data.host)
    if step_data.min_matches:
        deadline = time() + POLL_SECONDS
        while (len(lines) < step_data.min_matches or _missing(lines, step_data.expect)) and time() < deadline:
            sleep(2)
            lines = _matches(LOGGER, integration, start, step_data.host)

    seen: dict[str, str] = {}
    for line in lines:
        rule_ids = ID_RX.findall(line)
        score = SCORE_RX.search(line)
        LOGGER.info(
            f"🦊 ModSecurity match for {step_data.host}: rules={rule_ids} score={score[1] if score else '-'} "
            f"uri={(URI_RX.search(line) or [None, '-'])[1]} msg={(MSG_RX.search(line) or [None, '-'])[1]!r}"
        )
        LOGGER.info(f"🦊 raw: {line.strip()}")
        for rule_id in rule_ids:
            seen.setdefault(rule_id, line)

    if step_data.min_matches:
        if len(lines) < step_data.min_matches:
            LOGGER.error(f"🦊 Expected at least {step_data.min_matches} ModSecurity match(es) for {step_data.host} since {step_data.since}, got {len(lines)}")
            ctx.driver.save_screenshot("error.png")
            exit(1)
        missing = _missing(lines, step_data.expect)
        if missing:
            LOGGER.error(f"🦊 Expected rule(s) {missing} among the ModSecurity matches for {step_data.host} since {step_data.since}")
            ctx.driver.save_screenshot("error.png")
            exit(1)
        LOGGER.info(f"🦊 {len(lines)} ModSecurity match(es) logged for {step_data.host}, as expected ✅")
        return

    unexpected = sorted(rule_id for rule_id in seen if rule_id not in step_data.known and rule_id not in VERDICT_RULE_IDS)
    unnamed = [line for line in lines if not ID_RX.search(line)]
    if unexpected or unnamed:
        LOGGER.error(
            f"🦊 Unexpected ModSecurity rule(s) {unexpected} ({len(unnamed)} match(es) without a rule id) for {step_data.host} since {step_data.since}"
        )
        ctx.driver.save_screenshot("error.png")
        exit(1)

    tracked = sorted(rule_id for rule_id in step_data.known if rule_id in seen)
    if tracked:
        LOGGER.warning(f"🦊 Known false positive(s) {tracked} fired for {step_data.host} (tracked in the spec)")
    for rule_id in step_data.known:
        if rule_id not in seen:
            LOGGER.info(f"🦊 Known false positive {rule_id} did not fire; remove it from the spec if it is fixed")
    LOGGER.info(f"🦊 No unexpected ModSecurity match for {step_data.host} since {step_data.since} ✅")
