"""Every API route, called on a real database of each selected engine (``--db-engines``).

SQLite stores text in an integer column, a NUL byte and a 300 character name in a ``String(256)`` without a word; PostgreSQL
refuses all three, and no other test calls a route on anything but SQLite. The calls are built from the OpenAPI schema, so a new
route is swept without touching this file: its ordinary values first, then one odd value at a time in every path segment,
query parameter and body field, nested ones included.

A call fails the test when it answers 500, or when the database driver raised anything but an integrity error, whatever status
the route made of it, except an odd value the database refused (``DataError``) that the route answered with 400 or 422.
502 and 503 are the ordinary answers here: no instance and no broker is reachable.
"""

import sys
from base64 import b64encode
from itertools import count
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import quote

import test_biscuit_run_limit  # noqa: F401  (bootstrap: keypair, version, key file)

_ROOT = Path(__file__).resolve().parents[3]
sys.path += [str(_ROOT / "src" / "common" / d) for d in ("api", "cli", "gen")]

from fastapi.responses import PlainTextResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.exc import DataError, IntegrityError  # noqa: E402

from API import API  # type: ignore  # noqa: E402
from Configurator import Configurator  # type: ignore  # noqa: E402

import plugin_extensions  # type: ignore  # noqa: E402
from model import Base  # type: ignore  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.config as config_mod  # noqa: E402
import app.routers.jobs as jobs_mod  # noqa: E402
import app.utils as api_utils  # noqa: E402
from app.models.api_database import APIDatabase  # noqa: E402

TOKEN = "route-sweep-token"
SERVICE = "app2.example.com"
NUL = "a\x00b"
ODD_SEGMENTS = [NUL, "x" * 300, "99999999999999999999", "2147483648", "abc"]
# Wider than any column. The NUL byte is refused by one shared check, so each body sends it once, not once per field.
ODD_STRING = "x" * 5000
ODD_NUMBERS = [2**31, 10**20]

# A value the route accepts, by parameter or field name; a name missing here gets "abc".
GOOD = {
    "username": "alice",
    "hostname": "bw1",
    "service": SERVICE,
    "service_id": SERVICE,
    "plugin": "general",
    "plugin_id": "general",
    "job_name": "testjob",
    "file_name": "f.txt",
    "config_type": "server_http",
    "name": "c1",
    "template_id": "tpl1",
    "certificate_id": "1",
    "ip": "1.2.3.4",
    "session_id": "1",
    "current_session_id": "1",
    "keep_session_id": "1",
    "request_id": "abc",
    "table_name": "bans",
    "key": "bans",
    "search": "403",
    "search_panes": "status:403",
    "start": "1",
    "end": "3600",
    "password": "Sup3r-Secret-P@ss1",
    "url": "https://app2.example.com/x",
    "to_url": "https://example.com",
    "from_path": "/a",
    "match_path": "/m",
    "host": "10.0.0.1:80",
    "service_ids": SERVICE,
    "common_name": "app2.example.com",
    "fail_timeout": "10s",
    "convert_to": "draft",
    "uri": "/x",
    "credential_id": "cred1",
}
# Fields that must differ from one creation to the next, or the second one is refused before the database is written.
UNIQUE = {"id", "name", "hostname", "username", "server_name", "credential_id"}

_STEP = {"title": "s", "subtitle": "s", "settings": ["SERVER_NAME"], "configs": ["server_http/c1.conf"]}
_TEMPLATE = {
    "id": "@",
    "name": "@",
    "plugin_id": "general",
    "settings": {"SERVER_NAME": "a.example.com"},
    "steps": [_STEP],
    "configs": [{"type": "server_http", "name": "c1", "data": "# x", "step": 1}],
}
# Bodies the schema does not describe well enough to generate (free-form objects, cross-field rules). "@" is made unique.
BODIES = {
    "POST /users": {
        "username": "@",
        "password": "Sup3r-Secret-P@ss1",
        "email": "@@example.com",
        "roles": ["reader"],
        "totp_recovery_codes": ["c"],
        "language": "en",
    },
    "PATCH /users/{username}": {"theme": "dark", "email": "b@example.com", "totp_secret": "s", "totp_recovery_codes": ["c"], "language": "fr"},
    "POST /users/{username}/webauthn-credentials": {
        "credential_id": "@",
        "user_handle": "h",
        "public_key": "k",
        "name": "@",
        "sign_count": 1,
        "transports": ["usb"],
        "device_type": "single_device",
    },
    "PATCH /users/{username}/preferences/{key}": {"value": {"ip": True}},
    "POST /instances": {"hostname": "@", "name": "n", "port": 5000, "https_port": 5443, "server_name": "bwapi", "method": "api"},
    "PATCH /instances/{hostname}": {"name": "n", "port": 5000, "https_port": 5443, "server_name": "bwapi", "method": "api"},
    "POST /configs": {"service": SERVICE, "type": "server_http", "name": "@", "data": "# x"},
    "PATCH /configs/{service}/{config_type}/{name}": {"data": "# y", "is_draft": False},
    "POST /templates": _TEMPLATE | {"method": "ui"},
    "POST /templates/import": {"format": "bunkerweb-template/1", **_TEMPLATE},
    "PATCH /templates/{template_id}": {k: v for k, v in _TEMPLATE.items() if k != "id"} | {"name": "tpl1"},
    "POST /services": {"server_name": "@", "variables": {"USE_GZIP": "yes"}},
    "PATCH /services/{service}": {"variables": {"USE_GZIP": "yes"}},
    "PATCH /global_settings": {"USE_GZIP": "yes"},
    "PATCH /global_config": {"USE_GZIP": "yes"},
    "POST /resource_groups": {"id": "@", "name": "@", "description": "d", "entries": [{"kind": "ip", "value": "10.0.0.1", "comment": "c"}]},
    "PATCH /resource_groups/{group_id}": {"name": "g1", "description": "d", "entries": [{"kind": "ip", "value": "10.0.0.1"}]},
    "POST /upstreams": {"name": "@", "description": "d", "servers": [{"host": "10.0.0.1:80", "fail_timeout": "10s"}]},
    "POST /redirects": {"name": "@", "description": "d", "from_path": "/a", "to_url": "https://example.com"},
    "PATCH /users/{username}/webauthn-credentials/{credential_id}": {"name": "n", "sign_count": 2, "last_used": "2026-01-01T00:00:00+00:00"},
    "PATCH /instances/{hostname}/status": {"status": "up"},
    "POST /jobs/dispatch": {"jobs": [{"name": "j", "plugin_id": "general", "file": "j.py", "path": "jobs/j.py", "every": "once"}]},
    # The bulk routes of autoconf and the scheduler take free-form rows.
    "PUT /configs/bulk": {
        "custom_configs": [{"service_id": SERVICE, "type": "server_http", "name": "@", "data": "# x", "method": "autoconf"}],
        "method": "autoconf",
    },
    "PUT /instances/bulk": {
        "instances": [{"hostname": "@", "name": "n", "server_name": "bwapi", "type": "container", "status": "up", "env": {"API_HTTP_PORT": "5000"}}],
        "method": "autoconf",
    },
    "PUT /global_settings/config": {
        "config": {"SERVER_NAME": "app1.example.com", "MULTISITE": "yes", "USE_GZIP": "yes"},
        "method": "autoconf",
        "disable_cleanup": True,
    },
    "PUT /plugins/external": {
        "plugins": [
            {
                "id": "ext1",
                "name": "Ext",
                "description": "d",
                "version": "1.0",
                "stream": "no",
                "method": "manual",
                "checksum": "c",
                "settings": {"EXT_A": {"context": "global", "default": "", "help": "h", "id": "ext-a", "label": "l", "regex": "^.*$", "type": "text"}},
                "jobs": [{"name": "ext-job", "file": "j.py", "every": "once", "reload": False}],
            }
        ],
        "_type": "external",
        "delete_missing": False,
    },
}

_unique = count()


def _schema(spec, node):
    while True:
        if "$ref" in node:
            node = spec["components"]["schemas"][node["$ref"].rsplit("/", 1)[-1]]
            continue
        options = [o for o in node.get("anyOf", node.get("oneOf", node.get("allOf", []))) if o.get("type") != "null"]
        if not options:
            return node
        node = options[0]


def _generate(spec, node, name="", depth=0):
    node = _schema(spec, node)
    if "const" in node or "enum" in node:
        return node.get("const", node.get("enum", [None])[0])
    kind = node.get("type")
    if kind in ("integer", "number"):
        return 1
    if kind == "boolean":
        return False
    if kind == "array":
        return [_generate(spec, node.get("items", {}), name, depth + 1)] if depth < 4 else []
    if kind == "object" or "properties" in node:
        return {k: _generate(spec, v, k, depth + 1) for k, v in node.get("properties", {}).items()} if depth < 4 else {}
    return "@" if name in UNIQUE and depth else GOOD.get(name, "abc")


def _fresh(value):
    """``value`` with every "@" replaced, so that two creations never collide."""
    if isinstance(value, dict):
        return {k: _fresh(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_fresh(v) for v in value]
    if isinstance(value, str) and value.startswith("@"):
        return f"sw{next(_unique)}{value[1:]}"
    return value


def _mutations(body, where="body"):
    """``(where, body)`` with exactly one leaf replaced by an odd value, or one odd key added to an object."""
    if isinstance(body, dict):
        for key, value in body.items():
            for name, mutated in _mutations(value, f"{where}.{key}"):
                yield name, {**body, key: mutated}
        # Added, not renamed (a required key that goes missing is another matter), with a value of the map's own kind.
        yield f"{where} with a long key", {**body, "x" * 300: next(iter(body.values()), "abc")}
    elif isinstance(body, list):
        for index, value in enumerate(body[:1]):
            for name, mutated in _mutations(value, f"{where}[{index}]"):
                yield name, [mutated, *body[1:]]
    elif not isinstance(body, bool):
        for odd in ODD_NUMBERS if isinstance(body, (int, float)) else [ODD_STRING]:
            yield f"{where}={str(odd)[:24]!r}({len(str(odd))})", odd


class Sweep:
    def __init__(self, client, database_errors):
        self.client = client
        self.errors = database_errors
        self.failures = {}

    def call(self, label, where, method, url, **kwargs):
        del self.errors[:]
        response = self.client.request(method, url, **kwargs)
        errors = self.errors
        if where != "ordinary values" and response.status_code in (400, 422):
            errors = [e for e in errors if not isinstance(e, DataError)]
        if response.status_code == 500 or errors:
            cause = getattr(errors[0], "orig", errors[0]) if errors else None
            why = f"{type(cause).__name__}: {str(cause)[:200]}" if errors else response.text[:200]
            self.failures.setdefault(label, []).append(f"{where} -> {response.status_code}: {why}")
        return response


def _app():
    """The application as it ships: its global checks, core routers and plugin routers."""
    # Imported here: the module builds an application on import, which needs the database and plugin roots set up.
    from app.main import create_app

    app = create_app()

    @app.exception_handler(Exception)
    async def name_the_error(request, error):
        return PlainTextResponse(repr(error)[:300], status_code=500)

    # The loader logs and skips a router that fails to mount: the sweep must not shrink without a word.
    mounted = {route.split("/")[1] for route in app.openapi()["paths"]}
    shipped = {router.parent.parent.name for router in (_ROOT / "src" / "common" / "core").glob("*/api/router.py")}
    assert shipped <= mounted, f"plugin routers not mounted: {sorted(shipped - mounted)}"
    return app


def _seed(sweep):
    """Rows for the path parameters to point at, created through the API itself."""
    ids = {}

    def post(url, body, key=None, param=None):
        response = sweep.call(f"SEED POST {url}", "seed", "POST", url, json=body)
        assert response.status_code in (200, 201), f"seed POST {url} -> {response.status_code}: {response.text[:300]}"
        if key:
            ids[param] = response.json()[key]["id"]

    post("/users", {"username": "alice", "password": GOOD["password"], "email": "alice@example.com", "admin": True})
    post("/users/alice/login", {"ip": "1.2.3.4", "user_agent": "ua"})
    post("/services", {"server_name": SERVICE})
    post("/instances", {"hostname": "bw1", "name": "bw1", "port": 5000, "server_name": "bwapi", "method": "api"})
    post("/configs", {"service": SERVICE, "type": "server_http", "name": "c1", "data": "# x"})
    post("/templates", {"id": "tpl1", "name": "tpl1", "steps": [{"title": "s", "subtitle": "s"}]})
    post("/redirects", {"name": "r1", "from_path": "/a", "to_url": "https://example.com"}, "redirect", "redirect_id")
    post("/upstreams", {"name": "u1", "servers": [{"host": "10.0.0.1:80"}]}, "upstream", "upstream_id")
    post("/resource_groups", {"id": "g1", "name": "g1", "entries": [{"kind": "ip", "value": "10.0.0.1"}]})
    ids["group_id"] = "g1"
    post("/workflows", {"name": "w1", "definition": {}}, "workflow", "workflow_id")
    post("/selfsigned/certificates", {"name": "cert1", "common_name": SERVICE, "service_ids": [SERVICE]}, "certificate", "certificate_id")
    post("/users/alice/webauthn-credentials", {"credential_id": "cred1", "user_handle": "h", "public_key": "k", "name": "n"})
    return ids


def test_no_route_fails_on_the_database(db, tmp_path, monkeypatch):
    database_errors = []
    uri = db.sql_engine.url.render_as_string(hide_password=False)
    api_db = APIDatabase(db.logger, uri, log=False)

    def keep(context):
        # A value the driver itself cannot bind (SQLite past 64 bits) is not wrapped: keep what was raised.
        if not isinstance(context.sqlalchemy_exception, IntegrityError):
            database_errors.append(context.sqlalchemy_exception or context.original_exception)

    common = _ROOT / "src" / "common"
    configurator = Configurator(str(common / "settings.json"), str(common / "core"), [], [], {}, db.logger)
    assert db.init_tables([configurator.get_settings(), configurator.get_plugins("core"), [], []])[1] == ""
    assert db.initialize_db("1.7.0", "Docker") == ""
    db.save_config({"SERVER_NAME": "app1.example.com", "MULTISITE": "yes"}, "scheduler")

    # Plugins ship routers, tables and queries: the discovery roots are the image's, so point them at the tree.
    monkeypatch.setattr(plugin_extensions, "CORE_PLUGINS_PATH", str(common / "core"))
    monkeypatch.setattr(plugin_extensions, "PRO_PLUGINS_PATH", str(tmp_path / "pro"))
    monkeypatch.setattr(plugin_extensions, "EXTERNAL_PLUGINS_PATH", str(tmp_path / "external"))
    plugin_extensions.register_plugin_models(db.logger, db=db)
    Base.metadata.create_all(db.sql_engine, checkfirst=True)

    for engine in (db.sql_engine, api_db.sql_engine):
        event.listen(engine, "handle_error", keep)
    monkeypatch.setattr(api_utils, "_DB_INSTANCE", db)
    monkeypatch.setattr(api_utils, "_API_DB_INSTANCE", api_db)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=TOKEN, API_ROOT_PATH=None))
    monkeypatch.setattr(API, "request", lambda *a, **k: (False, "no instance in the route sweep", None, None))
    celery = MagicMock()
    for probe in ("active", "scheduled", "reserved", "stats"):
        getattr(celery.control.inspect.return_value, probe).return_value = {}
    monkeypatch.setattr(jobs_mod, "get_celery_app", lambda: celery)
    monkeypatch.setattr(config_mod.api_config, "API_RATE_LIMIT_ENABLED", "no")

    app = _app()
    client = TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {TOKEN}"}, raise_server_exceptions=False)
    sweep = Sweep(client, database_errors)
    try:
        good = GOOD | _seed(sweep)
        spec = app.openapi()
        order = ("get", "patch", "put", "post", "delete")
        operations = sorted(
            ((method, path, op) for path, item in spec["paths"].items() for method, op in item.items()), key=lambda o: (order.index(o[0]), o[1])
        )

        # Multipart bodies are not generated; sent first, while the service the files go to still exists.
        files = [("files", ("up.conf", b"# x", "text/plain"))]
        form = {"service": SERVICE, "type": "server_http"}
        for where, data in [("ordinary values", form), *((f"form {k}=NUL", form | {k: NUL}) for k in form)]:
            sweep.call("POST /configs/upload", where, "POST", "/configs/upload", files=files, data=data)

        for method, path, operation in operations:
            label = f"{method.upper()} {path}"
            parameters = operation.get("parameters", [])
            segments = [p["name"] for p in parameters if p["in"] == "path"]
            queries = [p for p in parameters if p["in"] == "query"]
            required = {p["name"]: good.get(p["name"], _generate(spec, p["schema"], p["name"])) for p in queries if p.get("required")}
            content = operation.get("requestBody", {}).get("content", {})
            body = None
            if "application/json" in content:
                body = BODIES.get(label, _generate(spec, content["application/json"]["schema"]))

            def url(odd=None, path=path, segments=segments):
                for name in segments:
                    path = path.replace("{%s}" % name, quote((odd or {}).get(name, good.get(name, "abc")), safe=""))
                return path

            def send(where, target, params=None, payload=None, method=method, label=label, required=required, body=body):
                kwargs = {"params": required | (params or {})} if required or params else {}
                if body is not None:
                    kwargs["json"] = _fresh(body if payload is None else payload)
                sweep.call(label, where, method, target, **kwargs)

            send("ordinary values", url())
            for name in segments:
                for odd in ODD_SEGMENTS:
                    send(f"path {name}={odd[:24]!r}({len(odd)})", url({name: odd}))
            for parameter in queries:
                name = parameter["name"]
                for value in [good.get(name, "abc"), *ODD_SEGMENTS]:
                    send(f"query {name}={value[:24]!r}({len(value)})", url(), params={name: value})
            if isinstance(body, dict):
                send("body with a NUL byte", url(), payload=body | {"nul": NUL})
            for where, mutated in _mutations(body) if body is not None else ():
                send(where, url(), payload=mutated)

        # The one value a caller sends before being anybody.
        headers = {"Authorization": "Basic " + b64encode(b"a\x00b:secret").decode()}
        for method, url in (("GET", "/bans"), ("POST", "/auth")):
            sweep.call(f"{method} {url}", "Basic username with a NUL byte", method, url, headers=headers)
    finally:
        client.close()
        api_db.close()

    report = "\n".join(f"{label}\n  " + "\n  ".join(found[:6]) for label, found in sorted(sweep.failures.items()))
    assert not sweep.failures, f"{len(sweep.failures)} route(s) failed on {db.sql_engine.name}:\n{report}"
