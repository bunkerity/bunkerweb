"""The installer never asks for the server IP: it picks one and prints one static note under the URLs."""

import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
from _installer_single import installer_text
from _t7_helpers import BASH, function

# dev keeps the network helpers in their own installer part; 1.7 has one file, so the same slice is cut out of it.
_TEXT = installer_text()
_NETWORK_DIR = tempfile.TemporaryDirectory(prefix="installer-network-")
NETWORK_PART = Path(_NETWORK_DIR.name) / "network.sh"
NETWORK_PART.write_text(
    _TEXT[_TEXT.index("# Loose 4-octet IPv4 shape check") : _TEXT.index("should_apply_redis_config() {")],
    encoding="utf-8",
)
PRIMARY = "10.0.0.5"

# `ip -4 addr show scope global` of a Docker host: the real NIC first, then bridges and a second NIC.
ADDRESSES = {
    "eth0": PRIMARY,
    "docker0": "172.17.0.1",
    "br-1a2b3c4d5e6f": "172.18.0.1",
    "veth9f8e7d": "172.19.0.9",
    "virbr0": "192.168.122.1",
    "eth1": "203.0.113.7",
    "eth0.100": "192.168.100.2",
    "wg0": "10.8.0.1",
    "eth2": "169.254.7.7",
}


def _ip_stub(addresses: dict[str, str], route_get: str | None = f"192.0.2.1 via 10.0.0.1 dev eth0 src {PRIMARY} uid 1000", route_default: str = "") -> str:
    """A shell `ip` that answers the three queries the installer makes. `route_get=None` is "Network is unreachable" (no default route)."""
    lines = "\n".join(f"    inet {ip}/24 brd 0.0.0.0 scope global {iface}" for iface, ip in addresses.items())
    get = f'echo "{route_get}"' if route_get is not None else "return 2"
    return f"""ip() {{
    case "$*" in
        "-4 route get 192.0.2.1") {get} ;;
        "-4 route show default") cat <<'EOF'
{route_default}
EOF
        ;;
        "-4 addr show scope global") cat <<'EOF'
{lines}
EOF
        ;;
    esac
}}"""


def _bash(script: str, cwd: Path | None = None, path: str = "/usr/bin:/bin") -> subprocess.CompletedProcess:
    """Run `script` in bash under `set -e`, the only shell option the installer sets (05-globals.sh)."""
    return subprocess.run([BASH, "-c", "set -e\n" + script], capture_output=True, text=True, check=False, timeout=30, cwd=cwd, env={"PATH": path})


def _resolve(
    server_ip: str = "",
    interactive: str = "yes",
    addresses: dict[str, str] | None = None,
    stub: str | None = None,
    cwd: Path | None = None,
    path: str = "/usr/bin:/bin",
    extra: str = "",
) -> dict[str, Any]:
    """Run the real resolve_display_server_ip with `ip` stubbed; any prompt helper that gets called shows up in the output."""
    stub = _ip_stub(ADDRESSES if addresses is None else addresses) if stub is None else stub
    script = f"""
source '{NETWORK_PART}'
print_warning() {{ printf 'WARN: %s\\n' "$*" >&2; }}
tui_section() {{ echo "PROMPT:tui_section"; }}
tui_menu() {{ echo "PROMPT:tui_menu"; }}
tui_input() {{ echo "PROMPT:tui_input"; return 1; }}
tui_msgbox() {{ echo "PROMPT:tui_msgbox"; }}
{stub}
{extra}
INTERACTIVE_MODE='{interactive}'
SERVER_IP_INPUT="${{TEST_SERVER_IP-}}"
resolve_display_server_ip < /dev/null
echo "IP=$RESOLVED_SERVER_IP"
"""
    result = subprocess.run(
        [BASH, "-c", "set -e\n" + script],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        cwd=cwd,
        env={"PATH": path, "TEST_SERVER_IP": server_ip},
    )
    assert result.returncode == 0, result.stderr
    fields: dict[str, Any] = dict(line.split("=", 1) for line in result.stdout.splitlines() if line.startswith("IP="))
    fields["prompts"] = [line for line in result.stdout.splitlines() if line.startswith("PROMPT:")]
    fields["stderr"] = result.stderr
    return fields


@pytest.mark.parametrize("interactive", ["yes", "no"])
def test_several_addresses_never_prompt_and_use_the_primary(interactive):
    got = _resolve(interactive=interactive)
    assert got["prompts"] == []
    assert got["IP"] == PRIMARY


def test_no_address_at_all_leaves_the_placeholder_to_the_callers():
    got = _resolve(addresses={})
    assert got["prompts"] == []
    assert got["IP"] == PRIMARY  # the kernel's source address answers even when `ip addr` lists nothing


def test_missing_ip_does_not_abort(tmp_path):
    """No `ip` on PATH: `hostname -I` answers, and with neither the result is empty. Never an abort under `set -e`."""
    got = _resolve(stub="", path=str(tmp_path), extra="hostname() { echo '10.1.1.1 203.0.113.9'; }")
    assert got["IP"] == "10.1.1.1"
    got = _resolve(stub="", path=str(tmp_path))
    assert got["IP"] == ""


def test_failing_ip_does_not_abort():
    got = _resolve(stub="ip() { return 1; }")
    assert got["prompts"] == []
    assert got["IP"] == ""


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("198.51.100.9", "198.51.100.9"),
        ("host 198.51.100.9 ignored", "198.51.100.9"),
        ("  bw.example.com  ", "bw.example.com"),
        ("a" * 253, "a" * 253),
    ],
)
def test_server_ip_option_wins(given, expected):
    got = _resolve(server_ip=given)
    assert got["prompts"] == []
    assert got["IP"] == expected


@pytest.mark.parametrize(
    "given",
    ["a" * 254, "$(touch pwned)", "bw.example.com/path", "two words", "host;id", "\x1b[31mred", "`id`", "*", "bw\\x1b[0m.example.com"],
    ids=["too-long", "command-substitution", "slash", "words", "semicolon", "esc-byte", "backtick", "star", "backslash"],
)
def test_invalid_server_ip_warns_without_echoing_it_and_falls_back_to_detection(given, tmp_path):
    got = _resolve(server_ip=given, cwd=tmp_path)
    assert "not a valid IPv4 address or host name" in got["stderr"]
    assert "\x1b" not in got["stderr"]
    assert given not in got["stderr"]
    assert got["IP"] == PRIMARY
    assert list(tmp_path.iterdir()) == []  # `$(touch pwned)` was never run


def test_star_is_not_expanded_against_the_current_directory(tmp_path):
    (tmp_path / "9.9.9.9").touch()
    assert _resolve(server_ip="*", cwd=tmp_path)["IP"] == PRIMARY
    out = _bash(f"source '{NETWORK_PART}'; extract_first_ipv4 '*'", cwd=tmp_path)
    assert out.stdout == "\n", out.stderr


@pytest.mark.parametrize("given", ["10.0.0.9", "  10.0.0.9  ", "host 10.0.0.9 other", "a\n10.0.0.9\nb"])
def test_extract_first_ipv4_keeps_its_result_for_normal_input(given):
    out = subprocess.run([BASH, "-c", f"set -e; source '{NETWORK_PART}'; extract_first_ipv4 \"$1\"", "_", given], capture_output=True, text=True, check=False)
    assert out.stdout == "10.0.0.9\n", out.stderr


def test_extract_first_ipv4_is_empty_without_an_address():
    out = subprocess.run(
        [BASH, "-c", f"set -e; source '{NETWORK_PART}'; extract_first_ipv4 \"$1\"", "_", "no address 999.x"], capture_output=True, text=True, check=False
    )
    assert out.stdout == "\n", out.stderr


def test_without_a_default_route_a_real_nic_beats_the_docker_bridge():
    """No source from the kernel, no default route: docker0 (RFC 1918, listed first) must not win over the NIC."""
    got = _resolve(addresses={"docker0": "172.17.0.1", "eth1": "203.0.113.7"}, stub=_ip_stub({"docker0": "172.17.0.1", "eth1": "203.0.113.7"}, route_get=None))
    assert got["IP"] == "203.0.113.7"


def test_without_a_default_route_a_private_real_nic_still_wins_over_a_public_one():
    addresses = {"docker0": "172.17.0.1", "eth1": "203.0.113.7", "eth0": PRIMARY}
    got = _resolve(stub=_ip_stub(addresses, route_get=None))
    assert got["IP"] == PRIMARY


def test_only_virtual_interfaces_leave_the_address_empty():
    got = _resolve(stub=_ip_stub({"docker0": "172.17.0.1", "br-1": "172.18.0.1"}, route_get=None))
    assert got["IP"] == ""


def test_hostname_is_not_consulted_when_ip_exists():
    stub = _ip_stub({"docker0": "172.17.0.1", "eth1": "203.0.113.7"}, route_get=None)
    got = _resolve(stub=stub, extra="hostname() { echo HOSTNAME_CALLED >&2; echo 172.17.0.1; }")
    assert "HOSTNAME_CALLED" not in got["stderr"]
    assert got["IP"] == "203.0.113.7"


def test_route_tokens_are_not_glob_expanded(tmp_path):
    """`ip route` prints interface names; a token like `s*` must stay literal, not expand to a file named `src`."""
    (tmp_path / "src").touch()
    stub = _ip_stub({"eth0": PRIMARY}, route_get="192.0.2.1 dev s* 10.0.0.77", route_default="default dev s* 10.0.0.78")
    got = _resolve(stub=stub, cwd=tmp_path)
    assert got["IP"] == PRIMARY


@pytest.mark.parametrize(
    ("iface", "virtual"),
    [
        *[
            (name, True)
            for name in (
                "docker0",
                "br-1a2b",
                "veth1",
                "virbr0",
                "cni0",
                "flannel.1",
                "cali1a2b",
                "vxlan0",
                "podman0",
                "lxcbr0",
                "lxdbr0",
                "incusbr0",
                "lxc0",
                "kube-ipvs0",
                "kube-bridge",
                "cilium_host",
                "tunl0",
                "weave",
                "nodelocaldns",
                "vmnet8",
                "vboxnet0",
            )
        ],
        *[(name, False) for name in ("eth0", "eth1", "ens3", "enp0s3", "bond0", "wg0", "eth0.100", "eth0:1", "brd0", "dummy0", "tun0", "lo")],
    ],
)
def test_virtual_interface_filter(iface, virtual):
    result = subprocess.run([BASH, "-c", f"source '{NETWORK_PART}'; is_virtual_interface '{iface}'"], capture_output=True, text=True, check=False, timeout=30)
    assert (result.returncode == 0) is virtual, result.stderr


_SUMMARY_VARS = """
GREEN=; YELLOW=; RED=; NC=
systemctl() { [ "$1" = cat ] && return 1; return 0; }
UPGRADE_SCENARIO=no; ENABLE_WIZARD=yes; UI_SELFSIGNED_INPUT=no; DB_DSN_GENERATED=""; DB_INSTALL=""
DISTRO_FAMILY=debian; REDIS_INSTALL=no; MANAGER_IP_INPUT=10.9.9.9; BUNKERWEB_INSTANCES_INPUT="127.0.0.1"
UI_ADMIN_PASSWORD_GENERATED=""; UI_ADMIN_CREATE=no; REDIS_REQUIREPASS_LOCAL=""; UI_REVERSE_PROXY_INPUT=yes
SERVICE_API=no; SERVICE_UI=yes; SERVER_IP_INPUT=""
_warn_no_local_api() { :; }
DOCKER_RECONFIGURATION=no; DOCKER_ENV_FILE=/opt/bunkerweb/.env; DOCKER_HTTPS_PORT=443
DOCKER_PROJECT_DIR=/opt/bunkerweb; DOCKER_IMAGE_TAG=1.6.19; DOCKER_AUTOCONF=no; DOCKER_SYSLOG=no
UI_ADMIN_USERNAME_INPUT=admin; DOCKER_UI_PORT=7000; DOCKER_API_PORT=5000; DOCKER_FASTAPI_PORT=8888
"""


def _summary(name: str, part: str, install_type: str, stub: str | None = None, server_ip: str = "", state: str = "") -> str:
    """Run the real final summary (lifted from its installer part) with only `systemctl` and `ip` stubbed."""
    script = f"""
source '{NETWORK_PART}'
print_warning() {{ printf 'WARN: %s\\n' "$*" >&2; }}
{_ip_stub(ADDRESSES) if stub is None else stub}
{_SUMMARY_VARS}
get_current_bunkerweb_version() {{ echo 1.6.19; }}; get_installed_nginx_version() {{ echo 1.30.0; }}
{function(installer_text(), name)}
INSTALL_TYPE='{install_type}'
SERVER_IP_INPUT='{server_ip}'
{state}
{name}
"""
    result = _bash(script)
    assert result.returncode == 0, result.stderr
    return result.stdout


NOTE_DETECTED = [
    "  ℹ️  These URLs use 10.0.0.5. If clients reach this server through another address (NAT, several interfaces),",
    "     use that one, or rerun the installer with --server-ip <address>.",
]
NOTE_PLACEHOLDER = [
    "  ℹ️  Replace your-server-ip with the address clients use to reach this server,",
    "     or rerun the installer with --server-ip <address>.",
]
SUMMARIES = [("show_final_info", ""), ("show_docker_final_info", "")]


def _note(out: str, note: list[str]) -> bool:
    lines = out.splitlines()
    if note[0] not in lines:
        return False
    i = lines.index(note[0])
    assert lines[i - 1] == "" and lines[i + 1] == note[1], out  # one blank line, then both note lines together
    return True


@pytest.mark.parametrize(("name", "part"), SUMMARIES)
@pytest.mark.parametrize(("install_type", "shown"), [("full", True), ("manager", True), ("worker", False), ("scheduler", False)])
def test_final_summaries_print_the_note_except_for_worker_and_scheduler(name, part, install_type, shown):
    assert _note(_summary(name, part, install_type), NOTE_DETECTED) is shown


@pytest.mark.parametrize(("name", "part"), SUMMARIES)
def test_final_summaries_print_the_placeholder_note_when_nothing_is_detected(name, part):
    out = _summary(name, part, "full", stub=_ip_stub({}, route_get=None))
    assert _note(out, NOTE_PLACEHOLDER), out
    assert not _note(out, NOTE_DETECTED)
    assert "your-server-ip" in out


@pytest.mark.parametrize(("name", "part"), SUMMARIES)
@pytest.mark.parametrize("given", ["bw.example.com", "198.51.100.9"])
def test_final_summaries_print_no_note_with_server_ip(name, part, given):
    out = _summary(name, part, "full", server_ip=given)
    assert "ℹ️" not in out and "--server-ip" not in out, out
    assert given in out


@pytest.mark.parametrize(("name", "part"), SUMMARIES)
@pytest.mark.parametrize(
    "state",
    ["UPGRADE_SCENARIO=yes", "DOCKER_RECONFIGURATION=yes", "INSTALLED_VERSION=1.6.19"],
    ids=["upgrade", "docker-reconfiguration", "status-screen"],
)
def test_final_summaries_print_no_note_after_the_first_install(name, part, state):
    out = _summary(name, part, "full", state=state)
    assert "ℹ️" not in out and "--server-ip" not in out, out


def test_the_upgrade_summary_still_warns_about_no_api():
    out = _summary("show_final_info", "", "full", state="UPGRADE_SCENARIO=yes\n_warn_no_local_api() { echo NO_API_WARNING; }")
    assert "NO_API_WARNING" in out


def test_the_status_screen_sets_the_installed_version_before_it_shows_the_summary():
    """check_existing_installation is what the "already installed, show status" path runs; its INSTALLED_VERSION is the signal."""
    body = function(installer_text(), "check_existing_installation")
    assert body.index("INSTALLED_VERSION=$(") < body.index("show_final_info")


def test_the_joined_installer_has_no_server_ip_menu():
    text = installer_text()
    assert "Server IP for the post-install URLs" not in text
    assert "enumerate_global_ipv4_candidates" not in text
    for gone in ("Other addresses on this host", "list_other_ipv4_addresses", "print_other_addresses_hint", "RESOLVED_OTHER_IPS"):
        assert gone not in text


def test_help_and_warning_name_only_the_server_ip_flag():
    """The installer never reads SERVER_IP_INPUT from the environment (dev c89a70ee8)."""
    text = installer_text()
    for line in text.splitlines():
        if "--server-ip" in line and ("echo" in line or "print_warning" in line):
            assert "SERVER_IP_INPUT" not in line, line
