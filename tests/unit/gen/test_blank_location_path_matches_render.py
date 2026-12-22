"""The location registry and the templates agree on what a blank path renders: nothing.

``reverse-proxy.conf``, ``grpc.conf`` and ``redirect.conf`` read the path of a rule from the merged
per-service config, key by key: a key that is present wins over the inherited one even when it is
empty, and an empty operand renders no ``location`` at all. The registry (``location_claims``) used
to fall back to the inherited path, and to the root, so it claimed a location that was never
rendered: a blank-path rule next to a rule on ``/`` was refused at save time although NGINX would
have accepted the result.

A blank path is refused by the plugin.json regex, so these configurations only exist under
``IGNORE_REGEX_CHECK=yes`` (the fixture switches it on) or as a value stored by an older release.
Every case goes through the real ``save_config`` and the real ``Templator`` (``render_db_tree``), then
compares the ``location`` blocks of the three families with what the registry claims for the same
settings, in both directions.
"""

from re import findall

import pytest

from location_claims import claim_counts, rendered_location  # type: ignore

SERVICE = "app1.example.com"
PREFIXES = ["", f"{SERVICE}_"]

RP = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://backend:8080"}
GRPC = {"USE_GRPC": "yes", "GRPC_HOST": "grpc://backend:50051"}
REDIRECT = {"REDIRECT_TO": "https://elsewhere.example.com"}
FAMILIES = {
    "reverse proxy": (RP, "REVERSE_PROXY_HOST", "REVERSE_PROXY_URL"),
    "gRPC": (GRPC, "GRPC_HOST", "GRPC_URL"),
    "redirect": (REDIRECT, "REDIRECT_TO", "REDIRECT_FROM"),
}
SWITCH = {"USE_REVERSE_PROXY": "yes", "USE_GRPC": "yes"}
FILES = ("reverse-proxy.conf", "grpc.conf", "redirect.conf")


def _rendered(tree):
    """``rendered_location`` keys of every ``location`` the three families rendered for the service."""
    found = []
    for name, text in tree.items():
        if name.startswith(f"{SERVICE}/") and name.endswith(FILES):
            for modifier, operand in findall(r'^\s*location\s+(?:(\S+)\s+)?"(.*)"\s*\{', text, flags=8):
                found.append(rendered_location("", f"{modifier} {operand}" if modifier else operand))
    return sorted(found)


def _claimed(globals_, service):
    flat = {**globals_, **{f"{SERVICE}_{key}": value for key, value in service.items()}}
    return sorted(path for path, labels in claim_counts(flat, PREFIXES).items() for _ in labels)


def _case(family, globals_=None, service=None, host_at="global"):
    base, trigger, _ = FAMILIES[family]
    scoped = dict(globals_ or {}), dict(service or {})
    # the rule's own trigger lives at the scope the case asks for
    target = scoped[0] if host_at == "global" else scoped[1]
    target[trigger] = base[trigger]
    return {**{k: v for k, v in base.items() if k.startswith("USE_")}, **scoped[0]}, scoped[1]


CASES = []
for family, (base, trigger, path) in FAMILIES.items():
    for host_at in ("global", "service"):
        CASES += [
            pytest.param(family, {path: "/api"}, {path: ""}, host_at, id=f"{family}-{host_at}-host-service-blank-hides-global-path"),
            pytest.param(family, {}, {path: ""}, host_at, id=f"{family}-{host_at}-host-service-blank-no-global-path"),
            pytest.param(family, {path: ""}, {}, host_at, id=f"{family}-{host_at}-host-global-blank"),
            pytest.param(family, {path: ""}, {path: "/api"}, host_at, id=f"{family}-{host_at}-host-service-path-beats-global-blank"),
            pytest.param(family, {path: "/api"}, {}, host_at, id=f"{family}-{host_at}-host-inherited-path"),
            pytest.param(family, {}, {path: "/api"}, host_at, id=f"{family}-{host_at}-host-service-path"),
            pytest.param(family, {}, {}, host_at, id=f"{family}-{host_at}-host-no-path-anywhere"),
            pytest.param(family, {}, {path: "~"}, host_at, id=f"{family}-{host_at}-host-bare-modifier"),
        ]


@pytest.mark.parametrize("family,globals_,service,host_at", CASES)
def test_the_registry_claims_exactly_the_locations_the_templates_render(render_db_tree, db, monkeypatch, family, globals_, service, host_at):
    monkeypatch.setattr(db, "_ignore_regex_check", True)
    globals_, service = _case(family, globals_, service, host_at)
    tree = render_db_tree(globals_, {SERVICE: service})
    assert _claimed(globals_, service) == _rendered(tree)


def test_a_blank_path_rule_next_to_a_rule_on_the_root_is_not_refused_and_renders_one_root(render_db_tree, db, monkeypatch):
    """The false refusal: the reverse proxy renders nothing, only the redirect owns ``/``."""
    monkeypatch.setattr(db, "_ignore_regex_check", True)
    globals_ = {**RP, **SWITCH, **REDIRECT, "REDIRECT_FROM": "/"}
    tree = render_db_tree(globals_, {SERVICE: {"REVERSE_PROXY_URL": ""}})
    assert _rendered(tree) == ["/"]
