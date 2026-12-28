r"""Root-run chmod and chown never act on a file a planted link points at (wave 31, lane L-LINUX-ROOTFS).

Two sites, both lifted from the shipped scripts and run against a temp root with real `chmod`/`chown`:

* afterRemoveDEB.sh / afterRemoveRPM.sh `chmod 0600 /var/tmp/<name>`: /var/tmp is world-writable, so any local user can
  leave a symbolic link under one of the names and have root chmod its target.
* start.sh / bunkerweb-scheduler.sh `chown -R nginx:nginx $NGINX_CONF_DIR`: nginx owns the tree and can put a hard link
  to a file it can read and write in it. A symbolic link inside the tree is not followed (`chown -R` re-owns the link
  itself), which the symlink test pins as "not exploitable".

The unit tests cannot be root, so the chown is real but retargeted: a shim turns `nginx:nginx` into a group the test
user already belongs to. A victim file keeps its original group unless root followed the link.

`ROOTFS_SCRIPT_ROOT` points the tests at another copy of the scripts (the red run uses the pre-fix ones).
"""

import os
import re
import stat
from pathlib import Path

import pytest
from _t7_helpers import ROOT, bash, block, retarget

SCRIPTS = Path(os.environ.get("ROOTFS_SCRIPT_ROOT", ROOT / "src/linux/scripts"))
SAFE_FS = SCRIPTS / "safe-fs.sh"
TARGET_GROUPS = [gid for gid in os.getgroups() if gid != os.getgid()]
LEGACY_ENV_FILES = ["variables.env", "ui.env", "scheduler.env", "api.env", "api.yml", "db.sqlite3"]
CHOWN_BLOCK = r'^\s*if \[ -d "\$NGINX_CONF_DIR" \]; then.*?^\s*fi\n'


def _shim(tmp_path: Path) -> Path:
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "chown").write_text(
        '#!/bin/bash\nargs=()\nfor a in "$@"; do [ "$a" = nginx:nginx ] && a=":$BW_TEST_GROUP"; args+=("$a"); done\nexec /usr/bin/chown "${args[@]}"\n'
    )
    (shim / "chown").chmod(0o755)
    (shim / "systemctl").write_text("#!/bin/bash\nexit 0\n")
    (shim / "systemctl").chmod(0o755)
    (shim / "id").write_text("#!/bin/bash\necho 0\n")
    (shim / "id").chmod(0o755)
    return shim


# ---- afterRemove: chmod 0600 /var/tmp/<name> ----------------------------------------------------------------------

REMOVE = [("afterRemoveDEB.sh", "debian", "remove"), ("afterRemoveRPM.sh", "rhel", "0")]


def _remove(tmp_path, script, distro, argument):
    for path in ("etc", "var/tmp", "var/backups/bunkerweb", "usr/share/bunkerweb"):
        (tmp_path / path).mkdir(parents=True, exist_ok=True)
    (tmp_path / "etc/os-release").write_text(f"ID={distro}\n")
    text = retarget((SCRIPTS / script).read_text(encoding="utf-8"), tmp_path, "/etc/", "/var/", "/usr/")
    env = {"PATH": f"{_shim(tmp_path)}:/usr/bin:/bin"}
    return bash(text, argument, env=env)


@pytest.mark.parametrize("script,distro,argument", REMOVE)
@pytest.mark.parametrize("name", LEGACY_ENV_FILES)
def test_removal_does_not_chmod_through_a_link_planted_in_var_tmp(tmp_path, script, distro, argument, name):
    victim = tmp_path / "victim"
    victim.write_text("root's file\n")
    victim.chmod(0o644)
    (tmp_path / "var/tmp").mkdir(parents=True)
    (tmp_path / "var/tmp" / name).symlink_to(victim)

    result = _remove(tmp_path, script, distro, argument)

    assert result.returncode == 0, result.stdout + result.stderr
    assert stat.S_IMODE(victim.stat().st_mode) == 0o644, "root chmod'ed the file the planted link points at"
    assert (tmp_path / "var/tmp" / name).is_symlink()


@pytest.mark.parametrize("script,distro,argument", REMOVE)
def test_removal_still_tightens_the_legacy_files_root_owns(tmp_path, script, distro, argument):
    """Anti-vacuity: the real legacy backups still end at 0600, a link beside them does not stop the loop."""
    (tmp_path / "var/tmp").mkdir(parents=True)
    victim = tmp_path / "victim"
    victim.write_text("x\n")
    victim.chmod(0o644)
    (tmp_path / "var/tmp/variables.env").symlink_to(victim)
    for name in ("ui.env", "scheduler.env", "api.yml", "db.sqlite3"):
        (tmp_path / "var/tmp" / name).write_text("data\n")
        (tmp_path / "var/tmp" / name).chmod(0o644)

    result = _remove(tmp_path, script, distro, argument)

    assert result.returncode == 0, result.stdout + result.stderr
    for name in ("ui.env", "scheduler.env", "api.yml", "db.sqlite3"):
        assert stat.S_IMODE((tmp_path / "var/tmp" / name).stat().st_mode) == 0o600, name


@pytest.mark.parametrize("script,distro,argument", REMOVE)
def test_the_uninstall_hint_does_not_name_the_removed_upgrade_marker(tmp_path, script, distro, argument):
    """postinstall.sh deletes /var/tmp/bunkerweb_upgrade: there is nothing to tell the administrator to remove."""
    result = _remove(tmp_path, script, distro, argument)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Backups: rm -rf" in result.stdout
    assert "bunkerweb_upgrade" not in result.stdout


# ---- start.sh / bunkerweb-scheduler.sh: chown -R nginx:nginx $NGINX_CONF_DIR ---------------------------------------

pytestmark_groups = pytest.mark.skipif(not TARGET_GROUPS, reason="needs a supplementary group other than the primary one")


def _chown_tree(tmp_path, script, tree):
    text = block((SCRIPTS / script).read_text(encoding="utf-8"), CHOWN_BLOCK, f"{script} NGINX_CONF_DIR chown")
    program = f"log() {{ :; }}\nsource {SAFE_FS}\nNGINX_CONF_DIR={tree}\n{text}\necho done\n"
    env = {"PATH": f"{_shim(tmp_path)}:/usr/bin:/bin", "BW_TEST_GROUP": str(TARGET_GROUPS[0])}
    return bash(program, env=env)


def _tree(tmp_path):
    tree = tmp_path / "etc/nginx"
    (tree / "sub").mkdir(parents=True)
    (tree / "nginx.conf").write_text("conf\n")
    (tree / "sub/site.conf").write_text("site\n")
    victim = tmp_path / "victim"
    victim.write_text("root's file\n")
    return tree, victim


@pytest.mark.parametrize("script", ["start.sh", "bunkerweb-scheduler.sh"])
@pytestmark_groups
def test_a_hard_link_in_the_tree_does_not_hand_its_target_to_nginx(tmp_path, script):
    tree, victim = _tree(tmp_path)
    os.link(victim, tree / "sub/planted")
    before = victim.stat().st_gid

    result = _chown_tree(tmp_path, script, tree)

    assert result.returncode == 0, result.stdout + result.stderr
    assert victim.stat().st_gid == before, "root re-owned a file reachable only through a hard link in nginx's tree"


@pytest.mark.parametrize("script", ["start.sh", "bunkerweb-scheduler.sh"])
@pytestmark_groups
def test_a_symbolic_link_in_the_tree_is_not_followed(tmp_path, script):
    """Not exploitable: chown -R re-owns a link itself and never its target. Pinned so the fix cannot regress it."""
    tree, victim = _tree(tmp_path)
    (tree / "sub/planted").symlink_to(victim)
    (tree / "sub/planted-dir").symlink_to(tmp_path)
    before = victim.stat().st_gid

    result = _chown_tree(tmp_path, script, tree)

    assert result.returncode == 0, result.stdout + result.stderr
    assert victim.stat().st_gid == before
    assert tmp_path.stat().st_gid == os.getgid()


@pytest.mark.parametrize("script", ["start.sh", "bunkerweb-scheduler.sh"])
@pytestmark_groups
def test_the_real_config_tree_still_belongs_to_nginx(tmp_path, script):
    """Anti-vacuity: files and directories at every depth are re-owned, with the link planted beside them."""
    tree, victim = _tree(tmp_path)
    os.link(victim, tree / "sub/planted")

    result = _chown_tree(tmp_path, script, tree)

    assert result.returncode == 0, result.stdout + result.stderr
    for path in (tree, tree / "sub", tree / "nginx.conf", tree / "sub/site.conf"):
        assert path.stat().st_gid == TARGET_GROUPS[0], path


@pytestmark_groups
def test_a_missing_config_dir_is_not_an_error(tmp_path):
    result = _chown_tree(tmp_path, "start.sh", tmp_path / "nope")
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"done", result.stdout)


@pytest.mark.parametrize("unclean", ["{}:", ":{}", "{}::/usr/bin", ".:{}", "{}:relative/bin"], ids=["trailing", "leading", "double", "dot", "relative"])
@pytestmark_groups
def test_an_empty_or_relative_path_entry_does_not_stop_the_chown(tmp_path, unclean):
    """find refuses -execdir on such a PATH: the package install stopped half configured. A `chown` in the current directory never runs."""
    tree, _ = _tree(tmp_path)
    (tmp_path / "chown").write_text(f"#!/bin/bash\ntouch {tmp_path}/planted-ran\n")
    (tmp_path / "chown").chmod(0o755)
    path = unclean.format(f"{_shim(tmp_path)}:/usr/bin:/bin")
    program = f'cd {tmp_path}\nsource {SAFE_FS}\nbefore=$PATH\nbw_chown_tree nginx:nginx {tree} || exit 1\n[ "$PATH" = "$before" ]\n'

    result = bash(program, env={"PATH": path, "BW_TEST_GROUP": str(TARGET_GROUPS[0])})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "planted-ran").exists()
    for entry in (tree, tree / "sub", tree / "nginx.conf", tree / "sub/site.conf"):
        assert entry.stat().st_gid == TARGET_GROUPS[0], entry
