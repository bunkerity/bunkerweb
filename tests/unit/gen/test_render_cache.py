"""Exercise the worker's fresh output directory and compare each publication with a clean render."""

import random
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

import config_snapshots
import Templator as T

COMMON = Path(__file__).resolve().parents[3] / "src/common"
A, B = "a.example.test", "b.example.test"


def tree(root):
    return {
        str(path.relative_to(root)): (path.stat().st_mode, path.stat().st_uid, path.stat().st_gid, None if path.is_dir() else path.read_bytes())
        for path in root.rglob("*")
    }


@pytest.fixture
def generate(tmp_path, monkeypatch, render_database):
    monkeypatch.setattr(T, "sep", str(tmp_path))
    monkeypatch.setattr(T, "effective_cpu_count", lambda: 2)
    monkeypatch.setenv("CUSTOM_CONFIGS_RENDER_PATH", str(tmp_path / "custom"))
    cache = Path("/var/cache/bunkerweb")

    def redirected(method):
        def call(path, *args, **kwargs):
            if path == Path("/usr/share/bunkerweb/db") and method.__name__ == "is_dir":
                return False
            if path.is_relative_to(cache):
                path = tmp_path / path.relative_to("/")
            return method(path, *args, **kwargs)

        return call

    for method in ("is_file", "is_dir", "read_text", "iterdir"):
        monkeypatch.setattr(Path, method, redirected(getattr(Path, method)))

    # Count actual Jinja evaluations in the forked workers, independent of any reuse counter.
    original = T.Templator._render_template
    seen = tmp_path / "seen"
    seen.mkdir()

    def trace(self, template, *args, **kwargs):
        if kwargs.get("subpath"):
            (seen / (kwargs["subpath"] + "@" + template.replace("/", "@"))).touch()
        return original(self, template, *args, **kwargs)

    monkeypatch.setattr(T.Templator, "_render_template", trace)
    read = config_snapshots.read_database_config
    main = str(COMMON / "gen/main.py")
    args = [main, "--settings", str(COMMON / "settings.json"), "--templates", str(COMMON / "confs"), "--core", str(COMMON / "core")]
    for name in ("plugins", "pro-plugins", "target"):
        args.extend([f"--{name}", str(tmp_path / name)])

    def run(services, **settings):
        declared = {f"{server}_{key}": val for server, values in services.items() for key, val in ({"SERVER_NAME": server} | values).items()}
        config = {"MULTISITE": "yes", "SERVER_NAME": " ".join(services), "USE_REAL_IP": "yes", "USE_REVERSE_PROXY": "yes", **settings, **declared}
        saved = render_database.save_config(config, "scheduler", changed=True)
        assert not isinstance(saved, str), saved
        snapshots = read(render_database, for_render=True)
        monkeypatch.setattr(config_snapshots, "read_database_config", lambda *a, **kw: tuple(d.copy() for d in snapshots))

        def render(prefix):
            with TemporaryDirectory(prefix=prefix, dir=tmp_path) as directory:
                monkeypatch.setattr(sys, "argv", [*args, "--output", directory])
                runpy.run_path(main, run_name="__main__")
                return tree(Path(directory))

        for marker in seen.iterdir():
            marker.unlink()
        actual = render("bw-render-")
        run.evaluated = {tuple(marker.name.replace("@", "/").split("/", 1)) for marker in seen.iterdir()}
        rendered = {server for server, _ in run.evaluated}
        expected = render("reference-")
        assert actual.keys() == expected.keys()
        for path, data in expected.items():
            assert actual[path] == data, path
        for service, values in services.items():
            assert (service in actual) == (values.get("IS_DRAFT") != "yes")
        run.output = actual
        return rendered

    return run


def test_one_service_and_file_dependencies(generate, tmp_path, monkeypatch):
    services = {A: {"MAX_CLIENT_SIZE": "9m"}, B: {}}
    assert generate(services) == {A, B}
    services[A]["MAX_CLIENT_SIZE"] = "12m"
    assert generate(services) == {A}
    assert generate(services) == set()

    realip = tmp_path / "var/cache/bunkerweb/realip" / B / "combined.list"
    realip.parent.mkdir(parents=True)
    for address in ("192.0.2.1", "192.0.2.2"):
        realip.write_text(address + "\n")
        assert generate(services) == {B}

    custom = tmp_path / "custom/modsec" / A / "policy.conf"
    custom.parent.mkdir(parents=True)
    custom.touch()
    assert generate(services) == {A}
    custom.unlink()
    assert generate(services) == {A}

    crs = tmp_path / "var/cache/bunkerweb/modsecurity"
    plugin = crs / "crs/plugins/example"
    plugin.mkdir(parents=True)
    (crs / "crs-plugins.json").write_text('{"a.example.test":["example"]}')
    assert generate(services) == {A, B}
    (plugin / "one-before.conf").touch()
    assert generate(services) == {A}

    mtls = tmp_path / "var/cache/bunkerweb/mtls" / B
    mtls.mkdir(parents=True)
    (mtls / "ca.pem").write_bytes(b"synthetic")
    assert generate(services) == {A, B}
    monkeypatch.setattr(T, "_best_ssl_ecdh_curve", lambda: "test-curve")
    assert generate(services) == {A, B}


def test_stream_port_owner_moves_to_unchanged_service(generate):
    services = {A: {"SERVER_TYPE": "stream"}, B: {"SERVER_TYPE": "stream"}, "third.test": {}}
    assert generate(services) == set(services)

    def owner():
        # The database may return either service first in SERVER_NAME.
        (server,) = [name for name in (A, B) if b":1337 reuseport" in generate.output[f"{name}/server-stream.conf"][-1]]
        return server

    previous = owner()
    services[previous]["LISTEN_STREAM_PORT"] = "9001"
    assert generate(services) == {A, B}
    assert owner() != previous


def test_random_changes_match_clean_renders(generate, tmp_path, monkeypatch):
    rng = random.Random(3318)
    services = {A: {}, B: {"MAX_CLIENT_SIZE": "4m"}}
    settings = {}
    plugin = tmp_path / "plugins/extra/confs/server-http/extra.conf"
    clock = SimpleNamespace(time=lambda: tick)
    original_import = T.import_module
    monkeypatch.setattr(T, "import_module", lambda name: clock if name == "time" else original_import(name))
    changing = tmp_path / "input.txt"
    custom = tmp_path / "custom/modsec" / B / "site.conf"
    cache = tmp_path / "var/cache/bunkerweb/realip" / A / "combined.list"
    for path in (plugin, custom, cache):
        path.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text("{{ SERVER_NAME }}")
    plugin.with_name("fresh.conf").write_text('{{ import("time").time() }} {{ read_lines("' + str(changing) + '")|join }}')
    tick = 0
    changing.write_text("start")
    generate(services)
    assert len(generate.evaluated) == 2 * (44 + 2)
    tick += 1
    changing.write_text("updated")
    generate(services)
    assert generate.evaluated == {(A, "server-http/fresh.conf"), (B, "server-http/fresh.conf")}
    for i in range(6):
        actions = ["change", "repeat", "service", "rename", "draft", "global", "custom", "plugin", "cache", "stream"]
        rng.shuffle(actions)
        for action in actions:
            tick += 1
            changing.write_text(f"file-{tick}")
            if action == "change":
                services[B]["MAX_CLIENT_SIZE"] = f"{rng.randrange(11, 99)}m"
            elif action == "repeat":
                if i % 2:
                    del services[A]["HTTP_PORT_1"]
                else:
                    services[A]["HTTP_PORT_1"] = str(rng.randrange(9000, 10000))
            elif action == "service":
                if i % 2:
                    del services["extra.test"]
                else:
                    services["extra.test"] = {}
            elif action == "rename":
                old = next((name for name in services if name.startswith("rename")), None)
                services[f"rename-{i}.test"] = {} if old is None else services.pop(old)
            elif action == "draft":
                services[B]["IS_DRAFT"] = "no" if i % 2 else "yes"
            elif action == "global":
                settings["CLIENT_BODY_TIMEOUT"] = f"{rng.randrange(10, 90)}s"
            elif action == "custom":
                if i % 2:
                    custom.unlink()
                else:
                    custom.write_text("# local\n")
            elif action == "plugin":
                if i % 3 == 2:
                    plugin.unlink()
                else:
                    plugin.write_text("{{ SERVER_NAME }} # " + str(i))
            elif action == "cache":
                cache.write_text(f"192.0.2.{i + 1}\n")
            elif action == "stream":
                services[A].update(SERVER_TYPE="stream" if i % 2 else "http", LISTEN_STREAM_PORT="8445")
            generate(services, **settings)
            for name, values in services.items():
                if values.get("IS_DRAFT") != "yes":
                    assert (name, "server-http/fresh.conf") in generate.evaluated
                    assert generate.output[f"{name}/server-http/fresh.conf"][-1] == f"{tick} {changing.read_text()}".encode()


def test_shipped_service_templates_are_reused(generate):
    generate({A: {}})
    assert len(generate.evaluated) == 44
    assert generate({A: {}}) == set()


def test_private_render_keeps_job_environment_validation(generate):
    with pytest.raises(SystemExit) as failure:
        generate({A: {"INJECT_BODY": "prefix\0suffix"}})
    assert failure.value.code != 0


def test_loader_winner_and_observed_file_are_rechecked(generate, tmp_path, monkeypatch):
    load = T.Templator._load_jinja_env
    directory = tmp_path / "plugins/extra/confs"
    template = directory / "server-http/server.conf"
    template.parent.mkdir(parents=True)

    def override(self):
        env = load(self)
        env.loader.searchpath.insert(0, str(directory))
        return env

    monkeypatch.setattr(T.Templator, "_load_jinja_env", override)
    services = {A: {}}
    generate(services)
    value = tmp_path / "value"
    value.write_text("first")
    template.write_text('{{ import("pathlib").Path("' + str(value) + '").read_text() }}')
    expected = {(A, "server-http/server.conf")}
    generate(services)
    assert generate.evaluated == expected
    assert generate(services) == set()
    value.write_text("next")
    generate(services)
    assert generate.evaluated == expected
    assert generate.output[f"{A}/server.conf"][-1] == b"next"
    template.write_text('{{ import("pathlib").Path("' + str(value) + '").read_text(encoding="utf-8") }}')
    for text in ("again", "last"):
        value.write_text(text)
        generate(services)
        assert generate.evaluated == expected
        assert generate.output[f"{A}/server.conf"][-1] == text.encode()
    template.unlink()
    generate(services)
    assert generate.evaluated == expected
    assert b"server_name" in generate.output[f"{A}/server.conf"][-1]


def test_literal_dependencies_follow_parent_source():
    from render_cache import template_keys

    sources = {"child": '{% extends "base" %}', "base": "{% block label %}before{% endblock %}"}
    before = template_keys(T.Environment(), sources, ["child"])
    sources["base"] = "{% block label %}after{% endblock %}"
    assert template_keys(T.Environment(), sources, ["child"])["child"] != before["child"]
    sources["base"] = '{% include "child" %}'
    assert not template_keys(T.Environment(), sources, ["child"])
    del sources["base"]
    assert not template_keys(T.Environment(), sources, ["child"])


def test_template_sources_dependencies_and_shared_maps(generate, tmp_path):
    root = tmp_path / "plugins/extra/confs"
    directory = root / "server-http"
    directory.mkdir(parents=True)
    partial = root / "partials/value"
    partial.parent.mkdir()
    partial.write_text("{{ SERVER_NAME }}")
    source = directory / "extra.conf"
    source.write_text('{% include "partials/value" %}')
    (directory / "other.conf").write_text('{{ all["SERVER_NAME"] }} {{ global_config["SERVER_NAME"] }}')
    (directory / "mutate.conf").write_text("{% set _ = all.clear() %}{% set _ = global_config.clear() %}")
    services = {A: {}, B: {}}
    generate(services)
    generate(services)
    always = {(host, "server-http/mutate.conf") for host in services}
    assert generate.evaluated == always
    assert generate.output[f"{B}/server-http/other.conf"][-1].split()[0] == B.encode()
    for template in (source, partial):
        template.write_text(template.read_text() + " changed")
        generate(services)
        assert generate.evaluated == always | {(host, "server-http/extra.conf") for host in services}
    partial.write_text('{{ read_lines("' + str(tmp_path / "file") + '") | join }}')
    for value in ("one", "two"):
        (tmp_path / "file").write_text(value)
        generate(services)
        assert generate.evaluated == always | {(host, "server-http/extra.conf") for host in services}
        assert generate.output[f"{B}/server-http/extra.conf"][-1] == f"{value} changed".encode()


@pytest.mark.parametrize(
    "source",
    [
        '{{ import("time").time() }}',
        '{{ import("json") }}',
        '{{ import("ti" ~ "me").time() }}',
        '{% set load = import %}{{ load("time").time() }}',
        '{{ import("os").getenv("HOSTNAME") }}',
        '{{ read_lines("value") | join }}',
        "{{ random(16) }}",
        "{{ [1, 2] | random }}",
        '{{ import("pathlib").Path("value").read_bytes() }}',
        '{{ import("pathlib").Path("value").stat().st_size }}',
        '{{ import("pathlib").Path("value")["read_text"]() }}',
        '{% set path = import("pathlib").Path("value") %}{{ (path | attr("read_text"))() }}',
        '{% set read = import("pathlib").Path("value").read_text %}{{ read() }}',
        '{% include "partial" %}',
        "{% include SERVER_NAME %}",
        '{% extends "partial" %}',
        '{% from "partial" import now %}{{ now() }}',
        "{{ plugin_conf_contexts | join }}",
        "{{ STREAM_REUSEPORT_PORTS | join }}",
        '{{ all.update({"SERVER_NAME": "other"}) }}',
        '{{ all["items"] }}',
        "{{ is_custom_conf }}",
        '{{ [all] | join(attribute="items") }}',
        '{{ SERVER_NAME is sameas all["SERVER_NAME"] }}',
    ],
)
def test_untracked_inputs(source):
    from render_cache import template_keys

    sources = {"candidate": source, "partial": "{{ random(12) }}", "safe": "{{ SERVER_NAME }}"}
    assert template_keys(T.Environment(), sources, sources).keys() == {"safe"}


def test_refused_inputs_change_without_settings_or_source_edits(generate, tmp_path, monkeypatch):
    root = tmp_path / "plugins/extra/confs"
    templates = root / "server-http"
    templates.mkdir(parents=True)
    value = tmp_path / "input"
    read = '{{ read_lines("' + str(value) + '") | join }}'
    (root / "partials").mkdir()
    (root / "partials/value").write_text(read)
    path = 'import("pathlib").Path("' + str(value) + '")'
    examples = {
        "clock": '{{ import("time").time() }}',
        "computed": '{{ import("ti" ~ "me").time() }}',
        "alias": '{% set load = import %}{{ load("time").time() }}',
        "helper": '{{ random(1, "12") }}',
        "filter": '{{ ["1", "2"] | random }}',
        "lines": read,
        "bytes": "{{ " + path + ".read_bytes() | int }}",
        "stat": "{{ " + path + ".stat().st_size }}",
        "method": "{{ " + path + '.read_text(encoding="utf-8") | trim }}',
        "include": '{% include "partials/value" %}',
        "parent": '{% extends "partials/value" %}',
    }
    for name, source in examples.items():
        (templates / f"{name}.conf").write_text(source)
    original_import, choice = T.import_module, random.choice
    clock = SimpleNamespace(time=lambda: tick)
    monkeypatch.setattr(T, "import_module", lambda name: clock if name == "time" else original_import(name))
    monkeypatch.setattr(T, "choice", lambda seq: tick if seq == "12" else choice(seq))
    monkeypatch.setattr(random, "choice", lambda seq: tick if seq == ["1", "2"] else choice(seq))
    for tick in ("1", "2"):
        value.write_text("1" if tick == "1" else "2\n")
        generate({A: {}})
        for name in examples:
            assert generate.output[f"{A}/server-http/{name}.conf"][-1] == tick.encode(), name
    assert generate.evaluated == {(A, f"server-http/{name}.conf") for name in examples}


def test_incomplete_or_unusable_state_and_interrupted_install(generate, tmp_path, monkeypatch):
    import render_cache
    import sync_tree

    services = {A: {}, B: {}}
    state = tmp_path / "var/tmp/bunkerweb/render-cache"
    assert generate(services) == {A, B}
    assert state.stat().st_mode & 0o777 == 0o600
    with monkeypatch.context() as patch:
        patch.setattr(render_cache, "version", "another Python build")
        assert generate(services) == {A, B}
    assert generate(services) == {A, B}
    for damage in ("truncate", "corrupt", "permissions", "missing", "link"):
        data = state.read_bytes()
        if damage == "truncate":
            state.write_bytes(data[:-1])
        elif damage == "corrupt":
            state.write_bytes(data[:70] + b"!" + data[71:])
        elif damage == "permissions":
            state.chmod(0o644)
        elif damage == "missing":
            state.unlink()
        else:
            state.rename(state.with_suffix(".old"))
            state.symlink_to(state.with_suffix(".old"))
        assert generate(services) == {A, B}, damage

    saved = state.read_bytes()
    services[A]["MAX_CLIENT_SIZE"] = "33m"

    def interrupt(source, destination):
        assert (source / B / "server.conf").is_file()
        assert not list(destination.iterdir())
        raise OSError("interrupted install")

    with monkeypatch.context() as patch:
        patch.setattr(sync_tree, "replace", interrupt)
        with pytest.raises(SystemExit) as failure:
            generate(services)
        assert failure.value.code != 0
    assert state.read_bytes() == saved
    assert generate(services) == {A}
