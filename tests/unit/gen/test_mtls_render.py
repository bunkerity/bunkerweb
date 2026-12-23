"""The mTLS server blocks: client verification stays on until the job's validated CA bundle is there.

``server-{http,stream}/mtls.conf`` point NGINX at the bundle and CRL the ``client-cert`` job published in the job
cache, never at the operator's own path: that file is validated by the job first and distributed to every instance.
The templates are rendered with plain Jinja and a stand-in ``pathlib``, so "the job published it" is the only input.
"""

from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader

CONFS = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "mtls" / "confs"
KINDS = ("server-http", "server-stream")

CACHE = "/var/cache/bunkerweb/mtls/app.example.com"
PLACEHOLDER = "ssl_client_certificate /usr/share/bunkerweb/core/mtls/misc/placeholder-ca.pem;"
OPERATOR_CA = "/etc/certs/operator-ca.pem"
OPERATOR_CRL = "/etc/certs/operator-crl.pem"

DEFAULTS = {
    "USE_MTLS": "yes",
    "SERVER_NAME": "app.example.com www.example.com",
    "MTLS_CA_CERTIFICATE": OPERATOR_CA,
    "MTLS_CRL": OPERATOR_CRL,
    "MTLS_VERIFY_CLIENT": "on",
    "MTLS_VERIFY_DEPTH": "2",
    "INTERCEPTED_ERROR_CODES": "400",
    "ERRORS": "",
    "INJECT_HEAD": "",
    "INJECT_BODY": "",
}


def render(kind, published=(), **overrides):
    """Directives of one template, without comments, up to the HTTP error location."""

    class CachedPath(PurePosixPath):
        def is_file(self):
            return str(self) in published

    env = Environment(  # same knobs as Templator._build_environment
        loader=FileSystemLoader(str(CONFS / kind)),
        lstrip_blocks=True,
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    text = env.get_template("mtls.conf").render({**DEFAULTS, "import": lambda _name: SimpleNamespace(Path=CachedPath), **overrides})
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    cut = next((i for i, line in enumerate(lines) if line.startswith("error_page")), len(lines))
    return lines[:cut]


@pytest.mark.parametrize("kind", KINDS)
def test_disabled_emits_nothing(kind):
    assert render(kind, USE_MTLS="no", published={f"{CACHE}/ca.pem"}) == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mode", ["on", "optional"])
def test_without_a_published_bundle_verification_points_at_the_placeholder(kind, mode):
    assert render(kind, MTLS_VERIFY_CLIENT=mode) == [PLACEHOLDER, f"ssl_verify_client {mode};", "ssl_verify_depth 2;"]


@pytest.mark.parametrize("kind", KINDS)
def test_optional_no_ca_needs_no_ca(kind):
    assert render(kind, MTLS_VERIFY_CLIENT="optional_no_ca") == ["ssl_verify_client optional_no_ca;", "ssl_verify_depth 2;"]


@pytest.mark.parametrize("kind", KINDS)
def test_the_published_bundle_and_crl_are_used_and_the_operator_paths_never(kind):
    assert render(kind, published={f"{CACHE}/ca.pem", f"{CACHE}/crl.pem"}) == [
        f"ssl_client_certificate {CACHE}/ca.pem;",
        f"ssl_crl {CACHE}/crl.pem;",
        "ssl_verify_client on;",
        "ssl_verify_depth 2;",
    ]
    assert f"ssl_crl {CACHE}/crl.pem;" not in render(kind, published={f"{CACHE}/ca.pem"})


@pytest.mark.parametrize("kind", KINDS)
def test_a_crl_alone_is_not_emitted(kind):
    assert not any(line.startswith("ssl_crl") for line in render(kind, published={f"{CACHE}/crl.pem"}))
