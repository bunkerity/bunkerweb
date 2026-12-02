"""A refused database cache write must not hide a certificate that was issued (dev ec205f0fa).

The end of `certbot-new.py` persists the Let's Encrypt tree with `JOB.cache_dir`. When the database refuses it, the run is a failure, but a certificate issued earlier in
the same run is on disk and must still be published and reloaded: exit 1 would call the run a success, exit 2 would publish nothing. The status carries both bits: 1 | 2 = 3.

`certbot-new.py` is a script (importing it runs it), so the `if CACHE_PATH.is_dir():` block is cut out of its syntax tree and executed with fakes for everything it calls, as in
`test_fix_r50_28_exit_status.py`.
"""

import ast
import builtins
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"


def _block():
    tree = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.If) and ast.unparse(n.test) == "CACHE_PATH.is_dir()"]
    assert len(nodes) == 1
    node = ast.Module(body=[nodes[0]], type_ignores=[])
    ast.fix_missing_locations(node)
    return node


def _run(tmp_path, status, cache_result):
    node = _block()
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    namespace = {name: MagicMock() for name in names if not hasattr(builtins, name)}
    live = tmp_path / "live" / "app.example.com"
    live.mkdir(parents=True)
    live.joinpath("fullchain.pem").write_text("certificate")
    job = MagicMock(restore_ok=True)
    job.cache_dir.return_value = cache_result
    namespace.update(
        {
            "status": status,
            "JOB": job,
            "DATA_PATH": tmp_path,
            "services": {},
            "existing_certificates": {},
            "zerossl_api_key_hashes": {},
            "sanitized_lineages": [],
            "listing_ok": True,
            "getenv": lambda key, default=None: default,
            "letsencrypt_cache_consistent": lambda path: (True, ""),
        }
    )
    namespace["CACHE_PATH"].is_dir.return_value = True
    namespace["CACHE_PATH"].glob.return_value = []
    exec(compile(node, "certbot-new.py", "exec"), namespace)  # noqa: S102
    job.cache_dir.assert_called_once_with(tmp_path)
    return namespace["status"]


@pytest.mark.parametrize(("before", "after"), [(0, 2), (1, 3), (2, 2), (3, 3)], ids=["nothing-issued", "issued", "failed", "issued-and-failed"])
def test_a_refused_cache_write_adds_the_failure_bit_and_keeps_the_change_bit(tmp_path, before, after):
    assert _run(tmp_path, before, (False, "db refused")) == after


@pytest.mark.parametrize("before", [0, 1, 3])
def test_an_accepted_cache_write_leaves_the_status_alone(tmp_path, before):
    assert _run(tmp_path, before, (True, "")) == before
