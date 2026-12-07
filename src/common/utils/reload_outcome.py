#!/usr/bin/env python3
"""How the failover banner state (`bw_metadata.failover_message`) is stored and parsed.

The state is a per-host map: `bw_metadata.failover_message` holds `{host: last refusal message}` and
`bw_metadata.failover` is true while it is not empty. `Database.record_reload_outcome` folds each reload
round into it; the web UI reads it back to show the last reload error of every instance.

Stored format, chosen so that parsing never guesses: each block is `"<host> - <first line>"` and
every further line of that message is prefixed with two spaces. A block starts exactly at a line
that is not indented. Text that does not parse cleanly in this format (rows written by an older
scheduler, which joined multi-line NGINX output unindented) is carried verbatim as one opaque
entry under `LEGACY_HOST` instead of being split into guessed hosts.
"""

from re import compile as re_compile
from typing import Any, Dict, Mapping, Optional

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


def normalize_host(host: Any) -> str:
    """Lower-case and whitespace-free, which is also how `urlsplit(...).hostname` reports it."""
    return "_".join(str(host).split()).lower()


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
            lines.append(line.removeprefix(_CONTINUATION))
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
