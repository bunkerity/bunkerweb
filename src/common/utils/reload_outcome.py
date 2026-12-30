#!/usr/bin/env python3
"""What a reload answer means for the UI's NGINX failover banner, and how that state is stored.

The banner is a per-host state: `bw_metadata.failover_message` holds `{host: refusal message}` and
`failover` is true while it is not empty. Every process that reloads instances (push-configs, the
worker's cache push, the API's reload routes, the certbot jobs) classifies the answers here and
hands them to `Database.record_reload_outcome`, which applies them under the metadata row lock.

Stored format, chosen so that parsing never guesses: each block is `"<host> - <first line>"` and
every further line of that message is prefixed with two spaces. A block starts exactly at a line
that is not indented. Text that does not parse cleanly in this format -- rows written by 1.6.x or by
the old push-configs, which joined multi-line NGINX output unindented -- is carried verbatim as one
opaque entry under `LEGACY_HOST` instead of being split into guessed hosts.
"""

from re import compile as re_compile
from typing import Any, Dict, Mapping, Optional

# The 503 answers of an instance that could not even start a reload because another swap holds it
# (api.lua): they say nothing about the configuration, so they must neither raise nor clear the banner.
BUSY_REPLIES = ("a configuration swap is still in progress", "cannot take the swap lock")
# The 503 answer of an instance whose preflight could not run inside its time budget (or could not be bounded: no
# `timeout` command) before nginx was signalled. It says nothing about the configuration either, but the operator has
# to be told that the reload was deferred and why: it is recorded for the banner as a warning, never as a refusal, and
# the next accepted reload of that host drops it.
NOT_ATTEMPTED_REPLY = "reload not attempted"
# Part of the 503 of an instance held by a publication (api.lua). The whole reply starts with BUSY_REPLIES[0], so a
# controller that predates it reads it as busy too.
PUSH_RUNNING_TEXT = "a configuration push is running"
# Pseudo-host of the opaque legacy entry. Parentheses can never appear in a hostname, so no real
# instance can collide with it; the banner reads "(earlier) - <the old text>".
LEGACY_HOST = "(earlier)"
# Pseudo-host of the retry state that has no single owner: the generation failed, instances were busy or silent,
# or none is listed. Same collision argument as LEGACY_HOST. Only the scheduler writes it, and a fleet round
# never prunes it: it ends when the scheduler writes `None` under it.
SCHEDULER_HOST = "(scheduler)"
# Pseudo-host of the closing line that counts the instances left out when even their names do not fit the column
# (`render_failover_message`). Never stored as an entry: `Database.record_reload_outcome` drops it before each fold.
OMITTED_HOST = "(omitted)"
PSEUDO_HOSTS = (LEGACY_HOST, SCHEDULER_HOST, OMITTED_HOST)

# Longest message the scheduler stores per entry: the column is a TEXT (64 KiB on MySQL) shared by every host.
RELOAD_MESSAGE_LIMIT = 8192
# Most bytes the rendered map may take: MySQL/MariaDB TEXT holds 65,535 bytes (not characters), with a margin.
FAILOVER_MESSAGE_LIMIT = 65000

_BLOCK = re_compile(r"(\S+) - (.*)")
_CONTINUATION = "  "


# api.lua's answer when nginx took the new configuration but its new workers did not publish readiness inside the
# confirmation window. Only the prefix is matched: the number of seconds is the instance's own constant, and an
# instance older than this code still says 10. It also opens the answer for settings the running workers took without a
# reload, not all of them in time, when the reload that followed was not attempted: never read as "nothing applied".
UNCONFIRMED_REPLY = "reload failed: timed out waiting for new workers"


def is_unconfirmed_reply(message: Any) -> bool:
    """Whether a reload refusal is a confirmation timeout rather than a configuration nginx rejected.

    `config check failed: ...` (nginx -t refused it) and `reload failed: initialization did not confirm readiness`
    (init aborted in the new generation) are NOT this: the first needs the operator, the second proves nothing about
    which workers run (it can follow the HUP, `api.lua:315` and `:348`, so the new generation may still be starting).
    Only the timeout means the configuration was valid and is live, merely not yet confirmed.
    """
    return str(message or "").startswith(UNCONFIRMED_REPLY)


def failover_is_unconfirmed(text: str) -> bool:
    """Whether every host in the stored failover banner state only timed out, so the banner must not blame the config.

    Text that is not cleanly in the stored format (a legacy entry) is never read this way: guessing that a refusal
    was a slow reload would hide a real configuration error.
    """
    entries = parse_failover_message(text)
    return bool(entries) and all(is_unconfirmed_reply(message) for message in entries.values())


def is_not_attempted_reply(body: Any) -> bool:
    """Whether one instance's reload answer is "never attempted" (api.lua 503 `reload not attempted: ...`)."""
    return isinstance(body, dict) and body.get("status") != "success" and str(body.get("msg") or "").startswith(NOT_ATTEMPTED_REPLY)


def failover_is_deferred(text: str) -> bool:
    """Whether the stored banner state holds a deferred reload and nothing worse than a slow one.

    Every host either timed out confirming or never attempted its reload, and at least one never attempted it: the
    banner says the reload was deferred (and the stored line says why). Any real refusal, or text that is not cleanly in
    the stored format, is not this.
    """
    entries = parse_failover_message(text)
    if not entries:
        return False
    deferred = False
    for message in entries.values():
        if message.startswith(NOT_ATTEMPTED_REPLY):
            deferred = True
        elif not is_unconfirmed_reply(message):
            return False
    return deferred


def not_attempted_reasons(responses: Optional[Mapping[str, Any]]) -> str:
    """`host: reload not attempted: <reason>` for each instance that deferred its reload, joined with `; `.

    Empty when none did. Lets a caller that only has a pass or fail for the whole fleet say why a reload was deferred.
    """
    return "; ".join(f"{host}: {body['msg']}" for host, body in (responses or {}).items() if is_not_attempted_reply(body))


def busy_refusal(responses: Optional[Mapping[str, Any]]) -> str:
    """`hosts: why, try again` when every failed answer only turned the reload away as busy, `""` otherwise."""
    failed = {}
    for host, body in (responses or {}).items():
        if not isinstance(body, dict):
            return ""
        if body.get("status") != "success":
            failed[host] = str(body.get("msg") or "")
    if not failed or not all(message.startswith(BUSY_REPLIES[0]) for message in failed.values()):
        return ""
    why = PUSH_RUNNING_TEXT if any(PUSH_RUNNING_TEXT in message for message in failed.values()) else "a configuration swap is in progress"
    return f"{', '.join(sorted(failed))}: {why}, try again"


def reload_applied_but_unconfirmed(responses: Optional[Mapping[str, Any]], instances: int) -> bool:
    """Whether a failed reload round failed ONLY because instances were slow to confirm, or never attempted it.

    True when every one of the `instances` answered, at least one answered with the confirmation timeout and
    every other answer is a success or "reload not attempted" (that instance gets no verdict here: it is deferred,
    never asked). An instance that did not answer or was busy, or one that really refused the configuration, makes
    the verdict unknown or false: restoring the last working configuration stays right there.
    """
    responses = responses or {}
    if len(responses) != instances:
        return False
    slow = False
    for body in responses.values():
        if not isinstance(body, dict) or not body:
            return False
        if body.get("status") == "success" or is_not_attempted_reply(body):
            continue
        if not is_unconfirmed_reply(body.get("msg")):
            return False
        slow = True
    return slow


def reload_not_attempted(responses: Optional[Mapping[str, Any]], instances: int) -> bool:
    """Whether a failed reload round failed ONLY because instances never started the reload.

    api.lua answers 503 `reload not attempted: ...` when its preflight used up the request's time budget (or could not
    be bounded) before nginx was signalled: no HUP was sent, no configuration was refused, the old generation is still
    serving. True when every one of the `instances` answered, at least one that way and every other answer is a
    success. An instance that did not answer, or one that really refused, leaves the verdict unknown or false.
    """
    responses = responses or {}
    if len(responses) != instances:
        return False
    skipped = False
    for body in responses.values():
        if not isinstance(body, dict) or not body:
            return False
        if body.get("status") == "success":
            continue
        if not str(body.get("msg") or "").startswith(NOT_ATTEMPTED_REPLY):
            return False
        skipped = True
    return skipped


def normalize_host(host: Any) -> str:
    """Lower-case and whitespace-free, which is also how `urlsplit(...).hostname` reports it."""
    return "_".join(str(host).split()).lower()


def classify_reload_responses(responses: Optional[Mapping[str, Any]]) -> Dict[str, Optional[str]]:
    """`{host: None}` when the instance accepted the reload, `{host: message}` when it refused.

    Hosts that did not answer, and hosts that answered "busy", are left out: the banner only moves
    on an actual verdict. A refusal keeps its first line and is capped (`cap_reload_message`).
    """
    results: Dict[str, Optional[str]] = {}
    for host, body in (responses or {}).items():
        if not isinstance(body, dict) or not body:
            continue
        message = str(body.get("msg") or "")
        if body.get("status") != "success" and message.startswith(BUSY_REPLIES):
            continue
        key = normalize_host(host)
        if key:
            results[key] = None if body.get("status") == "success" else cap_reload_message(message or "reload refused")
    return results


def cap_reload_message(message: Any) -> str:
    """The message as stored: cut at `RELOAD_MESSAGE_LIMIT` characters, with a marker when it was."""
    message = str(message)
    return message if len(message) <= RELOAD_MESSAGE_LIMIT else message[:RELOAD_MESSAGE_LIMIT] + "\n... (truncated)"


_TRUNCATED = _CONTINUATION + "... (truncated)"
_TRUNCATED_COST = len(_TRUNCATED.encode()) + 1  # the marker line and the line break before it


def _omitted_note(count: int) -> str:
    return f"{OMITTED_HOST} - {count} more instance(s) not listed"


def _cut(detail: str, size: int) -> str:
    """`detail` (what follows the `host - ` prefix) cut to `size` bytes, with a marker line only when the marker fits."""
    data = detail.encode()
    if len(data) <= size:
        return detail
    marked = size >= _TRUNCATED_COST
    cut = data[: size - _TRUNCATED_COST if marked else size].decode(errors="ignore")
    # A cut inside the two-space indent, or right after a line break, must not leave a half-indented or empty line: the parse would fail.
    if cut.endswith("\n" + _CONTINUATION[:1]):
        cut = cut[:-1]
    if not marked:
        return cut.removesuffix("\n")
    return cut + ("" if cut.endswith("\n") else "\n") + _TRUNCATED


def render_failover_message(entries: Mapping[str, str], limit: int = FAILOVER_MESSAGE_LIMIT) -> str:
    """The stored text, never more than `limit` bytes UTF-8: the column limit is in bytes, so multibyte text counts more.

    When the full text is over, every `host - ` prefix is reserved first and only the room left is shared fairly
    among the messages: a short one keeps everything, a long one is cut with a marker when the marker fits.
    When even the prefixes do not fit, the first hosts (sorted) are kept and a final `(omitted)` line counts the rest.
    """
    blocks = {}
    for host in sorted(entries):
        first, *rest = entries[host].split("\n")
        blocks[host] = (f"{host} - ", "\n".join([first, *(_CONTINUATION + line for line in rest)]))
    if sum(len(prefix.encode()) + len(detail.encode()) for prefix, detail in blocks.values()) + max(len(blocks) - 1, 0) <= limit:
        return "\n".join(prefix + detail for prefix, detail in blocks.values())

    # Every prefix is kept when they all fit; otherwise the omission line's room is reserved up front, sized for the largest count.
    room = limit
    if sum(len(prefix.encode()) for prefix, _ in blocks.values()) + len(blocks) - 1 > limit:
        room -= len(("\n" + _omitted_note(len(blocks))).encode())
    kept, used = {}, 0
    for host, (prefix, detail) in blocks.items():
        cost = len(prefix.encode()) + (1 if kept else 0)  # the 1 is the line break between two blocks
        if used + cost > room:
            break
        used += cost
        kept[host] = (prefix, detail)
    room = max(room - used, 0)
    # The kept blocks share what is left, shortest message first.
    share = {}
    for left, host in zip(range(len(kept), 0, -1), sorted(kept, key=lambda h: len(kept[h][1].encode()))):
        share[host] = min(len(kept[host][1].encode()), room // left)
        room -= share[host]
    lines = [prefix + _cut(detail, share[host]) for host, (prefix, detail) in kept.items()]
    if len(kept) < len(blocks):
        lines.append(_omitted_note(len(blocks) - len(kept)))
    return "\n".join(lines)


def parse_failover_message(text: str) -> Optional[Dict[str, str]]:
    """The stored text as `{host: message}`, or `None` when it is not cleanly in the stored format."""
    if not text.strip():
        return {}
    entries: Dict[str, str] = {}
    host: Optional[str] = None
    lines: list = []
    for line in text.split("\n"):
        if line.startswith(_CONTINUATION):
            if host is None:
                return None
            lines.append(line[len(_CONTINUATION) :])
            continue
        block = _BLOCK.fullmatch(line)
        if block is None or block.group(1) in entries or block.group(1) == host:
            return None
        if host is not None:
            entries[host] = "\n".join(lines)
        host, lines = block.group(1), [block.group(2)]
    if host is not None:
        entries[host] = "\n".join(lines)
    return entries


def record_reload_responses(db: Any, responses: Optional[Mapping[str, Any]], *, fleet: bool = False, logger: Any = None) -> None:
    """Classify a reload's answers and record them. Never raises: the caller's control flow is its own.

    `fleet` says the reload went to the whole fleet rather than one host; only then may the database
    treat "every known instance accepted" as the end of a legacy entry and forget instances that no
    longer exist.
    """
    try:
        results = classify_reload_responses(responses)
        if db is None or not results:
            return
        err = db.record_reload_outcome(results, fleet=fleet)
    except Exception as exc:
        err = str(exc)
    if err and logger is not None:
        if "read-only" in err:
            logger.debug(f"Not recording the failover state: {err}")
        else:
            logger.error(f"Failed to record the failover state: {err}")
