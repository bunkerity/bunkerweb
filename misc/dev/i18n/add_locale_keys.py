#!/usr/bin/env python3
"""Add or remove dotted English keys in every UI locale and regenerate gettext."""

import ast
import fcntl
import json
import re
import shutil
import subprocess
import sys
import time
from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # A dry run must not create even a local __pycache__.

from json_to_po import ICU_IN_VALUE, INTERPOLATION, PLURAL_SUFFIX, REPO, convert, flatten
from app.lang_config import SUPPORTED_LANGUAGE_CODES, babel_locale

LOCALES = Path("src/ui/app/static/locales")
TRANSLATIONS = Path("src/ui/translations")
GENERATOR = Path("misc/dev/i18n/json_to_po.py")
PIN = Path("tests/unit/ui/test_i18n_catalogs.py")
PIN_PREFIX = "assert len(_catalog('en')) == len(english) - len(pairs) == "
LOCK_TIMEOUT = 600


class InvalidKeys(ValueError):
    """The input batch cannot be processed as ordinary gettext messages."""


@contextmanager
def locked(root, dry_run):
    path = root / ".cache/locale-keys.lock"
    if dry_run and not path.exists():
        yield
        if path.exists():
            raise RuntimeError("another writer started during preview; retry --dry-run")
        return
    if not dry_run:
        path.parent.mkdir(exist_ok=True)
    with path.open("rb" if dry_run else "ab") as lock:
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"timed out after {LOCK_TIMEOUT}s waiting for {path}") from None
                time.sleep(min(0.1, remaining))
        yield


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidKeys(f"duplicate key: {key}")
        result[key] = value
    return result


def encode(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def insert(node, key, value, parts):
    name, *rest = parts
    if name in node:
        if not rest or not isinstance(node[name], dict) or not node[name]:
            raise InvalidKeys(f"cannot insert {key} without replacing an existing entry")
        node[name] = insert(node[name], key, value, rest)
        return node
    # Prepending keeps even the previous last sibling's comma unchanged.
    return {name: insert({}, key, value, rest) if rest else value, **node}


def delete_leaf(node, parts):
    name, *rest = parts
    if rest:
        delete_leaf(node[name], rest)
        if node[name]:
            return
    del node[name]


def move_pin(test, tree, english, delta):
    pins = [node for node in ast.walk(tree) if isinstance(node, ast.Assert) and ast.unparse(node).startswith(PIN_PREFIX)]
    if len(pins) != 1 or not isinstance(pins[0].test, ast.Compare) or len(pins[0].test.comparators) != 2:
        raise RuntimeError(f"{PIN}: expected one message count pin")
    literal = pins[0].test.comparators[-1]
    if not isinstance(literal, ast.Constant) or type(literal.value) is not int:
        raise RuntimeError(f"{PIN}: expected a literal integer pin")
    old = literal.value
    if old != len(english) - sum(key + PLURAL_SUFFIX in english for key in english):
        raise RuntimeError(f"{PIN}: pin {old} does not match the English catalog")
    lines = test.splitlines(keepends=True)
    line = lines[literal.lineno - 1]
    lines[literal.lineno - 1] = line[: literal.col_offset] + str(old + delta).encode() + line[literal.end_col_offset :]
    return old, b"".join(lines)


def validate(additions, english, tree):
    # Read the test's literal list without importing pytest or executing test code.
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PSEUDO_PLURAL_MARKERS" for t in stmt.targets):
            markers = ast.literal_eval(stmt.value)
            break
    else:
        raise RuntimeError(f"{PIN}: missing PSEUDO_PLURAL_MARKERS")
    pseudo_plural = re.compile(r"(?:" + "|".join(map(re.escape, markers)) + r")(?!\w)")
    keys = english.keys() | additions.keys()
    for key, value in additions.items():
        if not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", key):
            raise InvalidKeys(f"invalid dotted key: {key}")
        if not isinstance(value, str) or not value.strip() or "\0" in value or ICU_IN_VALUE.search(value) or pseudo_plural.search(value):
            raise InvalidKeys(f"{key}: expected non-empty text without NUL, ICU expressions or pseudo-plurals")
        if key + PLURAL_SUFFIX in keys or (key.endswith(PLURAL_SUFFIX) and key.removesuffix(PLURAL_SUFFIX) in keys):
            raise InvalidKeys(f"{key}: a new plural pair requires manual catalog test changes")
        form = convert(value, formatted=bool(INTERPOLATION.search(value)))
        if "%(" in form and "%" in form.replace("%(", "\0").replace("%%", ""):
            raise InvalidKeys(f"{key}: unescaped percent in formatted message")


def regenerate(root, changes):
    """Run the actual converter in isolation so even a partial run cannot touch live catalogs."""
    with TemporaryDirectory() as directory:
        stage = Path(directory)
        for path in (GENERATOR, Path("src/ui/app/lang_config.py")):
            (stage / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, stage / path)
        (stage / LOCALES).mkdir(parents=True)
        for path, data in changes.items():
            (stage / path).write_bytes(data)
        subprocess.run([sys.executable, "-B", str(stage / GENERATOR)], cwd=stage, stdout=subprocess.DEVNULL, check=True)
        for code in sorted(SUPPORTED_LANGUAGE_CODES):
            for name in ("messages.po", "messages.mo"):
                path = TRANSLATIONS / babel_locale(code) / "LC_MESSAGES" / name
                changes[path] = (stage / path).read_bytes()


def publish(root, changes):
    """Keep the original inodes until the final rename succeeds."""
    with ExitStack() as cleanup, ExitStack() as rollback:
        for path, data in changes.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=target.parent, delete=False) as handle:
                temp = Path(handle.name)
                cleanup.callback(temp.unlink, missing_ok=True)
                handle.write(data)
            if target.exists():
                shutil.copymode(target, temp)
                backup = temp.with_suffix(".bak")
                backup.hardlink_to(target)
                cleanup.callback(backup.unlink, missing_ok=True)
                rollback.callback(backup.replace, target)
            else:
                temp.chmod(0o644)
                rollback.callback(target.unlink, missing_ok=True)
            temp.replace(target)
        rollback.pop_all()


def update(root, keys, dry_run, remove=False):
    paths = sorted((root / LOCALES).glob("*.json"))
    if {path.stem for path in paths} != SUPPORTED_LANGUAGE_CODES:
        raise RuntimeError("locale files do not match supported languages")
    locales = {}
    for path in paths:
        raw = path.read_bytes()
        data = json.loads(raw)
        if not isinstance(data, dict) or encode(data) != raw:
            raise RuntimeError(f"{path}: unexpected JSON layout; refusing to reformat")
        locales[path.stem] = data

    english = dict(flatten(locales["en"]))
    conflicts = [key for key, value in keys.items() if key in english and english[key] != value]
    if conflicts:
        raise InvalidKeys("different English text: " + ", ".join(conflicts))
    batch = {key: value for key, value in keys.items() if (key in english) == remove}
    delta = -len(batch) if remove else len(batch)
    test = (root / PIN).read_bytes()
    tree = ast.parse(test, filename=str(PIN))
    old, updated = move_pin(test, tree, english, delta)

    if batch:
        validate(batch, english, tree)
        changes = {}
        for code, data in locales.items():
            messages = dict(flatten(data))
            if messages.keys() != english.keys():
                raise RuntimeError(f"{code}: keys differ from en.json")
            for key, value in reversed(batch.items()):
                if remove:
                    delete_leaf(data, key.split("."))
                    continue
                data = insert(data, key, value, key.split("."))
                if key.startswith(("navigation.", "breadcrumb.")):
                    other = ("navigation." if key.startswith("breadcrumb.") else "breadcrumb.") + key.split(".", 1)[1]
                    if english.get(other) == value and messages[other] != value:
                        raise InvalidKeys(f"{key}: requires localized copy matching {other} in {code}")
            changes[LOCALES / f"{code}.json"] = encode(data)
        if not dry_run:
            regenerate(root, changes)
            changes[PIN] = updated
            publish(root, changes)

    action = ("would remove" if dry_run else "removed") if remove else ("would add" if dry_run else "added")
    for key in keys:
        print(action if key in batch else "skipped", key)
    print(f"pin {old} -> {old + delta}")


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("keys", type=Path, help="flat JSON object mapping dotted keys to English text")
    parser.add_argument("--remove", action="store_true", help="remove matching entries and skip absent keys")
    parser.add_argument("--root", type=Path, default=REPO)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        try:
            keys = json.loads(args.keys.read_bytes(), object_pairs_hook=unique_keys)
        except json.JSONDecodeError as exc:
            raise InvalidKeys(str(exc)) from exc
        if not isinstance(keys, dict):
            raise InvalidKeys("expected a flat JSON object")
        with locked(args.root, args.dry_run):
            update(args.root, keys, args.dry_run, args.remove)
    except (OSError, ValueError, SyntaxError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        if isinstance(exc, TimeoutError):
            return 3
        return 2 if isinstance(exc, InvalidKeys) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
