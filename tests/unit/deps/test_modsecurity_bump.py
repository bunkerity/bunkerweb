"""ModSecurity / ModSecurity-nginx pins, their BunkerWeb patch set and the vendored trees must agree."""

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
CORE = DEPS.parent / "common/core"
ENTRIES = {dep["id"]: dep for dep in json.loads((DEPS / "deps.json").read_text())["git_repository"] if dep["id"] in ("modsecurity", "modsecurity-nginx")}
NGINX_SRC = DEPS / "src/modsecurity-nginx/src"


def test_pins():
    assert ENTRIES["modsecurity"]["name"] == "ModSecurity v3.0.19"
    assert ENTRIES["modsecurity"]["commit"] == "3e7c72a5da28805b9b39b1f08da86eebe4b48aa1"
    assert ENTRIES["modsecurity-nginx"]["name"] == "ModSecurity-nginx v1.0.6"
    assert ENTRIES["modsecurity-nginx"]["commit"] == "a09a58221eff802d6afd61665fa248cc20a74152"


def test_every_patch_in_misc_is_wired_and_every_wired_patch_exists():
    wired = set()
    for dep in ENTRIES.values():
        wired.update(re.findall(r"src/deps/misc/([\w.-]+\.patch)", dep["post_install"]))
    on_disk = {path.name for path in (DEPS / "misc").glob("modsecurity*.patch")}
    assert wired == on_disk


def test_access_phase_connector_is_upstreams_not_a_local_override():
    # Since v1.0.5 upstream ships its own ngx_http_modsecurity_access.c; a copy in misc, moved over it by install.sh, would replace it.
    assert not (DEPS / "misc/ngx_http_modsecurity_access.c").exists()
    assert "ngx_http_modsecurity_access.c" not in (DEPS / "install.sh").read_text()
    assert not (NGINX_SRC / "ngx_http_modsecurity_pre_access.c").exists()
    assert not (NGINX_SRC / "ngx_http_modsecurity_rewrite.c").exists()


def test_bunkerweb_patches_are_in_the_vendored_connector():
    access = (NGINX_SRC / "ngx_http_modsecurity_access.c").read_text()
    assert "NGX_HTTP_VERSION_30" in access and "r->headers_in.server" in access
    module = (NGINX_SRC / "ngx_http_modsecurity_module.c").read_text()
    for variable in ("modsecurity_reason", "modsecurity_unique_id", "modsecurity_rules", "modsecurity_anomaly_score"):
        assert variable in module
    assert "ngx_http_modsecurity_add_variables(cf)" in module
    assert "ngx_http_brotli_filter_module" in (DEPS / "src/modsecurity-nginx/config").read_text()
    assert "msc_get_rules_messages_rule_ids" in (DEPS / "src/modsecurity/headers/modsecurity/transaction.h").read_text()


@pytest.mark.skipif(not shutil.which("patch"), reason="requires patch")
@pytest.mark.parametrize("dep_id", sorted(ENTRIES))
def test_post_install_accepts_the_vendored_tree(tmp_path, dep_id):
    """The hook must find every patch already applied: a patch that drifted from the tree fails the revendor."""
    shutil.copytree(DEPS / "misc", tmp_path / "src/deps/misc")
    shutil.copy(DEPS / "apply_patch.sh", tmp_path / "src/deps/apply_patch.sh")
    shutil.copytree(DEPS / "src" / dep_id, tmp_path / "src/deps/src" / dep_id)
    before = {path: path.read_bytes() for path in (tmp_path / "src/deps/src" / dep_id).rglob("*") if path.is_file()}
    for _ in range(2):
        if dep_id == "modsecurity-nginx":
            (tmp_path / "src/deps/src/modsecurity-nginx/tests").mkdir(exist_ok=True)  # the hook `rm -r`s it, upstream ships it
        result = subprocess.run(["bash", "-c", ENTRIES[dep_id]["post_install"]], cwd=tmp_path, capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
    after = {path: path.read_bytes() for path in (tmp_path / "src/deps/src" / dep_id).rglob("*") if path.is_file()}
    assert after == before


def test_a_reload_does_not_copy_the_rules_into_the_workers():
    """An exiting worker must not free the rules it shares with the master, and the master gives freed rules back to the kernel before it forks."""
    module = (NGINX_SRC / "ngx_http_modsecurity_module.c").read_text()
    bodies = {name: module.split(f"ngx_http_modsecurity_cleanup_{name}(void *data)\n{{")[1].split("\n}")[0] for name in ("rules", "instance")}
    assert bodies["rules"].index("ngx_process == NGX_PROCESS_WORKER") < bodies["rules"].index("return;") < bodies["rules"].index("msc_rules_cleanup")
    assert bodies["instance"].index("msc_cleanup") < bodies["instance"].index("ngx_process != NGX_PROCESS_WORKER") < bodies["instance"].index("malloc_trim(0)")
    # glibc has not sorted the freed chunks yet: left to the workers, each of them copies one page per chunk.
    assert bodies["instance"].index("malloc_trim(0)") < bodies["instance"].index("malloc(4096)") < bodies["instance"].index("free(chunk)")


@pytest.mark.parametrize("conf", ["errors/confs/server-http/errors.conf", "errors/confs/default-server-http/errors.conf"])
def test_every_named_error_location_turns_modsecurity_off_itself(conf):
    """Connector 1.0.6 replaces the page of a denied request by NGINX's own one when a named ``error_page`` location
    does not say ``modsecurity off`` itself (the server level does not count): a request it denied would otherwise
    reach whatever that location serves."""
    blocks = re.findall(r"^location[^\n]*(?:@|bwerror)[^\n]*\{$.*?^\}$", (CORE / conf).read_text(), re.S | re.M)
    assert blocks, "no error location found"
    for block in blocks:
        assert re.search(r"^\s*modsecurity off;$", block, re.M), block.splitlines()[0]


@pytest.mark.parametrize("conf", ["server-http/modsecurity-rules.conf.modsec", "http/modsecurity-rules-global-crs.conf.modsec"])
def test_a_filename_inside_a_quoted_part_name_is_rejected(conf):
    """Upstream rule 200016 of 3.0.19: BunkerWeb ships its own body rules, so it needs its own copy."""
    text = (CORE / "modsecurity/confs" / conf).read_text()
    recommended = (DEPS / "src/modsecurity/modsecurity.conf-recommended").read_text()
    pattern = re.search(r'^SecRule MULTIPART_PART_HEADERS ("@rx .*?") \\\n    "id:200016,', recommended, re.M).group(1)
    rule = text.split("id:'9800205',")[0].rsplit("SecRule ", 1)[1]
    assert rule.startswith(f"MULTIPART_PART_HEADERS {pattern} ")
    assert "bunkerweb_reason=modsecurity-body-9800205" in text
