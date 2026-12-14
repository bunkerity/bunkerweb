"""The create sequence of the New service wizard, design port part A, lane P-WIZARD (wave 29). Rows WZ-1, WZ-2, WZ-5 of `report-DESIGN-SYNC2-A.md`.

No single API call creates a service with its upstream, redirects, certificate and template layers, so a creation is a sequence
(app/models/service_new.py). The rule these tests pin, step by step:

- nothing exists before step 1: whatever it refuses (a stale configuration, 409; a taken name; an unreachable API; a PEM that is not a PEM,
  checked before the call) leaves NOTHING created;
- from step 2 the draft exists and is never rolled back: the first failing call stops the sequence, the calls before it are ``done``, the
  calls after it ``skipped``, and ``todo`` lists what is left to do;
- the service is always created as a draft, the settings of an automatic certificate travel with the creation call, a custom certificate
  is uploaded with the new service already in its ``service_ids``, and the template layers are the last call.

``BW_WIZARD_UI_ROOT`` points the file at another copy of ``src/ui/app`` (used to run it against the unfixed tree for the RED proof).
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
APP = Path(os.environ.get("BW_WIZARD_UI_ROOT") or REPO_ROOT / "src" / "ui" / "app")
sys.path.insert(0, str(REPO_ROOT / "src" / "ui"))

from app.api_client import ApiClientError, ApiUnavailableError  # noqa: E402


def _module():
    spec = importlib.util.spec_from_file_location("service_new_under_test", APP / "models" / "service_new.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeApi:
    """Records every call; ``fail`` maps a method name to the exception it raises, ``fail_nth`` a (method, n) to one for the n-th call."""

    def __init__(self, fail=None, fail_nth=None):
        self.calls = []
        self.fail = fail or {}
        self.fail_nth = fail_nth or {}

    def _call(self, method, /, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        count = sum(1 for call in self.calls if call[0] == method)
        if method in self.fail:
            raise self.fail[method]
        if (method, count) in self.fail_nth:
            raise self.fail_nth[(method, count)]
        return {"status": "success"}

    def create_service(self, *args, **kwargs):
        return self._call("create_service", *args, **kwargs)

    def attach_upstream(self, *args, **kwargs):
        return self._call("attach_upstream", *args, **kwargs)

    def attach_redirect(self, *args, **kwargs):
        return self._call("attach_redirect", *args, **kwargs)

    def attach_certificate(self, *args, **kwargs):
        return self._call("attach_certificate", *args, **kwargs)

    def upload_certificate(self, *args, **kwargs):
        return self._call("upload_certificate", *args, **kwargs)

    def update_service(self, *args, **kwargs):
        return self._call("update_service", *args, **kwargs)

    @property
    def names(self):
        return [call[0] for call in self.calls]


def _request(**changes):
    request = {
        "names": ["app.example.com", "www.example.com"],
        "upstream": "up-1",
        "redirects": ["rd-1", "rd-2"],
        "templates": ["low", "api"],
        "certificate": {"mode": "existing", "id": "cert-1"},
    }
    request.update(changes)
    return request


def _states(result):
    return [(step["step"], step["target"], step["state"]) for step in result["steps"]]


def test_a_complete_creation_runs_the_calls_in_the_written_order():
    sequence = _module()
    api = FakeApi()

    result = sequence.create_service_sequence(api, _request())

    assert api.names == ["create_service", "attach_upstream", "attach_redirect", "attach_redirect", "attach_certificate", "update_service"]
    assert result["outcome"] == "complete" and result["service"] == "app.example.com" and result["todo"] == []
    assert _states(result) == [
        ("service", "app.example.com", "done"),
        ("upstream", "up-1", "done"),
        ("redirect", "rd-1", "done"),
        ("redirect", "rd-2", "done"),
        ("certificate", "cert-1", "done"),
        ("templates", "low api", "done"),
    ]


def test_the_service_is_always_a_draft_and_carries_every_server_name():
    sequence = _module()
    api = FakeApi()

    sequence.create_service_sequence(api, _request())

    _, args, kwargs = api.calls[0]
    assert args == ("app.example.com www.example.com",)
    assert kwargs["is_draft"] is True
    assert kwargs["variables"]["SERVER_NAME"] == "app.example.com www.example.com"
    # No layer rides on the creation call: the layers are the last step, so they are applied only once everything else is attached.
    assert "USE_TEMPLATE" not in kwargs["variables"]


def test_the_attachments_name_the_new_service_and_the_layers_are_one_ordered_value():
    sequence = _module()
    api = FakeApi()

    sequence.create_service_sequence(api, _request())

    assert api.calls[1][1] == ("up-1", "app.example.com")
    assert api.calls[2][1] == ("rd-1", "app.example.com") and api.calls[3][1] == ("rd-2", "app.example.com")
    assert api.calls[4][1] == ("cert-1", "app.example.com") and api.calls[4][2] == {"primary": True}
    assert api.calls[5][1] == ("app.example.com",) and api.calls[5][2] == {"variables": {"USE_TEMPLATE": "low api"}}


def test_no_template_is_applied_unseen():
    sequence = _module()
    api = FakeApi()

    sequence.create_service_sequence(api, _request(templates=[], upstream="", redirects=[], certificate={"mode": "none"}))

    assert api.names == ["create_service"]
    assert "USE_TEMPLATE" not in api.calls[0][2]["variables"]


def test_a_service_with_neither_upstream_nor_redirect_is_valid():
    sequence = _module()
    api = FakeApi()

    result = sequence.create_service_sequence(api, _request(upstream="", redirects=[], templates=[], certificate={"mode": "none"}))

    assert result["outcome"] == "complete" and api.names == ["create_service"]


@pytest.mark.parametrize(
    "fails, failed_step, done, skipped",
    [
        ("attach_upstream", "upstream", ["service"], ["redirect", "redirect", "certificate", "templates"]),
        ("attach_certificate", "certificate", ["service", "upstream", "redirect", "redirect"], ["templates"]),
        ("update_service", "templates", ["service", "upstream", "redirect", "redirect", "certificate"], []),
    ],
)
def test_the_first_failing_call_stops_the_sequence_and_the_draft_is_kept(fails, failed_step, done, skipped):
    sequence = _module()
    api = FakeApi(fail={fails: ApiClientError("Upstream up-1 does not exist", status_code=404)})

    result = sequence.create_service_sequence(api, _request())

    assert result["outcome"] == "partial" and result["service"] == "app.example.com"
    assert [s["step"] for s in result["steps"] if s["state"] == "done"] == done
    assert [s["step"] for s in result["steps"] if s["state"] == "skipped"] == skipped
    failed = [s for s in result["steps"] if s["state"] == "failed"]
    assert len(failed) == 1 and failed[0]["step"] == failed_step and failed[0]["message"] == "Upstream up-1 does not exist" and failed[0]["status"] == 404
    # Nothing after the failing call ran, and nothing was undone: no delete, no detach.
    assert len(api.calls) == 1 + len(done) - 1 + 1
    assert not any(name.startswith(("delete", "detach")) for name in api.names)
    # What is left to do is named, in order, for the page.
    assert [step for step, _ in result["todo"]] == [failed_step] + skipped


def test_a_failing_redirect_skips_the_next_redirect_the_certificate_and_the_layers():
    sequence = _module()
    api = FakeApi(fail_nth={("attach_redirect", 1): ApiClientError("path already claimed", status_code=409)})

    result = sequence.create_service_sequence(api, _request())

    assert _states(result) == [
        ("service", "app.example.com", "done"),
        ("upstream", "up-1", "done"),
        ("redirect", "rd-1", "failed"),
        ("redirect", "rd-2", "skipped"),
        ("certificate", "cert-1", "skipped"),
        ("templates", "low api", "skipped"),
    ]
    assert api.names == ["create_service", "attach_upstream", "attach_redirect"]


def test_an_unreachable_api_after_the_draft_exists_is_a_partial_result():
    sequence = _module()
    api = FakeApi(fail={"attach_upstream": ApiUnavailableError("API unavailable")})

    result = sequence.create_service_sequence(api, _request())

    assert result["outcome"] == "partial"
    assert [s for s in result["steps"] if s["state"] == "failed"][0]["unavailable"] is True


def test_a_stale_configuration_creates_nothing_and_says_so():
    sequence = _module()
    api = FakeApi(fail={"create_service": ApiClientError("The configuration changed", status_code=409)})

    result = sequence.create_service_sequence(api, _request())

    assert result["outcome"] == "none" and result["refusal"] == "stale" and result["service"] == "" and result["steps"] == []
    assert api.names == ["create_service"]


def test_a_refused_creation_creates_nothing_and_carries_the_api_sentence():
    sequence = _module()
    api = FakeApi(fail={"create_service": ApiClientError("Service app.example.com already exists", status_code=400)})

    result = sequence.create_service_sequence(api, _request())

    assert result["outcome"] == "none" and result["refusal"] == "api" and result["message"] == "Service app.example.com already exists"
    assert api.names == ["create_service"]


def test_an_unreachable_api_at_creation_creates_nothing():
    sequence = _module()
    api = FakeApi(fail={"create_service": ApiUnavailableError("API unavailable")})

    result = sequence.create_service_sequence(api, _request())

    assert result["outcome"] == "none" and result["refusal"] == "unavailable"


def test_an_automatic_certificate_is_the_letsencrypt_plugins_own_settings_on_the_creation_call():
    sequence = _module()
    api = FakeApi()

    sequence.create_service_sequence(api, _request(upstream="", redirects=[], templates=[], certificate={"mode": "auto", "ca": "zerossl", "staging": False}))

    variables = api.calls[0][2]["variables"]
    assert variables["AUTO_LETS_ENCRYPT"] == "yes" and variables["LETS_ENCRYPT_SERVER"] == "zerossl"
    assert "USE_LETS_ENCRYPT_STAGING" not in variables
    assert api.names == ["create_service"]


def test_the_staging_switch_is_the_letsencrypt_staging_setting():
    sequence = _module()
    api = FakeApi()

    sequence.create_service_sequence(api, _request(upstream="", redirects=[], templates=[], certificate={"mode": "auto", "ca": "letsencrypt", "staging": True}))

    assert api.calls[0][2]["variables"]["USE_LETS_ENCRYPT_STAGING"] == "yes"


def test_a_custom_certificate_is_uploaded_with_the_new_service_already_attached():
    sequence = _module()
    api = FakeApi()
    certificate = {"mode": "custom", "name": "app_example_com", "pem": "-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----", "key": "k"}

    result = sequence.create_service_sequence(api, _request(upstream="", redirects=[], templates=[], certificate=certificate))

    assert api.names == ["create_service", "upload_certificate"] and result["outcome"] == "complete"
    _, args, kwargs = api.calls[1]
    assert args[0][1].read() == certificate["pem"].encode() and args[1][1].read() == b"k"
    assert kwargs["name"] == "app_example_com" and json.loads(kwargs["service_ids"]) == ["app.example.com"] and kwargs["primary"] == "true"


def test_a_custom_certificate_that_is_not_pem_creates_nothing_at_all():
    sequence = _module()
    api = FakeApi()

    result = sequence.create_service_sequence(
        api,
        _request(certificate={"mode": "custom", "name": "c", "pem": "nope", "key": "nope"}),
        pem_refusal=lambda certificate, key: "The certificate file is not a valid PEM certificate.",
    )

    assert result["outcome"] == "none" and result["refusal"] == "invalid" and api.calls == []


def test_a_failed_upload_leaves_the_draft_and_names_the_certificate_step():
    sequence = _module()
    api = FakeApi(fail={"upload_certificate": ApiClientError("The private key does not match the certificate", status_code=400)})

    result = sequence.create_service_sequence(
        api, _request(upstream="", redirects=[], templates=["low"], certificate={"mode": "custom", "name": "c", "pem": "p", "key": "k"})
    )

    assert result["outcome"] == "partial"
    assert _states(result) == [("service", "app.example.com", "done"), ("certificate", "c", "failed"), ("templates", "low", "skipped")]


# ---------------------------------------------------------------------------------------------
# parse_request: what the page may send. Anything refused here creates nothing.
# ---------------------------------------------------------------------------------------------
def test_parse_request_keeps_the_choices_in_order_once_each():
    sequence = _module()

    parsed, problem = sequence.parse_request(
        {
            "server_name": " a.example.com  b.example.com ",
            "upstream": " u ",
            "redirects": ["r1", "r2", "r1"],
            "templates": ["high", "low", "high"],
            "certificate": {"mode": "none"},
        }
    )

    assert problem == "" and parsed["names"] == ["a.example.com", "b.example.com"] and parsed["upstream"] == "u"
    assert parsed["redirects"] == ["r1", "r2"] and parsed["templates"] == ["high", "low"]


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {"server_name": ""},
        {"server_name": "a.example.com", "redirects": "r1"},
        {"server_name": "a.example.com", "templates": [1]},
        {"server_name": "a.example.com", "certificate": {"mode": "free"}},
        {"server_name": "a.example.com", "certificate": {"mode": "existing"}},
        {"server_name": "a.example.com", "certificate": {"mode": "auto", "ca": "other"}},
        {"server_name": "a.example.com", "certificate": {"mode": "custom", "name": "", "pem": "p", "key": "k"}},
        {"server_name": "a.example.com", "certificate": {"mode": "custom", "name": "c", "pem": "p", "key": ""}},
        {"server_name": " ".join(f"a{i}.example.com" for i in range(30))},
    ],
)
def test_parse_request_refuses_what_the_page_never_sends(data):
    sequence = _module()

    parsed, problem = sequence.parse_request(data)

    assert parsed is None and problem


def test_staging_only_means_something_for_letsencrypt():
    sequence = _module()

    parsed, _ = sequence.parse_request({"server_name": "a.example.com", "certificate": {"mode": "auto", "ca": "zerossl", "staging": True}})

    assert parsed["certificate"]["staging"] is False


def test_the_page_that_finishes_a_step_is_the_tab_of_the_first_step_left_undone():
    sequence = _module()

    assert sequence.finish_tab([("redirect", "r"), ("templates", "low")]) == "attachments"
    assert sequence.finish_tab([("templates", "low")]) == "template"
    assert sequence.finish_tab([]) == ""
