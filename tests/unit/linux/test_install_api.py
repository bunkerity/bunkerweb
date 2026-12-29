"""install-bunkerweb.sh leaves a host whose scheduler, API, workers and web UI work together.

The scheduler and the UI work through the API since 1.7, so the script runs one wherever it runs a scheduler. The whole
script is sourced for the topology tests (its phases replaced by echoes); the configure steps are lifted.
"""

import pytest

from _installer_single import installer_text
from _t7_helpers import bash, function, retarget

TOKEN = "operator-token-0123456789"

MAIN_STUBS = r"""
for name in check_root detect_os tui_init detect_architecture ask_deployment_platform check_supported_os \
    _bw_state_load_and_prompt check_existing_installation show_rhel_database_warning show_debian_database_warning \
    ask_user_preferences check_ports _bw_phase_done _bw_state_clear install_nginx_debian ensure_job_broker \
    install_redis install_database apply_ui_host_config create_ui_admin_user write_default_variables_env_template \
    write_default_scheduler_env_template write_default_api_env_template set_config_kv apply_optional_integrations \
    show_final_info configure_worker_api_whitelist run_cmd ensure_config_file systemctl; do
    eval "$name() { :; }"
done
install_bunkerweb_debian() { env | grep '^SERVICE_' | sort; }
report() { echo "configure=$1 api_deferred=$FULL_API_DEFERRED"; }
configure_full_config() { report full; }
configure_manager_api_defaults() { report manager; }
start_manager_ui() { :; }
DISTRO_ID=debian
main
"""


def _main(tmp_path, *args):
    script = tmp_path / "installer.sh"
    script.write_text(installer_text().removesuffix('main "$@"\n'), encoding="utf-8")
    result = bash(f'source "{script}" --yes --no-tui "$@"\n{MAIN_STUBS}', *args, env={"PATH": "/usr/bin:/bin"})
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout + result.stderr


@pytest.mark.parametrize("args", [(), ("--scheduler-only", "--instances", "10.0.0.5")], ids=["full", "scheduler"])
def test_a_host_that_runs_a_scheduler_gets_its_api(tmp_path, args):
    assert "SERVICE_API=yes\n" in _main(tmp_path, *args)


@pytest.mark.parametrize(
    "args, configure",
    [(("--dns-resolvers", "1.1.1.1"), "full"), (("--manager", "--instances", "10.0.0.5"), "manager")],
    ids=["deferred-full", "manager"],
)
def test_a_deferred_start_defers_the_api_and_remembers_it(tmp_path, args, configure):
    output = _main(tmp_path, *args)
    assert "SERVICE_SCHEDULER=no\n" in output
    # postinstall must not start it before the settings are written; the configure step does
    assert "SERVICE_API=no\n" in output
    assert f"configure={configure} api_deferred=yes" in output
    assert "--no-api" not in output


@pytest.mark.parametrize(
    "args",
    [(), ("--dns-resolvers", "1.1.1.1"), ("--manager", "--instances", "10.0.0.5"), ("--scheduler-only", "--instances", "10.0.0.5")],
    ids=["full", "deferred-full", "manager", "scheduler"],
)
def test_no_api_is_honoured_and_warned_about(tmp_path, args):
    output = _main(tmp_path, *args, "--no-api")
    assert "SERVICE_API=no\n" in output and "api_deferred=yes" not in output
    assert "need the API of another host" in output and "API_URL and API_TOKEN" in output


@pytest.mark.parametrize("args", [("--worker", "--manager-ip", "10.0.0.5"), ("--ui-only",)], ids=["worker", "ui"])
def test_a_host_without_a_scheduler_is_left_as_it_was(tmp_path, args):
    output = _main(tmp_path, *args)
    assert "SERVICE_API=" not in output and "need the API of another host" not in output


def _configure(tmp_path, name, state):
    """Run a real configure step and return the services it (re)starts, in order, with the files it wrote."""
    (tmp_path / "etc/bunkerweb").mkdir(parents=True)
    conf = tmp_path / "etc/bunkerweb/variables.env"
    conf.write_text("SERVER_NAME=\n", encoding="utf-8")
    functions = "\n".join(function(installer_text(), part) for part in ("set_config_kv", name))
    stubs = "\n".join(
        f"{part}() {{ :; }}"
        for part in ("print_status", "print_warning", "write_default_variables_env_template", "ensure_config_file", "apply_optional_integrations", "sleep")
    )
    stubs += '\nsvc_restart_or_start() { echo "$1"; }\nrun_cmd() { echo "$*"; }\nsystemctl() { :; }'
    stubs += "\nextract_first_ipv4() { echo 192.0.2.10; }"
    result = bash(f"{retarget(functions, tmp_path, '/etc/bunkerweb')}\n{stubs}\n{state}\n{name}")
    assert result.returncode == 0, result.stderr
    api_env = tmp_path / "etc/bunkerweb/api.env"
    return result.stdout.splitlines(), conf.read_text(encoding="utf-8"), api_env.read_text(encoding="utf-8") if api_env.exists() else ""


@pytest.mark.parametrize("name", ["configure_full_config", "configure_manager_api_defaults"])
def test_a_deferred_api_starts_before_the_scheduler(tmp_path, name):
    started = _configure(tmp_path, name, "ENABLE_WIZARD=yes; FULL_API_DEFERRED=yes; FULL_START_DEFERRED=yes")[0]
    order = [line.split()[-1] if "scheduler" not in line else "bunkerweb-scheduler" for line in started]
    assert order.index("bunkerweb-api") < order.index("bunkerweb-scheduler")


@pytest.mark.parametrize("wizard", ["yes", "no"])
def test_a_deferred_full_stack_starts_with_its_web_ui(tmp_path, wizard):
    # --no-wizard with "no" to the API HTTPS question used to leave every service stopped
    started = _configure(tmp_path, "configure_full_config", f"ENABLE_WIZARD={wizard}; API_LISTEN_HTTPS_INPUT=no; FULL_START_DEFERRED=yes")[0]
    assert {"bunkerweb", "bunkerweb-scheduler", "bunkerweb-worker", "bunkerweb-worker-heavy", "bunkerweb-ui"} <= set(started)


def test_a_full_install_without_web_ui_keeps_it_stopped(tmp_path):
    started = _configure(tmp_path, "configure_full_config", "ENABLE_WIZARD=no; SERVICE_UI=no; FULL_START_DEFERRED=yes")[0]
    assert "bunkerweb-scheduler" in started and "bunkerweb-ui" not in started


@pytest.mark.parametrize(
    "listen, url, allowed",
    [
        ("API_LISTEN_PORT_INPUT=9999", "http://127.0.0.1:9999", None),
        ("API_LISTEN_ADDR_INPUT=0.0.0.0; API_LISTEN_PORT_INPUT=9999", "http://127.0.0.1:9999", None),
        ("API_LISTEN_ADDR_INPUT=192.0.2.10", "http://192.0.2.10:8888", "127.0.0.1 192.0.2.10"),
        ("API_LISTEN_ADDR_INPUT=0.0.0.0", None, None),
    ],
    ids=["port", "any-address-port", "address", "any-address"],
)
def test_the_scheduler_and_ui_follow_a_custom_api_listener(tmp_path, listen, url, allowed):
    _, conf, api_env = _configure(tmp_path, "configure_full_config", f"ENABLE_WIZARD=yes; SERVICE_API=yes; {listen}")
    assert (f"API_URL={url}\n" in conf) if url else ("API_URL=" not in conf)
    assert (f"WHITELIST_IPS={allowed}\n" in api_env) if allowed else ("WHITELIST_IPS" not in api_env)
