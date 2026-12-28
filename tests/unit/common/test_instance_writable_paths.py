"""An instance runs on a read-only file system (examples/hardened): only the tmpfs folders listed there can be written.

The reload marker used to sit directly in `/var/tmp/`, outside that list, so every configuration push was refused.
"""

import re
import shutil
from pathlib import Path

import pytest
import yaml

import test_api_reload_bounds_lua as bounds

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
WRITABLE = [
    mount.split(":")[0]
    for mount in yaml.safe_load((ROOT / "examples" / "hardened" / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["bunkerweb"]["tmpfs"]
]

# Paths outside that list which the instance names. It only reads them, or they lead elsewhere. A new file the instance
# writes does not belong here: put it under one of the folders of the list.
READ_ONLY = {
    "/data",  # the persistent folder of the image
    "/etc",
    "/etc/hostname",
    "/etc/os-release",
    "/etc/rc.conf.d",  # FreeBSD
    "/etc/rc.d",  # FreeBSD
    "/run/secrets",
    "/var/log/bunkerweb/error.log",  # a link to the container output
    "/var/log/nginx/error.log",  # only matched in the output of nginx -t
}


def _instance_files():
    """The code that runs in the BunkerWeb container."""
    yield from sorted((SRC / "bw" / "lua" / "bunkerweb").glob("*.lua"))
    yield SRC / "bw" / "entrypoint.sh"
    yield from (SRC / "common" / "helpers" / name for name in ("utils.sh", "data.sh", "healthcheck.sh"))
    yield from sorted(path for path in (SRC / "common" / "confs").rglob("*") if path.is_file())
    yield from sorted((SRC / "common" / "core").glob("*/*.lua"))
    yield from sorted(path for path in (SRC / "common" / "core").glob("*/confs/**/*") if path.is_file())


def test_the_instance_names_no_path_outside_the_writable_folders_of_the_hardened_example():
    literal = re.compile(r"(?<![\w.}/-])/(?:var|tmp|etc|run|data)(?![\w.-])[\w./-]*")
    outside = []
    for path in _instance_files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("#", "--")):
                continue
            for found in literal.findall(line):
                name = found.rstrip("./") or found
                if name in READ_ONLY or any(name == folder or name.startswith(folder + "/") for folder in WRITABLE):
                    continue
                outside.append(f"{path.relative_to(ROOT)}:{number}: {found}")
    assert not outside, "not writable on a read-only file system:\n" + "\n".join(outside)


@pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")
def test_a_reload_is_accepted_on_a_read_only_file_system(monkeypatch):
    folders = ", ".join(f'"{folder}/"' for folder in WRITABLE)
    read_only_open = f"""local function open(path, mode)
    if mode == "w" then
        for _, folder in ipairs({{ {folders} }}) do
            if path:sub(1, #folder) == folder then
                return {{ write = function(_, v) files[path] = v; marker = v; return true end, close = function() return true end }}
            end
        end
        return nil, path .. ": Read-only file system"
    end
    if files[path] == nil then return nil end
    return {{ read = function() return files[path] end, close = function() end }}
end
local function remove("""
    harness, replaced = re.subn(r"local function open\(path, mode\).*?\nlocal function remove\(", lambda _: read_only_open, bounds.HARNESS, flags=re.S)
    assert replaced == 1, "the open() of the reload harness moved"
    monkeypatch.setattr(bounds, "HARNESS", harness)

    answer = bounds.run_reload()

    assert answer["status"] == 200, answer
