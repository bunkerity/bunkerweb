"""The All-in-one entrypoint must keep CrowdSec's AppSec acquisition in step with CROWDSEC_APPSEC_URL.

`/etc/crowdsec/acquis.d/appsec.yaml` is baked into the image and points at the
`crowdsecurity/appsec-default` config, which only exists while the AppSec collections are
installed. The entrypoint installs them for a local endpoint and uninstalls them otherwise, so an
empty or external CROWDSEC_APPSEC_URL used to leave an acquisition behind whose config was gone:
CrowdSec exited with "no appsec-config found for crowdsecurity/appsec-default".

The fix parks the file next to itself under a name CrowdSec does not load, and moves it back for a
local endpoint, so an acquisition the operator customised survives the round trip. CrowdSec only
reads `*.yaml` and `*.yml` from `acquis.d` (checked with `crowdsec -t` on the 1.6.18 image: a bad
source in `x.yaml` or `x.yml` is fatal, in `x.yaml.bw-disabled` it is ignored).

These tests extract the shipped functions and run them against a temporary file.
"""

from pathlib import Path
from re import DOTALL, MULTILINE, search
from shutil import which
from subprocess import PIPE, STDOUT, CompletedProcess, run

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
ENTRYPOINT = ROOT / "src" / "all-in-one" / "entrypoint.sh"
PACKAGED_ACQUISITION = ROOT / "src" / "all-in-one" / "conf" / "appsec.yaml"

pytestmark = pytest.mark.skipif(which("bash") is None, reason="bash required")

LOCAL_URLS = [
    "http://127.0.0.1:7422",
    "http://localhost:7422",
    "http://127.0.0.1:7422/",
    "http://localhost:7422/appsec",
    "http://127.0.0.1",
    "http://localhost/",
]
EXTERNAL_URLS = [
    "",
    "http://crowdsec.example:7422",
    "http://localhost.example.org:7422",
    "http://127.0.0.10:7422",
    "http://127.0.0.1.evil.test",
    "http://127.0.0.1.evil.test:7422/",
    "http://localhostevil:7422",
    "http://127.0.0.1@evil.test:7422",
    "https://127.0.0.1:7422",
    "https://localhost:7422",
    "http://[::1]:7422",
    "127.0.0.1:7422",
]


def shipped_function(name: str) -> str:
    match = search(rf"^function {name}\(\) \{{\n.*?^\}}\n", ENTRYPOINT.read_text(encoding="utf-8"), DOTALL | MULTILINE)
    assert match, f"entrypoint.sh no longer defines {name}"
    return match.group(0)


def call(url: str, acquisition: Path, prelude: str = "") -> CompletedProcess:
    # log is stubbed to print "<icon> <message>": the image provides the real one.
    script = f'log() {{ echo "$2 $3"; }}; {prelude}\n{shipped_function("is_local_appsec_url")}\n{shipped_function("set_appsec_acquisition")}\nset_appsec_acquisition "$1" "$2"'
    return run(["bash", "-c", script, "bash", url, str(acquisition)], stdout=PIPE, stderr=STDOUT, text=True)


def parked(acquisition: Path) -> Path:
    return acquisition.with_name(acquisition.name + ".bw-disabled")


def customise(path: Path) -> str:
    content = "appsec_config: custom/appsec\nlabels:\n  type: appsec\nlisten_addr: 127.0.0.1:7999\nsource: appsec\n"
    path.write_text(content, encoding="utf-8")
    path.chmod(0o640)
    return content


def run_crowdsec_block(url: str, acquisition_status: int = 0) -> CompletedProcess:
    """Run the entrypoint's own acquisition + install/uninstall block, every call recorded as one output line.

    A marker line follows the block, like the rest of the entrypoint does: it only prints if the block let startup go on.
    """
    block = search(r'^\t(?:if ! )?set_appsec_acquisition "\$\{CROWDSEC_APPSEC_URL\}".*?^\tfi\n', ENTRYPOINT.read_text(encoding="utf-8"), DOTALL | MULTILINE)
    assert block, "entrypoint.sh no longer applies the acquisition before the collections"
    script = (
        'install_or_upgrade_collection() { echo "install $1"; }; uninstall_collection() { echo "uninstall $1"; }; log() { echo "$2 $3"; }\n'
        f"set_appsec_acquisition() {{ return {acquisition_status}; }}\n"
        f'{shipped_function("is_local_appsec_url")}\nCROWDSEC_APPSEC_URL="$1"\n{block.group(0)}echo STARTUP_CONTINUES\n'
    )
    return run(["bash", "-c", script, "bash", url], stdout=PIPE, text=True)


def crowdsec_block(url: str, acquisition_status: int = 0) -> list:
    result = run_crowdsec_block(url, acquisition_status)
    assert result.returncode == 0, result
    return [line for line in result.stdout.splitlines() if line != "STARTUP_CONTINUES"]


def collection_decision(url: str) -> str:
    actions = {line.split()[0] for line in crowdsec_block(url)}
    assert len(actions) == 1, actions
    return actions.pop()


@pytest.mark.parametrize("url", ["http://127.0.0.1:7422", "http://crowdsec.example:7422", ""], ids=["local", "external", "empty"])
def test_failed_acquisition_change_stops_the_startup(url):
    result = run_crowdsec_block(url, acquisition_status=1)
    out = result.stdout.splitlines()
    assert result.returncode == 1, result
    assert not [line for line in out if line.startswith(("install", "uninstall"))], out
    assert any(line.startswith("❌") and "AppSec" in line and "stop" in line for line in out), out
    assert "STARTUP_CONTINUES" not in out, out


@pytest.mark.parametrize("url, action", [("http://127.0.0.1:7422", "install"), ("http://crowdsec.example:7422", "uninstall")], ids=["local", "external"])
def test_successful_acquisition_change_still_moves_both_collections(url, action):
    out = crowdsec_block(url)
    assert out == [f"{action} crowdsecurity/appsec-virtual-patching", f"{action} crowdsecurity/appsec-generic-rules"]
    assert run_crowdsec_block(url).stdout.splitlines()[-1] == "STARTUP_CONTINUES"


@pytest.mark.parametrize("url", ["", "http://crowdsec.example:7422", "https://127.0.0.1:7422"], ids=["empty", "external", "https-loopback"])
def test_non_local_endpoint_parks_the_acquisition(tmp_path, url):
    acquisition = tmp_path / "appsec.yaml"
    acquisition.write_text(PACKAGED_ACQUISITION.read_text(encoding="utf-8"), encoding="utf-8")
    assert call(url, acquisition).returncode == 0
    assert not acquisition.exists()
    assert parked(acquisition).read_text(encoding="utf-8") == PACKAGED_ACQUISITION.read_text(encoding="utf-8")


def test_parked_name_is_not_one_crowdsec_loads(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    customise(acquisition)
    call("", acquisition)
    assert parked(acquisition).exists()
    assert parked(acquisition).suffix not in (".yaml", ".yml")
    assert not [p for p in tmp_path.iterdir() if p.suffix in (".yaml", ".yml")]


@pytest.mark.parametrize("middle", ["", "http://crowdsec.example:7422"], ids=["via-empty", "via-external"])
def test_customised_acquisition_survives_the_round_trip(tmp_path, middle):
    acquisition = tmp_path / "appsec.yaml"
    content = customise(acquisition)
    assert call("http://127.0.0.1:7422", acquisition).returncode == 0
    assert call(middle, acquisition).returncode == 0
    assert not acquisition.exists()
    assert call("http://localhost:7422", acquisition).returncode == 0
    assert acquisition.read_text(encoding="utf-8") == content
    assert acquisition.stat().st_mode & 0o777 == 0o640
    assert not parked(acquisition).exists()


@pytest.mark.parametrize("url", ["http://127.0.0.1:7422", "http://localhost:7422"])
def test_local_endpoint_writes_the_packaged_acquisition_when_nothing_exists(tmp_path, url):
    acquisition = tmp_path / "appsec.yaml"
    assert call(url, acquisition).returncode == 0
    # The packaged file carries explanatory comments: compare what CrowdSec reads, not the bytes.
    assert yaml.safe_load(acquisition.read_text(encoding="utf-8")) == yaml.safe_load(PACKAGED_ACQUISITION.read_text(encoding="utf-8"))
    assert acquisition.stat().st_mode & 0o777 == 0o660


def test_local_endpoint_keeps_an_existing_acquisition(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    acquisition.write_text("appsec_config: custom\n", encoding="utf-8")
    call("http://127.0.0.1:7422", acquisition)
    assert acquisition.read_text(encoding="utf-8") == "appsec_config: custom\n"


def test_missing_acquisition_is_not_an_error(tmp_path):
    assert call("", tmp_path / "appsec.yaml").returncode == 0


def test_identical_live_and_parked_copies_leave_one_parked_copy(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    content = customise(acquisition)
    parked(acquisition).write_text(content, encoding="utf-8")
    assert call("", acquisition).returncode == 0
    assert not acquisition.exists()
    assert parked(acquisition).read_text(encoding="utf-8") == content


def test_differing_live_and_parked_copies_are_reported_not_overwritten(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    acquisition.write_text("appsec_config: one\n", encoding="utf-8")
    parked(acquisition).write_text("appsec_config: two\n", encoding="utf-8")
    result = call("", acquisition)
    assert result.returncode != 0
    assert "❌" in result.stdout
    assert acquisition.read_text(encoding="utf-8") == "appsec_config: one\n"
    assert parked(acquisition).read_text(encoding="utf-8") == "appsec_config: two\n"


@pytest.mark.parametrize("url", LOCAL_URLS)
def test_local_hosts_are_local_for_both_decisions(tmp_path, url):
    acquisition = tmp_path / "appsec.yaml"
    call(url, acquisition)
    assert acquisition.exists()
    assert collection_decision(url) == "install"


@pytest.mark.parametrize("url", EXTERNAL_URLS)
def test_other_hosts_are_external_for_both_decisions(tmp_path, url):
    acquisition = tmp_path / "appsec.yaml"
    acquisition.write_text(PACKAGED_ACQUISITION.read_text(encoding="utf-8"), encoding="utf-8")
    call(url, acquisition)
    assert not acquisition.exists()
    assert collection_decision(url) == "uninstall"


def test_crowdsec_block_applies_the_acquisition_before_the_collections():
    script = ENTRYPOINT.read_text(encoding="utf-8")
    call_at = script.index('set_appsec_acquisition "${CROWDSEC_APPSEC_URL}"')
    assert call_at < script.index('install_or_upgrade_collection "crowdsecurity/appsec-virtual-patching"')


def test_no_prefix_match_is_left_on_the_appsec_url():
    assert 'CROWDSEC_APPSEC_URL}" == http://' not in ENTRYPOINT.read_text(encoding="utf-8")


def test_failed_move_is_reported_as_failure(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    content = customise(acquisition)
    result = call("", acquisition, prelude="mv() { return 1; }")
    assert result.returncode != 0
    assert "❌" in result.stdout
    assert "✅" not in result.stdout and "ℹ️" not in result.stdout
    assert acquisition.read_text(encoding="utf-8") == content


def test_failed_restore_move_is_reported_as_failure(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    customise(parked(acquisition))
    result = call("http://127.0.0.1:7422", acquisition, prelude="mv() { return 1; }")
    assert result.returncode != 0
    assert "❌" in result.stdout
    assert "✅" not in result.stdout and "ℹ️" not in result.stdout


def test_failed_write_is_reported_as_failure(tmp_path):
    result = call("http://127.0.0.1:7422", tmp_path / "missing" / "appsec.yaml")
    assert result.returncode != 0
    assert "❌" in result.stdout
    assert "✅" not in result.stdout and "ℹ️" not in result.stdout


def test_failed_chmod_is_reported_as_failure(tmp_path):
    acquisition = tmp_path / "appsec.yaml"
    result = call("http://127.0.0.1:7422", acquisition, prelude="chmod() { return 1; }")
    assert result.returncode != 0
    assert "❌" in result.stdout
    assert "✅" not in result.stdout and "ℹ️" not in result.stdout
