"""A forced renewal must keep the current certificate until the new one is published (dev 85a0f3eef).

A forced renewal (changed credentials, profile, staging flag, ACME server, removed name) used to run `certbot delete` before ordering, so a failed order left the service
without a certificate. It now orders into a scratch directory and `finalize_certbot_run` swaps the lineage in only once the order and its installation both succeeded.

`certbot-new.py` is a script (importing it runs it), so only its definitions are loaded, as in `test_registration_fallback.py`.
"""

from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

import certbot_concurrency
import letsencrypt_consistency as consistency
from test_certbot_new_readiness_gate import _load_definitions


def write_renewal_conf(config, name, body="old conf"):
    """A renewal conf that references the four live files under `config`, as certbot writes it."""
    live = Path(config) / "live" / name
    path = Path(config) / "renewal" / f"{name}.conf"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"archive_dir = {Path(config) / 'archive' / name}"] + [f"{part} = {live / (part + '.pem')}" for part in ("cert", "privkey", "chain", "fullchain")]
    path.write_text("\n".join(lines) + f"\n# {body}\n")
    return path


def write_lineage(config, name, bodies):
    """archive/<name>/<part>1.pem files and the live/<name>/<part>.pem symlinks into them, as certbot lays them out."""
    for part, body in bodies.items():
        archived = Path(config) / "archive" / name / f"{part}1.pem"
        archived.parent.mkdir(parents=True, exist_ok=True)
        archived.write_bytes(body)
        link = Path(config) / "live" / name / f"{part}.pem"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(f"../../archive/{name}/{part}1.pem")


def forced_run(tmp_path):
    """A live `svc` lineage under data/ and a finished scratch run holding its replacement."""
    data = tmp_path / "data"
    write_lineage(data, "svc", {"fullchain": b"old live", "privkey": b"old key", "cert": b"old cert", "chain": b"old chain"})
    write_renewal_conf(data, "svc", "old conf")
    paths, scratch = certbot_concurrency.prepare_certbot_paths("svc", True, tmp_path / "cache", data, str(tmp_path / "work"), str(tmp_path / "logs"))
    write_lineage(paths.config_dir, "svc", {"fullchain": b"new fullchain", "privkey": b"new privkey", "cert": b"new cert", "chain": b"new chain"})
    write_renewal_conf(paths.config_dir, "svc", "new conf")
    return data, paths, scratch


def finalize_forced(tmp_path, paths, scratch, data, log=None):
    return certbot_concurrency.finalize_certbot_run(
        paths, scratch, True, nullcontext(), data, str(tmp_path / "work"), str(tmp_path / "logs"), log or Mock(), replaced_lineage="svc"
    )


def assert_old_lineage_intact(data):
    assert (data / "live/svc/fullchain.pem").read_bytes() == b"old live"
    assert (data / "live/svc/privkey.pem").read_bytes() == b"old key"
    assert (data / "archive/svc/fullchain1.pem").read_bytes() == b"old live"
    assert "old conf" in (data / "renewal/svc.conf").read_text()


def failing_copy(monkeypatch):
    real_copy = certbot_concurrency.copy2

    def copy(src, dest, *args, **kwargs):
        if Path(src).name == "fullchain1.pem":
            raise OSError("disk full")
        return real_copy(src, dest, *args, **kwargs)

    monkeypatch.setattr(certbot_concurrency, "copy2", copy)


def test_forced_renewal_publication_failure_rolls_back_partial_merge(tmp_path, monkeypatch):
    data, paths, scratch = forced_run(tmp_path)
    failing_copy(monkeypatch)
    assert finalize_forced(tmp_path, paths, scratch, data) is False
    assert_old_lineage_intact(data)
    assert (data / "live/svc/cert.pem").read_bytes() == b"old cert"
    assert not scratch.exists()


def test_failed_restore_keeps_the_old_lineage_in_the_scratch_dir(tmp_path, monkeypatch):
    data, paths, scratch = forced_run(tmp_path)
    failing_copy(monkeypatch)
    monkeypatch.setattr(certbot_concurrency, "move", Mock(side_effect=OSError("busy")))
    assert finalize_forced(tmp_path, paths, scratch, data) is False
    assert scratch.is_dir()
    assert b"old live" in [path.read_bytes() for path in (scratch / "previous").rglob("fullchain.pem")]


def test_forced_renewal_backup_failing_partway_moves_back_only_what_was_saved(tmp_path, monkeypatch):
    data, paths, scratch = forced_run(tmp_path)
    real_move = consistency.move

    def move(src, dest, *args, **kwargs):
        if src.endswith("archive/svc") and "previous" in dest:
            raise OSError("no space left on device")
        return real_move(src, dest, *args, **kwargs)

    monkeypatch.setattr(consistency, "move", move)
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert_old_lineage_intact(data)
    assert (data / "live/svc/cert.pem").read_bytes() == b"old cert"
    assert (data / "live/svc/fullchain.pem").read_bytes() == b"old live"
    assert any("no space left" in call.args[0] for call in log.error.call_args_list)
    # nothing of the new lineage was published
    assert b"new" not in b"".join(path.read_bytes() for path in (data / "live").rglob("*.pem"))
    assert not scratch.exists()


def test_forced_renewal_unreadable_scratch_directory_fails_instead_of_dropping_the_backup(tmp_path, monkeypatch):
    data, paths, scratch = forced_run(tmp_path)
    real_walk = certbot_concurrency.walk

    def walk(top, topdown=True, onerror=None, followlinks=False):
        for root, dirs, files in real_walk(top, topdown, onerror, followlinks):
            if Path(root).name == "archive" and onerror:
                onerror(PermissionError(13, "Permission denied", root))
                continue
            yield root, dirs, files

    monkeypatch.setattr(certbot_concurrency, "walk", walk)
    assert finalize_forced(tmp_path, paths, scratch, data) is False
    assert_old_lineage_intact(data)
    assert (data / "live/svc/cert.pem").read_bytes() == b"old cert"
    assert not scratch.exists()


def test_forced_renewal_failing_path_rewrite_publishes_nothing(tmp_path, monkeypatch):
    data, paths, scratch = forced_run(tmp_path)
    real_write = Path.write_text

    def write_text(self, *args, **kwargs):
        if self.parent.name == "renewal" and self.is_relative_to(paths.config_dir):
            raise OSError("read-only file system")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", write_text)
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert_old_lineage_intact(data)
    assert any("read-only" in call.args[0] for call in log.error.call_args_list)


def test_forced_renewal_with_an_incomplete_installed_lineage_rolls_back(tmp_path):
    data, paths, scratch = forced_run(tmp_path)
    (paths.config_dir / "live/svc/chain.pem").unlink()
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert_old_lineage_intact(data)
    assert (data / "live/svc/chain.pem").read_bytes() == b"old chain"
    assert any("chain" in call.args[0] for call in log.error.call_args_list)
    assert not scratch.exists()


def test_forced_renewal_publishes_and_drops_the_backup_when_everything_works(tmp_path):
    data, paths, scratch = forced_run(tmp_path)
    assert finalize_forced(tmp_path, paths, scratch, data) is True
    assert (data / "live/svc/fullchain.pem").read_bytes() == b"new fullchain"
    assert (data / "live/svc/chain.pem").read_bytes() == b"new chain"
    assert (data / "live/svc/fullchain.pem").is_symlink()
    assert (data / "archive/svc/fullchain1.pem").read_bytes() == b"new fullchain"
    assert f"fullchain = {data}/live/svc/fullchain.pem" in (data / "renewal/svc.conf").read_text()
    assert not scratch.exists()


def assert_published_nothing(data, scratch, log, expected):
    assert_old_lineage_intact(data)
    assert (data / "live/svc/cert.pem").read_bytes() == b"old cert"
    assert all(path.is_symlink() for path in (data / "live/svc").iterdir())
    assert b"new" not in b"".join(path.read_bytes() for path in (data / "archive").rglob("*.pem"))
    assert any(expected in call.args[0] for call in log.error.call_args_list)
    assert not scratch.exists()


def test_strict_purge_refuses_a_lineage_dir_symlinked_outside_the_tree(tmp_path):
    data, _, _ = forced_run(tmp_path)
    external = tmp_path / "external"
    (data / "archive/svc").rename(external)
    (data / "archive/svc").symlink_to(external)
    conf = data / "renewal/svc.conf"
    with pytest.raises(consistency.PurgeError) as refused:
        consistency.purge_lineage(data, conf, tmp_path / "backup", strict=True)
    assert refused.value.acted == [conf.as_posix(), (data / "live/svc").as_posix()]
    assert (external / "fullchain1.pem").read_bytes() == b"old live"
    # the lenient mode other callers use keeps going and returns what it handled
    assert consistency.purge_lineage(data, conf, tmp_path / "backup2") == []


def test_forced_renewal_with_a_lineage_dir_symlinked_outside_the_tree_publishes_nothing(tmp_path):
    data, paths, scratch = forced_run(tmp_path)
    external = tmp_path / "external"
    (data / "archive/svc").rename(external)
    (data / "archive/svc").symlink_to(external)
    before = {path.name: path.read_bytes() for path in external.iterdir()}
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert (data / "archive/svc").is_symlink()
    assert {path.name: path.read_bytes() for path in external.iterdir()} == before
    assert (data / "live/svc").is_dir() and not (data / "live/svc").is_symlink()
    assert (data / "live/svc/fullchain.pem").read_bytes() == b"old live"
    assert (data / "live/svc/privkey.pem").read_bytes() == b"old key"
    assert "old conf" in (data / "renewal/svc.conf").read_text()
    assert any("Refusing to purge" in call.args[0] for call in log.error.call_args_list)
    assert not scratch.exists()


def test_forced_renewal_with_a_regular_file_in_place_of_a_live_link_rolls_back(tmp_path):
    data, paths, scratch = forced_run(tmp_path)
    live = paths.config_dir / "live/svc/privkey.pem"
    live.unlink()
    live.write_bytes(b"new privkey")
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert_published_nothing(data, scratch, log, "privkey")


@pytest.mark.parametrize("where", ["external", "other-lineage"])
def test_forced_renewal_with_a_live_link_resolving_outside_the_installed_archive_rolls_back(tmp_path, where):
    data, paths, scratch = forced_run(tmp_path)
    target = (tmp_path / "outside" / "cert.pem") if where == "external" else (data / "archive/other/cert1.pem")
    target.parent.mkdir(parents=True)
    target.write_bytes(b"foreign certificate")
    live = paths.config_dir / "live/svc/cert.pem"
    live.unlink()
    live.symlink_to(target)
    log = Mock()
    assert finalize_forced(tmp_path, paths, scratch, data, log) is False
    assert_published_nothing(data, scratch, log, "cert")
    assert target.read_bytes() == b"foreign certificate"


# --- the job: certbot-new.py wires a forced renewal through the scratch swap ---------------------------------------------------------------------------------------


@pytest.fixture
def job(tmp_path, monkeypatch):
    """certbot-new's definitions with the real scratch helpers; `certbot_new` is a double that writes a lineage into the config dir it is given."""
    module = _load_definitions()
    data = tmp_path / "data"
    write_lineage(data, "svc", {"fullchain": b"old live", "privkey": b"old key", "cert": b"old cert", "chain": b"old chain"})
    write_renewal_conf(data, "svc", "old conf")
    module.DATA_PATH = data
    module.CACHE_PATH = tmp_path / "cache"
    module.WORK_DIR = str(tmp_path / "work")
    module.LOGS_DIR = str(tmp_path / "logs")
    module.prepare_certbot_paths = certbot_concurrency.prepare_certbot_paths
    module.finalize_certbot_run = certbot_concurrency.finalize_certbot_run
    module.LOGGER = Mock()
    monkeypatch.delenv("LETS_ENCRYPT_CONCURRENT_REQUESTS", raising=False)
    module.config_dirs = []

    def order(returncode):
        def certbot_new(service, config, cmd_env, paths):
            module.config_dirs.append(paths.config_dir)
            if returncode == 0:
                write_lineage(paths.config_dir, service, {"fullchain": b"new fullchain", "privkey": b"new key", "cert": b"new cert", "chain": b"new chain"})
                write_renewal_conf(paths.config_dir, service, "new conf")
            return returncode

        module.certbot_new = certbot_new

    module.order = order
    return module


def forced_config(force_renew=True):
    return {
        "server_names": "svc",
        "wildcard": False,
        "email": "",
        "staging": False,
        "challenge": "http",
        "profile": "classic",
        "acme_server": "letsencrypt",
        "retries": 0,
        "force_renew": force_renew,
    }


def test_a_forced_renewal_that_fails_leaves_the_current_certificate(job):
    job.order(1)
    assert job.generate_certificate("svc", forced_config(), {}, concurrent_requests=False) is False
    assert_old_lineage_intact(job.DATA_PATH)
    assert job.config_dirs and job.DATA_PATH not in job.config_dirs


def test_a_forced_renewal_orders_into_scratch_and_replaces_the_lineage_once_it_succeeds(job):
    job.order(0)
    assert job.generate_certificate("svc", forced_config(), {}, concurrent_requests=False) is True
    assert job.DATA_PATH not in job.config_dirs
    assert (job.DATA_PATH / "live/svc/fullchain.pem").read_bytes() == b"new fullchain"
    assert (job.DATA_PATH / "archive/svc/fullchain1.pem").read_bytes() == b"new fullchain"
    assert "new conf" in (job.DATA_PATH / "renewal/svc.conf").read_text()
    assert not list(job.CACHE_PATH.glob("certbot-*"))


def test_an_order_that_cannot_be_published_is_a_failure_and_keeps_the_current_certificate(job, monkeypatch):
    job.order(0)
    failing_copy(monkeypatch)
    assert job.generate_certificate("svc", forced_config(), {}, concurrent_requests=False) is False
    assert_old_lineage_intact(job.DATA_PATH)


def test_an_unforced_order_still_writes_straight_into_the_live_tree(job):
    job.order(0)
    assert job.generate_certificate("svc", forced_config(force_renew=False), {}, concurrent_requests=False) is True
    assert job.config_dirs == [job.DATA_PATH]


def test_certbot_new_never_deletes_the_lineage_it_is_about_to_replace(job, monkeypatch, tmp_path):
    """The command itself: no `certbot delete` before the order, whatever the force flag."""
    job.certbot_delete = Mock(return_value=0)
    job.resolve_certbot_entrypoint = Mock(return_value=["certbot"])
    job.certbot_name_args = Mock(return_value=["-d", "svc"])
    job.select_account_id = Mock(return_value="")
    job.certbot_log_backup_flags = Mock(return_value=[])
    job.warn_profile_name_limit = Mock()
    job.stream_certbot = Mock(return_value=True)
    job.Popen = Mock(return_value=Mock(returncode=1))
    job.LOG_LEVEL = "INFO"
    job.JOBS_PATH = job.CACHE_PATH
    paths = certbot_concurrency.CertbotPaths(tmp_path / "scratch" / "config", tmp_path / "scratch" / "work", tmp_path / "scratch" / "logs")
    assert job.certbot_new("svc", forced_config(), {}, paths) == 1
    job.certbot_delete.assert_not_called()
    assert [call.args[0][1] for call in job.Popen.call_args_list] == ["certonly"]
