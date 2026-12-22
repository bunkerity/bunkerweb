"""One vendored NGINX tree: every distribution, Fedora 44 included, compiles its dynamic modules against it."""

import json
from pathlib import Path
import re

DEPS = Path(__file__).resolve().parents[3] / "src/deps"
ROOT = DEPS.parents[1]


def _nginx_entries():
    return [
        dep for dep in json.loads((DEPS / "deps.json").read_text())["git_repository"] if dep["id"].startswith("nginx") and not dep["id"].startswith("nginx_")
    ]


def test_deps_json_carries_a_single_nginx_entry():
    assert [dep["id"] for dep in _nginx_entries()] == ["nginx"]


def test_only_the_main_nginx_tree_is_vendored():
    assert sorted(path.name for path in (DEPS / "src").glob("nginx*") if not path.name.startswith("nginx_")) == ["nginx"]


def test_install_sh_has_no_per_distribution_nginx_tree():
    text = (DEPS / "install.sh").read_text()
    assert 'export CHANGE_DIR="/tmp/bunkerweb/deps/src/nginx"' in text
    assert not re.search(r"deps/src/nginx-\d", text)
    assert "fedora:44" not in text


def test_fedora_44_pins_follow_the_vendored_tree():
    version = re.search(r"Nginx v([\d.]+)", _nginx_entries()[0]["name"]).group(1)
    assert f"ENV NGINX_VERSION={version}\n" in (ROOT / "src/linux/Dockerfile-fedora-44").read_text()
    assert f"ENV NGINX_VERSION={version}\n" in (ROOT / "tests/linux/Dockerfile-fedora-44").read_text()
    fpm = (ROOT / "src/linux/fpm-fedora-44").read_text()
    assert f"--depends 'nginx = 2:{version}'" in fpm
    assert f"--depends 'nginx-mod-stream = 2:{version}'" in fpm
