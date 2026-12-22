"""Exercise the packaged runtime ownership step with real chown under a temporary root."""

from _t7_helpers import bash, block, function, retarget
from test_rootfs_link_hardening import SAFE_FS, SCRIPTS, TARGET_GROUPS, _shim, pytestmark_groups


@pytestmark_groups
def test_postinstall_repairs_runtime_tree_without_changing_shared_files(tmp_path):
    tree = tmp_path / "var/cache/bunkerweb"
    nested = tree / "sub/deeper"
    for name in ("var/lib", "etc", "var/tmp", "var/run", "var/log"):
        (tmp_path / name / "bunkerweb").mkdir(parents=True)
    nested.mkdir(parents=True)
    regular = nested / "normal"
    regular.touch()
    shared = tmp_path / "shared"
    shared.touch()
    (nested / "alias").hardlink_to(shared)
    before = shared.stat()

    script = (SCRIPTS / "postinstall.sh").read_text()
    ownership = block(script, r"^mapfile -t nginx_chown_paths .*?\n\n", "runtime ownership")
    program = f"source {SAFE_FS}\n{function(script, 'do_and_check_cmd')}\n{retarget(ownership, tmp_path, '/var/', '/etc/')}"
    env = {"PATH": f"{_shim(tmp_path)}:/usr/bin:/bin", "BW_TEST_GROUP": str(TARGET_GROUPS[0])}
    result = bash(program, env=env)

    assert result.returncode == 0, result.stdout + result.stderr
    after = shared.stat()
    assert (after.st_uid, after.st_gid) == (before.st_uid, before.st_gid)
    for path in (tree, tree / "sub", nested, regular):
        assert path.stat().st_gid == TARGET_GROUPS[0]
