"""BW-2713: renewal confs keep running the BunkerWeb certbot hooks after the interpreter path changes.

certbot stores the hook command it was issued with and runs it through a shell on every renewal.
Since #4249 that command starts with the absolute scheduler interpreter, so an upgrade that moves the
interpreter (new Python minor, moved venv) would leave existing certificates calling a missing binary.
"""

import shlex
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import letsencrypt_utils as utils
from letsencrypt_consistency import refresh_hook_interpreters

JOBS = Path("/usr/share/bunkerweb/core/letsencrypt/jobs")
NEW = "/usr/bin/python3.12"


def conf(tmp_path, auth, cleanup, name="app.example.com", extra=""):
    path = tmp_path / "renewal" / f"{name}.conf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"# renew_before_expiry = 30 days\nversion = 5.0.0\n\n[renewalparams]\naccount = abc\nauthenticator = manual\n"
        f"manual_auth_hook = {auth}\nmanual_cleanup_hook = {cleanup}\nserver = https://acme-v02.api.letsencrypt.org/directory\n{extra}"
    )
    return path


def hooks(path):
    values = dict(line.split(" = ", 1) for line in path.read_text().splitlines() if line.startswith("manual_"))
    return {key: shlex.split(value) for key, value in values.items()}


def test_a_moved_interpreter_is_rewritten_in_both_hooks(tmp_path):
    path = conf(tmp_path, f"/usr/bin/python3.11 {JOBS}/certbot-auth.py", f"/usr/bin/python3.11 {JOBS}/certbot-cleanup.py")
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert hooks(path) == {"manual_auth_hook": [NEW, f"{JOBS}/certbot-auth.py"], "manual_cleanup_hook": [NEW, f"{JOBS}/certbot-cleanup.py"]}
    assert "account = abc" in path.read_text()


def test_a_bare_script_path_from_before_4249_gets_the_interpreter(tmp_path):
    path = conf(tmp_path, f"{JOBS}/certbot-auth.py", f"{JOBS}/certbot-cleanup.py")
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert hooks(path)["manual_auth_hook"] == [NEW, f"{JOBS}/certbot-auth.py"]


@pytest.mark.parametrize(
    "prefix", ["/srv/hooks/", "/usr/bin/python3 /srv/hooks/", "/old/core/letsencrypt/jobs/", "/opt/ops/python3 /old/core/letsencrypt/jobs/"]
)
def test_a_same_named_script_elsewhere_is_an_operator_hook_and_stays_untouched(tmp_path, prefix):
    path = conf(tmp_path, f"{prefix}certbot-auth.py", f"{prefix}certbot-cleanup.py")
    before = path.read_bytes()
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == []
    assert path.read_bytes() == before


def test_only_the_bunkerweb_hook_of_a_mixed_conf_is_rewritten(tmp_path):
    path = conf(tmp_path, f"/usr/bin/python3.11 {JOBS}/certbot-auth.py", "/srv/hooks/certbot-cleanup.py")
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert hooks(path) == {"manual_auth_hook": [NEW, f"{JOBS}/certbot-auth.py"], "manual_cleanup_hook": ["/srv/hooks/certbot-cleanup.py"]}


@pytest.mark.parametrize("wrapper", ["/opt/operator/run-hook", "python3"])
def test_an_operator_command_calling_the_bunkerweb_script_is_preserved(tmp_path, wrapper):
    path = conf(tmp_path, f"{wrapper} {JOBS}/certbot-auth.py", f"{JOBS}/certbot-cleanup.py")
    before = path.read_bytes()
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert path.read_bytes() == before.replace(b"manual_cleanup_hook = ", f"manual_cleanup_hook = {NEW} ".encode())


def test_only_hook_lines_in_renewalparams_are_updated(tmp_path):
    path = conf(tmp_path, f"{JOBS}/certbot-auth.py", "/srv/cleanup", extra=f"[[webroot_map]]\nmanual_auth_hook = {JOBS}/certbot-auth.py\n")
    before = path.read_bytes()
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert path.read_bytes() == before.replace(b"manual_auth_hook = ", f"manual_auth_hook = {NEW} ".encode(), 1)


def test_refresh_preserves_line_endings_and_missing_final_newline(tmp_path):
    path = conf(tmp_path, f"{JOBS}/certbot-auth.py", "/srv/cleanup")
    before = path.read_bytes().rstrip(b"\n").replace(b"\n", b"\r\n")
    path.write_bytes(before)
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert path.read_bytes() == before.replace(b"manual_auth_hook = ", f"manual_auth_hook = {NEW} ".encode())


def test_current_hooks_are_not_rewritten_and_a_second_pass_is_a_no_op(tmp_path):
    path = conf(tmp_path, f"/usr/bin/python3.11 {JOBS}/certbot-auth.py", f"/usr/bin/python3.11 {JOBS}/certbot-cleanup.py")
    refresh_hook_interpreters(tmp_path, NEW, JOBS)
    before = path.read_bytes()
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == []
    assert path.read_bytes() == before


def test_an_interpreter_path_with_a_space_round_trips(tmp_path):
    odd = "/opt/bw python/bin/python3.12"
    path = conf(tmp_path, f"/usr/bin/python3.11 {JOBS}/certbot-auth.py", f"/usr/bin/python3.11 {JOBS}/certbot-cleanup.py")
    assert refresh_hook_interpreters(tmp_path, odd, JOBS) == ["app.example.com"]
    assert hooks(path)["manual_auth_hook"] == [odd, f"{JOBS}/certbot-auth.py"]
    assert refresh_hook_interpreters(tmp_path, odd, JOBS) == []


@pytest.mark.parametrize("hook", ["/usr/local/bin/my-auth.sh", "/usr/bin/python3 /srv/hooks/certbot-auth.py.bak", "/srv/certbot-auth.sh --flag"])
def test_an_operator_hook_is_left_alone(tmp_path, hook):
    path = conf(tmp_path, hook, hook)
    before = path.read_bytes()
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == []
    assert path.read_bytes() == before


def test_unreadable_and_hookless_confs_do_not_stop_the_others(tmp_path):
    (tmp_path / "renewal").mkdir()
    (tmp_path / "renewal" / "binary.example.com.conf").write_bytes(b"\xff\xfe")
    hookless = tmp_path / "renewal" / "dns.example.com.conf"
    hookless.write_text("[renewalparams]\nauthenticator = dns-cloudflare\n")
    path = conf(tmp_path, f"{JOBS}/certbot-auth.py", f"{JOBS}/certbot-cleanup.py")
    assert refresh_hook_interpreters(tmp_path, NEW, JOBS) == ["app.example.com"]
    assert hooks(path)["manual_auth_hook"][0] == NEW
    assert hookless.read_text() == "[renewalparams]\nauthenticator = dns-cloudflare\n"


def test_the_job_start_repair_rewrites_and_persists_the_hooks(tmp_path, monkeypatch):
    monkeypatch.setattr(utils, "sys_executable", NEW)
    monkeypatch.setattr(utils, "LETSENCRYPT_JOBS_PATH", JOBS)
    monkeypatch.setattr(utils, "le_cache_write_lock", lambda: __import__("contextlib").nullcontext())
    path = conf(tmp_path, f"/usr/bin/python3.11 {JOBS}/certbot-auth.py", f"/usr/bin/python3.11 {JOBS}/certbot-cleanup.py")
    (tmp_path / "live" / "app.example.com").mkdir(parents=True)
    job = SimpleNamespace(
        restore_ok=True, cache_dir=Mock(return_value=(True, "")), db=SimpleNamespace(get_job_cache_file=Mock(return_value=None)), job_name="letsencrypt"
    )
    utils.sanitize_and_persist(job, tmp_path, Mock())
    assert hooks(path)["manual_auth_hook"][0] == NEW
    job.cache_dir.assert_called_once_with(tmp_path)
