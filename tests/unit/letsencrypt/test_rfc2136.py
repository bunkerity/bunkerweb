"""`rfc2136` on lego's `dnsupdate`: lower-case TSIG algorithms, no HMAC-MD5, and a refusal that keeps the certificate already issued."""

import ast
from itertools import permutations
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_certbot_new_readiness_gate import _load_definitions

import letsencrypt_providers as P
from letsencrypt_utils import extract_provider

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"

ITEMS = {"server": "10.0.0.1", "name": "key", "secret": "c2VjcmV0"}


@pytest.mark.parametrize(
    "lego_input,items",
    [("rfc2136", {**ITEMS, "algorithm": "HMAC-SHA512"}), ("dnsupdate", {"nameserver": "10.0.0.1", "tsig_algorithm": "HMAC-SHA512"})],
)
def test_algorithm_is_lowered(lego_input, items):
    assert P.translate_credentials("dnsupdate", lego_input, items).env["DNSUPDATE_TSIG_ALGORITHM"] == "hmac-sha512"


@pytest.mark.parametrize("extra", [{}, {"algorithm": "HMAC-MD5"}, {"algorithm": "hmac-md5.sig-alg.reg.int"}])
def test_rfc2136_refuses_md5_and_a_missing_algorithm(extra):
    logger = Mock()
    assert P.translate_credentials("dnsupdate", "rfc2136", {**ITEMS, **extra}, logger) is None
    message = logger.error.call_args.args[0]
    assert "HMAC-MD5" in message and "HMAC-SHA256" in message and "'algorithm'" in message
    assert "c2VjcmV0" not in message


def test_the_lego_name_and_a_tsig_file_need_no_algorithm():
    assert "DNSUPDATE_TSIG_ALGORITHM" not in P.translate_credentials("dnsupdate", "dnsupdate", {"nameserver": "10.0.0.1"}).env
    assert P.translate_credentials("dnsupdate", "rfc2136", {"server": "10.0.0.1", "tsig_file": "/run/secrets/tsig.key"}) is not None


@pytest.mark.parametrize("extra", [{}, {"name": "key"}], ids=["server-only", "no-secret"])
def test_a_missing_algorithm_is_refused_only_with_an_inline_key(extra):
    prov = P.translate_credentials("dnsupdate", "rfc2136", {"server": "10.0.0.1", **extra})
    assert (prov is None) is bool(extra)


def test_a_tsig_file_next_to_an_inline_key_needs_no_algorithm():
    assert P.translate_credentials("dnsupdate", "rfc2136", {**ITEMS, "tsig_file": "/run/secrets/tsig.key"}) is not None


# What lego's `parseNameserver` accepts: it adds the brackets and port 53 itself, and rejects `[address]` without a port.
@pytest.mark.parametrize(
    "server,port,expected",
    [
        ("ns.example.com", None, "ns.example.com"),
        ("ns.example.com", "5353", "ns.example.com:5353"),
        ("ns.example.com:53", "5353", "ns.example.com:53"),
        ("10.0.0.1", None, "10.0.0.1"),
        ("10.0.0.1", "5353", "10.0.0.1:5353"),
        ("10.0.0.1:53", None, "10.0.0.1:53"),
        ("2001:db8::1", None, "2001:db8::1"),
        ("2001:db8::1", "5353", "[2001:db8::1]:5353"),
        ("[2001:db8::1]", None, "2001:db8::1"),
        ("[2001:db8::1]", "5353", "[2001:db8::1]:5353"),
        ("[2001:db8::1]:53", None, "[2001:db8::1]:53"),
        ("[2001:db8::1]:53", "5353", "[2001:db8::1]:53"),
    ],
)
def test_nameserver_is_a_form_lego_accepts(server, port, expected):
    items = {**ITEMS, "algorithm": "hmac-sha256", "server": server, **({"port": port} if port else {})}
    assert P.translate_credentials("dnsupdate", "rfc2136", items).env["DNSUPDATE_NAMESERVER"] == expected


def test_a_refusal_names_the_service(monkeypatch):
    for index, item in enumerate(("server 10.0.0.1", "name key", "secret c2VjcmV0"), 1):
        monkeypatch.setenv(f"app_LETS_ENCRYPT_DNS_CREDENTIAL_ITEM_{index}", item)
    logger = Mock()
    assert extract_provider("app", "app_LETS_ENCRYPT_DNS_CREDENTIAL_ITEM", "rfc2136", logger=logger) is None
    assert any("[Service: app]" in call.args[0] for call in logger.error.call_args_list)


@pytest.mark.parametrize("auto", ["yes", "no"])
def test_refused_credentials_are_marked_only_for_a_service_that_wants_a_certificate(monkeypatch, auto):
    module = _load_definitions()
    module.IS_MULTISITE = False
    module.extract_provider = Mock(return_value=None)
    for key, value in {
        "SERVER_NAME": "app.example.com",
        "AUTO_LETS_ENCRYPT": auto,
        "LETS_ENCRYPT_CHALLENGE": "dns",
        "LETS_ENCRYPT_DNS_PROVIDER": "rfc2136",
    }.items():
        monkeypatch.setenv(key, value)
    _, config = module.build_service_config("app.example.com")
    assert config["activated"] is False
    assert config["credentials_refused"] is (auto == "yes")


def test_refused_credentials_keep_the_certificate_out_of_the_old_certificate_cleanup():
    """`LETS_ENCRYPT_CLEAR_OLD_CERTS=yes` deletes every lineage left `active: False`; the loop that sets it is cut out of the script."""
    existing = {"app": {"active": False}, "gone": {"active": False}}
    services = {"app": {"activated": False, "force_renew": False, "credentials_refused": True}}
    _run_existing_certificates_loop(services, existing)
    assert existing == {"app": {"active": True}, "gone": {"active": False}}


def _run_existing_certificates_loop(services, existing):
    loops = [
        node
        for node in ast.walk(ast.parse(CERTBOT_NEW.read_text(encoding="utf-8")))
        if isinstance(node, ast.For) and ast.unparse(node.target) == "(server_name, config)" and "force_renew" in ast.unparse(node)
    ]
    assert len(loops) == 1
    exec(  # noqa: S102  -- the code under test, read from the repo
        compile(ast.Module(body=loops, type_ignores=[]), "certbot-new.py", "exec"), {"services": services, "existing_certificates": existing}
    )


# A shared wildcard lineage: which services hold it, whether it is ordered, and whether `LETS_ENCRYPT_CLEAR_OLD_CERTS` spares it.
@pytest.mark.parametrize(
    "kinds,ordered,kept",
    [
        *((kinds, False, True) for kinds in permutations(("disabled", "refused"))),
        *((kinds, True, True) for kinds in permutations(("disabled", "refused", "usable"))),
        *((kinds, True, True) for kinds in permutations(("disabled", "usable"))),
        (("disabled",), False, False),
    ],
)
def test_a_shared_certificate_follows_its_best_service_whatever_the_order(monkeypatch, kinds, ordered, kept):
    module = _load_definitions()
    module.IS_MULTISITE = True
    module.LOGGER = Mock()
    module.bytes_hash = lambda data, algorithm: data
    module.extract_provider = lambda service, *_: None if service.startswith("refused") else P.DnsMultiProvider("dnsupdate", {})
    names = [f"{kind}.example.com" for kind in kinds]
    for kind, name in zip(kinds, names):
        for key, value in {
            "SERVER_NAME": name,
            "AUTO_LETS_ENCRYPT": "no" if kind == "disabled" else "yes",
            "LETS_ENCRYPT_CHALLENGE": "dns",
            "LETS_ENCRYPT_DNS_PROVIDER": "rfc2136",
            "USE_LETS_ENCRYPT_WILDCARD": "yes",
        }.items():
            monkeypatch.setenv(f"{name}_{key}", value)
    services = module.load_services(" ".join(names))
    assert list(services) == ["example.com"]
    assert services["example.com"]["activated"] is ordered
    # `unparsed`: a certificate on disk that nothing can be compared with, so the loop only decides whether it is still wanted.
    existing = {"example.com": {"active": False, "unparsed": True}}
    _run_existing_certificates_loop(services, existing)
    assert existing["example.com"]["active"] is kept
