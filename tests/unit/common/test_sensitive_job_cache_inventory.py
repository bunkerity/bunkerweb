"""A core job that caches a file whose name says it is a key must be covered by the sensitive-entry map.

The sources of the core jobs are read, not run: every job script that writes to the job cache, with the sibling modules it
imports from its `jobs` directory, is searched for file names that look like private keys. A name built at run time from
parts that do not look like one is not seen.
"""

import ast
import re
from pathlib import Path

from common_utils import is_sensitive_job_cache_file  # type: ignore

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"
CACHE_WRITERS = {"cache_file", "cache_files", "cache_dir"}
# `x.key`, `key.pem`, `client-key.pem`, `credentials_<hash>.ini`. Setting names and dictionary keys carry no extension.
KEY_NAME_RX = re.compile(r"[\w.-]*\.key|([\w.-]*[_.-])?(key|credentials?)([_.-][\w.-]*)?\.(pem|der|p12|pfx|ini)", re.IGNORECASE)


def _strings(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.JoinedStr):  # f"credentials_{digest}.{kind}" reads as credentials_x.x
            yield "".join(part.value if isinstance(part, ast.Constant) else "x" for part in node.values)


def _with_siblings(script):
    """The parsed job script and every module of its directory that it imports, directly or not."""
    trees, pending = {}, [script]
    while pending:
        path = pending.pop()
        if path in trees or not path.is_file():
            continue
        trees[path] = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(trees[path]):
            names = [node.module] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            pending += [script.parent / f"{name}.py" for name in names if name]
    return trees.values()


def cached_key_names():
    found = set()
    for script in CORE.glob("*/jobs/*.py"):
        trees = _with_siblings(script)
        if not any(isinstance(node, ast.Call) and getattr(node.func, "attr", None) in CACHE_WRITERS for tree in trees for node in ast.walk(tree)):
            continue
        for tree in trees:
            found.update((script.parent.parent.name, script.stem, value) for value in _strings(tree) if KEY_NAME_RX.fullmatch(value))
    return found


def test_the_scan_sees_the_keys_the_core_jobs_cache():
    """Anti-vacuity: a literal, a constant, a constant of a sibling module and a dictionary key are all found."""
    assert {
        ("certificates", "deploy-certificates", "key.pem"),
        ("crowdsec", "crowdsec-conf", "client.key"),
        ("customcert", "custom-cert", "default-server-key.pem"),
        ("reverseproxy", "trusted-cert", "grpc-client.key"),
        ("selfsigned", "self-signed", "key.pem"),
    } <= cached_key_names()


def test_every_cached_key_is_readable_by_administrators_only():
    uncovered = sorted(entry for entry in cached_key_names() if not is_sensitive_job_cache_file(entry[2], entry[0], entry[1]))

    assert not uncovered, f"add these (plugin, job, file name) to _SENSITIVE_CORE_JOB_CACHE_RX in common_utils.py: {uncovered}"
