"""ModSecurity / ModSecurity-nginx pins, their BunkerWeb patch set and the vendored trees must agree."""

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
ENTRIES = {dep["id"]: dep for dep in json.loads((DEPS / "deps.json").read_text())["git_repository"] if dep["id"] in ("modsecurity", "modsecurity-nginx")}
NGINX_SRC = DEPS / "src/modsecurity-nginx/src"


def test_pins():
    assert ENTRIES["modsecurity"]["name"] == "ModSecurity v3.0.18"
    assert ENTRIES["modsecurity"]["commit"] == "98f35453fc7e555bf7e2a1ed663e4b908bbada55"
    assert ENTRIES["modsecurity-nginx"]["name"] == "ModSecurity-nginx v1.0.5"
    assert ENTRIES["modsecurity-nginx"]["commit"] == "8fc992d721b82261831f986d76187aa57d84ec95"


def test_every_patch_in_misc_is_wired_and_every_wired_patch_exists():
    wired = set()
    for dep in ENTRIES.values():
        wired.update(re.findall(r"src/deps/misc/([\w.-]+\.patch)", dep["post_install"]))
    on_disk = {path.name for path in (DEPS / "misc").glob("modsecurity*.patch")}
    assert wired == on_disk


def test_access_phase_connector_is_upstreams_not_a_local_override():
    # v1.0.5 ships its own ngx_http_modsecurity_access.c; a copy in misc, moved over it by install.sh, would replace it.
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
