"""Turn a plugin setting's Python regex into an HTML `pattern` the browser really checks.

Browsers compile `pattern` with the `v` flag, which refuses syntax Python takes as a literal
(a bare `-`, `{`, `/` or `;` in a class, `\\"` or `\\-` outside one, ...). A refused pattern is
ignored silently, so the field is never checked. `v_safe_pattern` gives a pattern whose verdict
is the server's (`check_variables`, the Configurator): `re.search` with Unicode `\\d`, `\\w`, `\\s`
and `\\b`, over the value canonicalized by setting type. A construct it does not know gives ""
(no pattern, the server check still holds).

The result only means that under the `v` flag: a script re-testing it must compile with "v".

Keep in step with `vSafePattern` in static/js/modules/setting_controls.js: both are compared
output for output by tests/unit/ui/test_setting_patterns_v_flag.py.
"""

from os import getenv
from re import compile as re_compile, error as RegexError

from resource_group_resolver import kind_for_key  # type: ignore

# Escaped outside a class: the v flag allows an identity escape only for these.
_SYNTAX = frozenset("^$\\.*+?()[]{}|/")
# Escaped inside a class: v class syntax characters, reserved (double) punctuators, and the
# syntax characters, all of which the v flag accepts escaped.
_CLASS_ESCAPED = frozenset("()[]{}/-\\|&!#%,:;<=>@`~^$.*+?")
_KEPT = re_compile(r"[bBnrtfv]|x[0-9A-Fa-f]{2}|u[0-9A-Fa-f]{4}")
_BACKREF = re_compile(r"[1-9][0-9]?")
_QUANTIFIER = re_compile(r"\{([0-9]*)(,([0-9]*))?\}")
_GROUP_NAME = re_compile(r"P<([A-Za-z_][A-Za-z0-9_]*)>")
_GROUP_OPENERS = ("(?:", "(?=", "(?!", "(?<=", "(?<!")
# Python's `\d`, `\w` and `\s` on a str, spelled as class items.
_DIGIT = r"\p{Decimal_Number}"
_WORD = r"\p{L}\p{N}_"
_SPACE = r"\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_SPACES = "[" + _SPACE + "]*"
_ANY = r"[\s\S]*"
# Each set escape, inside a class and outside one.
_SETS = {
    "d": (_DIGIT, _DIGIT),
    "D": (r"\P{Decimal_Number}", r"\P{Decimal_Number}"),
    "w": (_WORD, f"[{_WORD}]"),
    "W": (f"[^{_WORD}]", f"[^{_WORD}]"),
    "s": (_SPACE, f"[{_SPACE}]"),
    "S": (f"[^{_SPACE}]", f"[^{_SPACE}]"),
}
_W = f"[{_WORD}]"
_BOUNDARIES = {"b": f"(?:(?<={_W})(?!{_W})|(?<!{_W})(?={_W}))", "B": f"(?:(?<={_W})(?={_W})|(?<!{_W})(?!{_W}))"}


def _any_case(words: str) -> str:
    return "|".join("".join(f"[{char.upper()}{char}]" for char in word) for word in words.split())


# A `size` or `duration` value reaches its regex only after common/utils/unit_parser.py rewrote it
# ("10 MB" -> "10m", "1 hour" -> "1h"), so the browser checks that parser's grammar instead.
# (canonical unit, word aliases), largest first: NGINX wants them in that order.
_DURATION_UNITS = (
    ("y", "yr yrs year years"),
    ("M", "mo month months"),
    ("w", "week weeks"),
    ("d", "day days"),
    ("h", "hr hrs hour hours"),
    ("m", "min mins minute minutes"),
    ("s", "sec secs second seconds"),
    ("ms", "msec msecs millisecond milliseconds"),
)
_DURATION_GROUPS = "".join(f"(?:{_DIGIT}+{_SPACES}(?:{unit}|{_any_case(words)}){_SPACES})?" for unit, words in _DURATION_UNITS)
_UNIT_GRAMMARS = {
    "duration": f"{_SPACES}(?:{_DIGIT}+|(?={_DIGIT}){_DURATION_GROUPS}){_SPACES}",
    "size": f"{_SPACES}{_DIGIT}+(?:{_SPACES}[KkMmGg](?:[Ii]?[Bb])?)?{_SPACES}",
}


class _Unsupported(Exception):
    pass


def _class_literal(char: str) -> str:
    return "\\" + char if char in _CLASS_ESCAPED else char


def _escape(regex: str, index: int, in_class: bool) -> tuple[str, int, str]:
    """Spell the escape at regex[index] (a backslash). Returns (text, next index, "char" or "set")."""
    char = regex[index + 1 : index + 2]
    if not char:
        raise _Unsupported
    if char in _SETS:
        return _SETS[char][0 if in_class else 1], index + 2, "set"
    if not (char.isascii() and char.isalnum()):  # Python's identity escape: a literal
        if in_class:
            return _class_literal(char), index + 2, "char"
        return ("\\" + char if char in _SYNTAX else char), index + 2, "char"
    kept = _KEPT.match(regex, index + 1)
    if kept and not (in_class and char == "B"):
        return "\\" + kept.group(), kept.end(), "char"
    backref = None if in_class else _BACKREF.match(regex, index + 1)
    if backref and not regex[backref.end() : backref.end() + 1].isdigit():  # `\123` is an octal character
        return "\\" + backref.group(), backref.end(), "char"
    raise _Unsupported


def _class(regex: str, index: int) -> tuple[str, int]:
    """Spell the class opening at regex[index]. Returns (text, index after its `]`)."""
    out, index = ["["], index + 1
    if regex[index : index + 1] == "^":
        out.append("^")
        index += 1
    first, last = True, ""  # last item: "char" (can open a range), "set" (\w, \d...) or "range"
    while True:
        if index >= len(regex):
            raise _Unsupported
        char = regex[index]
        if char == "]" and not first:  # Python takes a leading `]` as a literal
            out.append("]")
            return "".join(out), index + 1
        first = False
        if char == "-" and last in ("char", "set") and regex[index + 1 : index + 2] not in ("", "]"):
            if last == "set":
                raise _Unsupported  # Python refuses `[\w-a]`
            if regex[index + 1] == "\\":
                end, index, kind = _escape(regex, index + 1, True)
                if kind != "char":
                    raise _Unsupported
            else:
                end, index = _class_literal(regex[index + 1]), index + 2
            out.append("-" + end)
            last = "range"
        elif char == "\\":
            text, index, last = _escape(regex, index, True)
            out.append(text)
        else:
            out.append(_class_literal(char))
            last = "char"
            index += 1


def _translate(regex: str, dotall: bool, trim: bool) -> str:
    done, out, index, quantified, assertion, closed, begin = [], [], 0, False, False, False, 0
    groups: list[bool] = []  # open groups, True for a lookaround

    def whole(ended: bool) -> str:
        # The browser matches the whole value, the server searches it: open each unanchored side.
        return ("" if regex.startswith("^", begin) else _ANY) + "".join(out) + ("" if ended else _ANY)

    while index < len(regex):
        char, was_quantified, quantified = regex[index], quantified, False
        was_assertion, assertion = assertion, False
        was_closed, closed = closed, False
        if was_assertion and (char in "*+?" or (char == "{" and _QUANTIFIER.match(regex, index))):
            raise _Unsupported  # the v flag refuses a quantified assertion
        if char == "\\":
            boundary = _BOUNDARIES.get(regex[index + 1 : index + 2])
            if boundary:
                out.append(boundary)
                index, assertion = index + 2, True
            else:
                text, index, _ = _escape(regex, index, False)
                out.append(text)
        elif char == "[":
            text, index = _class(regex, index)
            out.append(text)
        elif char == "(" and regex[index + 1 : index + 2] == "?":
            name = _GROUP_NAME.match(regex, index + 2)
            opener = f"(?<{name.group(1)}>" if name else next((o for o in _GROUP_OPENERS if regex.startswith(o, index)), None)
            if not opener:
                raise _Unsupported  # inline flags, atomic groups, conditionals, comments...
            out.append(opener)
            groups.append(opener in _GROUP_OPENERS[1:])
            index = name.end() if name else index + len(opener)
        elif char == "{":
            bounds = _QUANTIFIER.match(regex, index)
            if bounds and bounds.group() != "{}":
                out.append("{" + (bounds.group(1) or "0") + ("," + bounds.group(3) if bounds.group(2) else "") + "}")
                index, quantified = bounds.end(), True
            else:
                out.append("\\{")
                index += 1
        elif char in "}]":
            out.append("\\" + char)
            index += 1
        elif char == ".":
            out.append(r"[\s\S]" if dotall else r"[^\n]")
            index += 1
        elif char == "^":
            out.append(f"(?<=^{_SPACES})" if trim else "^")
            index, assertion = index + 1, True
        elif char == "$":
            # Python's `$` also matches before a final newline, which only a file value can hold.
            out.append(f"(?={_SPACES}$)" if trim else r"(?:\n?$)" if dotall else "$")
            index, assertion, closed = index + 1, True, not groups
        elif char == "|" and not groups:
            done.append(whole(was_closed))
            out, index = [], index + 1
            begin = index
        else:
            if char == "+" and was_quantified:
                raise _Unsupported  # Python 3.11 possessive quantifier (`a*+`)
            if char == "(":
                groups.append(False)
            elif char == ")":
                assertion = groups.pop()
            out.append(char)
            quantified = char in "*+?"
            index += 1
    return "|".join([*done, whole(closed)])


def regex_check_ignored() -> bool:
    return getenv("IGNORE_REGEX_CHECK", "no").lower() == "yes"


def checks_bare_regex(key: str) -> bool:
    """False when the server accepts values the setting's regex refuses: `@group` tokens, or IGNORE_REGEX_CHECK."""
    return not (regex_check_ignored() or kind_for_key(key))


def v_safe_pattern(regex, setting_type: str = "") -> str:
    """The `pattern` attribute for `regex`, or "" when it cannot be given the server's meaning."""
    # Past U+FFFF the JS twin, which walks UTF-16 units, would split characters: no pattern.
    if not isinstance(regex, str) or not regex or any(ord(char) > 0xFFFF for char in regex):
        return ""
    try:
        server = re_compile(regex)
    except RegexError:
        return ""  # the server skips the check of a regex it cannot compile
    grammar = _UNIT_GRAMMARS.get(setting_type)
    if grammar:
        # The page scripts test an empty value too (the browser does not), trimmed by the server first.
        return (f"^{_SPACES}$|" if server.search("") else "") + f"^{grammar}$"
    trim = setting_type == "number"  # the server strips the value before the regex sees it
    try:
        pattern = _translate(regex, setting_type == "file", trim)
    except _Unsupported:
        return ""
    return f"{_SPACES}(?:{pattern}){_SPACES}" if trim else pattern
