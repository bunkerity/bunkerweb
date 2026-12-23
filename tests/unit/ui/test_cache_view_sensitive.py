"""`GET /cache/<service>/<plugin>/<job>/<file>`: sensitive job-cache entries are for super administrators only.

The UI reaches the API with the admin `API_TOKEN`, so the API cannot tell which signed-in user is looking: the UI route
decides. It classifies the normalised name before the API is asked, and again on the STORED names the API reports (the
API looks the row up with the database collation, MariaDB/MySQL `_ci`: case-insensitive, trailing spaces ignored, so a
spelling the classifier does not recognise can still resolve a stored sensitive row).

The fake API below resolves like that column and answers like `routers/cache.py`: the JSON `file` block and the
`X-BW-Cache-*` download headers carry the stored names.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import quote

import pytest
from flask import Flask

PLACEHOLDER = b"PLACEHOLDER-BYTES"
LE_ARCHIVE = "folder:/var/cache/bunkerweb/letsencrypt/etc.tgz"
LE_TOKEN = "folder:_var_cache_bunkerweb_letsencrypt_etc.tgz"

# (plugin, job, stored name, bytes): every one is sensitive.
SENSITIVE_ROWS = [
    ("ui_sso", "ui-sso-secret", "secret", PLACEHOLDER),
    ("p", "j", "token.secret", PLACEHOLDER),
    ("p", "j", "state.secret.tgz", PLACEHOLDER),
    ("customcert", "custom-cert", "key.pem", PLACEHOLDER),
    ("customcert", "custom-cert", "default-server-key.pem", PLACEHOLDER),
    ("selfsigned", "self-signed", "key.pem", PLACEHOLDER),
    ("certificates", "deploy-certificates", "key.pem", PLACEHOLDER),
    ("letsencrypt", "certbot-new", "credentials_0123456789ab.ini", PLACEHOLDER),
    ("letsencrypt", "certbot-new", "gce-service-account.json", PLACEHOLDER),
    ("letsencrypt", "certbot-renew", LE_ARCHIVE, PLACEHOLDER),
    ("crowdsec", "crowdsec-conf", "crowdsec.conf", PLACEHOLDER),
    ("jobs", "failover-backup", "folder:/var/tmp/bunkerweb/failover.tgz", PLACEHOLDER),
    ("reverseproxy", "trusted-cert", "client-key.pem", PLACEHOLDER),
    ("reverseproxy", "trusted-cert", "grpc-client.key", PLACEHOLDER),
    ("crowdsec", "crowdsec-conf", "client.key", PLACEHOLDER),
]
ORDINARY_ROWS = [
    ("p", "j", "backup.json", b"hello"),
    ("p", "j", "SECRET", b"hello"),
    ("p", "j", "secret.txt", b"hello"),
    ("other", "other-job", "key.pem", b"hello"),
    ("customcert", "custom-cert", "cert.pem", b"hello"),
    ("letsencrypt", "certbot-new", "public_suffix_list.dat", b"hello"),
    ("other", "other-job", LE_ARCHIVE, b"hello"),
    ("crowdsec", "crowdsec-conf", "client.crt", b"hello"),
]
ROWS = SENSITIVE_ROWS + ORDINARY_ROWS

# (request plugin, job, UI path token for the name): the request spelling differs from the stored one but resolves to it.
COLLATION_VARIANTS = [
    ("ui_sso", "ui-sso-secret", "Secret"),
    ("UI_SSO", "UI-SSO-SECRET", "secret"),
    ("ui_sso ", "ui-sso-secret", "secret"),
    ("ui_sso", "ui-sso-secret ", "secret"),
    ("p", "j", "TOKEN.SECRET"),
    ("p ", "j", "token.secret"),
    ("customcert", "custom-cert", "KEY.PEM"),
    ("CustomCert", "Custom-Cert", "key.pem"),
    ("customcert ", "custom-cert", "key.pem"),
    ("customcert", "custom-cert ", "key.pem"),
    ("customcert", "custom-cert", "Default-Server-Key.PEM"),
    ("certificates", "deploy-certificates ", "key.pem"),
    ("letsencrypt", "certbot-new", "GCE-Service-Account.json"),
    ("letsencrypt ", "certbot-new", "credentials_0123456789ab.ini"),
    ("letsencrypt", "certbot-renew", LE_TOKEN + " "),
    ("letsencrypt", "certbot-renew ", LE_TOKEN),
    ("letsencrypt", "certbot-renew", "folder:_VAR_CACHE_BUNKERWEB_LETSENCRYPT_ETC.TGZ"),
    ("crowdsec", "crowdsec-conf ", "crowdsec.conf"),
    ("Jobs", "Failover-Backup", "folder:_var_tmp_bunkerweb_failover.tgz"),
    ("ReverseProxy", "Trusted-Cert", "CLIENT-KEY.PEM"),
    ("reverseproxy", "trusted-cert ", "grpc-client.key"),
]
NON_SUPER_ADMINS = [
    {"admin": False, "list_roles": ["reader"]},
    {"admin": False, "list_roles": ["writer"]},
    {"admin": False, "list_roles": ["admin"]},
]


def _same(left, right):
    return left.casefold().rstrip(" ") == right.casefold().rstrip(" ")


class FakeApi:
    """Resolves like a `*_general_ci` column and answers like `src/api/app/routers/cache.py` for an admin caller."""

    def __init__(self):
        self.calls = []

    def get_cache_file(self, service, plugin, job, filename, download=False):
        self.calls.append((plugin, job, filename, download))
        row = next((r for r in ROWS if _same(r[0], plugin) and _same(r[1], job) and _same(r[2], filename)), None)
        if row is None:
            raise AssertionError("not found: the API would answer 404")
        stored_plugin, stored_job, stored_file, content = row
        if download:
            headers = {
                "X-BW-Cache-Plugin": quote(stored_plugin, safe=""),
                "X-BW-Cache-Job": quote(stored_job, safe=""),
                "X-BW-Cache-File": quote(stored_file, safe=""),
            }
            return SimpleNamespace(content=content, headers=headers)
        return {
            "status": "success",
            "file": {
                "plugin": stored_plugin,
                "job_name": stored_job,
                "service": service,
                "file_name": stored_file,
                "data": content.decode(),
                "printable": True,
            },
        }


@pytest.fixture(scope="module")
def cache_route():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    module_name = "app.routes._cache_view_sensitive_test"
    route_path = Path(__file__).resolve().parents[3] / "src" / "ui" / "app" / "routes" / "cache.py"
    spec = importlib.util.spec_from_file_location(module_name, route_path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, module_name: module}):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def view(cache_route, monkeypatch):
    module = cache_route
    api = FakeApi()
    renders = []
    monkeypatch.setattr(module, "API_CLIENT", api)
    monkeypatch.setattr(module, "render_template", lambda name, **context: renders.append((name, context)) or "rendered")
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(module.cache)

    def call(user, plugin, job, filename, *, download=False):
        monkeypatch.setattr(module, "current_user", SimpleNamespace(**user))
        path = f"/cache/global/{quote(plugin, safe='')}/{quote(job, safe='')}/{quote(filename, safe=':')}"
        with app.test_request_context(path + ("?download=1" if download else "")):
            response = module.cache_view.__wrapped__("global", plugin, job, filename)
            if isinstance(response, str):
                return SimpleNamespace(status_code=200, body=response.encode())
            response.direct_passthrough = False
            return SimpleNamespace(status_code=response.status_code, body=response.get_data())

    call.api = api
    call.renders = renders
    return call


SUPER = {"admin": True, "list_roles": []}


@pytest.mark.parametrize("user", NON_SUPER_ADMINS, ids=["reader", "writer", "assigned-admin"])
@pytest.mark.parametrize("download", [False, True])
@pytest.mark.parametrize("plugin,job,name,_data", SENSITIVE_ROWS)
def test_a_sensitive_entry_is_refused_before_the_api_is_asked(view, user, download, plugin, job, name, _data):
    response = view(user, plugin, job, name, download=download)

    assert response.status_code == 403
    assert PLACEHOLDER not in response.body
    assert view.api.calls == []
    assert view.renders == []


@pytest.mark.parametrize("download", [False, True])
@pytest.mark.parametrize("plugin,job,name,_data", SENSITIVE_ROWS)
def test_the_super_administrator_reads_a_sensitive_entry(view, download, plugin, job, name, _data):
    response = view(SUPER, plugin, job, name, download=download)

    assert response.status_code == 200
    if download:
        assert response.body == PLACEHOLDER
    else:
        assert view.renders[-1][0] == "cache_view.html"


@pytest.mark.parametrize("user", NON_SUPER_ADMINS, ids=["reader", "writer", "assigned-admin"])
@pytest.mark.parametrize("download", [False, True])
@pytest.mark.parametrize("plugin,job,name,data", ORDINARY_ROWS)
def test_an_ordinary_entry_stays_open_to_every_signed_in_user(view, user, download, plugin, job, name, data):
    response = view(user, plugin, job, name, download=download)

    assert response.status_code == 200
    if download:
        assert response.body == data
    else:
        assert view.renders[-1][0] == "cache_view.html"


@pytest.mark.parametrize("user", NON_SUPER_ADMINS, ids=["reader", "writer", "assigned-admin"])
@pytest.mark.parametrize("download", [False, True])
@pytest.mark.parametrize("plugin,job,name", COLLATION_VARIANTS)
def test_a_collation_variant_of_a_sensitive_entry_gets_no_bytes(view, user, download, plugin, job, name):
    response = view(user, plugin, job, name, download=download)

    assert response.status_code == 403
    assert PLACEHOLDER not in response.body
    assert view.renders == []


@pytest.mark.parametrize("plugin,job,name", COLLATION_VARIANTS)
def test_the_super_administrator_still_reads_a_collation_variant(view, plugin, job, name):
    response = view(SUPER, plugin, job, name, download=True)

    assert response.status_code == 200 and response.body == PLACEHOLDER


@pytest.mark.parametrize(
    "plugin,job,name", [("P", "J", "NOTES.TXT"), ("customcert", "custom-cert", "CERT.PEM"), ("letsencrypt", "certbot-new", "PUBLIC_SUFFIX_LIST.DAT")]
)
def test_a_collation_variant_of_an_ordinary_entry_stays_readable(view, monkeypatch, plugin, job, name):
    monkeypatch.setattr(sys.modules[__name__], "ROWS", ROWS + [("p", "j", "notes.txt", b"hello")])

    response = view({"admin": False, "list_roles": ["reader"]}, plugin, job, name, download=True)

    assert response.status_code == 200
