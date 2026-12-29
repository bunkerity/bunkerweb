r"""The Linux wrappers never create, chown or chmod through a link planted in a directory nginx owns.

The four units run as root, but /etc/bunkerweb, /var/tmp/bunkerweb, /var/run/bunkerweb and /var/log/bunkerweb belong
to nginx. A link nginx plants there used to make root write the link target (`> /etc/bunkerweb/x.env`, `touch`),
chown it to root:nginx and chmod it to 660, and re-own a replaced directory (`chown nginx:nginx /var/tmp/bunkerweb`
turning `/etc` or any other directory into nginx's). The blocks below are lifted from the shipped scripts and run
against a temp root with a recording `chown`: the victim paths must come out untouched.

`LXP_SCRIPT_ROOT` points the lift at another copy of the scripts (the red run uses the pre-fix ones).
"""

import os
import re
from pathlib import Path

import pytest
from _t7_helpers import ROOT, bash, block, function, retarget

SCRIPTS = Path(os.environ.get("LXP_SCRIPT_ROOT", ROOT / "src/linux/scripts"))
SAFE_FS = SCRIPTS / "safe-fs.sh"
ENV_FILES = {
    "start.sh": ["variables.env"],
    "bunkerweb-scheduler.sh": ["scheduler.env", "variables.env"],
    "bunkerweb-ui.sh": ["ui.env"],
    "bunkerweb-api.sh": ["api.env", "api.yml"],
}
# From the first file comment to the directory block, and from the directory block to the next step of each script.
ENV_BLOCK = r"^\s*# Create (?:dummy variables\.env|the (?:scheduler|ui)\.env file|api\.env with defaults).*?" r"(?=^\s*# Create (?:PID folder|the PID, TMP))"
DIR_BLOCK = r"^\s*# Create (?:PID folder|the PID, TMP).*?(?=^\s*# (?:Stop nginx|Export variables|Extract environment))"
# The worker has no env file of its own to create, but it creates the same runtime directories.
DIR_SCRIPTS = [*ENV_FILES, "bunkerweb-worker.sh"]
PREFIXES = ("/etc/", "/var/run", "/var/tmp", "/var/log")
HEADER = """
log() { :; }
chown() { echo "$*" >> "$CHOWNS"; }
setpriv() { while [ "$1" != -- ]; do shift; done; shift; BW_TEST_AS_NGINX=nginx "$@"; }
CHOWNS="%(root)s/chowns"
source %(safe_fs)s
"""


def _run(tmp_path, lifted, tail=""):
    script = HEADER % {"root": tmp_path, "safe_fs": SAFE_FS} + retarget(lifted, tmp_path, *PREFIXES) + tail + "\necho done\n"
    result = bash(script, env={"PATH": "/usr/bin:/bin"})
    chowns = (tmp_path / "chowns").read_text(encoding="utf-8").splitlines() if (tmp_path / "chowns").exists() else []
    return result, chowns


def _victim_dir(tmp_path):
    victim = tmp_path / "victim"
    victim.mkdir()
    victim.chmod(0o755)
    return victim


@pytest.mark.parametrize("script,name", [(script, name) for script, names in ENV_FILES.items() for name in names])
def test_a_dangling_link_in_etc_bunkerweb_is_replaced_not_written_through(tmp_path, script, name):
    victim = _victim_dir(tmp_path)
    (tmp_path / "etc/bunkerweb").mkdir(parents=True)
    (tmp_path / "etc/bunkerweb" / name).symlink_to(victim / "created-as-root")

    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), ENV_BLOCK, "the env file blocks")
    result, chowns = _run(tmp_path, lifted)

    assert result.returncode == 0, result.stderr
    assert not (victim / "created-as-root").exists(), "root wrote through the planted link"
    assert not any(str(victim) in line for line in chowns), chowns
    created = tmp_path / "etc/bunkerweb" / name
    assert created.is_file() and not created.is_symlink(), "the link was not replaced by a regular file"
    assert created.stat().st_mode & 0o7777 == 0o660
    if name != "api.yml":
        assert created.read_text(encoding="utf-8").strip(), "the default content was lost"
    assert not list((tmp_path / "etc").glob(".bw-stage.*")), "the staging directory was left behind"


@pytest.mark.parametrize("script", ENV_FILES)
def test_existing_env_files_are_kept_even_when_they_are_links(tmp_path, script):
    """Anti-vacuity: an administrator's file, or a link to one, is what the wrapper leaves alone."""
    (tmp_path / "etc/bunkerweb").mkdir(parents=True)
    (tmp_path / "admin").mkdir()
    for index, name in enumerate(ENV_FILES[script]):
        path = tmp_path / "etc/bunkerweb" / name
        if index == 0:
            real = tmp_path / "admin" / name
            real.write_text("ADMIN=1\n", encoding="utf-8")
            path.symlink_to(real)
        else:
            path.write_text("ADMIN=2\n", encoding="utf-8")

    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), ENV_BLOCK, "the env file blocks")
    result, chowns = _run(tmp_path, lifted)

    assert result.returncode == 0, result.stderr
    first = ENV_FILES[script][0]
    assert (tmp_path / "etc/bunkerweb" / first).is_symlink()
    assert (tmp_path / "admin" / first).read_text(encoding="utf-8") == "ADMIN=1\n"
    for name in ENV_FILES[script][1:]:
        assert (tmp_path / "etc/bunkerweb" / name).read_text(encoding="utf-8") == "ADMIN=2\n"
    assert chowns == []


@pytest.mark.parametrize("script", ENV_FILES)
def test_a_fresh_host_still_gets_every_default_file(tmp_path, script):
    (tmp_path / "etc/bunkerweb").mkdir(parents=True)

    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), ENV_BLOCK, "the env file blocks")
    result, chowns = _run(tmp_path, lifted)

    assert result.returncode == 0, result.stderr
    for name in ENV_FILES[script]:
        created = tmp_path / "etc/bunkerweb" / name
        assert created.is_file() and created.stat().st_mode & 0o7777 == 0o660
        assert any(line.startswith("root:nginx ") for line in chowns), chowns


@pytest.mark.parametrize("script", DIR_SCRIPTS)
@pytest.mark.parametrize("directory", ["var/run/bunkerweb", "var/tmp/bunkerweb", "var/log/bunkerweb"])
def test_a_link_in_place_of_a_runtime_directory_is_refused_and_never_re_owned(tmp_path, script, directory):
    victim = _victim_dir(tmp_path)
    link = tmp_path / directory
    link.parent.mkdir(parents=True)
    link.symlink_to(victim)

    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")
    result, chowns = _run(tmp_path, lifted)

    assert result.returncode != 0, "the wrapper went on with a directory root does not control"
    assert "done" not in result.stdout
    assert victim.stat().st_mode & 0o7777 == 0o755, "root chmod'ed the link target"
    assert list(victim.iterdir()) == [], "root created something in the directory behind the link"
    assert not any(str(victim) in line or str(link) in line for line in chowns), f"root chowned through the link: {chowns}"


needs_unprivileged_runner = pytest.mark.skipif(
    os.geteuid() == 0, reason="needs two distinct real owners: the runner and root; the root run is covered by the package proof"
)

# `bw_nginx_user` and `bw_link_owner_uid` are plain variables in safe-fs.sh, so a test can name accounts that exist on its
# host. The runner stands for one of the two accounts and root (owner of /usr/share, a directory nobody here can change)
# for the other: real files, the real `stat`, two real owners, nothing stubbed.
ROOT_OWNED_DIR = "/usr/share"


def _accounts(nginx, link_owner):
    names = {"me": "$(id -un)", "root": "root"}
    uids = {"me": "$(id -u)", "root": "0"}
    return f"bw_nginx_user={names[nginx]}\nbw_link_owner_uid={uids[link_owner]}\n"


def _link_all_runtime_dirs(tmp_path, target):
    for directory in ("var/run/bunkerweb", "var/tmp/bunkerweb", "var/log/bunkerweb"):
        link = tmp_path / directory
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)


@needs_unprivileged_runner
@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_a_link_nginx_owns_is_refused_even_when_it_points_at_a_root_owned_directory(tmp_path, script):
    """nginx owns the link, root owns the target: `stat -c %U` read the link's owner and called it nginx's directory."""
    _link_all_runtime_dirs(tmp_path, ROOT_OWNED_DIR)
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")

    result, chowns = _run(tmp_path, _accounts(nginx="me", link_owner="root") + lifted)

    assert result.returncode != 0 and "done" not in result.stdout
    assert chowns == []


@needs_unprivileged_runner
@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_a_link_nginx_owns_is_refused_even_when_nginx_owns_the_target_too(tmp_path, script):
    """nginx can re-point its own link between the check and the write that follows: only a root-owned link is trusted."""
    target = _victim_dir(tmp_path)
    _link_all_runtime_dirs(tmp_path, target)
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")

    result, chowns = _run(tmp_path, _accounts(nginx="me", link_owner="root") + lifted)

    assert result.returncode != 0 and "done" not in result.stdout
    assert list(target.iterdir()) == []
    assert chowns == []


@needs_unprivileged_runner
@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_a_root_owned_link_to_a_directory_nginx_owns_is_kept_untouched(tmp_path, script):
    """An administrator who moved the data elsewhere keeps working. The link is the administrator's, the target is nginx's.

    The target is judged through the link (`stat -L`): the link's own owner differs from the target's here, which the plain
    `stat` the first version used got wrong."""
    _link_all_runtime_dirs(tmp_path, ROOT_OWNED_DIR)
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")

    result, chowns = _run(tmp_path, _accounts(nginx="root", link_owner="me") + lifted)

    assert result.returncode == 0, result.stderr
    assert chowns == []


@needs_unprivileged_runner
@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_a_root_owned_link_to_a_directory_nginx_does_not_own_is_refused(tmp_path, script):
    target = _victim_dir(tmp_path)
    _link_all_runtime_dirs(tmp_path, target)
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")

    result, chowns = _run(tmp_path, _accounts(nginx="root", link_owner="me") + lifted)

    assert result.returncode != 0 and "done" not in result.stdout
    assert list(target.iterdir()) == []
    assert chowns == []


@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_the_runtime_directories_get_their_mode_before_they_are_handed_to_nginx(tmp_path, script):
    """Until the chown the directory is root's, so nothing can swap it under the chmod."""
    stat_at_chown = 'chown() { echo "$* mode=$(stat -c %a "${@: -1}")" >> "$CHOWNS"; }\n'
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")
    script_text = HEADER % {"root": tmp_path, "safe_fs": SAFE_FS} + stat_at_chown + retarget(lifted, tmp_path, *PREFIXES) + "\necho done\n"
    result = bash(script_text, env={"PATH": "/usr/bin:/bin"})

    assert result.returncode == 0, result.stderr
    lines = (tmp_path / "chowns").read_text(encoding="utf-8").splitlines()
    tmp_dir = next(line for line in lines if line.split()[-2] == f"{tmp_path}/var/tmp/bunkerweb")
    assert tmp_dir.endswith("mode=2770"), lines


def test_start_sh_writes_tmp_env_by_renaming_over_a_planted_link(tmp_path):
    victim = _victim_dir(tmp_path)
    secret = victim / "root-file"
    secret.write_text("keep\n", encoding="utf-8")
    secret.chmod(0o600)
    (tmp_path / "var/tmp/bunkerweb").mkdir(parents=True)
    (tmp_path / "var/tmp/bunkerweb/tmp.env").symlink_to(secret)
    text = (SCRIPTS / "start.sh").read_text(encoding="utf-8")

    result, chowns = _run(tmp_path, function(text, "write_tmp_env_file"), f'\nwrite_tmp_env_file "{tmp_path}/var/tmp/bunkerweb/tmp.env" "IS_LOADING=yes"')

    assert result.returncode == 0, result.stderr
    assert secret.read_text(encoding="utf-8") == "keep\n", "root wrote through the planted link"
    assert secret.stat().st_mode & 0o7777 == 0o600, "root chmod'ed the link target"
    assert not any(str(secret) in line for line in chowns), chowns
    tmp_env = tmp_path / "var/tmp/bunkerweb/tmp.env"
    assert tmp_env.is_file() and not tmp_env.is_symlink()
    assert tmp_env.read_text(encoding="utf-8") == "IS_LOADING=yes\n"
    assert tmp_env.stat().st_mode & 0o7777 == 0o660
    assert not list((tmp_path / "var/tmp").glob(".bw-stage.*"))


# The swap: a directory only nginx can replace (/var/tmp/bunkerweb, whose parent is sticky) becomes a link to a directory
# root owns, after bw_ensure_dir has judged it and before the file is written. `mktemp` is the first thing both writers
# call, so the shim swaps there, then records who ran the command ("nginx" under the setpriv function above).
SHIM = r"""#!/bin/bash
if [ ! -e "$SWAP_DONE" ]; then
    : > "$SWAP_DONE"
    rm -rf -- "$SWAP_DIR"
    ln -s "$SWAP_TO" "$SWAP_DIR"
fi
echo "${BW_TEST_AS_NGINX:-root} $(basename "$0") $*" >> "$SHIM_LOG"
exec "/usr/bin/$(basename "$0")" "$@"
"""


def _race(tmp_path, lifted, tail, swap_to):
    shims = tmp_path / "shims"
    shims.mkdir()
    for name in ("mktemp", "mv", "chmod"):
        shim = shims / name
        shim.write_text(SHIM, encoding="utf-8")
        shim.chmod(0o755)
    directory = tmp_path / "var/tmp/bunkerweb"
    directory.mkdir(parents=True)
    env = {
        "PATH": f"{shims}:/usr/bin:/bin",
        "SWAP_DIR": str(directory),
        "SWAP_TO": str(swap_to),
        "SWAP_DONE": str(tmp_path / "swapped"),
        "SHIM_LOG": str(tmp_path / "shim.log"),
    }
    script = HEADER % {"root": tmp_path, "safe_fs": SAFE_FS} + lifted + tail + "\necho done\n"
    result = bash(script, env=env)
    log = (tmp_path / "shim.log").read_text(encoding="utf-8").splitlines() if (tmp_path / "shim.log").exists() else []
    return result, log


@needs_unprivileged_runner
def test_the_tmp_env_write_cannot_be_redirected_into_a_directory_nginx_cannot_write(tmp_path):
    """The directory is swapped for a link to one nginx cannot write between the check and the write.

    The staging and the rename run as nginx, so the swap can only reach what nginx could write anyway. The runner stands
    for nginx and the victim is a directory of the test's own with the write bit removed, which an unprivileged user cannot
    write whoever it is: no real system directory is involved, and no host's permissions decide the outcome (/usr/share is
    writable by the runner user on GitHub's images)."""
    text = (SCRIPTS / "start.sh").read_text(encoding="utf-8")
    victim = _victim_dir(tmp_path)
    victim.chmod(0o555)
    try:
        _, log = _race(tmp_path, function(text, "write_tmp_env_file"), f'\nwrite_tmp_env_file "{tmp_path}/var/tmp/bunkerweb/tmp.env" "IS_LOADING=yes"', victim)
        left_in_victim = sorted(entry.name for entry in victim.iterdir())
    finally:
        victim.chmod(0o755)

    assert (tmp_path / "swapped").exists(), "the swap never ran: the shim saw no mktemp"
    assert left_in_victim == [], "the file reached the directory behind the link"
    assert log, "anti-vacuity: nothing was staged"
    assert all(line.startswith("nginx ") for line in log), f"root staged or renamed after the swap: {log}"
    assert [line.split()[1] for line in log] == ["mktemp"], "nothing may be renamed once the staging failed"


def test_the_tmp_env_write_runs_every_step_as_nginx(tmp_path):
    """The same guarantee without a root-owned victim: whatever the directory resolves to, no step runs as root."""
    text = (SCRIPTS / "start.sh").read_text(encoding="utf-8")
    victim = _victim_dir(tmp_path)

    result, log = _race(tmp_path, function(text, "write_tmp_env_file"), f'\nwrite_tmp_env_file "{tmp_path}/var/tmp/bunkerweb/tmp.env" "IS_LOADING=yes"', victim)

    assert result.returncode == 0, result.stderr
    assert log and all(line.startswith("nginx ") for line in log), f"a step ran as root: {log}"
    assert [line.split()[1] for line in log] == ["mktemp", "chmod", "mv"], log


def test_a_write_as_nginx_replaces_a_planted_link_and_keeps_the_mode(tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("keep\n", encoding="utf-8")
    secret.chmod(0o600)
    directory = tmp_path / "var/tmp/bunkerweb"
    directory.mkdir(parents=True)
    (directory / "tmp.env").symlink_to(secret)

    result, _ = _run(tmp_path, f'\nprintf "A=1\\n" | bw_write_file_as_nginx "{directory}/tmp.env" 660')

    assert result.returncode == 0, result.stderr
    assert secret.read_text(encoding="utf-8") == "keep\n" and secret.stat().st_mode & 0o7777 == 0o600
    written = directory / "tmp.env"
    assert written.is_file() and not written.is_symlink() and written.read_text(encoding="utf-8") == "A=1\n"
    assert written.stat().st_mode & 0o7777 == 0o660
    assert [entry.name for entry in directory.iterdir()] == ["tmp.env"], "a staging file was left behind"


def test_a_write_as_nginx_without_a_way_to_become_nginx_writes_nothing(tmp_path):
    """No root fallback: when the helper cannot drop to nginx, the write fails and the destination stays as it was."""
    directory = tmp_path / "var/tmp/bunkerweb"
    directory.mkdir(parents=True)
    (directory / "tmp.env").write_text("OLD=1\n", encoding="utf-8")
    script = f"""
log() {{ :; }}
source {SAFE_FS}
bw_nginx_user=no-such-account-bw
printf 'NEW=1\\n' | bw_write_file_as_nginx "{directory}/tmp.env" 660
echo "rc=$?"
"""

    result = bash(script, env={"PATH": "/usr/bin:/bin"})

    assert "rc=0" not in result.stdout, result.stdout
    assert (directory / "tmp.env").read_text(encoding="utf-8") == "OLD=1\n"
    assert [entry.name for entry in directory.iterdir()] == ["tmp.env"]


def test_start_sh_replaces_a_previous_tmp_env(tmp_path):
    """Anti-vacuity: the file still changes on every start."""
    (tmp_path / "var/tmp/bunkerweb").mkdir(parents=True)
    (tmp_path / "var/tmp/bunkerweb/tmp.env").write_text("OLD=1\n", encoding="utf-8")
    text = (SCRIPTS / "start.sh").read_text(encoding="utf-8")

    result, _ = _run(tmp_path, function(text, "write_tmp_env_file"), f'\nwrite_tmp_env_file "{tmp_path}/var/tmp/bunkerweb/tmp.env" "NEW=1"')

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "var/tmp/bunkerweb/tmp.env").read_text(encoding="utf-8") == "NEW=1\n"


def test_a_failed_tmp_env_write_stops_the_start():
    text = (SCRIPTS / "start.sh").read_text(encoding="utf-8")
    assert re.search(r'write_tmp_env_file "\$tmp_env_path" "\$tmp_env_content" \|\| \{\n.*?exit 1', text, re.S), "start() ignores a failed tmp.env write"


def test_every_wrapper_sources_the_helper_it_calls():
    for script in DIR_SCRIPTS:
        text = (SCRIPTS / script).read_text(encoding="utf-8")
        assert "source /usr/share/bunkerweb/scripts/safe-fs.sh" in text, script


@pytest.mark.parametrize("script", DIR_SCRIPTS)
def test_a_rebooted_host_gets_every_runtime_directory(tmp_path, script):
    """Anti-vacuity: /var/run and /var/tmp are wiped by a reboot, and the wrapper recreates them for nginx."""
    lifted = block((SCRIPTS / script).read_text(encoding="utf-8"), DIR_BLOCK, "the runtime directory blocks")
    result, chowns = _run(tmp_path, lifted)

    assert result.returncode == 0, result.stderr
    for directory in ("var/run/bunkerweb", "var/tmp/bunkerweb", "var/log/bunkerweb"):
        assert (tmp_path / directory).is_dir(), f"{directory} was not recreated"
        assert f"nginx:nginx {tmp_path / directory}" in "\n".join(chowns), f"{directory} was not handed to nginx: {chowns}"
    assert (tmp_path / "var/tmp/bunkerweb").stat().st_mode & 0o7777 == 0o2770


@pytest.mark.parametrize("definition", sorted(ROOT.glob("src/linux/fpm-fedora-*")) + sorted(ROOT.glob("src/linux/fpm-rhel-*")), ids=lambda p: p.name)
def test_rpm_packages_depend_on_the_tools_that_drop_to_nginx(definition):
    """setpriv and runuser come from util-linux, which a minimal Fedora does not have. It is Essential on Debian and Ubuntu."""
    assert "--depends util-linux " in definition.read_text(encoding="utf-8")
