"""A package install or upgrade leaves the scheduler and the API of one host with the same, non-empty API_TOKEN.

The tests source postinstall.sh in library mode, with /etc/bunkerweb moved under a temporary root, and run the shipped
token step against fake systemctl, chown and setpriv.
"""

import re
import subprocess

import pytest

from _installer_single import installer_text
from _t7_helpers import BASH, bash, block, function, retarget, source
from test_postinstall_topology import FAKE_SYSTEMCTL, POSTINSTALL
from test_rootfs_link_hardening import SAFE_FS

SCRIPT = POSTINSTALL.read_text(encoding="utf-8")
TOKEN = "operator-token-0123456789"


def _run(tmp_path, *, env=None, upgrade=False, marker=None, enabled=()):
    shim = tmp_path / "shim"
    shim.mkdir(exist_ok=True)
    for name, body in (
        ("systemctl", FAKE_SYSTEMCTL),
        ("chown", "#!/bin/bash\nexit 0\n"),
        ("setpriv", '#!/bin/bash\nwhile [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n'),
    ):
        (shim / name).write_text(body, encoding="utf-8")
        (shim / name).chmod(0o755)
    (tmp_path / "etc/bunkerweb").mkdir(parents=True, exist_ok=True)
    lib = tmp_path / "postinstall.sh"
    lib.write_text(retarget(SCRIPT, tmp_path, "/etc/bunkerweb"), encoding="utf-8")
    flag = tmp_path / "upgrade-flow"
    if upgrade:
        flag.touch()
    if marker:
        (tmp_path / "INSTALL_TYPE").write_text(f"{marker}\n", encoding="utf-8")

    if "provision_api_token()" in SCRIPT:
        step = "provision_api_token"
    else:  # POSTINSTALL_SH pointing at the script before the fix, where the step was top-level code
        pattern = r"^# Resolve a single shared API_TOKEN.*?(?=^do_and_check_cmd systemctl daemon-reload)"
        step = retarget(block(SCRIPT, pattern, "token step"), tmp_path, "/etc/bunkerweb")
    program = f'source "{lib}"\nsource "{SAFE_FS}"\nset -o pipefail\nresolve_topology\n{step}\n'

    child = {
        "PATH": f"{shim}:/usr/bin:/bin",
        "BW_POSTINSTALL_LIB_ONLY": "1",
        "BW_UPGRADE_FLAG": str(flag),
        "INSTALL_TYPE_MARKER": str(tmp_path / "INSTALL_TYPE"),
        "FAKE_SYSTEMCTL_LOG": str(tmp_path / "systemctl.log"),
        "FAKE_ENABLED": " ".join(enabled),
        "FAKE_ACTIVE": "",
        "FAKE_UNIT_FILES": "",
    } | (env or {})
    result = subprocess.run([BASH, "-c", program], capture_output=True, text=True, env=child, check=False, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout + result.stderr


def _conf(tmp_path, name="variables.env"):
    return tmp_path / "etc/bunkerweb" / name


def _seed(tmp_path, text, name="variables.env"):
    _conf(tmp_path, name).parent.mkdir(parents=True, exist_ok=True)
    _conf(tmp_path, name).write_text(text, encoding="utf-8")


def _tokens(tmp_path):
    return re.findall(r"^API_TOKEN=(.*)$", _conf(tmp_path).read_text(encoding="utf-8"), re.M)


def _assert_generated(tmp_path, output):
    (token,) = _tokens(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{64}", token)
    assert token not in output
    assert _conf(tmp_path).stat().st_mode & 0o777 == 0o660


@pytest.mark.parametrize(
    "env",
    [
        {"UI_WIZARD": "no"},
        {"MANAGER_MODE": "yes", "UI_WIZARD": "no"},
        {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "yes", "SERVICE_UI": "no"},
        {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "no"},  # install-bunkerweb.sh deferring a full stack
        {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "no", "SERVICE_UI": "yes", "SERVICE_API": "yes"},
    ],
    ids=["standalone", "manager", "scheduler", "deferred-full", "ui-with-api"],
)
@pytest.mark.parametrize("seed", [None, "SERVER_NAME=\nAPI_TOKEN=\nHTTP_PORT=80\n"], ids=["no-file", "empty-token"])
def test_fresh_install_gives_a_token_where_the_api_runs(tmp_path, env, seed):
    if seed:
        _seed(tmp_path, seed)
    _assert_generated(tmp_path, _run(tmp_path, env=env))
    assert "SERVER_NAME=" in _conf(tmp_path).read_text(encoding="utf-8")


def test_created_file_is_the_dummy_file_of_start_sh(tmp_path):
    _run(tmp_path)
    start = function(source("src/linux/scripts/start.sh"), "start")
    dummy = block(start, r'echo "# remove IS_LOADING.*?bw_create_file', "dummy file")
    expected = [line for line in re.findall(r'echo "(.*?)"', dummy) if line != "API_TOKEN="]
    created = _conf(tmp_path).read_text(encoding="utf-8").splitlines()
    assert created[:-1] == expected and created[-1].startswith("API_TOKEN=")


OTHER_HOSTS = {
    "worker": {"WORKER_MODE": "yes"},
    "ui": {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "no", "SERVICE_UI": "yes"},
    "api": {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "no", "SERVICE_UI": "no", "SERVICE_API": "yes"},
    "external-scheduler": {"SERVICE_SCHEDULER": "no"},
}


@pytest.mark.parametrize("env", OTHER_HOSTS.values(), ids=OTHER_HOSTS)
@pytest.mark.parametrize("seed", [None, "SERVER_NAME=\nAPI_TOKEN=\n", "SERVER_NAME=\n"], ids=["no-file", "empty-token", "no-line"])
def test_no_token_is_invented_for_a_host_that_talks_to_another(tmp_path, env, seed):
    if seed:
        _seed(tmp_path, seed)
    _run(tmp_path, env=env)
    assert (_conf(tmp_path).read_text(encoding="utf-8") if _conf(tmp_path).exists() else None) == seed


@pytest.mark.parametrize("marker", ["full", "manager", "scheduler", None])
def test_upgrade_repairs_an_empty_token(tmp_path, marker):
    _seed(tmp_path, "SERVER_NAME=www.example.com\nAPI_TOKEN=\n")
    _assert_generated(tmp_path, _run(tmp_path, upgrade=True, marker=marker, enabled=("bunkerweb-scheduler",)))
    assert "SERVER_NAME=www.example.com\n" in _conf(tmp_path).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "marker, enabled",
    [
        ("worker", ("bunkerweb-scheduler",)),
        ("ui", ()),
        ("api", ()),
        (None, ()),
        ("full", ()),
    ],
    ids=["worker", "ui", "api", "legacy-instance", "scheduler-disabled"],
)
def test_upgrade_leaves_the_empty_token_of_a_host_without_a_scheduler(tmp_path, marker, enabled):
    _seed(tmp_path, "API_TOKEN=\n")
    _run(tmp_path, upgrade=True, marker=marker, enabled=enabled)
    assert _tokens(tmp_path) == [""]


@pytest.mark.parametrize(
    "name, line",
    [("scheduler.env", "API_TOKEN=own\n"), ("scheduler.env", "API_URL=http://10.0.0.5:8888\n")],
    ids=["scheduler-token", "remote-api"],
)
def test_a_per_service_token_or_a_remote_api_is_left_alone(tmp_path, name, line):
    _seed(tmp_path, "API_TOKEN=\n")
    _seed(tmp_path, line, name)
    _run(tmp_path)
    assert _tokens(tmp_path) == [""]


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.10:8888",
        "http://localhost.example.org:8888",
        "http://127.0.0.1.example.org",
        "http://localhost@10.0.0.5:8888",
        "http://[::10]:8888",
        "http://10.0.0.5:8888/?next=//127.0.0.1",
    ],
)
def test_an_api_that_only_looks_local_is_remote(tmp_path, url):
    _seed(tmp_path, f"API_TOKEN=\nAPI_URL={url}\n")
    _run(tmp_path)
    assert _tokens(tmp_path) == [""]


@pytest.mark.parametrize("url", ["", "http://127.0.0.1:8888", '"http://LocalHost"', "https://user:pass@localhost:8888/api", "http://[::1]:8888"])
def test_an_api_on_this_host_gets_a_token(tmp_path, url):
    _seed(tmp_path, f"API_TOKEN=\nAPI_URL={url}\n")
    _assert_generated(tmp_path, _run(tmp_path))


def test_an_existing_token_is_kept(tmp_path):
    _seed(tmp_path, "API_TOKEN=\nAPI_TOKEN=already-there\n")
    _run(tmp_path, env={"API_TOKEN": TOKEN}, upgrade=True, marker="full", enabled=("bunkerweb-scheduler",))
    assert _tokens(tmp_path) == ["", "already-there"]


@pytest.mark.parametrize("env", [{}, {"WORKER_MODE": "yes"}], ids=["standalone", "worker"])
@pytest.mark.parametrize("seed", [None, "API_TOKEN=\n"], ids=["no-file", "empty-token"])
def test_the_operator_token_from_the_environment_is_used(tmp_path, env, seed):
    if seed:
        _seed(tmp_path, seed)
    output = _run(tmp_path, env=env | {"API_TOKEN": TOKEN})
    assert _tokens(tmp_path) == [TOKEN]
    assert TOKEN not in output


@pytest.mark.parametrize("content", ["API_TOKEN=\n", "SERVER_NAME=\n", None], ids=["empty-token", "no-line", "dangling"])
def test_a_link_is_never_written_through(tmp_path, content):
    target = tmp_path / "target"
    if content is not None:
        target.write_text(content, encoding="utf-8")
    _conf(tmp_path).parent.mkdir(parents=True)
    _conf(tmp_path).symlink_to(target)
    assert "symbolic link" in _run(tmp_path)
    assert _conf(tmp_path).is_symlink()
    assert (target.read_text(encoding="utf-8") if target.exists() else None) == content


def test_the_installer_keeps_the_token_of_a_manager(tmp_path):
    """install-bunkerweb.sh configures a manager after the package gave it its token, and may run again later."""
    _seed(tmp_path, f"SERVER_NAME=\nAPI_TOKEN={TOKEN}\n")
    functions = "\n".join(function(installer_text(), name) for name in ("set_config_kv", "configure_manager_api_defaults"))
    stubs = "extract_first_ipv4() { echo 192.0.2.10; }\n" + "\n".join(
        f"{name}() {{ :; }}"
        for name in ("print_status", "print_warning", "write_default_variables_env_template", "apply_optional_integrations", "run_cmd", "sleep", "systemctl")
    )
    result = bash(f"{retarget(functions, tmp_path, '/etc/bunkerweb')}\n{stubs}\nconfigure_manager_api_defaults")
    assert result.returncode == 0, result.stderr
    assert "API_LISTEN_IP=0.0.0.0" in _conf(tmp_path).read_text(encoding="utf-8")
    assert _tokens(tmp_path) == [TOKEN]


def _upgrade_16(tmp_path, variables, api, *, env=None, marker=None, enabled=("bunkerweb-scheduler",)):
    """A bare apt/dnf upgrade of a 1.6 host: the token lives in api.env alone."""
    if variables is not None:
        _seed(tmp_path, variables)
    _seed(tmp_path, api, "api.env")
    return _run(tmp_path, env=env, upgrade=True, marker=marker, enabled=enabled)


def _variables(tmp_path):
    return _conf(tmp_path).read_text(encoding="utf-8") if _conf(tmp_path).exists() else None


def _urls(tmp_path):
    return re.findall(r"^API_URL=(.*)$", _variables(tmp_path), re.M)


@pytest.mark.parametrize(
    "variables",
    [None, "SERVER_NAME=www.example.com", "SERVER_NAME=www.example.com\nAPI_TOKEN=\n"],
    ids=["no-file", "no-newline", "empty-token"],
)
@pytest.mark.parametrize(
    "api, token",
    [(f"API_TOKEN={TOKEN}\n", TOKEN), (f'API_TOKEN=old\nAPI_TOKEN="{TOKEN}"', f'"{TOKEN}"')],
    ids=["plain", "last-line-quoted"],
)
def test_an_upgrade_takes_the_token_of_api_env(tmp_path, variables, api, token):
    # The operator's environment does not override it: api.env is what the API reads.
    output = _upgrade_16(tmp_path, variables, api, env={"API_TOKEN": "from-the-environment"})
    assert _tokens(tmp_path) == [token] and _urls(tmp_path) == []
    assert TOKEN not in output
    assert _conf(tmp_path).stat().st_mode & 0o777 == 0o660
    if variables:
        assert "SERVER_NAME=www.example.com\n" in _variables(tmp_path)


@pytest.mark.parametrize(
    "variables, kwargs",
    [
        ("API_TOKEN=\nAPI_URL=http://10.0.0.5:8888\n", {}),
        ("API_TOKEN=\n", {"env": {"SERVICE_API": "no"}}),
        ("API_TOKEN=\n", {"marker": "worker"}),
        ("API_TOKEN=\n", {"marker": "api"}),
        ("API_TOKEN=\n", {"marker": "ui"}),
        ("API_TOKEN=\n", {"env": {"SERVICE_BUNKERWEB": "no", "SERVICE_SCHEDULER": "no", "SERVICE_UI": "yes", "SERVICE_API": "yes"}}),
        ("API_TOKEN=\n", {"enabled": ()}),
    ],
    ids=["remote-api", "no-api", "worker", "api-only", "ui", "ui-with-api", "no-scheduler"],
)
def test_the_token_of_api_env_stays_there_where_it_does_not_apply(tmp_path, variables, kwargs):
    output = _upgrade_16(tmp_path, variables, f"API_TOKEN={TOKEN}\nLISTEN_PORT=9999\n", **kwargs)
    assert _variables(tmp_path) == variables
    assert TOKEN not in output


def test_two_different_tokens_are_reported_and_left(tmp_path):
    output = _upgrade_16(tmp_path, "API_TOKEN=the-instance-token\n", f"API_TOKEN={TOKEN}\n")
    (warning,) = [line for line in output.splitlines() if "must be equal" in line]
    assert "/etc/bunkerweb/variables.env" in warning and "/etc/bunkerweb/api.env" in warning
    assert TOKEN not in output and "the-instance-token" not in output
    assert _variables(tmp_path) == "API_TOKEN=the-instance-token\n"


@pytest.mark.parametrize(
    "variables, env",
    [(f"API_TOKEN={TOKEN}\n", {}), ("API_TOKEN=other\nAPI_URL=http://10.0.0.5:8888\n", {}), ("API_TOKEN=other\n", {"SERVICE_API": "no"})],
    ids=["equal", "remote-api", "no-api"],
)
def test_no_token_warning(tmp_path, variables, env):
    assert "must be equal" not in _upgrade_16(tmp_path, variables, f"API_TOKEN={TOKEN}\n", env=env)
    assert _variables(tmp_path) == variables


@pytest.mark.parametrize(
    "listen, url",
    [
        ("LISTEN_ADDR=127.0.0.1\nLISTEN_PORT=8888\n", None),
        ("LISTEN_PORT=9999\n", "http://127.0.0.1:9999"),
        ("LISTEN_ADDR=0.0.0.0\n", None),
        ("LISTEN_ADDR=0.0.0.0\nLISTEN_PORT=9999\n", "http://127.0.0.1:9999"),
        ("LISTEN_ADDR=192.0.2.10\n", "http://192.0.2.10:8888"),
        ("API_LISTEN_ADDR=192.0.2.10\nLISTEN_ADDR=127.0.0.1\n", "http://192.0.2.10:8888"),
        ("LISTEN_ADDR=::\n", "http://[::1]:8888"),
        ("LISTEN_PORT=9999\nAPI_SSL_ENABLED=yes\n", None),
        ("LISTEN_PORT=9999\nSSL_ENABLED=True\n", None),
        ("LISTEN_PORT=9999 # mine\n", None),
    ],
    ids=["default", "port", "any-address", "any-address-port", "address", "api-prefixed", "any-ipv6", "tls", "tls-short-name", "malformed"],
)
def test_an_upgrade_points_the_scheduler_at_a_custom_api_listener(tmp_path, listen, url):
    output = _upgrade_16(tmp_path, "SERVER_NAME=\n", f"API_TOKEN={TOKEN}\n{listen}")
    assert _tokens(tmp_path) == [TOKEN]
    assert _urls(tmp_path) == ([url] if url else [])
    assert ("WHITELIST_IPS" in output) is bool(url and "192.0.2.10" in url)


def test_an_api_url_of_the_operator_is_kept(tmp_path):
    _upgrade_16(tmp_path, "API_URL=http://127.0.0.1:7777\n", f"API_TOKEN={TOKEN}\nLISTEN_PORT=9999\n")
    assert _urls(tmp_path) == ["http://127.0.0.1:7777"] and _tokens(tmp_path) == [TOKEN]


def test_a_custom_listener_without_a_token_in_api_env_gets_both(tmp_path):
    _assert_generated(tmp_path, _upgrade_16(tmp_path, "SERVER_NAME=\n", "LISTEN_PORT=9999\n"))
    assert _urls(tmp_path) == ["http://127.0.0.1:9999"]


@pytest.mark.parametrize("variables, warned", [("", True), ("API_URL=http://127.0.0.1:9999\n", False)], ids=["no-url", "url-set"])
def test_a_custom_listener_beside_an_existing_token_is_reported(tmp_path, variables, warned):
    variables += f"API_TOKEN={TOKEN}\n"
    output = _upgrade_16(tmp_path, variables, "LISTEN_PORT=9999\n")
    assert ("set API_URL=http://127.0.0.1:9999" in output) is warned
    assert TOKEN not in output and _variables(tmp_path) == variables


@pytest.mark.parametrize("ui, shared", [("", False), ("API_TOKEN=the-token-of-the-other-host\n", True)], ids=["no-token", "own-token"])
def test_a_token_is_not_shared_with_a_web_ui_that_uses_a_remote_api(tmp_path, ui, shared):
    _seed(tmp_path, f"API_URL=http://10.0.0.5:8888\n{ui}", "ui.env")
    _upgrade_16(tmp_path, "SERVER_NAME=\n", f"API_TOKEN={TOKEN}\n")
    assert _tokens(tmp_path) == ([TOKEN] if shared else [])
