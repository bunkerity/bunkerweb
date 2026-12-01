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
# Pseudo-host of the opaque legacy entry. Parentheses can never appear in a hostname, so no real
# instance can collide with it; the banner reads "(earlier) - <the old text>".
LEGACY_HOST = "(earlier)"

_BLOCK = re_compile(r"(\S+) - (.*)")
_CONTINUATION = "  "


# api.lua's answer when nginx took the new configuration but its new workers did not publish readiness inside the
# confirmation window. Only the prefix is matched: the number of seconds is the instance's own constant, and an
# instance older than this code still says 10.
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
    on an actual verdict.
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
            results[key] = None if body.get("status") == "success" else (message or "reload refused")
    return results


def render_failover_message(entries: Mapping[str, str]) -> str:
    blocks = []
    for host in sorted(entries):
        first, *rest = entries[host].split("\n")
        blocks.append("\n".join([f"{host} - {first}", *(_CONTINUATION + line for line in rest)]))
    return "\n".join(blocks)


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
