"""The credential cleanup of `certbot-new.py` keeps what the active providers wrote and trusts only deletions the database confirmed.

`certbot-new.py` is a script (importing it runs it), so the `if CACHE_PATH.is_dir():` block is cut out of its syntax tree and executed with fakes for everything it calls, as
in `test_certbot_new_cache_write_status.py`. The cache directory and the providers are real; `JOB.del_cache` is a fake that models the real helper: without `db_first` the file
goes before the row, so a refused row leaves a missing file and a surviving row; with `db_first` a refused row keeps the file.
"""

import ast
import builtins
import os
from pathlib import Path
from re import MULTILINE, finditer
from typing import Optional, Set
from unittest.mock import MagicMock

import pytest
from common_utils import bytes_hash
from letsencrypt_providers import DnsMultiProvider, translate_credentials

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"
SECRET = "super-secret-credential-body"


def _block():
    tree = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.If) and ast.unparse(n.test) == "CACHE_PATH.is_dir()"]
    assert len(nodes) == 1
    node = ast.Module(body=[nodes[0]], type_ignores=[])
    ast.fix_missing_locations(node)
    return node


def _helper(scandir=os.scandir):
    """The module-level `retained_credential_files` of the script, or None while it does not exist. `scandir` is the directory listing it uses, replaceable to inject a failure."""
    tree = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "retained_credential_files"]
    if not nodes:
        return None
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {"Path": Path, "finditer": finditer, "MULTILINE": MULTILINE, "Optional": Optional, "Set": Set, "scandir": scandir}
    exec(compile(module, "certbot-new.py", "exec"), namespace)  # noqa: S102
    return namespace["retained_credential_files"]


def _credentials_name(provider):
    return f"credentials_{bytes_hash(provider.get_formatted_credentials(), algorithm='sha256')[:12]}.{provider.get_file_type()}"


def _run(
    tmp_path,
    services,
    files,
    *,
    status=0,
    refused=(),
    restore_ok=True,
    lineages=None,
    before_run=None,
    extra=(),
    bad_conf=None,
    scandir=os.scandir,
    cache_cls=None,
):
    """Run the block; return (status, names deleted, LOGGER, names still on disk, del_cache calls)."""
    cache = (cache_cls or type(tmp_path))(tmp_path / "cache")
    cache.mkdir()
    for name in [*files, *extra]:
        cache.joinpath(name).write_text(SECRET)
    if before_run is not None:
        before_run()

    # lineages: {name: [files its renewal conf points at]}; the conf is written as certbot writes it, the credentials path in dns_multi_credentials.
    renewal = tmp_path / "renewal"
    renewal.mkdir()
    for lineage, pointed in (lineages or {}).items():
        lines = [f"dns_multi_credentials = {cache / pointed[0]}"] if pointed else []
        renewal.joinpath(f"{lineage}.conf").write_text("\n".join(["[renewalparams]", "authenticator = dns-multi", *lines]) + "\n")

    if bad_conf:
        renewal.joinpath(f"{bad_conf}.conf").write_bytes(b"\xff\xfe not utf-8 \xff")
    calls = []
    deleted = []

    def del_cache(name, *, db_first=False, **_kwargs):
        calls.append((name, db_first))
        path = cache / name
        if name in refused:
            if not db_first:
                path.unlink()  # the half failure: the file is gone, the row stays
            return False, "db refused"
        path.unlink()
        deleted.append(name)
        return True, ""

    node = _block()
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    namespace = {name: MagicMock() for name in names if not hasattr(builtins, name)}
    live = tmp_path / "live" / "app.example.com"
    live.mkdir(parents=True)
    live.joinpath("fullchain.pem").write_text("certificate")
    job = MagicMock(restore_ok=restore_ok)
    job.del_cache.side_effect = del_cache
    job.cache_dir.return_value = (True, "")
    logger = MagicMock()
    namespace.update(
        {
            "status": status,
            "JOB": job,
            "LOGGER": logger,
            "CACHE_PATH": cache,
            "DATA_PATH": tmp_path,
            "services": services,
            "existing_certificates": {},
            "zerossl_api_key_hashes": {},
            "sanitized_lineages": [],
            "listing_ok": True,
            "bytes_hash": bytes_hash,
            "getenv": lambda key, default=None: default,
            "letsencrypt_cache_consistent": lambda path: (True, ""),
        }
    )
    helper = _helper(scandir)
    if helper is not None:
        namespace["retained_credential_files"] = helper
    exec(compile(node, "certbot-new.py", "exec"), namespace)  # noqa: S102
    return namespace["status"], deleted, logger, sorted(p.name for p in cache.iterdir()), calls


def _service(provider, *, exists=True):
    return {"exists": exists, "challenge": "dns", "provider": provider}


def _google_provider():
    provider = translate_credentials(
        "gcloud",
        "google",
        {"client_email": "svc@example.iam.gserviceaccount.com", "private_key": "-----BEGIN KEY-----", "project_id": "demo"},
        None,
    )
    assert provider is not None and provider.sidecars, "the google provider must write a service-account sidecar"
    return provider


def _logged(logger):
    return " ".join(str(arg) for call in logger.method_calls for arg in call.args)


# --- Finding 1: a deletion is database-confirmed and its result is read ---


def test_the_cleanup_deletes_database_first(tmp_path):
    stale = "credentials_000000000000.ini"
    _, deleted, _, _, calls = _run(tmp_path, {}, [stale])
    assert deleted == [stale]
    assert calls == [(stale, True)]


@pytest.mark.parametrize(("before", "after"), [(0, 2), (1, 3), (2, 2), (3, 3)])
def test_a_refused_deletion_sets_the_failure_bit_and_keeps_the_change_bit(tmp_path, before, after):
    stale = "credentials_000000000000.ini"
    status, deleted, logger, remaining, _ = _run(tmp_path, {}, [stale], status=before, refused={stale})
    assert status == after
    assert deleted == []
    assert remaining == [stale], "a refused row keeps its file, so the next run sees both"
    errors = " ".join(str(c.args[0]) for c in logger.error.call_args_list)
    assert stale in errors
    assert SECRET not in _logged(logger)


def test_a_refused_deletion_does_not_stop_the_others(tmp_path):
    first, second = "credentials_aaaaaaaaaaaa.ini", "credentials_bbbbbbbbbbbb.ini"
    status, deleted, _, remaining, _ = _run(tmp_path, {}, [first, second], refused={first})
    assert status == 2
    assert deleted == [second]
    assert remaining == [first]


def test_an_accepted_deletion_leaves_the_status_alone(tmp_path):
    status, _, logger, _, _ = _run(tmp_path, {}, ["credentials_000000000000.ini"], status=1)
    assert status == 1
    logger.error.assert_not_called()


# --- Finding 2: the keep-set holds the sidecars of the active providers ---


def test_the_google_sidecar_of_an_active_service_survives(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    status, deleted, _, remaining, _ = _run(tmp_path, {"app.example.com": _service(provider)}, [credentials, sidecar])
    assert deleted == []
    assert remaining == sorted([credentials, sidecar])
    assert status == 0


def test_a_stale_sidecar_and_a_stale_credentials_file_are_still_removed(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    stale_sidecar = "gce_service_account_000000000000.json"
    stale_credentials = "credentials_000000000000.ini"
    _, deleted, _, remaining, _ = _run(tmp_path, {"app.example.com": _service(provider)}, [credentials, sidecar, stale_sidecar, stale_credentials])
    assert sorted(deleted) == sorted([stale_sidecar, stale_credentials])
    assert remaining == sorted([credentials, sidecar])


def test_the_sidecar_of_a_provider_no_service_uses_any_more_is_removed(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    other = DnsMultiProvider("cloudflare", {"CF_DNS_API_TOKEN": "t"})
    other_name = _credentials_name(other)
    _, deleted, _, remaining, _ = _run(tmp_path, {"app.example.com": _service(other)}, [other_name, _credentials_name(provider), sidecar])
    assert sorted(deleted) == sorted([_credentials_name(provider), sidecar])
    assert remaining == [other_name]


def test_a_service_that_is_not_active_keeps_nothing(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    _, deleted, _, _, _ = _run(tmp_path, {"app.example.com": _service(provider, exists=False)}, [_credentials_name(provider), sidecar])
    assert sidecar in deleted


# --- Leftover of F4-CERTBOT: a failed restore must not erase the issuance bit ---


@pytest.mark.parametrize(("before", "after"), [(0, 2), (1, 3), (2, 2), (3, 3)])
def test_a_failed_restore_adds_the_failure_bit_and_keeps_the_change_bit(tmp_path, before, after):
    status, _, _, _, _ = _run(tmp_path, {}, [], status=before, restore_ok=False)
    assert status == after


# --- F6-CERTBOT3: a lineage that survives the run keeps the files its renewal conf needs ---


def test_a_failed_expansion_keeps_the_credentials_and_the_sidecar_of_the_surviving_lineage(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    # The expansion failed: exists is False, but the previous certificate is still on disk and its renewal conf still names the credentials file.
    status, deleted, _, remaining, _ = _run_with_sidecar_path(
        tmp_path, {"app.example.com": _service(provider, exists=False)}, provider, lineages={"app.example.com": [credentials]}, status=2
    )
    assert deleted == []
    assert remaining == sorted([credentials, sidecar])
    assert status == 2, "the failure bit of the failed expansion is not touched by the cleanup"


def _run_with_sidecar_path(tmp_path, services, provider, **kwargs):
    """Like _run, but the credentials file holds the path of the sidecar as extract_provider writes it (CACHE_PATH/<basename>)."""
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    cache = tmp_path / "cache"

    def prepare():
        cache.joinpath(credentials).write_text(f"GCE_SERVICE_ACCOUNT_FILE={cache / sidecar}\n")

    return _run(tmp_path, services, [credentials, sidecar], before_run=prepare, **kwargs)


def test_a_failed_first_issuance_with_no_previous_certificate_loses_its_credentials(tmp_path):
    # No lineage, so nothing renews from these files; they hold a secret. The next run rewrites them (`not credentials_path.is_file()` in certbot_new).
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    _, deleted, _, remaining, _ = _run(tmp_path, {"new.example.com": _service(provider, exists=False)}, [credentials, sidecar], lineages={})
    assert sorted(deleted) == sorted([credentials, sidecar])
    assert remaining == []


def test_a_service_removed_for_good_loses_its_files(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    # The service is gone and its lineage was deleted (LETS_ENCRYPT_CLEAR_OLD_CERTS=yes): no conf names the files.
    _, deleted, _, remaining, _ = _run(tmp_path, {}, [credentials, sidecar], lineages={})
    assert sorted(deleted) == sorted([credentials, sidecar])
    assert remaining == []


def test_a_lineage_of_a_removed_service_that_is_kept_still_renews_so_it_keeps_its_credentials(tmp_path):
    provider = _google_provider()
    sidecar = next(iter(provider.sidecars))
    credentials = _credentials_name(provider)
    # certbot-renew renews every lineage in renewal/, including one whose service is gone while LETS_ENCRYPT_CLEAR_OLD_CERTS is off.
    _, deleted, _, remaining, _ = _run_with_sidecar_path(tmp_path, {}, provider, lineages={"old.example.com": [credentials]})
    assert deleted == []
    assert remaining == sorted([credentials, sidecar])


def test_a_file_that_no_conf_and_no_service_names_goes_next_to_a_kept_one(tmp_path):
    provider = _google_provider()
    credentials = _credentials_name(provider)
    stale = "credentials_000000000000.ini"
    _, deleted, _, remaining, _ = _run_with_sidecar_path(tmp_path, {}, provider, lineages={"app.example.com": [credentials]}, extra=[stale])
    assert deleted == [stale]
    assert stale not in remaining and credentials in remaining


def test_an_unreadable_renewal_conf_deletes_nothing(tmp_path):
    provider = _google_provider()
    credentials = _credentials_name(provider)
    stale = "credentials_000000000000.ini"
    # A conf that cannot be read hides what it references: the cleanup keeps everything rather than delete a file a lineage may need.
    cache_files = [credentials, stale]
    _, deleted, logger, remaining, _ = _run(tmp_path, {}, cache_files, lineages={"app.example.com": [credentials]}, bad_conf="app.example.com")
    assert deleted == []
    assert remaining == sorted(cache_files)
    assert "renewal" in _logged(logger).lower()


# --- F7-CERTBOT4: an unreadable renewal directory is not "no lineage" ---


def _failing_scandir(unreadable_name, error=PermissionError(13, "Permission denied")):
    """os.scandir that raises `error` for the directory named `unreadable_name`, as the real call does for a directory the process may not list."""

    def scandir(path):
        if Path(path).name == unreadable_name:
            raise error
        return os.scandir(path)

    return scandir


def test_an_unreadable_renewal_directory_deletes_nothing(tmp_path):
    provider = _google_provider()
    credentials = _credentials_name(provider)
    stale = "credentials_000000000000.ini"
    # glob() swallows the PermissionError of scandir and yields nothing: the lineage that needs `credentials` would look absent.
    cache_files = [credentials, stale]
    _, deleted, logger, remaining, _ = _run(tmp_path, {}, cache_files, lineages={"app.example.com": [credentials]}, scandir=_failing_scandir("renewal"))
    assert deleted == []
    assert remaining == sorted(cache_files)
    assert "renewal" in _logged(logger).lower()
    logger.warning.assert_called()


def test_the_helper_answers_none_when_the_renewal_directory_cannot_be_listed(tmp_path):
    (tmp_path / "renewal").mkdir()
    (tmp_path / "cache").mkdir()
    assert _helper(_failing_scandir("renewal"))(tmp_path, tmp_path / "cache") is None


def test_an_absent_renewal_directory_is_no_lineage_not_a_failure(tmp_path):
    (tmp_path / "cache").mkdir()
    # A fresh install has no renewal/ yet: nothing renews, nothing is retained.
    assert _helper()(tmp_path, tmp_path / "cache") == set()


def test_a_conf_that_vanishes_between_the_listing_and_the_read_gives_none(tmp_path):
    renewal = tmp_path / "renewal"
    renewal.mkdir()
    conf = renewal / "app.example.com.conf"
    conf.write_text("[renewalparams]\n")
    (tmp_path / "cache").mkdir()

    def scandir(path):
        entries = list(os.scandir(path))
        conf.unlink()  # a concurrent delete of the lineage after it was listed
        return _Listing(entries)

    assert _helper(scandir)(tmp_path, tmp_path / "cache") is None


class _Listing:
    """What `os.scandir` returns, over entries read before the directory changed."""

    def __init__(self, entries):
        self.entries = entries

    def __enter__(self):
        return iter(self.entries)

    def __exit__(self, *exc):
        return False


def test_an_unreadable_cache_directory_gives_none_instead_of_dropping_the_sidecar(tmp_path):
    provider = _google_provider()
    credentials = _credentials_name(provider)
    cache = tmp_path / "cache"
    cache.mkdir()
    cache.joinpath(credentials).write_text(f"GCE_SERVICE_ACCOUNT_FILE={cache / next(iter(provider.sidecars))}\n")
    renewal = tmp_path / "renewal"
    renewal.mkdir()
    renewal.joinpath("app.example.com.conf").write_text(f"dns_multi_credentials = {cache / credentials}\n")
    # glob("*.json") over a directory that cannot be listed yields nothing: the sidecar the credentials file names would not be kept.
    assert _helper(_failing_scandir("cache"))(tmp_path, cache) is None
    assert _helper()(tmp_path, cache) == {credentials}


# --- F8-CERTBOT5: an unknown retained set means no listing for deletion at all ---


def test_an_unknown_retained_set_lists_nothing_for_deletion_and_deletes_nothing(tmp_path):
    late = "credentials_late00000000.ini"

    class RacingCache(type(tmp_path)):
        """A cache directory another process writes into: every listing after the first one finds a new credential."""

        listings = 0
        ini_listings = 0

        def glob(self, pattern):
            type(self).listings += 1
            if pattern == "*.ini":
                type(self).ini_listings += 1
                if type(self).ini_listings == 2:  # the second listing, after the first built a keep-set
                    self.joinpath(late).write_text(SECRET)
            return super().glob(pattern)

    stale = "credentials_000000000000.ini"
    # renewal/ cannot be listed: the retained set is None
    status, deleted, logger, remaining, calls = _run(tmp_path, {}, [stale], scandir=_failing_scandir("renewal"), cache_cls=RacingCache)

    assert calls == [], "no del_cache call while the retained set is unknown"
    assert deleted == []
    assert RacingCache.listings == 0, "the cache directory is not listed for deletion (nor for a keep-set)"
    assert stale in remaining
    assert status == 0
    assert "Skipping the cleanup of unused credential files" in _logged(logger)
