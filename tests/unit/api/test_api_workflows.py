"""Workflow router response and rollback contracts.

The router ships inside the plugin, so it is loaded here the way the plugin loader loads
it — under a synthetic package, with FastAPI and ``app.utils`` stubbed — rather than through
a live app.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "src" / "common" / "core" / "workflows"
# Handlers take the request only to hand it to authorize_resource, which these tests stub.
REQUEST = object()


class _Router:
    def __init__(self, **_kwargs):
        pass

    def get(self, *_args, **_kwargs):
        return lambda function: function

    post = get
    patch = get
    put = get
    delete = get


class _JSONResponse:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.body = json.dumps(content).encode()


def _load_router():
    modules = {
        "fastapi": ModuleType("fastapi"),
        "fastapi.responses": ModuleType("fastapi.responses"),
        "app": ModuleType("app"),
        "app.utils": ModuleType("app.utils"),
        "app.auth": ModuleType("app.auth"),
        "app.routers": ModuleType("app.routers"),  # the parent the lock-refusal helper resolves under (see conftest.py)
        "app.auth.biscuit": ModuleType("app.auth.biscuit"),
        "bw_workflows": ModuleType("bw_workflows"),
        "bw_workflows.api": ModuleType("bw_workflows.api"),
    }
    modules["app"].__path__ = []
    modules["app.auth"].__path__ = []
    modules["app.routers"].__path__ = []
    modules["app.auth.biscuit"].authorize_resource = Mock()
    modules["fastapi"].Request = object
    modules["bw_workflows"].__path__ = [str(PLUGIN)]
    # Real path, so ``from .schemas import ...`` loads the plugin's own Pydantic models.
    modules["bw_workflows.api"].__path__ = [str(PLUGIN / "api")]
    modules["fastapi"].APIRouter = _Router
    modules["fastapi"].Query = lambda default=..., **_kwargs: default
    modules["fastapi.responses"].JSONResponse = _JSONResponse
    modules["app.utils"].get_db = Mock()

    saved = {name: sys.modules.get(name) for name in modules}
    sys.modules.update(modules)
    try:
        path = PLUGIN / "api" / "router.py"
        spec = importlib.util.spec_from_file_location("bw_workflows.api.router", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        schemas = sys.modules["bw_workflows.api.schemas"]
    finally:
        for name, previous in saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous
    return module, schemas


ROUTER, SCHEMAS = _load_router()


def _json(response):
    return json.loads(response.body)


def _rule(rule_id="r1"):
    return {
        "id": rule_id,
        "name": "block FR",
        "enabled": True,
        "condition": {"op": "country", "values": ["FR"]},
        "action": {"type": "block"},
        "threshold": None,
    }


def _workflow(services=None, rules=None):
    return {
        "id": "wf-1",
        "name": "login-protection",
        "description": "",
        "schema_version": 1,
        "rules_count": len(rules or []),
        "enabled_rules_count": len(rules or []),
        "services": services or [],
        "definition": {"schema_version": 1, "rules": rules or []},
    }


def test_list_contract(monkeypatch):
    db = Mock()
    db.get_workflows.return_value = {"items": [_workflow()], "total": 1, "offset": 0, "limit": 100}
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.list_workflows(search="", service_id="", offset=0, limit=100)

    assert response.status_code == 200
    body = _json(response)
    assert body["total"] == 1 and body["workflows"][0]["id"] == "wf-1"


def test_create_attaches_every_requested_service(monkeypatch):
    db = Mock()
    db.create_workflow.return_value = ("wf-1", "")
    db.attach_workflow.return_value = ""
    db.get_workflow_details.return_value = _workflow(["a.example.com", "b.example.com"])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    payload = SCHEMAS.WorkflowCreateRequest(name="login-protection", service_ids=["a.example.com", "b.example.com"])
    response = ROUTER.create_workflow(REQUEST, payload)

    assert response.status_code == 201
    assert db.attach_workflow.call_count == 2


def test_create_rolls_back_when_an_attachment_is_refused(monkeypatch):
    db = Mock()
    db.create_workflow.return_value = ("wf-1", "")
    # The second service is already at its rule budget, so the whole creation is undone.
    db.attach_workflow.side_effect = ["", "Service b.example.com would hold 101 active workflow rules"]
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    payload = SCHEMAS.WorkflowCreateRequest(name="login-protection", service_ids=["a.example.com", "b.example.com"])
    response = ROUTER.create_workflow(REQUEST, payload)

    assert response.status_code == 400
    assert db.delete_workflow.called
    assert db.detach_workflow.call_count == 2


def test_saving_an_invalid_definition_returns_the_anchored_errors(monkeypatch):
    db = Mock()
    errors = [{"path": "rules[0].condition.value", "code": "regex_invalid", "message": "Invalid regular expression"}]
    db.save_workflow_definition.return_value = ("Invalid regular expression", errors)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.save_workflow_definition("wf-1", SCHEMAS.WorkflowDefinitionRequest(definition={"schema_version": 1, "rules": []}))

    assert response.status_code == 400
    # The editor needs the path to anchor the message on the offending node.
    assert _json(response)["errors"] == errors


def test_validate_reports_invalid_without_failing_the_request(monkeypatch):
    db = Mock()
    errors = [{"path": "rules[0].condition", "code": "group_missing", "message": "Resource group ghost does not exist"}]
    db.validate_workflow_definition.return_value = (None, errors)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition={"schema_version": 1, "rules": []}))

    # A draft that does not validate is a successful answer to "is this valid?", not a 4xx.
    assert response.status_code == 200
    body = _json(response)
    assert body["valid"] is False and body["errors"] == errors


def test_validate_returns_a_summary_per_rule(monkeypatch):
    db = Mock()
    db.validate_workflow_definition.return_value = ({"schema_version": 1, "rules": [_rule()]}, [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition={"schema_version": 1, "rules": [_rule()]}))

    body = _json(response)
    assert body["valid"] is True
    assert body["summaries"] == [{"id": "r1", "summary": "If country is FR, then block"}]


def _crowdsec_rule():
    return {
        "id": "r1",
        "name": "answer the CrowdSec ban",
        "enabled": True,
        "condition": {"op": "crowdsec", "field": "remediation", "values": ["ban"]},
        "action": {"type": "block"},
        "threshold": None,
    }


def test_a_crowdsec_draft_warns_about_a_service_without_crowdsec(monkeypatch):
    """A notice, never a refusal: the leaf answers UNKNOWN there, so the rule simply never
    fires — but the operator has to learn that in the editor, not from the scheduler log."""
    db = Mock()
    definition = {"schema_version": 1, "rules": [_crowdsec_rule()]}
    db.validate_workflow_definition.return_value = (definition, [])
    db.get_config.return_value = {
        "a.example.com_USE_CROWDSEC": "no",
        "b.example.com_USE_CROWDSEC": "yes",
        "b.example.com_CROWDSEC_DEFER_TO_WORKFLOWS": "yes",
    }
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition=definition, service_ids=["a.example.com", "b.example.com"]))

    body = _json(response)
    assert body["valid"] is True
    assert [warning["service"] for warning in body["warnings"]] == ["a.example.com"]
    assert body["warnings"][0]["code"] == "crowdsec_disabled"
    assert db.get_config.call_args.kwargs["filtered_settings"] == ("USE_CROWDSEC", "CROWDSEC_DEFER_TO_WORKFLOWS")


def test_a_ban_draft_warns_about_a_service_that_does_not_defer(monkeypatch):
    """The editor has to say it too: CrowdSec is on, the leaf is answered, and the rule still
    cannot fire because CrowdSec applies the ban before the workflows run."""
    db = Mock()
    definition = {"schema_version": 1, "rules": [_crowdsec_rule()]}
    db.validate_workflow_definition.return_value = (definition, [])
    db.get_config.return_value = {"USE_CROWDSEC": "yes"}
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    body = _json(ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition=definition, service_ids=["a.example.com"])))

    assert [warning["code"] for warning in body["warnings"]] == ["crowdsec_defer_disabled"]
    assert "CROWDSEC_DEFER_TO_WORKFLOWS" in body["warnings"][0]["message"]

    # A captcha leaf reaches the workflows through the antibot delegation whatever the setting
    # says, so it must not be warned about.
    captcha = {"schema_version": 1, "rules": [dict(_crowdsec_rule(), condition={"op": "crowdsec", "field": "remediation", "values": ["captcha"]})]}
    db.validate_workflow_definition.return_value = (captcha, [])
    assert _json(ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition=captcha, service_ids=["a.example.com"])))["warnings"] == []


def test_the_editor_gets_the_warning_without_sending_its_attachments(monkeypatch):
    db = Mock()
    definition = {"schema_version": 1, "rules": [_crowdsec_rule()]}
    db.validate_workflow_definition.return_value = (definition, [])
    db.get_workflow_details.return_value = {"services": ["a.example.com"]}
    db.get_config.return_value = {"USE_CROWDSEC": "no"}
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition=definition, workflow_id="wf-1"))

    assert [warning["service"] for warning in _json(response)["warnings"]] == ["a.example.com"]
    db.get_workflow_details.assert_called_once_with("wf-1")


def test_a_draft_without_a_crowdsec_leaf_asks_the_database_nothing(monkeypatch):
    db = Mock()
    db.validate_workflow_definition.return_value = ({"schema_version": 1, "rules": [_rule()]}, [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition={"schema_version": 1, "rules": [_rule()]}, service_ids=["a.example.com"]))

    assert _json(response)["warnings"] == []
    db.get_config.assert_not_called()
    db.get_workflow_details.assert_not_called()


def test_a_budget_overflow_is_reported_as_a_field_error(monkeypatch):
    db = Mock()
    # The db layer emits the anchored triplet now, so the router no longer builds one by hand.
    errors = [{"path": "rules", "code": "budget_exceeded", "message": "Service a.example.com would hold 101 active workflow rules"}]
    db.validate_workflow_definition.return_value = ({"schema_version": 1, "rules": []}, errors)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition={"schema_version": 1, "rules": []}, service_ids=["a.example.com"]))

    body = _json(response)
    assert body["valid"] is False and body["errors"] == errors


def test_a_missing_challenge_credential_fails_validation_not_just_the_save(monkeypatch):
    """Validate ran fewer checks than save, so the editor said valid and Save answered 400."""
    db = Mock()
    message = "Service a.example.com cannot serve a hcaptcha challenge: ANTIBOT_HCAPTCHA_SITEKEY is not configured"
    errors = [{"path": "rules", "code": "provider_missing", "message": message}]
    db.validate_workflow_definition.return_value = ({"schema_version": 1, "rules": []}, errors)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.validate_workflow(SCHEMAS.WorkflowValidateRequest(definition={"schema_version": 1, "rules": []}, service_ids=["a.example.com"]))

    assert response.status_code == 200
    body = _json(response)
    assert body["valid"] is False and body["errors"] == errors


def test_missing_workflow_is_a_404(monkeypatch):
    db = Mock()
    db.get_workflow_details.return_value = None
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    assert ROUTER.get_workflow("ghost").status_code == 404
    assert ROUTER.get_workflow_definition("ghost").status_code == 404


def test_conflicts_map_to_409(monkeypatch):
    db = Mock()
    db.delete_workflow.return_value = "Workflow is attached to a service"
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    assert ROUTER.delete_workflow("wf-1").status_code == 409


def _test_request(**overrides):
    # A resolved lookup always carries a country, so the form ships one — the bare default
    # would be refused before the handler ever reaches the db.
    return SCHEMAS.WorkflowTestRequest(request=SCHEMAS.WorkflowTestRequestFacts(**{"country": "FR", **overrides}))


def _context(rules, *, security_mode="block", deny_status=403, is_draft=False, attached=True):
    return {
        "service": {"id": "a.example.com", "attached": attached, "is_draft": is_draft, "security_mode": security_mode, "deny_status": deny_status},
        "workflows": [{"id": "wf-1", "name": "login-protection", "definition": {"schema_version": 1, "rules": rules}}],
        "group_index": {},
    }


def test_a_match_reports_the_status_the_client_would_actually_see(monkeypatch):
    """A rule with no status of its own falls back to the instance's DENY_HTTP_STATUS."""
    db = Mock()
    db.test_workflow_definition.return_value = (_context([_rule()], deny_status=444), [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.test_workflow("wf-1", _test_request(country="FR"))

    body = _json(response)
    assert response.status_code == 200
    assert body["outcome"]["type"] == "match" and body["outcome"]["effective_status"] == 444
    assert body["outcome"]["enforced"] is True


def test_a_service_in_detect_mode_matches_but_does_not_enforce(monkeypatch):
    """The dangerous lie is "blocks with 403" on a service that blocks nothing."""
    db = Mock()
    db.test_workflow_definition.return_value = (_context([_rule()], security_mode="detect"), [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    body = _json(ROUTER.test_workflow("wf-1", _test_request(country="FR")))

    assert body["outcome"]["type"] == "match" and body["outcome"]["enforced"] is False


def test_a_query_string_in_the_test_uri_is_refused_not_silently_stripped(monkeypatch):
    """$uri carries the normalised path only, so accepting it would answer confidently wrong."""
    db = Mock()
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.test_workflow("wf-1", _test_request(uri="/login?next=/admin"))

    assert response.status_code == 400
    body = _json(response)
    assert body["errors"][0]["path"] == "request" and body["errors"][0]["code"] == "request_invalid"
    assert not db.test_workflow_definition.called


def test_a_draft_service_reports_that_nothing_runs_there_yet(monkeypatch):
    db = Mock()
    db.test_workflow_definition.return_value = (_context([_rule()], is_draft=True), [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    body = _json(ROUTER.test_workflow("wf-1", _test_request(country="FR")))

    assert body["outcome"] == {"type": "service_draft"}


def test_an_unattached_workflow_says_so_instead_of_inventing_a_ladder(monkeypatch):
    db = Mock()
    db.test_workflow_definition.return_value = ({"service": None, "workflows": [], "group_index": {}}, [])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    body = _json(ROUTER.test_workflow("wf-1", _test_request()))

    assert body["outcome"] == {"type": "not_attached"} and body["service"] is None


def test_an_invalid_draft_comes_back_in_the_shape_validate_uses(monkeypatch):
    """Same payload as /validate, so the editor paints it with the code it already has."""
    db = Mock()
    errors = [{"path": "rules[0].condition", "code": "ip_invalid", "message": "not an IP"}]
    db.test_workflow_definition.return_value = (None, errors)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    response = ROUTER.test_workflow("wf-1", _test_request())

    assert response.status_code == 200
    body = _json(response)
    assert body["valid"] is False and body["errors"] == errors


def test_testing_a_workflow_that_does_not_exist_is_a_404(monkeypatch):
    db = Mock()
    db.test_workflow_definition.return_value = (None, [{"path": "", "code": "not_found", "message": "Workflow not found"}])
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)

    assert ROUTER.test_workflow("ghost", _test_request()).status_code == 404


def test_attaching_authorizes_every_target_service_before_touching_the_database(monkeypatch):
    db = Mock()
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    refuse = Mock(side_effect=PermissionError)
    monkeypatch.setattr(ROUTER, "authorize_resource", refuse)

    for call in (
        lambda: ROUTER.create_workflow(REQUEST, SCHEMAS.WorkflowCreateRequest(name="policy", service_ids=["a.example.com"])),
        lambda: ROUTER.attach_workflow(REQUEST, "wf-1", SCHEMAS.WorkflowAttachmentRequest(service_id="a.example.com")),
        lambda: ROUTER.detach_workflow(REQUEST, "wf-1", "a.example.com"),
    ):
        with pytest.raises(PermissionError):
            call()
        refuse.assert_called_with(REQUEST, "services", "service_update", "a.example.com")
    assert db.method_calls == []
