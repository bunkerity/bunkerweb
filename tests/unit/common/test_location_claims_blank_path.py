"""A blank path renders no ``location``, so it must claim no path either.

``reverse-proxy.conf``, ``grpc.conf`` and ``redirect.conf`` read the path of a rule from the merged
per-service config, key by key: a key that is present wins over the inherited one even when its
value is empty, and an empty operand (or a bare modifier such as ``~``) renders nothing. The
registry used to fall back to the inherited path -- and to the root -- for a blank, so it claimed a
location that was never rendered and refused a save NGINX would have accepted.

The plugin.json regex refuses a blank path, so only ``IGNORE_REGEX_CHECK=yes`` (or a value stored by
an older release) gets one this far; ``tests/unit/gen/test_blank_location_path_matches_render.py``
pins the same cases against the real renderer.
"""

import pytest

from location_claims import claim_counts, inline_family_conflict  # type: ignore

SERVER = "www.example.com"
MULTISITE = ["", f"{SERVER}_"]

# family label, trigger, path setting, switch that the family needs, a value for the trigger
FAMILIES = [
    ("reverse proxy", "REVERSE_PROXY_HOST", "REVERSE_PROXY_URL", {"USE_REVERSE_PROXY": "yes"}, "http://backend:8080"),
    ("gRPC", "GRPC_HOST", "GRPC_URL", {"USE_GRPC": "yes"}, "grpc://backend:50051"),
    ("redirect", "REDIRECT_TO", "REDIRECT_FROM", {}, "https://elsewhere.example.com"),
]
FAMILY = pytest.mark.parametrize("label,trigger,path,switch,target", FAMILIES, ids=[family[0] for family in FAMILIES])


def server(settings):
    return {f"{SERVER}_{key}": value for key, value in settings.items()}


@FAMILY
def test_a_service_blank_path_hides_the_inherited_one(label, trigger, path, switch, target):
    config = {trigger: target, path: "/shared", **switch, **server({path: ""})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_service_blank_path_with_no_inherited_one_claims_nothing_not_the_root(label, trigger, path, switch, target):
    config = {trigger: target, **switch, **server({path: ""})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_service_trigger_with_a_service_blank_path_claims_nothing(label, trigger, path, switch, target):
    config = {**switch, **server({trigger: target, path: ""})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_global_blank_path_is_inherited_by_a_service_trigger(label, trigger, path, switch, target):
    config = {path: "", **switch, **server({trigger: target})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_global_blank_path_is_overridden_by_a_service_path(label, trigger, path, switch, target):
    config = {trigger: target, path: "", **switch, **server({path: "/api"})}
    assert claim_counts(config, MULTISITE) == {"/api": [label]}


@FAMILY
def test_a_global_blank_path_with_a_global_trigger_claims_nothing(label, trigger, path, switch, target):
    config = {trigger: target, path: "", **switch}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_single_site_blank_path_claims_nothing(label, trigger, path, switch, target):
    assert claim_counts({trigger: target, path: "", **switch}, [""]) == {}


@FAMILY
def test_a_path_that_is_absent_everywhere_is_still_the_root(label, trigger, path, switch, target):
    assert claim_counts({trigger: target, **switch}, MULTISITE) == {"/": [label]}


@FAMILY
def test_only_the_suffix_with_the_blank_path_loses_its_claim(label, trigger, path, switch, target):
    config = {trigger: target, path: "/a", f"{trigger}_1": target, f"{path}_1": "", **switch}
    assert claim_counts(config, MULTISITE) == {"/a": [label]}


@FAMILY
@pytest.mark.parametrize("bare", ["~", "~*", "=", "^~", "= ", "^~  "])
def test_a_bare_modifier_has_no_operand_and_claims_nothing(label, trigger, path, switch, target, bare):
    assert claim_counts({trigger: target, path: bare, **switch}, MULTISITE) == {}


@FAMILY
def test_a_blank_path_does_not_collide_with_a_rule_on_the_root(label, trigger, path, switch, target):
    """The save the registry refused although only the redirect renders a location."""
    other = [other for other in FAMILIES if other[0] != label][0]
    config = {trigger: target, path: "", **switch, other[1]: other[4], other[2]: "/", **other[3]}
    assert claim_counts(config, MULTISITE) == {"/": [other[0]]}
    assert inline_family_conflict(config, SERVER, MULTISITE) == ""


@FAMILY
def test_a_trigger_made_of_spaces_still_renders_so_it_still_claims(label, trigger, path, switch, target):
    """The templates test ``value != ""``: whitespace is a value, and the location renders."""
    assert claim_counts({trigger: "  ", path: "/api", **switch}, MULTISITE) == {"/api": [label]}
