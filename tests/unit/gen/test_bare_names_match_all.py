"""A bare ``{{ KEY }}`` in an NGINX template must read what ``all["KEY"]``, variables.env and the database say.

The generator runs as ``gen/main.py`` itself, fed by a real SQLite ``Database``: the bare names are built from the stored
rows and ``all`` from the resolved configuration, so only the real pair can show them drifting apart.
"""

import logging
import sys
from contextlib import suppress
from functools import partial
from json import loads
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

import pytest

COMMON = Path(__file__).resolve().parents[3] / "src" / "common"
LOG = logging.getLogger("bare-names")
MISSING = "<undefined>"


def configurator(env):
    from Configurator import Configurator  # type: ignore

    return Configurator(str(COMMON / "settings.json"), str(COMMON / "core"), [], [], env, LOG)


def boot(db):
    """First scheduler start: tables, then the built-in templates."""
    conf = configurator({"SERVER_NAME": "app1.test"})
    ok, err = db.init_tables([conf.get_settings(), conf.get_plugins("core"), conf.get_plugins("external"), conf.get_plugins("pro")])
    assert not err, err
    assert db.initialize_db(version="1.6.21~rc1", integration="Docker") == ""
    for name in ("low", "high"):
        settings = loads((COMMON / "core" / "templates" / "templates" / f"{name}.json").read_text())["settings"]
        assert db.create_template(name, name=name, settings=settings, steps=[{"title": "S", "settings": list(settings)}]) == ""


def env_save(db, env):
    conf = configurator(env)
    ret = db.save_config(conf.get_config(db, first_run=False), "scheduler", changed=False, explicit_keys=conf.explicit_keys)
    assert not isinstance(ret, str), ret


def generate(db, tmp_path, monkeypatch, templates, core):
    """Run gen/main.py against ``db`` and return the installed output directory."""
    import sync_tree  # type: ignore
    import Templator as T  # type: ignore

    db_dir = "/usr/share/bunkerweb/db"
    is_dir = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda self: self.as_posix() == db_dir or is_dir(self))
    monkeypatch.setitem(sys.modules, "Database", SimpleNamespace(Database=lambda *args, **kwargs: db))
    monkeypatch.setattr(T, "sep", str(tmp_path))  # Jinja bytecode cache
    guard = partial(sync_tree.install_guard, reloading=tmp_path / "reloading", generating=tmp_path / "generating", nginx_pid=tmp_path / "nginx.pid")
    monkeypatch.setattr(sync_tree, "install_guard", guard)

    output, plugins = tmp_path / "output", tmp_path / "plugins"
    output.mkdir()
    plugins.mkdir()
    argv = ["main.py", "--settings", str(COMMON / "settings.json"), "--templates", str(templates), "--core", str(core)]
    argv += ["--plugins", str(plugins), "--pro-plugins", str(plugins), "--output", str(output), "--target", str(tmp_path / "target")]
    monkeypatch.setattr(sys, "argv", argv)
    with suppress(KeyError):
        monkeypatch.delenv("DATABASE_URI")
    run_path(str(COMMON / "gen" / "main.py"), run_name="__main__")
    return output


def probe_line(name, expression):
    return f'{name}\t{{{{ {expression} }}}}\t{{{{ all["{name}"] }}}}\n'


def assert_bare_names_match(db, tmp_path, monkeypatch):
    from env_file import parse_env_file  # type: ignore

    multisite = db.get_config()["MULTISITE"] == "yes"
    services = db.get_config()["SERVER_NAME"].split()
    prefixes = tuple(f"{service}_" for service in services)
    resolved = db.get_config(methods=True)

    keys, from_template, global_keys, global_from_template = set(), set(), set(), set()
    for key, data in resolved.items():
        prefix = next((p for p in prefixes if multisite and key.startswith(p)), "")
        name = key[len(prefix) :]  # noqa: E203
        if name in ("SERVER_NAME", "NGINX_PREFIX", "DATABASE_URI"):
            continue
        (keys if prefix or not multisite else global_keys).add(name)
        if data["template"]:
            (from_template if prefix or not multisite else global_from_template).add(name)

    # `| default` and `is defined` ignore the Undefined fallback, so a template value must be a real variable.
    probe = "".join(probe_line(name, name) for name in sorted(keys))
    probe += "".join(probe_line(name, f'{name}|default("{MISSING}")') for name in sorted(from_template))
    global_probe = "".join(probe_line(name, name) for name in sorted(global_keys or keys))
    global_probe += "".join(probe_line(name, f'{name}|default("{MISSING}")') for name in sorted(global_from_template))

    confs, core = tmp_path / "confs", tmp_path / "core"
    (confs / "server-http").mkdir(parents=True)
    (confs / "http").mkdir()
    core.mkdir()
    (confs / "server-http" / "probe.conf").write_text(probe)
    (confs / "http" / "probe-global.conf").write_text(global_probe)

    output = generate(db, tmp_path, monkeypatch, confs, core)
    variables = parse_env_file(output / "variables.env")

    wrong = []
    for service in services:
        prefix = f"{service}_" if multisite else ""
        path = output / service / "probe.conf" if multisite else output / "probe.conf"
        for line in path.read_text().splitlines():
            name, bare, in_all = line.split("\t")
            expected = resolved.get(f"{prefix}{name}", resolved.get(name))
            if expected is None:  # a key only another service has
                continue
            if bare == MISSING and not expected["template"]:  # only another service's template provides it
                continue
            if not bare == in_all == variables.get(f"{prefix}{name}", variables.get(name)) == expected["value"]:
                wrong.append(f"{service} {name}: nginx={bare!r} all={in_all!r} database={expected['value']!r}")
    for line in (output / "http" / "probe-global.conf").read_text().splitlines():
        name, bare, in_all = line.split("\t")
        if bare != in_all:
            wrong.append(f"global {name}: nginx={bare!r} all={in_all!r}")
    assert not wrong, "\n".join(wrong)


# MAX_CLIENT_SIZE: low=100m, high=10m, plugin default 10m. SSL_PROTOCOLS: high narrows the plugin default.
SERVICE = {"MAX_CLIENT_SIZE": "20m", "REFERRER_POLICY": "no-referrer"}
GLOBAL = {"MAX_CLIENT_SIZE": "5m", "REFERRER_POLICY": "same-origin"}


@pytest.mark.parametrize("service_value", [False, True], ids=["no-S", "S"])
@pytest.mark.parametrize("global_value", [False, True], ids=["no-G", "G"])
@pytest.mark.parametrize("service_template", [None, "high", ""], ids=["inherit", "high", "opt-out"])
@pytest.mark.parametrize("global_template", [None, "low"], ids=["no-template", "low"])
def test_multisite_grid(db, tmp_path, monkeypatch, global_template, service_template, global_value, service_value):
    env = {"MULTISITE": "yes", "SERVER_NAME": "app1.test app2.test"}
    if global_template:
        env["USE_TEMPLATE"] = global_template
    if service_template is not None:
        env["app1.test_USE_TEMPLATE"] = service_template
    if global_value:
        env |= GLOBAL
    if service_value:
        env |= {f"app1.test_{key}": value for key, value in SERVICE.items()}
    boot(db)
    env_save(db, env)
    assert_bare_names_match(db, tmp_path, monkeypatch)


@pytest.mark.parametrize("global_value", [False, True], ids=["no-G", "G"])
@pytest.mark.parametrize("template", [None, "low", "high"], ids=["no-template", "low", "high"])
def test_single_site_grid(db, tmp_path, monkeypatch, template, global_value):
    env = {"MULTISITE": "no", "SERVER_NAME": "app1.test"}
    if template:
        env["USE_TEMPLATE"] = template
    if global_value:
        env |= GLOBAL
    boot(db)
    env_save(db, env)
    assert_bare_names_match(db, tmp_path, monkeypatch)


def test_global_value_written_by_the_api_under_a_global_template(db, tmp_path, monkeypatch):
    boot(db)
    env_save(db, {"MULTISITE": "yes", "SERVER_NAME": "app1.test app2.test", "USE_TEMPLATE": "low"})
    ret = db.save_config(dict(GLOBAL), "api", changed=True, skip_service_management=True, partial=True)
    assert not isinstance(ret, str), ret
    assert_bare_names_match(db, tmp_path, monkeypatch)


def test_service_template_beats_a_stored_global_value_in_the_nginx_files(db, tmp_path, monkeypatch):
    boot(db)
    env_save(db, {"MULTISITE": "yes", "SERVER_NAME": "app1.test app2.test", "MAX_CLIENT_SIZE": "5m", "app1.test_USE_TEMPLATE": "low"})
    output = generate(db, tmp_path, monkeypatch, COMMON / "confs", COMMON / "core")

    def body_size(service):
        files = sorted((output / service / "server-http").glob("*.conf"))
        return [line.strip() for file in files for line in file.read_text().splitlines() if line.strip().startswith("client_max_body_size ")]

    assert body_size("app1.test") == ["client_max_body_size 100m;"]
    assert body_size("app2.test") == ["client_max_body_size 5m;"]
