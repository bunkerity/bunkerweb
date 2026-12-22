"""Trigger and path of a location rule are each inherited on their own, as the templates read them.

``reverse-proxy.conf``, ``grpc.conf`` and ``redirect.conf`` loop over the merged per-service
config: the trigger (``*_HOST``, ``REDIRECT_TO``) picks the suffix, and the path of that suffix is
looked up in the same merged dict. A service value beats the global one *per key*, so a global
trigger with a service-only path renders the service path. The registry used to read the path only
under the prefix that held the trigger and claimed the global ``/`` instead, which let a redirect on
that very path through the save and reach NGINX as ``duplicate location``.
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
def test_a_global_trigger_with_a_service_only_path_claims_the_service_path(label, trigger, path, switch, target):
    config = {trigger: target, **switch, **server({path: "/api"})}
    assert claim_counts(config, MULTISITE) == {"/api": [label]}


@FAMILY
def test_a_service_trigger_with_a_global_path_claims_the_global_path(label, trigger, path, switch, target):
    config = {path: "/shared", **switch, **server({trigger: target})}
    assert claim_counts(config, MULTISITE) == {"/shared": [label]}


@FAMILY
def test_a_trigger_and_a_path_that_are_both_inherited_claim_the_global_path(label, trigger, path, switch, target):
    config = {trigger: target, path: "/shared", **switch}
    assert claim_counts(config, MULTISITE) == {"/shared": [label]}


@FAMILY
def test_a_service_path_beats_the_global_path_of_an_inherited_trigger(label, trigger, path, switch, target):
    config = {trigger: target, path: "/shared", **switch, **server({path: "/api"})}
    assert claim_counts(config, MULTISITE) == {"/api": [label]}


@FAMILY
def test_a_service_blank_trigger_frees_the_path_it_inherited(label, trigger, path, switch, target):
    config = {trigger: target, **switch, **server({trigger: "", path: "/api"})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_a_service_blank_path_hides_the_inherited_one(label, trigger, path, switch, target):
    # the template reads the merged key as it is, and renders no location for an empty path
    config = {trigger: target, path: "/shared", **switch, **server({path: ""})}
    assert claim_counts(config, MULTISITE) == {}


@FAMILY
def test_an_inherited_trigger_without_any_path_claims_the_root(label, trigger, path, switch, target):
    config = {trigger: target, **switch, **server({"SOMETHING_ELSE": "x"})}
    assert claim_counts(config, MULTISITE) == {"/": [label]}


@FAMILY
def test_only_the_suffix_whose_path_is_overridden_moves(label, trigger, path, switch, target):
    """Rule 0 and rule 1 are global; the service rewrites the path of rule 1 only."""
    config = {
        trigger: target,
        path: "/zero",
        f"{trigger}_1": target,
        f"{path}_1": "/one",
        **switch,
        **server({f"{path}_1": "/service-one"}),
    }
    assert claim_counts(config, MULTISITE) == {"/zero": [label], "/service-one": [label]}


@FAMILY
def test_a_service_path_on_a_suffix_the_service_does_not_trigger_claims_nothing(label, trigger, path, switch, target):
    config = {trigger: target, **switch, **server({f"{path}_1": "/orphan"})}
    assert claim_counts(config, MULTISITE) == {"/": [label]}


@FAMILY
def test_a_single_site_deployment_reads_its_one_scope(label, trigger, path, switch, target):
    config = {trigger: target, path: "/only", **switch}
    assert claim_counts(config, [""]) == {"/only": [label]}


def test_the_refusal_names_the_service_path_and_both_families():
    config = {
        "USE_REVERSE_PROXY": "yes",
        "REVERSE_PROXY_HOST": "http://backend:8080",
        **server({"REVERSE_PROXY_URL": "/api", "REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/api"}),
    }
    error = inline_family_conflict(config, SERVER, MULTISITE)
    assert SERVER in error and "/api" in error and "reverse proxy" in error and "redirect" in error, error


def test_a_service_path_that_differs_from_the_redirect_is_not_refused():
    config = {
        "USE_REVERSE_PROXY": "yes",
        "REVERSE_PROXY_HOST": "http://backend:8080",
        **server({"REVERSE_PROXY_URL": "/api", "REDIRECT_TO": "https://elsewhere.example.com", "REDIRECT_FROM": "/old"}),
    }
    assert inline_family_conflict(config, SERVER, MULTISITE) == ""
